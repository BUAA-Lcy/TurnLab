"""自学书 §24.2 业务三选二。第 11 课工程三题使用 python -m practice.check。"""
import argparse
from collections import Counter
from copy import deepcopy
import random


NAMES = {"A": "audit", "B": "accept", "C": "replay"}
HINTS = {
    "A": ("目标、取回、展示各画一个集合。未取回的目标也可能被旧图层展示。",
          "扫描所有页，在加入已见集合前记录重复。计算覆盖率时分子和分母都要去重。"),
    "B": ("先检查候选是否有效，分清恰好到期与过期。非法动作不能占资源。",
          "按收益稳定降序遍历原下标。车辆和网格各用一个集合，只在接纳时一起更新。"),
    "C": ("把首次可见时刻和决定新旧的排序键分开。晚入库的旧事件未必更优。",
          "按 max(发生, 入库) 和打分时刻分别排序，保存打分下标。"
          "向前扫描，维护 (发生, 入库, 原下标) 最大的可见记录。"),
}


def samples():
    target = [1, 2, 3, 4, 5]
    pages = [[1, 2, 2], [2, 3, 4, 8]]
    drawn = [1, 2, 4, 8, 8, 9]
    bids = [("V1", "A", 6, 80, 99), ("V1", "A", 7, 49, 98), ("V1", "A", 7, 50, 10),
            ("V2", "A", 7, 90, 9), ("V1", "B", 7, 80, 9), ("V2", "B", 7, 80, 1)]
    events = [(2, 3, 20), (4, 9, 40), (3, 6, 30), (2, 7, 21)]
    return {
        "A": [
            ("书中样例", (target, pages, drawn), ({5}, {3}, {8, 9}, {2}, 0.6)),
            ("空目标", ([], [[]], [9]), (set(), set(), {9}, set(), None)),
            ("旧图层混入", (target, pages, drawn + [5]), ({5}, {3}, {8, 9}, {2}, 0.8)),
            ("目标重复", ([1, 1, 2], [[1]], [1, 1]), ({2}, set(), set(), set(), 0.5)),
            ("非目标跨页重复", ([1], [[9], [9]], []), ({1}, set(), set(), {9}, 0)),
            ("重复且未展示", ([3], [[3, 3]], []), (set(), {3}, set(), {3}, 0)),
            ("没有取数页", ([1], [], [1, 7]), ({1}, set(), {7}, set(), 1)),
        ],
        "B": [
            ("恰好到期", (bids, 7, 50), [2, 5]),
            ("一秒后", (bids, 7, 51), [3, 4]),
            ("快照变更", (bids, 8, 50), []),
            ("稳定同分", ([(2, 3, 1, 0, 5), (1, 3, 1, 0, 5)], 1, 0), [0]),
            ("非正收益", ([(0, 1, 1, 2, 0), (1, 0, 1, 2, -1)], 1, 1), []),
            ("返回接纳顺序", ([(1, 2, 1, 2, 1), (2, 1, 1, 2, 3)], 1, 2), [1, 0]),
            ("空候选", ([], 7, 0), []),
        ],
        "C": [
            ("乱序打分与迟到旧值", (events, [9, 4, 7, 1, 7]), [40, 20, 30, None, 30]),
            ("同刻取后者", ([(2, 3, 6), (2, 3, 7)], [3]), [7]),
            ("不能按数值破同分", ([(2, 3, 9), (2, 3, 0)], [3]), [0]),
            ("版本晚入库", ([(1, 5, 3), (1, 2, 2)], [2, 5]), [2, 3]),
            ("两种时刻都要检查", ([(5, 2, 6), (1, 9, 7)], [2, 5, 9]), [None, 6, 6]),
            ("空来源", ([], [0, 1]), [None, None]),
            ("空查询", (events, []), []),
        ],
    }


def random_case(task, seed):
    """短输入独立对照。A 全量计数，B 重复选最优，C 每次扫描所有记录。"""
    rng = random.Random(seed)
    def ids():
        return [rng.randrange(6) for _ in range(rng.randrange(9))]

    if task == "A":
        target, pages, drawn = ids(), [ids() for _ in range(rng.randrange(5))], ids()
        counts = Counter(item for page in pages for item in page)
        scope = set(target)
        coverage = sum(x in drawn for x in scope) / len(scope) if scope else None
        return (target, pages, drawn), (
            {x for x in target if not counts[x]},
            {x for x in target if counts[x] and x not in drawn},
            {x for x in drawn if x not in target},
            {x for x, count in counts.items() if count > 1}, coverage)
    if task == "B":
        clock = rng.randrange(4)
        bids = [(rng.randrange(5), rng.randrange(4), rng.randrange(3), rng.randrange(6),
                 rng.randint(-1, 5)) for _ in range(rng.randrange(20))]
        live = [i for i, (_, _, v, end, g) in enumerate(bids) if v == 1 and end >= clock and g > 0]
        result = []
        while live:
            winner = max(live, key=lambda i: bids[i][4])
            result.append(winner)
            live = [i for i in live if bids[i][0] != bids[winner][0] and bids[i][1] != bids[winner][1]]
        return (bids, 1, clock), result
    times = ids()
    events = [(t, rng.randrange(6), rng.randint(-9, 9)) for t in ids()]
    result = []
    for when in times:
        visible = [(t, a, i) for i, (t, a, _) in enumerate(events) if t <= when and a <= when]
        result.append(events[max(visible)[2]][2] if visible else None)
    return (events, times), result


def judge(fn, args, expected):
    try:
        actual = fn(*deepcopy(args))
    except NotImplementedError:
        return "请在 practice/book_starter.py 作答，追加 --hint 1 可查看提示"
    except Exception as exc:
        return f"意外异常 {type(exc).__name__} {exc}"
    if (type(actual) is not type(expected) or actual != expected
            or any(isinstance(x, bool) for x in actual)):
        return f"输入 {args!r}\n    得到 {actual!r}\n    期望 {expected!r}"
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=NAMES, type=str.upper, help="A、B、C，省略则全部")
    parser.add_argument("--solution", action="store_true", help="只检查参考解")
    parser.add_argument("--hint", type=int, choices=(1, 2))
    parser.add_argument("--seed", type=int, default=2402)
    parser.add_argument("--trials", type=int, default=500, help="每题随机对照数")
    args = parser.parse_args()
    if args.trials < 0:
        parser.error("trials 必须非负")
    if args.solution:
        from . import book_solution as module
    else:
        from . import book_starter as module

    print("自学书 §24.2　" + ("参考解" if args.solution else "个人解"))
    failed = False
    for key in [args.task] if args.task else NAMES:
        name = NAMES[key]
        if args.hint:
            print(key, name, HINTS[key][args.hint - 1])
            continue
        fn = getattr(module, name)
        cases = samples()[key]
        for title, inputs, expected in cases:
            detail = judge(fn, inputs, expected)
            if detail:
                print(f"{key} {name}　定例「{title}」失败　{detail}")
                failed = True
                break
        else:
            for seed in range(args.seed, args.seed + args.trials):
                detail = judge(fn, *random_case(key, seed))
                if detail:
                    print(f"{key} {name}　随机对照失败　{detail}\n    复现参数 --task {key} --seed {seed} --trials 1")
                    failed = True
                    break
            else:
                print(f"{key} {name}　定例 {len(cases)}/{len(cases)}　随机对照 {args.trials}/{args.trials}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
