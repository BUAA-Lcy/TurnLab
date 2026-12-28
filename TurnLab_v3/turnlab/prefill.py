"""Multi-row causal GQA with an already computed prefix, using NumPy.

Q and Y have shape [Hq,L,D], K and V [Hkv,P+L,D]. Row i may read keys
0 through P+i inclusive. Reverse traversal changes the order of key tiles only.

python -m turnlab.prefill
python -m turnlab.prefill --prefix 2 --rows 2 --cols 2 --reverse --json
python -m turnlab.prefill --verify
"""
import argparse
from contextlib import contextmanager
from itertools import islice, product
import json

import numpy as np

from .axes import INPUTS


@contextmanager
def _checked(precision):
    # exp of a very negative difference may safely round to zero. An overflowing
    # dot product or unnormalized weighted sum cannot be used as an answer.
    try:
        with np.errstate(over='raise', invalid='raise', divide='raise', under='ignore'):
            yield
    except FloatingPointError as exc:
        raise ValueError(f'{precision} 中间结果超出数值范围，请检查输入的数量级') from exc


def _finite(values):
    # Some BLAS implementations do not propagate floating-point status flags.
    if not np.isfinite(values).all():
        raise FloatingPointError('nonfinite arithmetic result')


def _arrays(q, k, v, prefix, dtype):
    q, k, v = (np.asarray(x) for x in (q, k, v))
    if q.ndim != 3 or k.ndim != 3 or k.shape != v.shape:
        raise ValueError('需要 Q[Hq,L,D] 和形状相同的 K、V[Hkv,P+L,D]')
    if min(*q.shape, *k.shape) < 1 or q.shape[2] != k.shape[2] or q.shape[0] % k.shape[0]:
        raise ValueError('各轴须非空，头维数相同，查询头数为键值头数的整数倍')
    if type(prefix) is not int or prefix < 0 or k.shape[1] != prefix + q.shape[1]:
        raise ValueError('P 须为非负整数，键的总行数须等于 P + L')
    if any(x.dtype.kind not in 'fiu' for x in (q, k, v)):
        raise ValueError('输入须是实数数组')
    with np.errstate(over='ignore'):
        arrays = tuple(x.astype(dtype, copy=False) for x in (q, k, v))
    if not all(np.isfinite(x).all() for x in arrays):
        raise ValueError('输入须能用相应精度表示为有限数')
    return arrays


@_checked('FP64')
def reference(q, k, v, prefix=0):
    """Independent FP64 oracle. Slice the visible prefix of each row directly."""
    q, k, v = _arrays(q, k, v, prefix, np.float64)
    heads, length, dim = q.shape
    out = np.empty_like(q)
    for h in range(heads):
        group = h * k.shape[0] // heads
        for i in range(length):
            end = prefix + i + 1
            scores = (k[group, :end] * q[h, i]).sum(axis=1) / np.sqrt(dim)
            _finite(scores)
            weights = np.exp(scores - scores.max())
            weights /= weights.sum()
            out[h, i] = (weights[:, None] * v[group, :end]).sum(axis=0)
    _finite(out)
    return out


@_checked('FP32')
def tiled(q, k, v, prefix=0, rows=2, cols=2, reverse=False, *, return_stats=False):
    """Online FP32 attention. Only a single rows × cols score tile is live.

    Counts include all query heads. 'computed' counts evaluated dot products,
    including masked cells inside visited tiles. 'pairs' counts permitted pairs.
    'empty_rows' counts row/visited-tile intersections with no permitted key.
    """
    if any(type(x) is not int or x < 1 for x in (rows, cols)):
        raise ValueError('行块和列块大小须为正整数')
    if type(reverse) is not bool or type(return_stats) is not bool:
        raise ValueError('reverse 和 return_stats 须为布尔值')
    q, k, v = _arrays(q, k, v, prefix, np.float32)
    heads, length, dim = q.shape
    group, total = heads // k.shape[0], k.shape[1]
    scale = np.float32(dim ** -0.5)
    out = np.empty_like(q)
    stats = dict(tiles=0, visited=0, skipped=0, full=0, partial=0, empty_rows=0,
                 pairs=0, computed=0, max_score_elements=0)
    starts = range(0, total, cols)
    if reverse:
        starts = starts[::-1]

    for h in range(heads):
        kh, vh = k[h // group], v[h // group]
        for i in range(0, length, rows):
            query = q[h, i:i+rows]
            r = len(query)
            last = prefix + i + np.arange(r)
            # m is the running maximum, z the rescaled mass, a the weighted sum.
            m = np.full(r, -np.inf, dtype=np.float32)
            z = np.zeros(r, dtype=np.float32)
            a = np.zeros((r, dim), dtype=np.float32)
            for j in starts:
                stats['tiles'] += 1
                if j > last[-1]:
                    stats['skipped'] += 1
                    continue
                end = min(j + cols, total)
                scores = np.matmul(query, kh[j:end].T)
                _finite(scores)
                scores *= scale
                allowed = np.arange(j, end)[None, :] <= last[:, None]
                scores[~allowed] = -np.inf

                # The first 'empty' rows see no key in this tile. Leave their
                # state untouched, even if m is still -inf in reverse traversal.
                empty = max(0, j - prefix - i)
                stats['visited'] += 1
                stats['full' if end-1 <= last[0] else 'partial'] += 1
                stats['empty_rows'] += empty
                stats['pairs'] += int(allowed.sum())
                stats['computed'] += scores.size
                stats['max_score_elements'] = max(stats['max_score_elements'], scores.size)

                active = slice(empty, None)
                s = scores[active]
                new_m = np.maximum(m[active], s.max(axis=1))
                factor = np.exp(m[active] - new_m)
                s -= new_m[:, None]
                np.exp(s, out=s)  # Reuse the score tile for unnormalized weights.
                z[active] = z[active]*factor + s.sum(axis=1)
                a[active] = a[active]*factor[:, None] + s @ vh[j:end]
                _finite(a[active])
                m[active] = new_m
                del s, scores, allowed  # Drop the view before allocating another score tile.
            out[h, i:i+r] = a / z[:, None]
    _finite(out)
    return (out, stats) if return_stats else out


def example(prefix=0):
    """The first query head from §6.2, held constant as the allowed interval grows."""
    if type(prefix) is not int or not 0 <= prefix <= 3:
        raise ValueError('例题的前缀长度取 0、1、2 或 3')
    row = np.asarray(INPUTS['u'][0], dtype=np.float32) * np.float32(2*np.log(2))
    q = np.broadcast_to(row, (1, 4-prefix, 4)).copy()
    k, v = (np.asarray(INPUTS[key][:1], dtype=np.float32) for key in ('k', 'v'))
    return q, k, v


def demo(prefix=0, rows=2, cols=2, reverse=False):
    q, k, v = example(prefix)
    y, stats = tiled(q, k, v, prefix, rows, cols, reverse, return_stats=True)
    truth = reference(q, k, v, prefix)
    np.testing.assert_allclose(y, truth, rtol=2e-6, atol=2e-6)
    return dict(prefix=prefix, rows=rows, cols=cols, reverse=reverse, stats=stats,
                first=y[0, :, 0].tolist(), output=y[0].tolist(), max_abs=float(np.max(np.abs(y-truth))))


def check_decoder(model, ids, snapshot=None, *, rows=3, cols=2, reverse=False):
    """Check a layer-at-a-time forward pass against the original token-at-a-time decoder.

    The original decoder determines safe reuse. Its outputs are only comparison
    targets. The batched path obtains old K/V from the snapshot's physical pages.
    """
    from .resume import ATOL, RTOL, D, HQ, HKV, WIDTH, rms, rotate

    ids = tuple(ids)
    target = model.full(ids) if snapshot is None else model.resume(ids, snapshot)
    start = target.start
    length = len(ids) - start
    x = model.embedding[list(ids[start:])]
    angles = [pos * model.freq for pos in range(start, len(ids))]
    rotation = [(np.cos(angle), np.sin(angle)) for angle in angles]

    def rotated(projected, heads):
        batch = projected.reshape(length, heads, D)
        return np.stack([rotate(batch[i], c, s) for i, (c, s) in enumerate(rotation)], axis=1)

    def compare(actual, expected):
        np.testing.assert_allclose(actual, expected, atol=ATOL, rtol=RTOL)
        return float(np.max(np.abs(actual-expected)))

    layers = []
    for index, (wq, wk, wv, wo, up, down) in enumerate(model.weights):
        norm = np.stack([rms(row) for row in x])
        q = rotated(norm @ wq, HQ)
        k = rotated(norm @ wk, HKV)
        v = (norm @ wv).reshape(length, HKV, D).transpose(1, 0, 2)
        k_error = compare(k, target.k[index])
        v_error = compare(v, target.v[index])
        if start:
            # Gather only complete, safe pages. This CPU demonstration copies them.
            pages = tuple(islice(snapshot.layers[index].chunks(), start // snapshot.page))
            k = np.concatenate([old_k for old_k, _ in pages] + [k], axis=1)
            v = np.concatenate([old_v for _, old_v in pages] + [v], axis=1)
        y, stats = tiled(q, k, v, start, rows, cols, reverse, return_stats=True)
        x = x + y.transpose(1, 0, 2).reshape(length, WIDTH) @ wo
        x = x + np.maximum(np.stack([rms(row) for row in x]) @ up, 0) @ down
        layers.append(dict(layer=index, k_error=k_error, v_error=v_error, stats=stats))

    logits = np.stack([rms(row) for row in x]) @ model.output
    # Decoder.full exposes only the last logits. Truncate at each position to
    # obtain independent answers for *all* rows, including the first new one.
    expected = np.stack([model.full(ids[:end]).logits for end in range(start+1, len(ids)+1)])
    error = max(compare(logits, expected), compare(logits[-1], target.logits))
    return dict(prefix=start, length=length, reverse=reverse, layers=layers,
                checked_logits=logits.size, logits_error=error, passed=True)


def verify():
    """All example partitions and both full and resumed two-layer decoder paths."""
    from .gemm import TOKENS, PREFIX, PAGE
    from .resume import Decoder

    errors = [demo(p, r, c, backwards)['max_abs']
              for p, r, c, backwards in product(range(4), range(1, 5), range(1, 5), (False, True))]
    model = Decoder(seed=7)
    snapshot, _, _ = model.pause(TOKENS[:PREFIX], page=PAGE)
    checks = [check_decoder(model, TOKENS, cache, reverse=backwards)
              for cache, backwards in product((None, snapshot), (False, True))]
    return dict(examples=len(errors), example_max_abs=max(errors), tokens=list(TOKENS),
                pause=PREFIX, page=PAGE, decoder=checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--prefix', type=int, default=0, choices=range(4), help='已经处理的位置数')
    parser.add_argument('--rows', type=int, default=2, help='每块查询行数')
    parser.add_argument('--cols', type=int, default=2, help='每块键列数')
    parser.add_argument('--reverse', action='store_true', help='从后向前访问键块')
    parser.add_argument('--verify', action='store_true', help='另核对所有例题分块及两层解码器')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    try:
        result = demo(args.prefix, args.rows, args.cols, args.reverse)
        if args.verify:
            result['verify'] = verify()
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
        return
    order = '逆序' if args.reverse else '正序'
    print(f'已处理 {args.prefix} 个位置，按 {args.rows} 行、{args.cols} 列分块，{order}访问键块。')
    for pos, value in enumerate(result['first'], args.prefix):
        print(f'第 {pos} 号位置可见第 0 至 {pos} 号键，输出的第一分量为 {value:.8g}。')
    s = result['stats']
    print(f"共 {s['tiles']} 块，跳过 {s['skipped']} 块，完整可见 {s['full']} 块，部分可见 {s['partial']} 块。")
    print(f"实际计算 {s['computed']} 个点积，其中 {s['pairs']} 个参与归一化。与 FP64 对照的最大绝对差为 {result['max_abs']:.4g}。")
    if args.verify:
        checks = result['verify']
        print(f"已核对 {checks['examples']} 组例题。另用两层解码器在第 {checks['pause']} 个词元后暂停，每页 {checks['page']} 个位置。")
        for item in checks['decoder']:
            order = '逆序' if item['reverse'] else '正序'
            print(f"{order}，复用 {item['prefix']} 个位置，计算 {item['length']} 行。两层 K、V 核对通过，"
                  f"{item['checked_logits']} 个 logits 的最大绝对差为 {item['logits_error']:.4g}。")
        print('这里按逻辑页序拼接旧键值，实际复制了前缀。数值对照没有测量设备性能。')


if __name__ == '__main__':
    main()
