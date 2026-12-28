"""两次读取与一次改写。图中各点代表有关动作完成，不代表 Python 发出命令。

图模型假定访问同一格的动作可分成先后，数据已就绪，箭头给出了全部约束。
任何读晚于改写的反例仅在纸面和本程序中排列，不能在设备上无序争用同一格。
"""
import argparse
from collections import deque
from itertools import permutations, product
import json

from .completion import CompletionQueue
from .page_pool import PagePool

NODES = "XYEFW"
WAITS = ("F", "EF", "E", "-")
SCHEMA = "turnlab/stream-orders/1"


def _settings():
    return product((False, True), (False, True), WAITS)


def _orders(edges, prefix=""):
    """只选前驱都已排好的点，因而不会在末尾再排除非法次序。"""
    if len(prefix) == len(NODES):
        yield prefix
        return
    for node in NODES:
        if node not in prefix and all(a in prefix for a, b in edges if b == node):
            yield from _orders(edges, prefix + node)


def _path(edges, source):
    """用最短的一条路径作证。不存在路径时返回空串。"""
    todo = deque([source])
    while todo:
        path = todo.popleft()
        if path[-1] == "W":
            return path
        todo.extend(path + b for a, b in edges if a == path[-1] and b not in path)
    return ""


def replay(order):
    """沿一种已选定的顺序，抄下两个读取实际取到的第三个值。"""
    if type(order) is not str or sorted(order) != sorted(NODES):
        raise ValueError("五个动作须各出现一次")
    slot, read = 3, {}
    for action in order:
        if action == "W":
            slot = 7
        elif action in "XY":
            read[action] = slot
    return [read["X"], read["Y"]]


class _Marker:
    done = False

    def query(self):
        return self.done


def _release(order, wait):
    """模拟每步后立即查询。返回第一次放开页 1 时已执行的动作数。"""
    pool = PagePool(3, 2)
    pool.ensure("A", 3)
    pool.fork("A", "B")
    pool.ensure("B", 4)
    queue = CompletionQueue(pool)
    events = {name: _Marker() for name in "EF"}
    if wait != "-":
        token = queue.register("A")
        queue.seal(token, [events[k] for k in wait])
    pool.drop("A")
    if pool.free:  # 故意省去保护的对照组
        return 0
    for i, name in enumerate(order, start=1):
        if name in events:
            events[name].done = True
        if queue.poll():
            pool.audit()
            if pool.refs != (1, 0, 1) or pool.free != 1:
                raise ValueError("归还的物理页不符")
            return i
    raise ValueError("所有动作结束后仍未归还")


def scenario(early=False, join=False, wait="F"):
    """early 表示 E 放在 X 之前，join 表示 F 还要等 E。wait 是 W 直接等待的事件。"""
    if type(early) is not bool or type(join) is not bool or wait not in WAITS:
        raise ValueError("请核对 E 的位置、F 是否等待 E 和 W 的等待范围")
    edges = ["EX" if early else "XE", "YF"]
    if join:
        edges.append("EF")
    edges.extend(x + "W" for x in wait if x != "-")
    paths = {x: _path(edges, x) for x in "XY"}
    orders = list(_orders(edges))
    wrong = [o for o in orders if 7 in replay(o)]
    release = {o: _release(o, wait) for o in orders}
    return dict(early=early, join=join, wait=wait, edges=edges, paths=paths, orders=orders, release=release,
                wrong=len(wrong), witness=wrong[0] if wrong else "")


def material():
    return {"schema": SCHEMA, "cases": [scenario(*s) for s in _settings()]}


def verify(data):
    """独立按 5! 种排列筛选，核对路径、反例与枚举的完备性。"""
    def check(ok):
        if not ok:
            raise ValueError("有向边、合法次序、反例或保护路径不符")

    check(type(data) is dict and data.get("schema") == SCHEMA and type(data.get("cases")) is list
          and len(data["cases"]) == 16)
    for c, (early, join, wait) in zip(data["cases"], _settings(), strict=True):
        check(type(c) is dict and c.get("early") is early and c.get("join") is join and c.get("wait") == wait)
        allowed = set()
        for p in permutations(NODES):
            x, y, e, f, w = map(p.index, NODES)
            if (x < e) == early or y > f or (join and e > f):
                continue
            if ("E" in wait and e > w) or ("F" in wait and f > w):
                continue
            allowed.add("".join(p))
        required = ["EX" if early else "XE", "YF"] + (["EF"] if join else [])
        required += [k+"W" for k in "EF" if k in wait]
        expected = {
            "X": "" if early else "XEW" if "E" in wait else "XEFW" if join and "F" in wait else "",
            "Y": "YFW" if "F" in wait else "",
        }
        check(c.get("edges") == required and c.get("paths") == expected)
        orders = c.get("orders")
        check(type(orders) is list and all(type(o) is str for o in orders)
              and len(allowed) == len(orders) and set(orders) == allowed)
        release = c.get("release")
        check(type(release) is dict and set(release) == allowed)
        for o in orders:
            last = max((o.index(k)+1 for k in "EF" if k in wait), default=0)
            check(type(release[o]) is int and release[o] == last <= o.index("W"))
        wrong = [o for o in orders if o.index("W") < max(o.index("X"), o.index("Y"))]
        check(type(c.get("wrong")) is int and c["wrong"] == len(wrong)
              and c.get("witness") == (wrong[0] if wrong else ""))
        for k in "XY":
            check(bool(expected[k]) == all(o.index(k) < o.index("W") for o in allowed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--early", action="store_true", help="将 E 放在 X 前面")
    parser.add_argument("--join", action="store_true", help="要求 F 同时等到 E")
    parser.add_argument("--wait", choices=WAITS, default="F", help="W 直接等待的事件，- 表示不等")
    parser.add_argument("--order", help="按给定次序逐项检验，如 YFWXE")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if (args.verify or args.json) and (args.order is not None or args.early or args.join or args.wait != "F"):
        parser.error("全表复核与单组试算请分别运行")
    if args.verify or args.json:
        data = material()
        verify(data)
        rows = data["cases"]
        count = sum(len(c["orders"]) for c in rows)
        safe = sum(not c["wrong"] for c in rows)
        print(json.dumps(data) if args.json else
              f"Verified {len(rows)} dependency graphs, {count} orders and {safe} safe graphs.")
        return
    c = scenario(args.early, args.join, args.wait)
    order = args.order if args.order is not None else c["witness"] or c["orders"][0]
    try:
        x, y = replay(order)
    except ValueError as exc:
        parser.error(str(exc))
    for a, b in c["edges"]:
        if order.index(b) < order.index(a):
            parser.error(f"{order} 不符合 {a} → {b}")
    print("必须遵守", "，".join(" → ".join(edge) for edge in c["edges"]))
    for name, path in c["paths"].items():
        print(" → ".join(path) if path else name + " 无法保证在 W 前完成")
    print(f"允许 {len(c['orders'])} 种次序，其中 {c['wrong']} 种会读到 7。")
    released = c["release"][order]
    print("归还时已完成的动作", order[:released] or "无")
    print(f"{order}  X 第三个值 {x}，Y 第三个值 {y}")


if __name__ == "__main__":
    main()
