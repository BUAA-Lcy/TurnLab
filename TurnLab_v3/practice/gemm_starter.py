"""现场编程　矩形矩阵的分块乘法（建议 15 分钟）

只修改本文件，使用 Python 标准库。运行 python -m practice.gemm_check 检验。
可追加 --hint 1、--hint 2 或 --hint 3 逐步查看提示，追加 --solution 检验参考解。
"""
from collections.abc import Sequence


def blocked(a: Sequence[Sequence[int]], b: Sequence[Sequence[int]],
            block: int, depth: int) -> tuple[list[list[int]], int, int]:
    """求 C = AB，返回 (C, A 的读取次数, B 的读取次数)。C 为整数列表组成的列表。

    a、b 是按行排列的只读整数矩阵，形状依次为 M × K、K × N。
    各维长度、块边长 block 和归约步长 depth 均为正整数，输入保证合法。
    依次从上到下、从左到右计算 block × block 的输出块。每块独立完成。
    每块按 k 递增分轮，依次取 depth 项。末块和末轮均只处理有效范围。

    每轮先把所需的 A、B 两个小块各读入一次，再用它们更新该输出块的部分和。
    同轮内读入次序不限。每取一个输入元素计一次，包括取到零。求长度、取行
    引用和使用已读入的局部数据均不计。判题时按轮核对实际读取的元素坐标。
    不得修改输入，不使用矩阵运算库。

    例　a = [[2, 5, 7], [3, 6, 8]]，b = [[1, 2], [0, -1], [3, 1]]。
    blocked(a, b, 2, 2) 应返回 ([[23, 6], [27, 8]], 6, 6)。
    追问　固定 block，仅改变 depth，为什么各轮读入量之和保持不变？
    """
    raise NotImplementedError
