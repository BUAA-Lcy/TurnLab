"""参考解　分别登记两类页表，合计对每个物理页的引用。"""


def reclaim(pages: int, requests: dict[str, tuple[int, ...]],
            reads: dict[str, tuple[int, ...]],
            events: list[tuple[str, str]]) -> list[tuple[int, ...]]:
    """在字典平均常数时间、名称长度有界的条件下，计时 O(N + R + M
    + Σ k_i log(k_i + 1))。若出现过 U 个不同的页号，辅助空间 O(N + U)，
    不计输出。字典只记录实际引用的页，页表元组可以直接借用。
    """
    if type(pages) is not int or pages <= 0 or type(events) is not list:
        raise ValueError("页数须为正整数，事件须用列表给出")

    live, refs = {}, {}
    for kind, tables in (("cancel", requests), ("finish", reads)):
        if type(tables) is not dict:
            raise ValueError("请求和读取各用一个字典表示")
        for name, table in tables.items():
            if type(name) is not str or not name.strip() or type(table) is not tuple:
                raise ValueError("名称或页表格式错误")
            seen = set()
            for p in table:
                if type(p) is not int or not 0 <= p < pages or p in seen:
                    raise ValueError("页号无效或在同一张表内重复")
                seen.add(p)
                refs[p] = refs.get(p, 0) + 1
            live[kind, name] = table

    result = []
    for event in events:
        if (type(event) is not tuple or len(event) != 2
                or any(type(v) is not str for v in event) or event not in live):
            raise ValueError("事件无效或对应的表已经移除")
        # 处理后，refs[p] 恰等于剩余页表中含 p 的表数。
        released = []
        for p in live.pop(event):
            refs[p] -= 1
            if refs[p] == 0:
                released.append(p)
        result.append(tuple(sorted(released)))
    return result
