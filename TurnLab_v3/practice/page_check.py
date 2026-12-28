"""第 17 课判题。随机对照逐个写槽，与参考解的按页规划相互独立。"""
import argparse
from copy import deepcopy
from itertools import groupby
import random


HINTS = (
    "先画已有尾页。length 除以 page 的余数为 0 时，下一次写入要开新页。",
    "看追加数、尾页余数和尾页引用数。只有确实写入未满的共享尾页才需副本。",
    "先算总页数的增量，另加副本数。按编号遍历空闲页，先替换旧尾页，"
    "再按 min(剩余数, 页长 - 起始槽) 生成写段。",
)


def samples():
    """Each case names the rule that its failure calls into question."""
    return [
        ("空池空写", (0, 4, [], [], 0), ([], None, [])),
        ("稀疏池按编号领页", (0, 3, [], [1, 0, 5, 0], 4),
         ([1, 3], None, [(1, 0, 3), (3, 0, 1)])),
        ("私有尾页刚好写满", (3, 4, [0], [1], 1),
         ([0], None, [(0, 3, 1)])),
        ("共享但未追加，无需复制", (3, 4, [0], [2], 0),
         ([0], None, [])),
        ("共享满页直接开新页", (4, 4, [1], [0, 2], 1),
         ([1, 0], None, [(0, 0, 1)])),
        ("共享尾页只复制已有位置", (1, 4, [2], [0, 0, 3], 1),
         ([0], (2, 0, 1), [(0, 1, 1)])),
        ("先复制再跨页", (6, 4, [3, 1], [0, 2, 0, 1], 3),
         ([3, 0, 2], (1, 0, 2), [(0, 2, 2), (2, 0, 1)])),
        ("每页一个写段", (1, 2, [3], [0, 0, 0, 1], 6),
         ([3, 0, 1, 2], None, [(3, 1, 1), (0, 0, 2), (1, 0, 2), (2, 0, 1)])),
        ("一词元一页", (1, 1, [1], [0, 2, 0], 2),
         ([1, 0, 2], None, [(0, 0, 1), (2, 0, 1)])),
        ("仅副本缺页", (3, 4, [0], [2], 1), MemoryError),
        ("副本后缺页", (3, 4, [0], [2, 0], 2), MemoryError),
        ("空池无法增长", (0, 4, [], [], 1), MemoryError),
        ("不允许负长度", (-1, 4, [], [], 1), ValueError),
        ("页长必须为正", (0, 0, [], [], 1), ValueError),
        ("不允许负追加数", (0, 4, [], [0], -1), ValueError),
        ("拒绝布尔追加数", (0, 4, [], [0], True), ValueError),
        ("检查未引用页的计数", (0, 4, [], [-1], 0), ValueError),
        ("计数须为整数", (1, 4, [0], [1.0], 0), ValueError),
        ("页表必须是列表", (1, 4, (0,), [1], 0), ValueError),
        ("计数必须是列表", (0, 4, [], None, 0), ValueError),
        ("页表过短", (5, 4, [0], [1], 0), ValueError),
        ("页号不能为布尔值", (1, 4, [False], [1], 0), ValueError),
        ("负下标会误读池尾", (1, 4, [-1], [1], 0), ValueError),
        ("页号越界", (1, 4, [1], [1], 0), ValueError),
        ("同一页不能映射两次", (5, 4, [0, 0], [2], 0), ValueError),
        ("无效页表优先于容量不足", (1, 4, [0], [0], 20), ValueError),
    ]


def oracle(length, page, table, refs, append):
    """Only for small, well-formed cases. Represent each token by its physical slot."""
    slots = [(p, b) for p in table for b in range(page)][:length]
    free = [p for p in reversed(range(len(refs))) if not refs[p]]
    copy = None
    for _ in range(append):
        start = len(slots) % page
        if start == 0:
            if not free:
                return MemoryError
            dest = free.pop()
        else:
            dest = slots[-1][0]
            if refs[dest] > 1:
                if not free:
                    return MemoryError
                original, dest = dest, free.pop()
                slots[-start:] = [(dest, b) for b in range(start)]
                copy = (original, dest, start)
        slots.append((dest, start))
    pages = [p for p, b in slots if b == 0]
    writes = []
    for p, group in groupby(slots[length:], key=lambda pair: pair[0]):
        run = list(group)
        writes.append((p, run[0][1], len(run)))
    return pages, copy, writes


def random_case(seed):
    rng = random.Random(seed)
    page = rng.choice((1, 2, 3, 4, 7, 16, 32, 64))
    refs = [rng.choice((0, 0, 0, 1, 1, 2, 4)) for _ in range(rng.randrange(20))]
    live = [p for p, count in enumerate(refs) if count]
    table = rng.sample(live, rng.randint(0, len(live)))
    length = len(table) * page - (rng.randrange(page) if table else 0)
    args = (length, page, table, refs, rng.randint(0, 3 * page))
    return args, oracle(*args)


def same(got, want):
    if type(got) is not type(want):
        return False
    if isinstance(want, (tuple, list)):
        return len(got) == len(want) and all(same(a, b) for a, b in zip(got, want))
    return got == want


def judge(fn, args, want):
    inputs = deepcopy(args)
    try:
        got = fn(*inputs)
    except NotImplementedError:
        return "请先在 practice/page_starter.py 作答，可用 --hint 1 查看提示"
    except (ValueError, MemoryError) as exc:
        got = type(exc)
    except Exception as exc:
        return f"意外异常 {type(exc).__name__} {exc}"
    if not same(inputs, args):
        return "输入被改动，请在副本上规划，失败时也要保留现场"
    if not same(got, want):
        return f"输入 {args!r}\n    得到 {repr(got)[:300]}\n    期望 {want!r}"
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true")
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seed", type=int, default=1701)
    parser.add_argument("--hint", type=int, choices=range(1, len(HINTS) + 1))
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint - 1])
        return 0
    if args.trials < 0:
        parser.error("trials must be nonnegative")
    if args.solution:
        from .page_solution import plan_append
    else:
        from .page_starter import plan_append

    cases = samples()
    for i, (name, inputs, want) in enumerate(cases):
        error = judge(plan_append, inputs, want)
        if error:
            print(f"定例 {i}/{len(cases)}，首个失败项为「{name}」\n    {error}")
            return 1
    print(f"定例 {len(cases)}/{len(cases)}")
    for seed in range(args.seed, args.seed + args.trials):
        error = judge(plan_append, *random_case(seed))
        if error:
            print(f"随机对照失败，复现时加 --seed {seed} --trials 1\n    {error}")
            return 1
    print(f"随机对照 {args.trials}/{args.trials}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
