"""自学书 §24.2 业务三选二的参考实现。参数契约见 book_starter.py。"""


def audit(target, pages, drawn):
    """用集合作逐段对账，覆盖率单独按目标与展示求交。"""
    scope, shown = set(target), set(drawn)
    fetched, repeated = set(), set()
    for page in pages:
        for key in page:
            if key in fetched:
                repeated.add(key)
            fetched.add(key)
    coverage = len(scope & shown) / len(scope) if scope else None
    return scope - fetched, (scope & fetched) - shown, shown - scope, repeated, coverage


def accept(bids, version, now):
    """一次稳定排序，只有接纳才占用车和网格。"""
    cars, grids, accepted = set(), set(), []
    for i in sorted(range(len(bids)), key=lambda i: -bids[i][4]):
        car, grid, revision, limit, gain = bids[i]
        if revision != version or now > limit or gain <= 0:
            continue
        if car not in cars and grid not in grids:
            cars.add(car)
            grids.add(grid)
            accepted.append(i)
    return accepted


def replay(events, times):
    """按可见时刻扫描。可见后不会过期，所以只须保留最佳记录。"""
    rows = sorted((max(t, a), t, a, i, v) for i, (t, a, v) in enumerate(events))
    result = [None] * len(times)
    j, best = 0, None
    for k in sorted(range(len(times)), key=times.__getitem__):
        while j < len(rows) and rows[j][0] <= times[k]:
            item = rows[j]
            if best is None or item[1:4] > best[1:4]:
                best = item
            j += 1
        if best is not None:
            result[k] = best[4]
    return result
