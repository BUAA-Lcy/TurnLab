"""因果注意力的分块计算。辅助空间不计输出列表时为常数。"""


def _check(*values):
    if any(type(x) is not int or x < 0 for x in values):
        raise ValueError("参数须为非负整数")


def _triangle(n):
    """从 1 加到 n。上界非正时和为 0。"""
    n = max(0, n)
    return n * (n + 1) // 2


def valid_count(prefix: int, i0: int, i1: int, j0: int, j1: int) -> int:
    _check(prefix, i0, i1, j0, j1)
    if i0 > i1 or j0 > j1:
        raise ValueError("区间起点不能大于终点")

    def from_column(j):
        # 从第 j 列向右数，第 i 行有 max(0, P+i-j+1) 个有效格。
        # 随 i 递增，正项依次增加 1。求 [i0,i1) 上的和，可用两个三角数相减。
        return _triangle(prefix + i1 - j) - _triangle(prefix + i0 - j)

    # 减去从 j1 开始的所有列，恰好留下 [j0,j1)。
    return from_column(j0) - from_column(j1)


def tiles(prefix: int, length: int, rows: int, cols: int) -> list[tuple[int, int, int, int, int]]:
    _check(prefix, length, rows, cols)
    if not rows or not cols:
        raise ValueError("行块和键块的大小须为正整数")
    result = []
    for i0 in range(0, length, rows):
        i1 = min(i0 + rows, length)
        # 本块最后一行 i1−1 能看见的最右一列为 P+i1−1。
        # 因此 j0 < P+i1 是访问整块的充要条件。右端仍按矩阵边界截断。
        for j0 in range(0, prefix + i1, cols):
            j1 = min(j0 + cols, prefix + length)
            valid = valid_count(prefix, i0, i1, j0, j1)
            result.append((i0, i1, j0, j1, valid))
    return result
