"""一轮调度判题。小规模随机题按输入位置逐一分配，用于核对分组与预算。"""
import argparse
from copy import deepcopy
import random


HINTS = (
    "在例题的四个名字下面标出各自的阶段。调换优先阶段后，哪两对名字的先后关系始终不变？",
    "先检查整个列表，再按优先阶段和另一阶段各从头扫描一次。若只余一次机会，某项尚有很多输入时能取几次？",
    "每次取数同时受本阶段的单次上限、请求剩余量、本轮剩余预算限制。取完立即扣除预算，归零就返回。",
)


def fixed():
    example = [("甲", "prefill", 5), ("乙", "decode", 3), ("丙", "prefill", 2), ("丁", "decode", 1)]
    yield "解码优先", (example, 6, 3, "decode"), [("乙", 1), ("丁", 1), ("甲", 3), ("丙", 1)]
    yield "预填充优先", (example, 6, 3, "prefill"), [("甲", 3), ("丙", 2), ("乙", 1)]
    yield "空队列", ([], 2, 1, "decode"), []
    yield "恰好用完", (example, 2, 4, "decode"), [("乙", 1), ("丁", 1)]
    yield "不足一块", (example, 2, 4, "prefill"), [("甲", 2)]
    yield "预算有余", (example, 20, 1, "prefill"), [("甲", 1), ("丙", 1), ("乙", 1), ("丁", 1)]
    yield "只含解码", ([("乙", "decode", 8)], 6, 5, "prefill"), [("乙", 1)]
    yield "按队列原序", ([("z", "prefill", 1), ("a", "prefill", 7)], 5, 7, "decode"), [("z", 1), ("a", 4)]


def invalid():
    first = ("甲", "decode", 1)
    for bad in (0, -1, True, False, 1.0, "2", None):
        yield [first], bad, 1, "decode"
        yield [first], 1, bad, "decode"
        yield [first, ("乙", "prefill", bad)], 1, 1, "decode"
    for bad in ("", "both", "Decode", None, []):
        yield [first], 1, 1, bad
        yield [first, ("乙", bad, 1)], 1, 1, "decode"
    for bad in ("", "  ", "甲", None, 1, []):
        yield [first, (bad, "prefill", 2)], 1, 1, "decode"
    for bad in (None, (first,), "甲", [None], [list(first)], [first[:2]], [first + (4,)]):
        yield bad, 1, 1, "decode"


def random_case(seed):
    rng = random.Random(seed)
    phases = ("decode", "prefill")
    active = [(str(i), rng.choice(phases), rng.randint(1, 12)) for i in range(rng.randrange(15))]
    rng.shuffle(active)
    budget, chunk, mode = rng.randint(1, 45), rng.randint(1, 10), rng.choice(phases)
    # 用原序号打破同组并列。把每项展开为可申请的位置，再截取预算内的前若干项。
    positions = []
    for i in sorted(range(len(active)), key=lambda k: (active[k][1] != mode, k)):
        name, phase, remaining = active[i]
        for j in range(remaining):
            if j == 0 or (phase == "prefill" and j < chunk):
                positions.append(name)
    counts = {}
    for name in positions[:budget]:
        counts[name] = counts.get(name, 0) + 1
    return (active, budget, chunk, mode), list(counts.items())


def judge(fn, label, inputs, expected):
    original = deepcopy(inputs)
    where = f"{label}　plan{original!r}"
    try:
        result = fn(*inputs)
    except NotImplementedError:
        raise SystemExit("请在 practice/batch_starter.py 作答，可用 --hint 1 查看提示。")
    except ValueError:
        if expected is not ValueError:
            raise SystemExit(f"{where}\n合法输入被拒绝。")
    except Exception as exc:
        raise SystemExit(f"{where}\n出现 {type(exc).__name__}　{exc}")
    else:
        if expected is ValueError:
            raise SystemExit(f"{where}\n应当抛出 ValueError。")
        if (type(result) is not list or result != expected or
                any(type(pair) is not tuple or type(pair[1]) is not int for pair in result)):
            raise SystemExit(f"{where}\n期望 {expected!r}，得到 {result!r}。")
    if inputs != original:
        raise SystemExit(f"{where}\n输入被改动。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true", help="检验参考解")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=620)
    parser.add_argument("--trials", type=int, default=500)
    args = parser.parse_args()
    if args.trials < 0:
        parser.error("随机对照次数须为非负整数")
    if args.hint:
        print(HINTS[args.hint-1])
        return
    if args.solution:
        from .batch_solution import plan
    else:
        from .batch_starter import plan
    cases, bad = list(fixed()), list(invalid())
    for label, inputs, expected in cases:
        judge(plan, label, inputs, expected)
    for inputs in bad:
        judge(plan, "非法输入", inputs, ValueError)
    print(f"固定对照　{len(cases)} 例通过。非法输入　{len(bad)} 例通过。")
    for seed in range(args.seed, args.seed+args.trials):
        judge(plan, f"随机对照，可加 --seed {seed} --trials 1 复现", *random_case(seed))
    print(f"逐位置随机对照　{args.trials} 例通过。")


if __name__ == "__main__":
    main()
