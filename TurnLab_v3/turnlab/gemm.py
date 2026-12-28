"""The matrix multiplication chapter. Only the projection check uses NumPy.

python -m turnlab.gemm trace
python -m turnlab.gemm trace --example edge --row 2 --col 4 --block 2 --depth 2
python -m turnlab.gemm count --m 128 --n 17 --k 128
python -m turnlab.gemm verify
"""
import argparse
import json
from math import ceil

EXAMPLES = {
    "basic": ([[2, 5, 7], [3, 6, 8]],
              [[1, 2], [0, -1], [3, 1]]),
    "edge": ([[2, 5, 7], [3, 6, 8], [1, -1, 2]],
             [[1, 2, 0, 1, -2], [0, -1, 1, 2, 3], [3, 1, 2, 0, 1]]),
}
WIDTHS = (1, 8, 16, 17, 32, 64, 128)
SIDES = (128, 1024)
BLOCKS = (8, 16, 32)
TOKENS = (2, 5, 7, 3, 6, 8, 1, 4, 9)
PREFIX, PAGE = 6, 4


def _positive(*values, maximum=4096):
    if not all(type(x) is int and 1 <= x <= maximum for x in values):
        raise ValueError(f"各维度和步长须为 1 到 {maximum} 的正整数")


def count(m, n, k, block=16, depth=16):
    """One matrix product. FP16 inputs, FP32 output, no initial C read.

    'slots' counts a full padded inner loop even on partial tiles. It is
    neither the number of hardware instructions nor the task's FLOP count.
    """
    _positive(m, n, k, block, depth)
    gy, gx, rounds = ceil(m / block), ceil(n / block), ceil(k / depth)
    a, b, c = m*k*gx, k*n*gy, m*n
    return dict(m=m, n=n, k=k, block=block, depth=depth, gx=gx, gy=gy, rounds=rounds,
                load_a=a, load_b=b, writes=c, useful=m*n*k,
                slots=gx*gy*rounds*block*block*depth, flop=2*m*n*k,
                pen=m*n*(2*k-1), direct=4*m*n*k+4*c,
                tiled=2*(a+b)+4*c, once=2*(m*k+k*n)+4*c)


def trace(example="basic", row=1, col=0, block=2, depth=2):
    """Pack the two input panels for every round of the selected output block."""
    if example not in EXAMPLES:
        raise ValueError("例题须为 basic 或 edge")
    _positive(block, depth, maximum=16)
    a, b = EXAMPLES[example]
    m, k, n = len(a), len(b), len(b[0])
    if not (type(row) is type(col) is int and 0 <= row < m and 0 <= col < n):
        raise ValueError("所选行列超出输出矩阵")
    y0, x0 = row // block * block, col // block * block
    partial = [[0]*block for _ in range(block)]
    steps = []
    for p in range(0, k, depth):
        left = [[a[i][t] if i < m and t < k else None for t in range(p, p+depth)]
                for i in range(y0, y0+block)]
        right = [[b[t][j] if j < n and t < k else None for j in range(x0, x0+block)]
                 for t in range(p, p+depth)]
        # None distinguishes an out-of-range zero from a real zero in the data.
        for i in range(block):
            for j in range(block):
                for t in range(depth):
                    partial[i][j] += (left[i][t] or 0)*(right[t][j] or 0)
        steps.append(dict(start=p, a=left, b=right, partial=[line[:] for line in partial],
                          value=partial[row-y0][col-x0]))
    return dict(origin=[y0, x0], row=row, col=col, steps=steps,
                totals=count(m, n, k, block, depth))


def projections():
    """Compare scalar, row-at-a-time and batched projections against lesson 05.

    Only layer 0 is reconstructed from embeddings. Later layers depend on
    attention. Compare cached K after rotation and V before any reshape change.
    """
    import numpy as np
    from .resume import ATOL, D, Decoder, HKV, RTOL, rms, rotate

    model = Decoder(seed=7)
    snapshot, _, _ = model.pause(TOKENS[:PREFIX], page=PAGE)
    full, resumed = model.full(TOKENS), model.resume(TOKENS, snapshot)
    if resumed.start != 4:
        raise AssertionError("复用长度与例题不符")
    np.testing.assert_allclose(full.logits, resumed.logits, atol=ATOL, rtol=RTOL)
    rows = []
    for path, expected in (("full", full), ("resume", resumed)):
        start = expected.start
        x = np.stack([rms(model.embedding[t]) for t in TOKENS[start:]])
        for label, w in zip("QKV", model.weights[0][:3], strict=True):
            # With one token per column, A=W^T, B=X^T, C=Y^T.
            y = (w.T @ x.T).T
            per_row = np.stack([v @ w for v in x])
            scalar = np.array([[sum(float(l)*float(r) for l, r in zip(v, col, strict=True))
                                for col in w.T] for v in x])
            for reference in (scalar, per_row):
                np.testing.assert_allclose(y, reference, atol=ATOL, rtol=RTOL)
            error = None
            if label != "Q":  # The decoder's trace retains K and V only.
                v = y.reshape(len(x), HKV, D).copy()
                if label == "K":
                    for i in range(len(x)):
                        angle = (start+i) * model.freq
                        v[i] = rotate(v[i], np.cos(angle), np.sin(angle))
                target = expected.k if label == "K" else expected.v
                diff = v.transpose(1, 0, 2) - target[0]
                np.testing.assert_allclose(v.transpose(1, 0, 2), target[0], atol=ATOL, rtol=RTOL)
                error = float(np.abs(diff).max())
            rows.append(dict(path=path, start=start, projection=label,
                             m=w.shape[1], n=len(x), k=w.shape[0],
                             components=y.size, max_row_error=float(np.abs(y-per_row).max()),
                             max_scalar_error=float(np.abs(y-scalar).max()),
                             max_cache_error=error))
    return rows


def material():
    return dict(examples=EXAMPLES, widths=WIDTHS, sides=SIDES, blocks=BLOCKS,
                sizes=[count(side, n, side, b, 16)
                       for side in SIDES for n in WIDTHS for b in BLOCKS],
                tokens=TOKENS, prefix=PREFIX, page=PAGE)


def describe(t):
    return (f"输出块网格 {t['gx']} 列 × {t['gy']} 行，沿 K 分 {t['rounds']} 轮。\n"
            f"全矩阵读 A、B 各 {t['load_a']}、{t['load_b']} 个元素，写 C {t['writes']} 个元素。\n"
            f"有效乘加 {t['useful']} 次，补齐后共 {t['slots']} 个乘加位置。\n"
            f"按笔算计 {t['pen']} 次运算，按乘加计 {t['flop']} FLOP。\n"
            f"含输出写回的有效字节数　逐元素 {t['direct']}，分块 {t['tiled']}，各读一次 {t['once']}。\n"
            "以上采用 FP16 输入与 FP32 输出。未测量硬件流量或运行时间。")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    cmds = ap.add_subparsers(dest="cmd", required=True)
    show = cmds.add_parser("trace", help="核对指定位置的每轮部分和")
    show.add_argument("--example", choices=EXAMPLES, default="basic")
    calc = cmds.add_parser("count", help="改变形状与分块方式")
    check = cmds.add_parser("verify", help="复算第 05 课解码器的第一层投影，需要 NumPy")
    for item in (show, calc, check):
        item.add_argument("--json", action="store_true")
    for key, value in (("row", 1), ("col", 0), ("block", 2), ("depth", 2)):
        show.add_argument("--"+key, type=int, default=value)
    for key, value in (("m", 128), ("n", 16), ("k", 128), ("block", 16), ("depth", 16)):
        calc.add_argument("--"+key, type=int, default=value)
    args = vars(ap.parse_args())
    cmd, raw = args.pop("cmd"), args.pop("json")
    try:
        if cmd == "verify":
            data = projections()
        else:
            data = (trace if cmd == "trace" else count)(**args)
    except (ValueError, ImportError) as exc:
        ap.error(str(exc))
    if raw:
        print(json.dumps(data, ensure_ascii=False, allow_nan=False))
    elif cmd == "verify":
        for item in data:
            err = item["max_cache_error"]
            print(f"{item['path']}  {item['projection']}  M,N,K = {item['m']},{item['n']},{item['k']}  "
                  f"最大绝对差　逐位置 {item['max_row_error']:.3g}，逐项 {item['max_scalar_error']:.3g}，"
                  f"缓存 {err if err is not None else '无 Q 缓存'}")
        print("第一层投影与末位 logits 数值检查通过。未测量加速比。")
    elif cmd == "trace":
        print(f"选中 C({data['row']}, {data['col']})。块的左上角为 {data['origin']}，null 表示越界补零。")
        for i, step in enumerate(data["steps"]):
            print(f"第 {i} 轮　A {json.dumps(step['a'])}，B {json.dumps(step['b'])}，部分和 {step['value']}")
        print(describe(data["totals"]))
    else:
        print(describe(data))


if __name__ == "__main__":
    main()
