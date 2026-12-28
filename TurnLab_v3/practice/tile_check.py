"""因果注意力分块判题。小矩形逐格核对，另用少数大矩形检验边界。"""
import argparse
from collections import Counter
from multiprocessing import get_context
import random


HINTS = (
    "在纸上画出 P=2、L=2 的两行四列。第 0 行和第 1 行分别能看见哪几列？",
    "行块最后一行是 i1−1。用它判断从哪一列起可以跳过余下的块。注意区分键块的起点和终点。",
    "从列 j 向右，每行有效格数为 max(0, P+i−j+1)。正项逐行增加 1。分别从 j0、j1 起求和再相减。",
)


def oracle(prefix, length, rows, cols):
    # 逐格判定后再归入各块。此处只用于小例题，不依赖解答中的块边界公式。
    counts = Counter()
    for i in range(length):
        for j in range(prefix + length):
            if j <= prefix + i:
                counts[i // rows, j // cols] += 1
    return [(u*rows, min(length, (u+1)*rows), v*cols, min(prefix+length, (v+1)*cols), count)
            for (u, v), count in sorted(counts.items())]


def judge(fn, label, args, expected):
    where = f"{label}　{fn.__name__}{args!r}"
    try:
        result = fn(*args)
    except NotImplementedError:
        raise SystemExit("请在 practice/tile_starter.py 作答，可用 --hint 1 查看提示。")
    except ValueError:
        if expected is ValueError:
            return
        raise SystemExit(f"{where}\n合法输入被拒绝。")
    except Exception as exc:
        raise SystemExit(f"{where}\n出现 {type(exc).__name__}　{exc}")
    if expected is ValueError:
        raise SystemExit(f"{where}\n应当抛出 ValueError。")
    if type(result) is not type(expected):
        raise SystemExit(f"{where}\n返回类型应为 {type(expected).__name__}。")
    if type(expected) is int:
        if result != expected:
            raise SystemExit(f"{where}\n期望 {expected}，得到 {result!r}。")
        return
    for index, (item, want) in enumerate(zip(result, expected), 1):
        if type(item) is not tuple or not all(type(x) is int for x in item) or item != want:
            raise SystemExit(f"{where}\n第 {index} 块应为 {want}，得到 {item!r}。")
    if len(result) != len(expected):
        raise SystemExit(f"{where}\n应访问 {len(expected)} 块，得到 {len(result)} 块。")


def fixed():
    yield "四行例题", (0, 4, 2, 2), [(0, 2, 0, 2, 3), (2, 4, 0, 2, 4), (2, 4, 2, 4, 3)]
    yield "前缀与新查询", (2, 2, 2, 2), [(0, 2, 0, 2, 4), (0, 2, 2, 4, 3)]
    yield "矩形保留未来列", (0, 4, 2, 3), [(0, 2, 0, 3, 3), (2, 4, 0, 3, 6), (2, 4, 3, 4, 1)]
    yield "只含当前位置", (0, 1, 1, 1), [(0, 1, 0, 1, 1)]
    yield "前缀末端不对齐", (3, 1, 2, 3), [(0, 1, 0, 3, 3), (0, 1, 3, 4, 1)]
    yield "两个方向都有尾块", (2, 3, 2, 3), [
        (0, 2, 0, 3, 6), (0, 2, 3, 5, 1), (2, 3, 0, 3, 3), (2, 3, 3, 5, 2)]
    yield "块大于矩阵", (1, 3, 5, 9), [(0, 3, 0, 4, 9)]
    yield "没有新查询", (4, 0, 2, 3), []


def invalid(fn, base, positive=()):
    count = 0
    for index in range(len(base)):
        for bad in [-1, True, False, 1.0, "1", None] + ([0] if index in positive else []):
            args = list(base)
            args[index] = bad
            judge(fn, "非法输入", tuple(args), ValueError)
            count += 1
    return count


def check_extra(fn):
    cases = [
        ((2, 0, 2, 2, 4), 3),
        ((2, 0, 2, 4, 6), 0),
        ((0, 0, 3, 2, 5), 1),
        ((7, 2, 4, 1, 5), 8),
        ((0, 1, 1, 0, 2), 0),
        ((1, 0, 2, 2, 2), 0),
        ((0, 3, 2, 0, 1), ValueError),
        ((0, 0, 1, 2, 1), ValueError),
    ]
    for args, expected in cases:
        judge(fn, "选做题边界", args, expected)
    return len(cases) + invalid(fn, (2, 0, 2, 2, 4))


def random_case(target, seed, extra):
    rng = random.Random(seed)
    label = f"随机对照，可加 --seed {seed} --trials 1 复现"
    args = (rng.randrange(17), rng.randrange(19), rng.randint(1, 20), rng.randint(1, 20))
    judge(target.tiles, label, args, oracle(*args))
    if extra:
        # 坐标可以很大，实际枚举的边长至多为 12。
        p = rng.randrange(15)
        i0 = rng.choice((0, 2**90)) + rng.randrange(12)
        j0 = max(0, p+i0+rng.randint(-12, 12))
        i1, j1 = i0+rng.randrange(13), j0+rng.randrange(13)
        total = sum(j <= p+i for i in range(i0, i1) for j in range(j0, j1))
        judge(target.valid_count, "选做题（加 --extra）" + label, (p, i0, i1, j0, j1), total)


def large(tiles, extra):
    # 主问题只给两行，允许先解出逐行计数的方法。选做题的行数和列数都很大。
    n = 10**40 + 3
    judge(tiles, "大整数前缀", (n, 2, 2, n+2), [(0, 2, 0, n+2, 2*n+3)])
    if extra:
        judge(extra, "大整数下三角", (n, n, 2*n, 2*n, 3*n), n*(n+1)//2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true", help="检验参考实现")
    parser.add_argument("--extra", action="store_true", help="同时检验选做题")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=402)
    parser.add_argument("--trials", type=int, default=500)
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint-1])
        return
    if args.trials < 0:
        parser.error("随机试验次数须为非负整数")
    if args.solution:
        from . import tile_solution as target
    else:
        from . import tile_starter as target
    cases = list(fixed())
    for label, inputs, expected in cases:
        judge(target.tiles, label, inputs, expected)
    bad = invalid(target.tiles, (2, 3, 2, 3), (2, 3))
    print(f"固定对照　{len(cases)} 例通过。非法输入　{bad} 例通过。")
    if args.extra:
        print(f"选做题边界与非法输入　{check_extra(target.valid_count)} 例通过。")
    for seed in range(args.seed, args.seed + args.trials):
        random_case(target, seed, args.extra)
    print(f"逐格对照　每题 {args.trials} 例通过。")

    # 逐行枚举若误用于巨型矩形，及时终止该项，避免判题程序无限等待。
    process = get_context("spawn").Process(target=large, args=(
        target.tiles, target.valid_count if args.extra else None))
    process.start()
    process.join(5)
    if process.is_alive():
        process.terminate()
        process.join()
        raise SystemExit("大整数用例超时。请检查是否仍按行或按格枚举。")
    if process.exitcode:
        raise SystemExit("大整数用例未通过。")
    print(f"大整数对照　{2 if args.extra else 1} 例通过。四行例题访问 3 块，共 12 格，其中 10 格有效。")


if __name__ == "__main__":
    main()
