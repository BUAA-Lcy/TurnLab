"""取消与回收的判题程序。小规模对照每步重建仍被占用的页集合。"""
import argparse
from copy import deepcopy
from itertools import permutations, product
import random


HINTS = (
    "在第 1 页旁写下 A 和 X。划去 A 后，还有哪一次读取没有结束？",
    "请求与读取可以同名。试用 (操作, 名称) 区分页表，把两组表中的引用都算到对应物理页上。",
    "先检查全部页表并计数。每步从自己的记录中取出并删除一张表，只将其中从 1 减到 0 的页号排序。",
)


def samples():
    a, b, x = ("cancel", "A"), ("cancel", "B"), ("finish", "X")
    return [
        ("题中示例", (3, {"A": (0, 1), "B": (0, 2)}, {"X": (0, 1)}, [a, x, b]),
         [(), (1,), (0, 2)]),
        ("先读完再取消", (2, {"A": (1, 0)}, {"X": (1, 0)}, [x, a]), [(), (0, 1)]),
        ("在途读可独立存在", (5, {}, {"X": (4, 1)}, [x]), [(1, 4)]),
        ("两次读取先后结束", (1, {}, {"X": (0,), "Y": (0,)}, [("finish", "Y"), x]),
         [(), (0,)]),
        ("同名不合并", (3, {"A": (0, 2)}, {"A": (0, 1)}, [a, ("finish", "A")]),
         [(2,), (0, 1)]),
        ("同名按原字符匹配", (2, {"A": (0,), " A ": (1,)}, {}, [a]), [(0,)]),
        ("初始空闲页不计", (5, {"A": (3,), "B": (3, 0)}, {}, [b, a]), [(0,), (3,)]),
        ("只给部分事件", (3, {"A": (1, 0), "B": (1,)}, {"X": (1,)}, [a]), [(0,)]),
        ("空表也可移除", (1, {"A": ()}, {"X": ()}, [a, x]), [(), ()]),
        ("没有事件", (2, {}, {}, []), []),
        ("页数为正", (0, {}, {}, []), ValueError),
        ("页数不接受布尔值", (True, {}, {}, []), ValueError),
        ("请求须用字典", (1, [], {}, []), ValueError),
        ("读取须用字典", (1, {}, None, []), ValueError),
        ("名称非空白", (1, {"  ": ()}, {}, []), ValueError),
        ("名称为字符串", (1, {}, {1: ()}, []), ValueError),
        ("页表须用元组", (2, {"A": [0]}, {}, [a]), ValueError),
        ("页号不接受布尔值", (2, {}, {"X": (True,)}, [x]), ValueError),
        ("页号不接受小数", (2, {"A": (0.0,)}, {}, []), ValueError),
        ("负页号", (2, {}, {"X": (-1,)}, []), ValueError),
        ("未移除的表也须检查", (2, {"A": (0,)}, {"X": (2,)}, [a]), ValueError),
        ("同表页号重复", (3, {"A": (2, 1, 2)}, {}, [a]), ValueError),
        ("事件须用列表", (2, {"A": (0,)}, {}, (a,)), ValueError),
        ("事件项须用元组", (2, {"A": (0,)}, {}, [list(a)]), ValueError),
        ("缺名称", (2, {}, {}, [("cancel",)]), ValueError),
        ("名称不可散列", (2, {}, {}, [("finish", [])]), ValueError),
        ("未知操作", (2, {}, {"X": (0,)}, [("drop", "X")]), ValueError),
        ("未知请求", (2, {"A": (1,)}, {}, [a, b]), ValueError),
        ("错用操作", (2, {}, {"A": (0,)}, [a]), ValueError),
        ("空表不能重复取消", (2, {"A": ()}, {}, [a, a]), ValueError),
        ("读取不能重复结束", (2, {}, {"X": (0,)}, [x, x]), ValueError),
    ]


def oracle(pages, requests, reads, events):
    """仅处理合法输入。直接从有引用变为无引用的集合差求解，不维护计数。"""
    owners, pending = requests.copy(), reads.copy()

    def occupied():
        return set().union(*owners.values(), *pending.values())

    before, output = occupied(), []
    for kind, name in events:
        tables = owners if kind == "cancel" else pending
        del tables[name]
        after = occupied()
        output.append(tuple(sorted(before - after)))
        before = after
    return output


def exhaustive():
    """两页，三张表。5³ 种表组合，每组有 1 + 3 + 6 + 6 种合法事件序列。"""
    choices = [(), (0,), (1,), (0, 1), (1, 0)]
    labels = [("cancel", "A"), ("cancel", "B"), ("finish", "X")]
    for a, b, x in product(choices, repeat=3):
        for size in range(4):
            for seq in permutations(labels, size):
                args = (2, {"A": a, "B": b}, {"X": x}, list(seq))
                yield args, oracle(*args)


def random_case(seed):
    rng = random.Random(seed)
    pages = rng.randint(1, 24)

    def tables():
        return {str(i): tuple(rng.sample(range(pages), rng.randint(0, pages)))
                for i in range(rng.randrange(8))}

    requests, reads = tables(), tables()
    events = [("cancel", name) for name in requests] + [("finish", name) for name in reads]
    rng.shuffle(events)
    if rng.randrange(2):
        events = events[:rng.randrange(len(events) + 1)]
    args = (pages, requests, reads, events)
    return args, oracle(*args)


def same(a, b):
    """兼查嵌套类型，以免把 False 当成页号 0。"""
    if type(a) is not type(b):
        return False
    if isinstance(b, dict):
        return same(list(a.items()), list(b.items()))
    if isinstance(b, (tuple, list)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def judge(fn, args, want):
    inputs = deepcopy(args)
    try:
        got = fn(*inputs)
    except NotImplementedError:
        return "请先在 practice/lease_starter.py 作答，可用 --hint 1 查看提示"
    except ValueError:
        error = "" if want is ValueError else "合法输入被拒绝"
    except Exception as exc:
        error = f"意外异常 {type(exc).__name__} {exc}"
    else:
        if want is ValueError:
            error = "非法输入应抛出 ValueError"
        elif not same(got, want):
            error = f"得到 {repr(got)[:300]}\n    期望 {want!r}"
        else:
            error = ""
    if not same(inputs, args):
        error = "输入被改动，正常和异常返回时都要保留原始数据"
    return f"输入 {args!r}\n    {error}" if error else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true")
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seed", type=int, default=1504)
    parser.add_argument("--hint", type=int, choices=range(1, len(HINTS) + 1))
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint - 1])
        return 0
    if args.trials < 0:
        parser.error("trials must be nonnegative")
    if args.solution:
        from .lease_solution import reclaim
    else:
        from .lease_starter import reclaim

    cases = samples()
    for i, (name, inputs, want) in enumerate(cases):
        error = judge(reclaim, inputs, want)
        if error:
            print(f"定例 {i}/{len(cases)}，首个失败项为「{name}」\n    {error}")
            return 1
    print(f"定例 {len(cases)}/{len(cases)}")
    for n, case in enumerate(exhaustive(), 1):
        error = judge(reclaim, *case)
        if error:
            print(f"两页穷举第 {n} 例失败\n    {error}")
            return 1
    print(f"两页穷举 {n}/{n}")
    for seed in range(args.seed, args.seed + args.trials):
        error = judge(reclaim, *random_case(seed))
        if error:
            print(f"随机对照失败，复现时加 --seed {seed} --trials 1\n    {error}")
            return 1
    print(f"随机对照 {args.trials}/{args.trials}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
