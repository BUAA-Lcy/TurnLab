"""现场编程　两份数据怎样合并（建议 15 分钟）

只修改本文件，使用 Python 标准库。运行 python -m practice.tp_check 检验。
可追加 --hint 1、--hint 2 或 --hint 3 逐步查看提示，追加 --solution 检验参考解。

求 Y = ReLU(Z) U + b₂。Z 有 M 行、2K 列，U 有 2K 行、D 列。
将 Z 左右平分，进程 0、1 各得 K 列。b₂ 的 D 个数要加到结果的每一行。
M、K、D 均为正整数。输入为只读整数数列，矩阵按行给出，形状保证合法。
两函数都应返回按行排列的整数列表组成的列表，不得修改输入。
"""
from collections.abc import Sequence

Matrix = Sequence[Sequence[int]]


def send(z: Matrix, rows: Matrix | None) -> list[list[int]]:
    """给定本进程的 Z 分片 z，求应发送的矩阵。激活值为每个元素与零的较大者。

    按列拼接时，rows 为 None。发送激活后的 M × K 矩阵。
    按位置求和时，rows 是与该分片相对应的 U 的 K 行。发送 M × D 的部分积。

    例　进程 0、1 的 z 分别为 [[2], [6]] 和 [[-1], [1]]。
    若按位置求和，U 的两行为 [1, -2] 和 [3, 4]。
    两个进程应分别发出 [[2, -4], [6, -12]] 和 [[0, 0], [3, 4]]。
    """
    raise NotImplementedError


def merge(a: Matrix, b: Matrix, u: Matrix | None, bias: Sequence[int]) -> list[list[int]]:
    """已知进程 0、1 的发送矩阵 a、b 和偏置 bias，求 Y。

    按列拼接时，u 为完整的 U。按位置求和时，u 为 None。
    例　沿用上例的两个部分积，bias = [2, -1]。结果为 [[4, -5], [11, -9]]。
    追问　按每个数 4 B 估算，当 2K、D 满足什么关系时两种做法发送量相同？
    """
    raise NotImplementedError
