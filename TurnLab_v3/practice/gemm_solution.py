"""参考解　输出块保留部分和，每一轮只装入有效输入。"""
from collections.abc import Sequence


def blocked(a: Sequence[Sequence[int]], b: Sequence[Sequence[int]],
            block: int, depth: int) -> tuple[list[list[int]], int, int]:
    m, k, n = len(a), len(b), len(b[0])
    c = [[0] * n for _ in range(m)]
    reads_a = reads_b = 0
    for top in range(0, m, block):
        rows = range(top, min(top + block, m))
        for left in range(0, n, block):
            cols = range(left, min(left + block, n))
            for start in range(0, k, depth):
                terms = range(start, min(start + depth, k))
                # 只在此处读取输入。即使元素值为零，也占一个位置。
                tile_a = [[a[i][t] for t in terms] for i in rows]
                tile_b = [[b[t][j] for j in cols] for t in terms]
                reads_a += len(rows) * len(terms)
                reads_b += len(terms) * len(cols)
                # u、v、s 是块内编号，i、j 是输出矩阵中的行号和列号。
                for u, i in enumerate(rows):
                    for v, j in enumerate(cols):
                        c[i][j] += sum(x * tile_b[s][v] for s, x in enumerate(tile_a[u]))
    return c, reads_a, reads_b
