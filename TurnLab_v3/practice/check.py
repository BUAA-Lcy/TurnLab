"""Deterministic interview judge. Each test gets a fresh input.

python -m practice.check --task 2
python -m practice.check --solution
"""

import argparse
import copy
from collections.abc import Iterator


def examples():
    return {
        1: ("latest_evidence", [
            ("空记录", ([],), {}),
            ("乱序到达", ([("q", 2, "b"), ("q", 1, "a")],), {"q": (2, "b")}),
            ("不同来源与重复", ([("q", 1, "a"), ("p", 2, "b"), ("p", 2, "b")],),
             {"q": (1, "a"), "p": (2, "b")}),
            ("最终版本冲突", ([("t", 1, "a"), ("t", 1, "b"), ("t", 1, "a")],), ValueError),
            ("冲突被更新覆盖", ([("q", 1, ""), ("q", 1, "x"), ("q", 2, "y")],),
             {"q": (2, "y")}),
            ("过期冲突无效", ([("q", 3, "x"), ("q", 2, "a"), ("q", 2, "b")],),
             {"q": (3, "x")}),
            ("单次迭代器", (iter([("p", 0, "0"), ("p", 4, "4")]),), {"p": (4, "4")}),
        ]),
        2: ("busy_ms", [
            ("空记录", ([],), 0),
            ("相交与间隔", ([(0, 12), (10, 25), (30, 32)],), 27),
            ("嵌套与重复", ([(1, 18), (2, 6), (7, 10), (1, 18)],), 17),
            ("端点相接", ([(8, 10), (0, 8), (10, 10)],), 10),
            ("反向区间", ([(1, 4), (3, 2)],), ValueError),
            ("负端点", ([(-1, 3)],), ValueError),
            ("稀疏时间轴", (iter([(10**12, 10**12 + 3), (1, 4), (0, 2)]),), 7),
        ]),
        3: ("dispatch", [
            ("空作业", ([], 4), []),
            ("两个槽位", ([12, 20, 28, 8], 2),
             [(0, 0, 12), (1, 0, 20), (0, 12, 40), (1, 20, 28)]),
            ("同时空闲", ([5, 5, 3], 2), [(0, 0, 5), (1, 0, 5), (0, 5, 8)]),
            ("零时长", ([0, 0, 3, 1], 2), [(0, 0, 0), (0, 0, 0), (0, 0, 3), (1, 0, 1)]),
            ("槽多于作业", ([2, 3], 1000), [(0, 0, 2), (1, 0, 3)]),
            ("非法槽数", ([], 0), ValueError),
            ("非法时长", ([3, -1], 1), ValueError),
        ]),
    }


def judge(fn, args, expected):
    single_pass = any(isinstance(a, Iterator) for a in args)
    saved = None if single_pass else copy.deepcopy(args)
    try:
        actual = fn(*args)
    except ValueError:
        if expected is not ValueError:
            return "意外抛出 ValueError"
    except Exception as exc:
        return f"{type(exc).__name__} {exc}"
    else:
        if expected is ValueError:
            return "应抛出 ValueError"
        if actual != expected or type(actual) is not type(expected):
            return f"得到 {actual!r}，期望 {expected!r}"
    if not single_pass and args != saved:
        return "原始输入发生变化"
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", type=int, choices=(1, 2, 3))
    parser.add_argument("--solution", action="store_true")
    args = parser.parse_args()
    if args.solution:
        from . import solution as target
    else:
        from . import starter as target
    failures = 0
    print("参考解" if args.solution else "作答区")
    for i, (name, cases) in examples().items():
        if args.task and i != args.task:
            continue
        passed = 0
        for label, values, expected in cases:
            error = judge(getattr(target, name), values, expected)
            if error:
                print(f"  × {label}  {error}")
                failures += 1
            else:
                passed += 1
        print(f"{i}. {name}  {passed}/{len(cases)}")
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
