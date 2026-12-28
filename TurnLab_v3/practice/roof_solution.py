"""屋顶线模型的整数解法。1 GFLOP/s = 1 FLOP/ns，1 GB/s = 1 字节/ns。"""


def _check(t, *positive):
    if type(t) is not int or t < 0 or any(type(x) is not int or x <= 0 for x in positive):
        raise ValueError("运算量、传输量与两项上限须为正整数，用时须为非负整数")


def roofline(w: int, q: int, p: int, b: int, t: int) -> tuple[str, int, tuple[str, ...]]:
    _check(t, w, q, p, b)
    # 比较 w/p 与 q/b。两边同乘正数 p*b，不等号的方向不变。
    if w * b > q * p:
        limit = "compute"
    elif w * b < q * p:
        limit = "memory"
    else:
        limit = "ridge"

    # 任一项多出的不足 1 ns 的部分，都要向上取到下一个整数。
    minimum = max((w + p - 1) // p, (q + b - 1) // b)
    # 分别检验 t 纳秒内的计算容量和传输容量。两个条件可以同时成立。
    violations = []
    if w > t * p:
        violations.append("compute")
    if q > t * b:
        violations.append("memory")
    return limit, minimum, tuple(violations)


def max_bytes(w: int, p: int, b: int, t: int) -> int | None:
    _check(t, w, p, b)
    # 两项工作可重叠，不能把计算所需的时间从 t 中扣去。
    return None if w > p * t else b * t
