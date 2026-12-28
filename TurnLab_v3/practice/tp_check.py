"""张量并行判题。独立核对两个进程各自发送的矩阵及合并后的结果。"""
import argparse
import random


HINTS = (
    "先写出两行数据的左右两段。按列拼接时，第 0 行的右段应接在哪一段之后？",
    "按位置求和时，第 i 行第 j 列的部分积只用本地的 K 项。先对 z 取正部，再乘权重，保留乘积的符号。",
    "send 中 rows 为 None 就返回激活结果。merge 中 u 为 None 就将两份部分积逐项相加。最后对每行加同一份偏置。",
)


def _readonly(matrix):
    return tuple(tuple(row) for row in matrix)


def _check(label, expected, fn, *args):
    try:
        got = fn(*args)
    except NotImplementedError:
        raise SystemExit("请在 practice/tp_starter.py 作答，可用 --hint 1 查看提示。")
    except Exception as exc:
        raise SystemExit(f"{label}\n出现 {type(exc).__name__}　{exc}")
    if (type(got) is not list or any(type(row) is not list or any(type(x) is not int for x in row)
                                     for row in got) or got != expected):
        raise SystemExit(f"{label}\n期望 {expected!r}\n得到 {got!r}")
    return _readonly(got)


def judge(send, merge, label, z, u, bias):
    # 用按行、按列取内积的整矩阵算法独立求解。
    m, k, d = len(z), len(u) // 2, len(bias)
    h = [[max(0, x) for x in row] for row in z]
    y = [[sum(x * w for x, w in zip(row, col)) + b
          for col, b in zip(zip(*u), bias)] for row in h]
    for mode in ("gather", "reduce"):
        where = f"{label}　{mode}　M={m}，K={k}，D={d}"
        parts = []
        for rank in (0, 1):
            start, end = rank * k, (rank + 1) * k
            local = _readonly(row[start:end] for row in z)
            if mode == "gather":
                rows = None
                expected = [row[start:end] for row in h]
            else:
                rows = _readonly(u[start:end])
                expected = [[sum(row[t] * u[t][j] for t in range(start, end))
                             for j in range(d)] for row in h]
            parts.append(_check(f"{where}　进程 {rank} 的发送矩阵", expected, send, local, rows))
        whole = _readonly(u) if mode == "gather" else None
        _check(f"{where}　合并后的 Y", y, merge, *parts, whole, tuple(bias))


def fixed():
    yield "课文例题", [[2, -1], [6, 1]], [[1, -2], [3, 4]], [2, -1]
    yield "只剩偏置", [[-3, 0]], [[-1, 2], [-2, -1]], [5, -3]
    yield "保留负的部分积", [[1, 2]], [[-2], [-3]], [0]
    yield "部分积恰好相消", [[4, 2], [2, 1]], [[1], [-2]], [3]
    yield "每份两列", [[2, 3, -1, 4], [0, 5, 1, -2]], [[2], [3], [4], [5]], [-4]
    yield "逐行拼接", [[1, 2], [3, 4], [5, 6]], [[1, 0], [0, 1]], [0, 0]
    yield "中间宽度较小", [[3, 1]], [[0, 2, 5], [1, 6, -3]], [-1, 7, 2]
    yield "每份三列", [[-2, 5, 1, 1, 2, 3]], [[i, 2-i] for i in range(6)], [1, 2]


def random_case(send, merge, seed):
    rng = random.Random(seed)
    m, k, d = (rng.randint(1, 6) for _ in range(3))

    def row(width):
        return [rng.randint(-4, 4) for _ in range(width)]

    judge(send, merge, f"随机对照，可用 --seed {seed} --trials 1 复现",
          [row(2*k) for _ in range(m)], [row(d) for _ in range(2*k)], row(d))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true", help="检验参考解")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=32064)
    parser.add_argument("--trials", type=int, default=500)
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint - 1])
        return
    if args.trials < 0:
        parser.error("随机试验次数须为非负整数")
    if args.solution:
        from .tp_solution import send, merge
    else:
        from .tp_starter import send, merge
    cases = list(fixed())
    for case in cases:
        judge(send, merge, *case)
    print(f"固定对照　{len(cases)} 例通过")
    for seed in range(args.seed, args.seed + args.trials):
        random_case(send, merge, seed)
    print(f"随机对照　{args.trials} 例通过，已核对两种方法的发送矩阵及最终结果。")


if __name__ == "__main__":
    main()
