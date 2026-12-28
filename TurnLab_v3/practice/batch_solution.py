"""一轮调度的参考解。先验证所有请求，再按两组的先后顺序分配预算。"""


def plan(active: list[tuple[str, str, int]], budget: int, chunk: int,
         mode: str) -> list[tuple[str, int]]:
    phases = ("decode", "prefill")
    if type(active) is not list or mode not in phases:
        raise ValueError("请求须组成列表，优先阶段须为 decode 或 prefill")
    if any(type(x) is not int or x <= 0 for x in (budget, chunk)):
        raise ValueError("预算和预填充分块大小须为正整数")

    seen = set()
    for item in active:
        if type(item) is not tuple or len(item) != 3:
            raise ValueError("每项须为三元组")
        name, phase, remaining = item
        if type(name) is not str or not name.strip() or name in seen:
            raise ValueError("名称不得为空或重复")
        if phase not in phases or type(remaining) is not int or remaining <= 0:
            raise ValueError("阶段或剩余位置数无效")
        seen.add(name)

    # 每组只沿原列表向前走一次，故同一阶段的请求不会交换次序。
    result = []
    other = "prefill" if mode == "decode" else "decode"
    for current in (mode, other):
        for name, phase, remaining in active:
            if phase != current:
                continue
            # 到达这里时 budget 仍为正。三个上界中最小的一个决定本次处理量。
            limit = 1 if phase == "decode" else chunk
            take = min(limit, remaining, budget)
            result.append((name, take))
            budget -= take
            if budget == 0:
                return result
    return result


# 每个请求恰属一组，因此无须再次分配剩余预算。设有 n 个请求，按集合
# 查找的平均成本计算，时间和辅助空间均为 O(n)。辅助空间主要用于检查重名。
