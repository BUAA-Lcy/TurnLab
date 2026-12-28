"""A controlled, read-only KV lifetime experiment. Ticks are not milliseconds.

python -m turnlab.lease --pages 3 --readers 1 --need 1
python -m turnlab.lease --verify

The unsafe run forgets to register the old readers. For the counterexample
only, a fixed list models the bytes left in a page. We never dereference
deallocated storage. Values in the free list are invalid, even if unchanged.
"""
from __future__ import annotations

import argparse
from fractions import Fraction
from itertools import product
import json

from .page_pool import PagePool

POLICIES = ("unsafe", "held", "barrier")
TICKS = ("initial", "fork", "submit", "cancel", "arrive", "read", "second", "batch", "close")
SCHEMA = "turnlab/lease/1"


def _grid():
    return product((3, 4, 5), (1, 2), (1, 2))


def experiment(pages: int, readers: int, need: int, policy: str) -> dict:
    """Replay a fixed order. Old requests can no longer publish a result."""
    if (any(type(x) is not int for x in (pages, readers, need))
            or (pages, readers, need) not in _grid() or policy not in POLICIES):
        raise ValueError("页数为 3 至 5，读操作数和申请页数均为 1 或 2，请核对回收方法")

    storage = [[None, None] for _ in range(pages)]

    def copy_page(src, dst, valid):
        storage[dst] = storage[src][:valid] + [None] * (2 - valid)

    pool = PagePool(pages, 2, copy_page)
    jobs, leases = {}, {}
    frames = []
    admitted = None
    inputs = tuple(range(7, 7 + 2 * need))

    def write(name, start, values):
        pool.ensure(name, start + len(values))
        table = pool.table(name)
        for i, value in enumerate(values, start):
            storage[table[i // 2]][i % 2] = value

    def read(table, length):
        # Equal attention scores give a uniform weighted average.
        values = [storage[table[i // 2]][i % 2] for i in range(length)]
        return dict(values=values, mean=str(Fraction(sum(values), length)))

    for t, event in enumerate(TICKS):
        observed = None
        if t == 0:
            write("A", 0, (1, 2, 3))
        elif t == 1:
            pool.fork("A", "B")
            write("B", 3, (4,))
        elif t == 2:
            for name in "XY"[:readers]:
                if policy == "unsafe":
                    jobs[name] = (pool.table("A"), pool.length("A"))
                else:
                    handle = leases[name] = pool.hold("A")
                    jobs[name] = (handle.table, handle.length)
        elif t == 3:
            pool.drop("A")
        elif t in (5, 6):
            name = "XY"[t - 5]
            if name in jobs:
                observed = dict(name=name, **read(*jobs.pop(name)))
                if policy == "held":
                    pool.finish(leases.pop(name))
        elif t == 7:
            observed = dict(name="B", **read(pool.table("B"), pool.length("B")))
            pool.drop("B")
            for handle in leases.values():
                pool.finish(handle)
            leases.clear()
        elif t == 8:
            observed = dict(name="C", **read(pool.table("C"), pool.length("C")))
            pool.drop("C")

        # Admission follows the operation within this tick, never precedes it.
        if t >= 4 and admitted is None:
            try:
                write("C", 0, inputs)
            except MemoryError:
                if pool.table("C") or pool.length("C"):
                    raise AssertionError("一次失败的申请留下了部分页表")
            else:
                admitted = t
        pool.audit()
        tables = {k: list(pool.table(k)) for k in "ABC" if pool.table(k)}
        # Keep the unprotected jobs observable. Counting request owners alone
        # would fail to show the error in the unsafe group.
        pending = {name: list(table) for name, (table, _) in jobs.items()}
        frames.append(dict(t=t, event=event, tables=tables, pending=pending,
                           holds=list(pool.holds), refs=list(pool.refs), free=pool.free,
                           cells=[row.copy() for row in storage], observed=observed,
                           admitted=admitted))
    return dict(policy=policy, frames=frames, admit=admitted, wait=admitted - 4)


def material():
    return dict(schema=SCHEMA, cases=[
        dict(pages=p, readers=r, need=c, **{k: experiment(p, r, c, k) for k in POLICIES})
        for p, r, c in _grid()
    ])


def _check(test, reason):
    if not test:
        raise ValueError(reason)


def _exact(a, b):
    # JSON type identity matters for identifiers, clock ticks and counts.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def _check_case(row, p, r, c, method):
    """An independent, closed-form solution. No PagePool calls or simulated heap."""
    end = 4 + r
    release = {"unsafe": 3, "held": end, "barrier": 7}[method]
    # Before t=7 only the spare pages and possibly page 1 are available.
    if c <= p - 3 or (method == "unsafe" and c <= p - 2):
        admit = 4
    elif method == "held" and c <= p - 2:
        admit = end
    else:
        admit = 7
    available = ([0, 1] if admit == 7 else
                 ([1] if admit >= release else []) + list(range(3, p)))
    c_table = available[:c]
    _check(_exact([row["policy"], row["admit"], row["wait"]], [method, admit, admit - 4]),
           "准入时刻或等待时间错误")
    _check(len(row["frames"]) == 9, "缺少时刻记录")
    for t, frame in enumerate(row["frames"]):
        tables = {}
        cells = [[1, 2], [3, None], [3, 4] if t >= 1 else [None, None]]
        cells.extend([[None, None] for _ in range(p - 3)])
        if t < 3:
            tables["A"] = [0, 1]
        if 1 <= t < 7:
            tables["B"] = [0, 2]
        if admit <= t < 8:
            tables["C"] = c_table
        if t >= admit:
            for i, page in enumerate(c_table):
                cells[page] = [7 + 2 * i, 8 + 2 * i]
        pending = {name: [0, 1] for i, name in enumerate("XY"[:r]) if 2 <= t < 5 + i}
        count = (r if method == "barrier" and 2 <= t < 7 else
                 len(pending) if method == "held" else 0)
        holds = [count, count] + [0] * (p - 2)
        refs = [holds[j] + sum(j in table for table in tables.values()) for j in range(p)]
        observed = None
        if 5 <= t <= end:
            replaced = admit == 4 and 1 in c_table
            observed = dict(name="XY"[t - 5], values=[1, 2, 7 if replaced else 3],
                            mean="10/3" if replaced else "2")
        if t == 7:
            observed = dict(name="B", values=[1, 2, 3, 4], mean="5/2")
        if t == 8:
            observed = dict(name="C", values=[7, 8, 9, 10][:2*c], mean="15/2" if c == 1 else "17/2")
        target = dict(t=t, event=TICKS[t], tables=tables, pending=pending, holds=holds, refs=refs,
                      free=refs.count(0), cells=cells, observed=observed,
                      admitted=admit if t >= admit else None)
        _check(_exact(frame, target), f"{method} 时刻 {t} 的页表、读数或计数不符")


def verify(data):
    try:
        _check(data["schema"] == SCHEMA and len(data["cases"]) == 12, "实验清单不符")
        for case, args in zip(data["cases"], _grid()):
            _check(_exact([case[k] for k in ("pages", "readers", "need")], list(args)), "实验条件不符")
            for method in POLICIES:
                _check_case(case[method], *args, method)
    except (TypeError, KeyError, IndexError) as exc:
        raise ValueError("记录缺少字段或类型错误") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, choices=(3, 4, 5), default=3)
    parser.add_argument("--readers", type=int, choices=(1, 2), default=1)
    parser.add_argument("--need", type=int, choices=(1, 2), default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.json or args.verify:
        data = material()
        verify(data)
        print(json.dumps(data, ensure_ascii=False) if args.json else
              "Verified 12 conditions, 36 page lifetimes and 324 observations.")
        return
    for policy in POLICIES:
        row = experiment(args.pages, args.readers, args.need, policy)
        print(f"{policy}   C 准入 {row['admit']}   等待 {row['wait']} 格")
        for f in row["frames"]:
            obs = f["observed"]
            detail = f"{obs['name']} {obs['values']} → {obs['mean']}" if obs else ""
            print(f"  {f['t']}  引用 {f['refs']}  保护 {f['holds']}  空闲 {f['free']}  {detail}")


if __name__ == "__main__":
    main()
