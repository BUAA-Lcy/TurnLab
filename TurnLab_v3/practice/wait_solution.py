"""参考解　将目标的排队区间分别与在先调用的执行区间求交。"""


def wait_segments(calls: list[list[int]], task_id: int, turn: int) -> list[tuple[int, int]]:
    if (type(calls) is not list or type(task_id) is not int or task_id < 0
            or type(turn) is not int or turn not in (1, 2)):
        raise ValueError("轨迹或目标编号、轮次不合法")

    seen = {}
    last_end = 0
    for row in calls:
        if (type(row) is not list or len(row) != 6
                or any(type(x) is not int or x < 0 for x in row)):
            raise ValueError("每行须含六个非负整数")
        key, phase, ready, start, end, hit = row
        if not ready <= start < end or start < last_end:
            raise ValueError("时刻次序不合法")
        if phase not in (1, 2) or (key, phase) in seen:
            raise ValueError("轮次不合法或重复")
        if phase == 1 and (hit or (key, 2) in seen):
            raise ValueError("首轮命中或发生在第二轮之后")
        if phase == 2 and (key, 1) in seen and ready < seen[key, 1][4]:
            raise ValueError("第二轮过早就绪")
        seen[key, phase] = row
        last_end = end

    if (task_id, turn) not in seen:
        raise ValueError("未找到目标调用")
    left, right = seen[task_id, turn][2:4]
    segments = []
    for index, (_, _, _, start, end, _) in enumerate(calls, 1):
        if start >= right:
            break
        duration = min(right, end) - max(left, start)
        if duration > 0:
            segments.append((index, duration))
    # 执行区间互不重叠。它们覆盖整个等待区间时，各段时长之和恰为 right - left。
    return segments
