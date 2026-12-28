"""现场编程　屋顶线模型中的两条约束（建议 12 分钟）

只修改本文件。运行 python -m practice.roof_check 检验。
追加 --hint 1、--hint 2 或 --hint 3 查看提示，追加 --solution 检验参考解。
以下只用 Python 标准库。须对任意大小的整数给出精确结果。

w 为运算量（FLOP），q 为通过指定存储界面的总字节数。
p 为运算速率上限（GFLOP/s），b 为同一界面的带宽上限（GB/s）。
这里 G 表示 10 的 9 次方。t 为给定的用时（ns），按精确值处理。
w、q、p、b 为正整数，t 为非负整数。各参数只接受 Python int，
不接受 bool。输入不合法时抛出 ValueError。
"""


def roofline(w: int, q: int, p: int, b: int, t: int) -> tuple[str, int, tuple[str, ...]]:
    """计算与传输可以重叠。返回三项，依次为

    1. 较紧的约束。计算所需时间下界较大时填 "compute"，传输所需时间
       下界较大时填 "memory"，相等时填 "ridge"。比较前不得取整。
    2. 同时满足两条约束的最小整数纳秒数。
    3. 给定的 t 违反了哪些约束。按 "compute"、"memory" 的顺序列成元组。
       恰好等于下界时不违反这条约束。两条都不违反时返回空元组。

    例　roofline(7, 9, 4, 6, 1) 应返回 ("compute", 2, ("compute", "memory"))。
    计算至少需 1.75 ns，传输至少需 1.5 ns。给定的 1 ns 对两者都不足。
    例　roofline(8, 12, 4, 6, 2) 应返回 ("ridge", 2, ())。
    """
    raise NotImplementedError


def max_bytes(w: int, p: int, b: int, t: int) -> int | None:
    """选做　固定运算量和用时，求满足两条约束的最大传输字节数。

    若只做计算也来不及，返回 None。追加 --extra 检验此问。
    例　max_bytes(8, 4, 6, 2) 返回 12，max_bytes(9, 4, 6, 2) 返回 None。

    口试　两条约束都满足，能否保证这段程序一定能在 t 纳秒内完成？
    """
    raise NotImplementedError
