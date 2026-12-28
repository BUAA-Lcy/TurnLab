"""生成轨迹的参考解。分数是否超差与词元选择是否一致分别记录。"""
from math import isfinite


def _finite(value):
    try:
        return type(value) in (int, float) and isfinite(value)
    except OverflowError:
        return False


def _outside(x, y, atol, rtol):
    difference = abs(y - x)
    limit = atol + rtol * abs(x)
    if difference == limit == float("inf"):
        # 两边在浮点运算中都溢出时，不能用无穷大相等判定没有超差。
        from fractions import Fraction
        return abs(Fraction(y) - Fraction(x)) > Fraction(atol) + Fraction(rtol) * abs(Fraction(x))
    return difference > limit


def first_diff(reference: list[list[float]], candidate: list[list[float]],
               atol: float = 3e-5, rtol: float = 3e-5
               ) -> tuple[tuple[int, int] | None, tuple[int, int, int] | None]:
    if not all(_finite(v) and v >= 0 for v in (atol, rtol)):
        raise ValueError("容差必须是有限非负数")
    if any(type(table) is not list or not table for table in (reference, candidate)):
        raise ValueError("分数表须为非空列表")
    if len(reference) != len(candidate):
        raise ValueError("两张表的步数必须相同")

    # 先检查完整输入，避免首次选择分歧掩盖后面的缺行、缺列或无效分数。
    width = None
    for table in (reference, candidate):
        for row in table:
            if type(row) is not list or not row or width not in (None, len(row)):
                raise ValueError("各行须为等长的非空列表")
            width = len(row)
            if not all(map(_finite, row)):
                raise ValueError("分数必须是有限数")

    score = None
    for step, (left, right) in enumerate(zip(reference, candidate)):
        if score is None:
            for token, (x, y) in enumerate(zip(left, right)):
                if _outside(x, y, atol, rtol):
                    score = (step, token)
                    break
        # index 找到第一个最大值。当前步的输入相同，选择分歧从下一步才影响输入。
        a, b = left.index(max(left)), right.index(max(right))
        if a != b:
            return score, (step, a, b)
    return score, None


# 每个分数最多访问常数次。按数值运算为常数代价计算，时间 O(TV)，辅助空间 O(1)。
