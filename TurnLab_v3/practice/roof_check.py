"""屋顶线模型判题。用精确分数核对整数解，逐项检验给定的用时。"""
import argparse
from fractions import Fraction
from math import ceil
import random


HINTS = (
    "先把两项上限都换成每纳秒可完成的量。若给出 2 ns，最多可完成多少次运算、传输多少字节？",
    "1.75 ns 与 1.5 ns 向上取整都得到 2 ns。比较两个分数时，可把它们化为同分母的分数。",
    "用 (a + d - 1) // d 求正分数 a/d 的上取整。再分别检验 w 与 t*p、q 与 t*b 的大小，两个判断不可互斥。",
)


def oracle(w, q, p, b, t):
    times = {"compute": Fraction(w, p), "memory": Fraction(q, b)}
    longest = max(times.values())
    limits = [name for name, duration in times.items() if duration == longest]
    violated = tuple(name for name, duration in times.items() if t < duration)
    return limits[0] if len(limits) == 1 else "ridge", ceil(longest), violated


def judge(fn, label, args, expected):
    context = f"{label}　{fn.__name__}{args!r}"
    try:
        result = fn(*args)
    except NotImplementedError:
        raise SystemExit("请在 practice/roof_starter.py 作答，可用 --hint 1 查看提示。")
    except ValueError:
        if expected is ValueError:
            return
        raise SystemExit(f"{context}\n合法输入被拒绝。")
    except Exception as exc:
        raise SystemExit(f"{context}\n出现 {type(exc).__name__}　{exc}")
    exact = type(result) is type(expected)
    if exact and type(expected) is tuple:
        exact = (len(result) == 3 and type(result[0]) is str and type(result[1]) is int
                 and type(result[2]) is tuple and all(type(x) is str for x in result[2]))
    if expected is ValueError or not exact or result != expected:
        want = "抛出 ValueError" if expected is ValueError else repr(expected)
        raise SystemExit(f"{context}\n期望 {want}\n得到 {result!r}")


def fixed():
    both = ("compute", "memory")
    yield "两个下界取整后相同", (7, 9, 4, 6, 1), ("compute", 2, both)
    yield "两项下界同时取到", (8, 12, 4, 6, 2), ("ridge", 2, ())
    yield "计算恰好完成", (8, 13, 4, 6, 2), ("memory", 3, ("memory",))
    yield "传输恰好完成", (9, 12, 4, 6, 2), ("compute", 3, ("compute",))
    yield "时间为零", (1, 2, 3, 4, 0), ("memory", 1, both)
    yield "约束均有余量", (1, 2, 3, 4, 8), ("memory", 1, ())
    yield "两项时间重叠", (12, 10, 4, 5, 3), ("compute", 3, ())
    # 原理篇例 2 的假想设备。两项下界均为 1843.2 ns。
    yield "转折点的非整数下界", (2*480**3, 12*480**2, 120000, 1500, 1843), ("ridge", 1844, both)
    big = 2**53
    yield "相邻大整数", (big+1, big, 1, 1, big), ("compute", big+1, ("compute",))
    yield "相邻大整数交换", (big, big+1, 1, 1, big), ("memory", big+1, ("memory",))
    yield "两分数的差极小", (big+1, big+2, big, big+1, 1), ("compute", 2, both)
    huge = 10**350
    yield "超出浮点范围", (huge, 2*huge, 1, 2, huge), ("ridge", huge, ())


def invalid(fn, base):
    count = 0
    for i in range(len(base)):
        errors = [-1, True, False, 1.0, "1", None]
        if i != len(base) - 1:
            errors.append(0)  # 只有最后一项用时允许为零。
        for bad in errors:
            args = list(base)
            args[i] = bad
            judge(fn, "非法输入", tuple(args), ValueError)
            count += 1
    return count


def random_case(seed):
    rng = random.Random(seed)
    scale = rng.choice((32, 10**6, 2**60, 10**45))
    p, b, ticks = (rng.randint(1, scale) for _ in range(3))
    if rng.randrange(2):
        # 在同一整数时间的两侧各挪动一个单位，覆盖等号和近似相等的情形。
        w = max(1, p*ticks + rng.randint(-1, 1))
        q = max(1, b*ticks + rng.randint(-1, 1))
    else:
        w, q = rng.randint(1, scale), rng.randint(1, scale)
    t = rng.choice((0, ticks, ceil(Fraction(w, p)), ceil(Fraction(q, b))))
    return w, q, p, b, max(0, t + rng.randint(-1, 1))


def check_extra(fn, label, args, expected):
    w, _, p, b, t = args
    # 用原题对时间的判断确定是否可行，再按每字节所需时间反求数量。
    capacity = None if "compute" in expected[2] else int(t / Fraction(1, b))
    judge(fn, "选做　" + label, (w, p, b, t), capacity)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true", help="检验参考实现")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=338)
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--extra", action="store_true", help="同时检验选做题")
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint-1])
        return
    if args.trials < 0:
        parser.error("随机试验次数须为非负整数")
    if args.solution:
        from . import roof_solution as target
    else:
        from . import roof_starter as target
    cases = list(fixed())
    for label, inputs, expected in cases:
        judge(target.roofline, label, inputs, expected)
        if args.extra:
            check_extra(target.max_bytes, label, inputs, expected)
    bad = invalid(target.roofline, (7, 9, 4, 6, 1))
    print(f"固定对照　{len(cases)} 例通过。非法输入　{bad} 例通过。")
    for seed in range(args.seed, args.seed + args.trials):
        inputs = random_case(seed)
        case = (f"随机对照，可用 --seed {seed} --trials 1 复现", inputs, oracle(*inputs))
        judge(target.roofline, *case)
        if args.extra:
            check_extra(target.max_bytes, *case)
    print(f"精确分数对照　{args.trials} 例通过。")
    if args.extra:
        bad = invalid(target.max_bytes, (8, 4, 6, 2))
        print(f"选做　{len(cases)+args.trials} 例与 {bad} 例非法输入通过。")
    print("两项下界即使都满足，也不能保证程序能在给定时间内完成。")


if __name__ == "__main__":
    main()
