"""线程束练习判题。按区间并集核对分段，按存储体逐一核对字编号。"""
import argparse
import random


HINTS = (
    "把起点为 30、宽度为 4 的访问逐字节列出。第二问中的 30 表示字编号，先分清两个编号的单位。",
    "对字节地址作带余除法，哪一项给出段号？对字编号作同样的除法，哪一项给出存储体编号？",
    "第一问先将访问过的字节地址去重，再按段计数。第二问先将完整字编号去重，再统计各个余数出现的次数。",
)


def segment_oracle(lanes, width):
    spans = []
    for left in sorted(x for x in lanes if x is not None):
        right = left + width
        if spans and left <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], right)
        else:
            spans.append([left, right])
    totals = {}
    for start, end in spans:
        while start < end:
            segment = start // 32
            stop = min(end, (segment + 1) * 32)
            totals[segment] = totals.get(segment, 0) + stop - start
            start = stop
    return totals


def bank_oracle(lanes):
    # 对每个存储体只计每个字编号的首次出现。
    return max(sum(w is not None and (w & 31) == bank and w not in lanes[:i]
                   for i, w in enumerate(lanes)) for bank in range(32))


def judge(fn, label, lanes, expected, *args):
    data = lanes.copy() if type(lanes) is list else lanes
    where = f"{label}　{fn.__name__}{(lanes, *args)!r}"
    try:
        got = fn(data, *args)
    except NotImplementedError:
        raise SystemExit("请在 practice/warp_starter.py 作答，可用 --hint 1 查看提示。")
    except ValueError:
        if data != lanes:
            raise SystemExit(f"{where}\n输入被修改。")
        if expected is ValueError:
            return
        raise SystemExit(f"{where}\n合法输入被拒绝。")
    except Exception as exc:
        raise SystemExit(f"{where}\n出现 {type(exc).__name__}　{exc}")
    if data != lanes:
        raise SystemExit(f"{where}\n输入被修改。")
    exact = type(got) is type(expected)
    if type(got) is dict:
        exact = exact and all(type(k) is int and type(v) is int for k, v in got.items())
    if expected is ValueError or not exact or got != expected:
        raise SystemExit(f"{where}\n期望 {expected!r}\n得到 {got!r}")
    return got


def fixed():
    for lanes in ([], [None] * 32):
        yield "空访问", "segments", lanes, {}
        yield "空访问", "bank_degree", lanes, 0
    yield "首地址为零", "segments", [None, 0], {0: 4}
    yield "末字节恰在段内", "segments", [28, 32], {0: 4, 1: 4}
    yield "跨段与重叠", "segments", [30, 31, 30, None], {0: 2, 1: 3}
    yield "重叠累加", "segments", [3, 2, 0], {0: 7}
    yield "跨越三个段", "segments", [31], {0: 1, 1: 32, 2: 1}, 34
    yield "大地址", "segments", [2**60 - 1], {2**55 - 1: 1, 2**55: 3}
    yield "广播", "bank_degree", [0] * 32, 1
    yield "部分广播", "bank_degree", [0, 32, 32, None, 1], 2
    yield "最繁忙的存储体", "bank_degree", [3, 35, 1, 67, 4, 36], 3
    for bad in ((1, 2), [None] * 33, [-1], [0, True], [1.0]):
        for name in ("segments", "bank_degree"):
            yield "非法线程列表", name, bad, ValueError
    for width in (0, -1, True, 4.0):
        yield "非法宽度", "segments", [], ValueError, width


def random_case(target, seed):
    rng = random.Random(seed)
    base = rng.choice((0, 31, 2**52))
    lanes = [None if rng.randrange(5) == 0 else base + rng.randrange(96)
             for _ in range(rng.randint(0, 32))]
    width = rng.choice((1, 2, 3, 4, 8, 16, 32, 65))
    label = f"随机对照，可用 --seed {seed} --trials 1 复现"
    judge(target.segments, label, lanes, segment_oracle(lanes, width), width)
    judge(target.bank_degree, label, lanes, bank_oracle(lanes))


def relations(target):
    lanes = [0, 1, 31, 32, 63, None, 67, 99]
    coverage = segment_oracle(lanes, 4)
    degree = bank_oracle(lanes)
    for name, changed in (("线程次序反转", lanes[::-1]), ("增加重复访问", lanes + lanes),
                          ("增加空闲线程", lanes + [None] * 24)):
        judge(target.segments, name, changed, coverage)
        judge(target.bank_degree, name, changed, degree)
    moved = [x + 96 if x is not None else None for x in lanes]
    judge(target.segments, "平移三段", moved, {s + 3: n for s, n in coverage.items()})
    shifted = [x + 5 if x is not None else None for x in lanes]
    judge(target.bank_degree, "存储体循环移位", shifted, degree)


def transpose(target):
    # 线程块为 32 × 8。取 y = 0 的线程束，矩阵首字节地址按 0 计。
    across = [4 * x for x in range(32)]
    direct = [4 * 64 * x for x in range(32)]  # 转置后的每行有 64 个元素
    row = judge(target.segments, "输入行读取与分块后行写入", across, dict.fromkeys(range(4), 32))
    col = judge(target.segments, "直接按列写入", direct, dict.fromkeys(range(0, 256, 8), 4))
    a = judge(target.bank_degree, "共享数组行宽 32", [32 * x for x in range(32)], 32)
    b = judge(target.bank_degree, "共享数组行宽 33", [33 * x for x in range(32)], 1)
    print("64 × 96 FP32 矩阵转置，按线程束的一条指令计算")
    print(f"全局内存　沿行读取 {len(row)} 段，直接写入 {len(col)} 段，分块后沿行写入 {len(row)} 段")
    print(f"共享内存　按列读取时，行宽 32 和 33 对应的单个存储体提供的不同字数上限分别为 {a} 和 {b}")
    print("以上是逻辑模型的计算结果，实际用时须在设备上测量。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true", help="检验参考实现")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=3208)
    parser.add_argument("--trials", type=int, default=500)
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint - 1])
        return
    if args.trials < 0:
        parser.error("随机试验次数须为非负整数")
    if args.solution:
        from . import warp_solution as target
    else:
        from . import warp_starter as target
    cases = list(fixed())
    for label, name, *case in cases:
        judge(getattr(target, name), label, *case)
    print(f"固定与非法输入　{len(cases)} 例通过")
    for seed in range(args.seed, args.seed + args.trials):
        random_case(target, seed)
    print(f"随机对照　每题 {args.trials} 例通过")
    relations(target)
    print("变形检验　8 例通过")
    transpose(target)


if __name__ == "__main__":
    main()
