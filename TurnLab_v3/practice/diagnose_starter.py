"""在开发集修改 decide，冻结后用新题比较。运行时加 --student。"""


def decide(high, low, can_probe):
    """high 是并发 2 的一对读数。申请补测前 low 为 None。

    仅在 can_probe 为真时可返回 "probe"。最终选一个词
    stable、queue、delay、both 或 unknown。失败时 difference() 返回 None。
    """
    d2 = high.difference()
    if d2 is None:
        return "unknown"
    if low is None:
        # 先试最保守的做法。哪些读数值得花这一次预算？
        return "probe" if can_probe else "unknown"
    d1 = low.difference()
    if d1 is None:
        return "unknown"
    # TODO 用 d2 和 d1 区分固定等待、槽位竞争和混合变化。
    if abs(d2) <= 15 and abs(d1) <= 15:
        return "stable"
    return "unknown"
