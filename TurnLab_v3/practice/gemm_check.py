"""分块矩阵乘法判题。用逐项内积核对结果，按轮核对从原矩阵读到的位置。"""
import argparse
from collections.abc import Sequence
import random


HINTS = (
    "把输出块的左上角记为 (i, j)。若本轮从 k 开始，分别写出 A 和 B 所需的行、列范围。",
    "先用 min 截去三处越界部分。若本块有 r 行、c 列，本轮有 t 项，应装入 r × t 和 t × c 个数。",
    "按输出块行、块列、归约起点三层循环。每轮先保存两个小块，再用块内下标计算。输出只在第一轮前置零。",
)


class ReadRow(Sequence):
    """记录下标访问。迭代与切片也按实际取出的元素计数。"""

    def __init__(self, values, name, row, trace):
        self.values, self.name, self.row, self.trace = values, name, row, trace

    def __len__(self):
        return len(self.values)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[j] for j in range(*index.indices(len(self)))]
        value = self.values[index]
        self.trace.append((self.name, self.row, index % len(self)))
        return value


def check_trace(trace, m, k, n, block, depth):
    # 每轮内可以先读任意一侧。轮长固定，比较坐标集合即可识别漏读和重读。
    pos = 0
    for top in range(0, m, block):
        for left in range(0, n, block):
            for start in range(0, k, depth):
                rows = range(top, min(top + block, m))
                cols = range(left, min(left + block, n))
                terms = range(start, min(start + depth, k))
                want = {("A", i, t) for i in rows for t in terms}
                want.update(("B", t, j) for t in terms for j in cols)
                got = set(trace[pos:pos + len(want)])
                if got != want:
                    missing = min(want - got)
                    return (f"输出块左上角 ({top}, {left})，本轮 k 从 {start} 开始。"
                            f"应读 {len(want)} 个不同位置，未见 {missing}。请检查分轮、越界或重复读取。")
                pos += len(want)
    if pos != len(trace):
        return f"最后一轮后仍多读了 {len(trace) - pos} 个数。"
    return ""


def judge(fn, label, a, b, block, depth):
    m, k, n = len(a), len(b), len(b[0])
    c = [[sum(x * y for x, y in zip(row, col)) for col in zip(*b)] for row in a]
    expected = (c, m * k * ((n + block - 1) // block), k * n * ((m + block - 1) // block))
    trace = []
    aa = tuple(ReadRow(tuple(row), "A", i, trace) for i, row in enumerate(a))
    bb = tuple(ReadRow(tuple(row), "B", i, trace) for i, row in enumerate(b))
    where = f"{label}　M={m}, K={k}, N={n}, block={block}, depth={depth}"
    try:
        got = fn(aa, bb, block, depth)
    except NotImplementedError:
        raise SystemExit("请在 practice/gemm_starter.py 作答，可用 --hint 1 查看提示。")
    except Exception as exc:
        raise SystemExit(f"{where}\n出现 {type(exc).__name__}　{exc}")
    if (type(got) is not tuple or len(got) != 3 or type(got[0]) is not list
            or any(type(row) is not list or any(type(x) is not int for x in row) for row in got[0])
            or any(type(x) is not int for x in got[1:]) or got != expected):
        raise SystemExit(f"{where}\n期望 {expected!r}\n得到 {got!r}")
    error = check_trace(trace, m, k, n, block, depth)
    if error:
        raise SystemExit(f"{where}\n{error}")
    return got


def fixed():
    a = [[2, 5, 7], [3, 6, 8], [1, -1, 2]]
    b = [[1, 2, 0, 1, -2], [0, -1, 1, 2, 3], [3, 1, 2, 0, 1]]
    yield "例 2", a[:2], [row[:2] for row in b], 2, 2
    yield "例 3", a, b, 2, 2
    yield "末轮恰好取完", a, b, 2, 3
    yield "只有一排输出块", a, b, 3, 2
    yield "整块大于输入", a, b, 8, 7
    yield "逐项读取", a, b, 1, 1
    yield "输入全为零", [[0, 0, 0]], [[0], [0], [0]], 2, 2
    yield "单列且有负数", [[2], [0], [-1]], [[-3]], 2, 1
    yield "一列乘一行", [[2], [4]], [[0, -2, 3, 7, 1]], 2, 3


def random_case(fn, seed):
    rng = random.Random(seed)
    m, k, n = (rng.randint(1, 9) for _ in range(3))
    a = [[rng.randint(-3, 3) for _ in range(k)] for _ in range(m)]
    b = [[rng.randint(-3, 3) for _ in range(n)] for _ in range(k)]
    label = f"随机对照，可用 --seed {seed} --trials 1 复现"
    judge(fn, label, a, b, rng.randint(1, 6), rng.randint(1, 6))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true", help="检验参考解")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=12816)
    parser.add_argument("--trials", type=int, default=500)
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint - 1])
        return
    if args.trials < 0:
        parser.error("随机试验次数须为非负整数")
    if args.solution:
        from .gemm_solution import blocked
    else:
        from .gemm_starter import blocked
    cases = list(fixed())
    for case in cases:
        judge(blocked, *case)
    print(f"固定对照　{len(cases)} 例通过")
    for seed in range(args.seed, args.seed + args.trials):
        random_case(blocked, seed)
    print(f"随机对照　{args.trials} 例通过，已核对矩阵乘积、各轮读取位置及读取次数。")


if __name__ == "__main__":
    main()
