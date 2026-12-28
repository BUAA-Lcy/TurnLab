"""参考解　沿着 Z 的列和 U 的行，在同一个位置切开。"""
from collections.abc import Sequence

Matrix = Sequence[Sequence[int]]


def _product(h, u):
    # H 的第 k 列乘 U 的第 k 行，得到一个外积。将这些外积逐项累加。
    out = [[0] * len(u[0]) for _ in h]
    for k, row in enumerate(u):
        for i, values in enumerate(h):
            for j, weight in enumerate(row):
                out[i][j] += values[k] * weight
    return out


def send(z: Matrix, rows: Matrix | None) -> list[list[int]]:
    h = [[max(0, value) for value in row] for row in z]
    return h if rows is None else _product(h, rows)


def merge(a: Matrix, b: Matrix, u: Matrix | None, bias: Sequence[int]) -> list[list[int]]:
    if u is not None:
        # 同一行的两段先拼在一起，再计算整行的乘积。
        h = [[*left, *right] for left, right in zip(a, b)]
        result = _product(h, u)
    else:
        result = [[x + y for x, y in zip(left, right)] for left, right in zip(a, b)]
    return [[value + offset for value, offset in zip(row, bias)] for row in result]
