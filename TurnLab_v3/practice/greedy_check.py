"""双轨迹判题。随机题在整数刻度上独立求解，选做实验读取解码器的真实输出。"""
import argparse
from copy import deepcopy
from pathlib import Path
import random


HINTS = (
    "把例题的两行各画一个圈，标出选中的词元。分数超差的一项是否一定在圈内？",
    "先检查两张表的所有元素。比较时，容差中的绝对值取自参照表。并列最高分应取哪一列？",
    "先查当前行的超差项，再比较两个最大值首次出现的列号。出现选择分歧时，下一行的输入已不同。",
)


def fixed():
    same = (None, None)
    yield "题中示例", ([[4, 1], [2, 2], [1, 5]], [[4, 0], [2, 2.25], [6, 1]], .25, 0), (
        (0, 1), (1, 0, 1))
    yield "只有一个词元", ([[0]], [[0]], 0, 0), same
    yield "非首选项超差", ([[3, 0]], [[3, -1]], 0, 0), ((0, 1), None)
    yield "选择分歧当步末项超差", ([[0, 1, 2]], [[0, 1, 1]], 0, 0), ((0, 2), (0, 2, 1))
    yield "分歧后不再逐项对照", ([[1, 1], [0, 2]], [[1, 1.25], [6, 0]], .25, 0), (
        None, (0, 0, 1))
    yield "并列取较小编号", ([[-3, -2, -2]], [[-2, -2, -2]], 1, 0), (None, (0, 1, 0))
    yield "同一步多个超差项", ([[5, 1, 2]], [[5, 4, 8]], 0, 0), ((0, 1), (0, 0, 2))
    yield "容差两项相加恰取等", ([[-4]], [[-4.75]], .25, .125), same
    yield "参照分数较小", ([[4]], [[5.125]], 0, .25), ((0, 0), None)
    yield "参照分数较大", ([[5.125]], [[4]], 0, .25), same
    yield "参照分数为零", ([[0]], [[.25]], .125, 8), ((0, 0), None)
    yield "只提供两张表", ([[0, 2]], [[1e-5, 2.00008]]), same
    yield "默认容差外", ([[0, 2]], [[1e-4, 2.00008]]), ((0, 0), None)


def invalid():
    table = [[1, 2], [3, 4]]
    for bad in (None, (), [], [1, 2], [[], []], [[1, 2]], [[1, 2], [3]], [[1], [3]],
                [(1, 2), [3, 4]]):
        yield bad, table, 0, 0
        yield table, bad, 0, 0
    for bad in (None, True, False, "1", float("nan"), float("inf"), -float("inf"), 10**400):
        # 第 0 步已经选择不同词元。第 1 步仍须检查。
        broken = [[2, 1], [3, bad]]
        yield broken, table, 0, 0
        yield table, broken, 0, 0
        yield table, table, bad, 0
        yield table, table, 0, bad
    yield table, table, -.1, 0
    yield table, table, 0, -1


def random_case(seed):
    rng = random.Random(seed)
    steps, width = rng.randint(1, 8), rng.randint(1, 9)
    unit = 16
    absolute, relative = rng.randrange(9), rng.randrange(5)
    a = [[rng.randint(-32, 32) for _ in range(width)] for _ in range(steps)]
    b = deepcopy(a)
    for row in b[rng.randrange(steps):]:
        for j in range(width):
            row[j] += rng.choice([0, 0, 0, 1, -1, rng.randint(-32, 32)])
        if width >= 2 and rng.randrange(3) == 0:
            row[0] = row[-1] = max(row)

    # 先给所有词元排名。首个排名第一的词元不同的步骤，仍有相同的输入。
    def winner(row):
        return min((-value, i) for i, value in enumerate(row))[1]

    rankings = [(t, winner(left), winner(right)) for t, (left, right) in enumerate(zip(a, b))]
    choice = next((item for item in rankings if item[1] != item[2]), None)
    shared = steps if choice is None else choice[0] + 1
    # 同乘 unit²，分数与容差全部按整数比较。候选集合中取字典序最小的一项。
    misses = [(t, j) for t in range(shared) for j in range(width)
              if abs(b[t][j] - a[t][j]) * unit > absolute * unit + relative * abs(a[t][j])]
    left, right = ([[v / unit for v in row] for row in table] for table in (a, b))
    return (left, right, absolute / unit, relative / unit), (min(misses, default=None), choice)


def judge(fn, label, args, expected):
    # 避免一道题原地改动输入后影响下一题。
    inputs = deepcopy(args)
    where = f"{label}　first_diff{args!r}"
    try:
        result = fn(*inputs)
    except NotImplementedError:
        raise SystemExit("请在 practice/greedy_starter.py 作答，可用 --hint 1 查看提示。")
    except ValueError:
        if expected is not ValueError:
            raise SystemExit(f"{where}\n合法输入被拒绝。")
    except Exception as exc:
        raise SystemExit(f"{where}\n出现 {type(exc).__name__}　{exc}")
    else:
        if expected is ValueError:
            raise SystemExit(f"{where}\n应当抛出 ValueError。")
        if (type(result) is not tuple or result != expected
                or any(type(x) is not tuple or any(type(v) is not int for v in x)
                       for x in result if x is not None)):
            raise SystemExit(f"{where}\n期望 {expected!r}，得到 {result!r}。")
    if repr(inputs) != repr(args):
        raise SystemExit(f"{where}\n输入被改动。")


def model_check(fn, weights=None):
    """用同一模型分别全量计算与复用旧页。实际选择分歧时只对照共同输入。"""
    import numpy as np
    from turnlab.page_task import prompt
    from turnlab.resume import Decoder

    if weights is None:
        model = Decoder(7)
    else:
        from turnlab.checkpoint import load
        model = load(weights)
    ids = tuple(prompt(4, 13))
    saved, *_ = model.pause(ids, page=2)

    def generate(reuse):
        tokens, rows = [], []
        for _ in range(3):
            history = ids + tuple(tokens)
            trace = model.resume(history, saved, require_tokens=4) if reuse else model.full(history)
            rows.append(trace.logits)
            tokens.append(int(np.argmax(trace.logits)))
        return tokens, np.stack(rows).astype(np.float64)

    a, reference = generate(False)
    b, candidate = generate(True)
    if not np.isfinite(reference).all() or not np.isfinite(candidate).all():
        raise ValueError("解码器出现非有限分数")
    choice = next(((i, x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y), None)
    n = len(a) if choice is None else choice[0] + 1
    x, y = reference[:n], candidate[:n]
    failures = np.argwhere(~np.isclose(y, x, rtol=3e-5, atol=3e-5))
    score = tuple(map(int, failures[0])) if len(failures) else None
    judge(fn, "真实分数", (reference.tolist(), candidate.tolist()), (score, choice))
    print(f"全量选择 {a}　复用 4 项后的选择 {b}　共同输入 {n} 步　最大绝对差 {np.max(abs(x-y)):.6g}")
    if score or choice:
        raise SystemExit(f"两条实际轨迹出现差别。首次超差 {score}，首次选择分歧 {choice}。")

    # 单独从参照轨迹制成反例，实际运行记录不动。
    changed = reference.copy()
    token = (a[1] + 1) % reference.shape[1]
    changed[1, token] -= 1 + 3e-5 * abs(changed[1, token])
    judge(fn, "非首选项变化", (reference.tolist(), changed.tolist()), ((1, token), None))
    print(f"人为降低非首选项的分数。首次超差 (1, {token})，三步的选择均未改变。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true", help="检验参考解")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seed", type=int, default=605)
    parser.add_argument("--model", action="store_true", help="附加两层解码器对照，须安装 NumPy")
    parser.add_argument("--weights", type=Path, help="用指定的权重文件做模型对照，须安装 NumPy")
    args = parser.parse_args()
    if args.trials < 0:
        parser.error("随机对照次数须为非负整数")
    if args.hint:
        print(HINTS[args.hint-1])
        return
    if args.solution:
        from .greedy_solution import first_diff
    else:
        from .greedy_starter import first_diff
    cases, bad = list(fixed()), list(invalid())
    for item in cases:
        judge(first_diff, *item)
    for inputs in bad:
        judge(first_diff, "非法输入", inputs, ValueError)
    print(f"固定对照　{len(cases)} 例通过。非法输入　{len(bad)} 例通过。")
    for seed in range(args.seed, args.seed + args.trials):
        judge(first_diff, f"随机对照，可加 --seed {seed} --trials 1 复现", *random_case(seed))
    print(f"按整数刻度独立对照　{args.trials} 例通过。")
    if args.model or args.weights:
        try:
            model_check(first_diff, args.weights)
        except (ImportError, OSError, ValueError) as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()
