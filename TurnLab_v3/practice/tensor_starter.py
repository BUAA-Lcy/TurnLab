"""NumPy 手写算子加试。在这个文件作答，命令见第 11 课。"""

import numpy as np


def masked_mha(q, k, v, valid):
    """Q、K、V 均已投影并拆头，形状均为 [B,H,T,D]。返回同形 FP32。

    valid 是 [B,T] 布尔数组。只允许有效查询读取本条序列中有效且不晚于自己的键。
    全遮挡行输出全零。形状不符或 valid 非布尔时抛出 ValueError。禁止修改输入。
    """
    raise NotImplementedError("请实现带掩码的多头自注意力")


def rope(x, offset=0, base=10000.0):
    """旋转 x 的相邻维对 (0,1), (2,3), ...，保持形状 [B,H,T,D]，返回 FP32。

    offset 是本段首项在原序列中的位置。第 t 项第 i 对逆时针旋转
    (offset+t) * base**(-2*i/D) 弧度。两个下标都从 0 起算。禁止修改输入。
    各维为正，D 为偶数。offset 是非负整数，base 是有限正实数。
    参数均为标量，不接受布尔值。形状或参数不合要求时抛出 ValueError。
    """
    raise NotImplementedError("请实现相邻维 RoPE")
