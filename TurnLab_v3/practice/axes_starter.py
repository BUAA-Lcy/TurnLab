"""原理篇第 6.2 节与实验第 01 课　单位置分组查询注意力

在本文件作答。运行 python -m practice.axes_check 检查，追加 --hint 查看提示。
"""
import numpy as np


def grouped(q: np.ndarray, k: np.ndarray, v: np.ndarray,
            valid: np.ndarray, pos: int) -> np.ndarray:
    """计算位置 pos 上全部查询头的注意力输出，返回形状 [Hq, D] 的 FP32 数组。

    q 的形状为 [Hq, D]，k、v 的形状均为 [Hkv, T, D]。各轴长度均为正整数。
    三个输入是 NumPy FP16 或 FP32 数组，可混用，元素为有限数。测试取适中数值，
    使 FP32 能表示各点积。valid 是形状为 [T] 的 NumPy 布尔数组。
    pos 是 Python 或 NumPy 整数，不能是布尔值，且 0 ≤ pos < T。位置从 0 编号。

    Hq 为 Hkv 的整数倍。每 G = Hq / Hkv 个相邻查询头共用一个键值头。
    若 valid[pos] 为假，全部输出为零。否则仅使用 valid[t] 为真且 t ≤ pos
    的位置。各头独立计算点积，除以 √D 后在可见位置间作 softmax 归一化，
    再将对应的值向量加权求和。结果不含后续输出投影。

    输入不符合上述形状、类型、有限性、分组或位置要求时抛出 ValueError。
    不得修改输入。用 NumPy 向量化计算，不按头或位置逐项循环，不把 K、V
    复制为 Hq 份。完成后说明每次矩阵乘法的内维和归一化轴。

    思考　若 T = D，错误地转置某个矩阵可能不改变结果形状。只核对第一个
    查询头的首个分量，能否发现这一错误？试用第 6.2 节的矩阵检验。
    """
    raise NotImplementedError
