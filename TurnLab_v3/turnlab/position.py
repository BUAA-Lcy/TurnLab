"""RoPE after a pause. Keep the prompt, weights and visible keys fixed.

The page size in the question is a token. Each KV page in this experiment
holds R tokens. We save and reuse exactly one complete page of the prompt.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from . import checkpoint
from .common import read
from .page_task import END, cases, prompt, render
from .resume import ATOL, RTOL, D, HQ, Decoder, rms, rotate

SHIFT = 7
REUSE = (4, 2)
EXAMPLES = ((4, 13), (2, 13))
MODES = ('full', 'resume', 'shift', 'reset')


class _Shifted(Decoder):
    """Both the saved keys and the new queries/keys use the shifted origin."""
    @staticmethod
    def _position(start, j):
        return SHIFT + start + j


class _Reset(Decoder):
    """Deliberate error confined to this experiment."""
    @staticmethod
    def _position(start, j):
        return j


def _models():
    model = checkpoint.load()
    # Share only the read-only weights. Each variant packs its own prefix.
    params = model.embedding, model.weights, model.output, model.checkpoint_sha256
    return dict(full=model, resume=model, shift=_Shifted._loaded(*params), reset=_Reset._loaded(*params))


def _inspect(model, ids, snapshot, trace):
    """Reconstruct the last query of layer 0 and read its actual five keys.

    The first layer lets us isolate angles before contextual states can differ.
    Return unscaled dot products, without the 1/sqrt(D) or the softmax.
    """
    r = trace.start
    positions = [model._position(0, j) for j in range(r)]
    positions.extend(model._position(r, j) for j in range(len(ids) - r))
    angle = positions[-1] * model.freq
    q = (rms(model.embedding[ids[-1]]) @ model.weights[0][0]).reshape(HQ, D)
    query = rotate(q, np.cos(angle), np.sin(angle))[0]
    old = [k[0] for k, _ in snapshot.layers[0].chunks()] if snapshot is not None else []
    keys = np.concatenate([*old, trace.k[0, 0]], axis=0)
    return dict(positions=positions, dots=np.einsum('td,d->t', keys, query).tolist())


def _compare(values, ref):
    if not np.isfinite(values).all():
        raise ValueError('词表分数应为有限数')
    delta = np.abs(values.astype(np.float64) - ref)
    failed = (delta > ATOL + RTOL * np.abs(ref.astype(np.float64))).sum(axis=-1)
    return values.argmax(axis=-1), delta.max(axis=-1), failed


def _scan(models, reuse, questions, examples):
    if type(reuse) is not int or reuse not in REUSE:
        raise ValueError('复用长度取 4 或 2')
    data = {name: [] for name in MODES}
    samples = {}
    for pair in questions:
        ids = prompt(*pair)
        rows = {}
        for name, model in models.items():
            if name == 'full':
                snapshot = None
                trace = model.full(ids)
            else:
                snapshot, _, _ = model.pause(ids[:reuse], page=reuse)
                trace = model.resume(ids, snapshot, require_tokens=reuse)
                if trace.start != reuse:
                    raise AssertionError('实际复用长度与实验条件不同')
            data[name].append(trace.logits)
            if pair in examples:
                choice, error, failed = _compare(trace.logits, data['full'][-1])
                rows[name] = dict(choice=int(choice), max_error=float(error), failed=int(failed),
                                  **_inspect(model, ids, snapshot, trace))
        if rows:
            samples[pair] = dict(page=pair[0], pos=pair[1], ids=list(ids), rows=rows)
    return {name: np.stack(values) for name, values in data.items()}, [samples[p] for p in examples]


def logits(reuse=4):
    """Four FP32 [224, 64] matrices in page_task.cases() order, first choice only."""
    return _scan(_models(), reuse, cases(), ())[0]


def example(page=4, pos=13, reuse=4):
    pair = (page, pos)
    return _scan(_models(), reuse, [pair], [pair])[1][0]


def material():
    """Small JSON report for the offline book. No generated token is fed back."""
    models = _models()
    groups = []
    for reuse in REUSE:
        values, examples = _scan(models, reuse, cases(), EXAMPLES)
        ref = values['full']
        stats = {}
        for mode in MODES[1:]:
            choices, errors, failures = _compare(values[mode], ref)
            same = choices == ref.argmax(axis=1)
            if mode != 'reset' and (failures.any() or not same.all()):
                raise AssertionError(f'R={reuse}，{mode} 与全量分数或首选词元不一致')
            stats[mode] = dict(passed=int((failures == 0).sum()), same=int(same.sum()),
                               stop=int((choices == END).sum()), max_error=float(errors.max()))
        groups.append(dict(reuse=reuse, count=len(ref), stats=stats, examples=examples))
    return dict(schema='turnlab/position/1', checkpoint_sha256=models['full'].checkpoint_sha256,
                shift=SHIFT, groups=groups)


def _check(actual, ref, path='position'):
    if type(actual) is type(ref):
        if isinstance(ref, dict) and actual.keys() == ref.keys():
            for k, v in ref.items():
                _check(actual[k], v, f'{path}.{k}')
            return
        if isinstance(ref, list) and len(actual) == len(ref):
            for i, v in enumerate(ref):
                _check(actual[i], v, f'{path}[{i}]')
            return
        if isinstance(ref, float):
            if path.endswith('.max_error') and actual < 0:
                raise ValueError(f'{path} 最大绝对差不能为负数')
            if np.isfinite(actual) and abs(actual-ref) <= ATOL + RTOL*abs(ref):
                return
        elif isinstance(ref, (int, str)) and actual == ref:
            return
    raise ValueError(f'{path} 与重新计算的记录不一致')


def verify(record):
    """Check the model digest and discrete fields exactly, then each archived float."""
    _check(record, material())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--page', type=int, help='题面页长，2 至 8')
    parser.add_argument('--pos', type=int, help='题面位置，0 至 31')
    parser.add_argument('--reuse', type=int, choices=REUSE, help='实际复用长度，等于实验中的 KV 页容量')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--verify', type=Path, help='重新执行两组并核对已有记录')
    group.add_argument('--out', type=Path, help='将两组摘要和例题写入新文件')
    args = parser.parse_args()
    if (args.out or args.verify) and any(v is not None for v in (args.page, args.pos, args.reuse)):
        parser.error('单题演示与整套实验请分开运行')
    try:
        if args.verify:
            verify(read(args.verify))
            print('Verified RoPE: 2 prefixes, 224 prompts each, 3 comparisons per prompt.')
        elif args.out:
            result = material()
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open('x', encoding='utf-8') as f:
                print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2), file=f)
            for group in result['groups']:
                print(f"R={group['reuse']}  共 {group['count']} 题")
                for name, r in group['stats'].items():
                    print(f"  {name}  分数通过 {r['passed']}  首选相同 {r['same']}  "
                          f"首选为止 {r['stop']}  最大绝对差 {r['max_error']:.6g}")
        else:
            reuse = args.reuse or 4
            sample = example(4 if args.page is None else args.page,
                             13 if args.pos is None else args.pos, reuse)
            print(f"{render(sample['ids'])}    KV 页容量与复用长度均为 {reuse}")
            for name, row in sample['rows'].items():
                print(f"{name}  位置 {row['positions']}  首选 {render([row['choice']])}  "
                      f"超差 {row['failed']}/64  最大绝对差 {row['max_error']:.6g}")
                print('  第一层头 0 末项查询与各键的内积  ' + '  '.join(f'{x:.6f}' for x in row['dots']))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
