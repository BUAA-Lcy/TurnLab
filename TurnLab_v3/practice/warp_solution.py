"""参考解　全局内存按字节去重，共享内存读操作按字编号去重。"""
from collections import Counter


def _active(lanes):
    if type(lanes) is not list or len(lanes) > 32:
        raise ValueError("一次指令须用长度不超过 32 的列表表示")
    active = [x for x in lanes if x is not None]
    if any(type(x) is not int or x < 0 for x in active):
        raise ValueError("地址或字编号须为非负整数")
    return active


def segments(addresses: list[int | None], width: int = 4) -> dict[int, int]:
    if type(width) is not int or width <= 0:
        raise ValueError("访问宽度须为正整数")
    # 先求字节地址的并集，再用商确定段号。元素为 FP32 时至多枚举 128 个字节。
    used = set()
    for addr in _active(addresses):
        used.update(range(addr, addr + width))
    return dict(Counter(byte // 32 for byte in used))


def bank_degree(words: list[int | None]) -> int:
    # 广播只消去相同的字编号。同一存储体中的不同字仍须分别计数。
    counts = Counter(word % 32 for word in set(_active(words)))
    return max(counts.values(), default=0)
