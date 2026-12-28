"""排队分解判题。小样本逐微秒计数，完整轨迹按事件时刻推进。"""
import argparse
from collections import Counter
from pathlib import Path
import random

from turnlab.common import read
from turnlab.dispatch import verify


HINTS = (
    "在时间轴上标出目标就绪和开始的时刻。若它在某次调用执行到一半时就绪，哪一段应计入等待？",
    "把目标的等待区间与一条执行区间上下对齐。公共部分从哪一个起点开始，到哪一个终点结束？",
    "先核对整条轨迹并定位目标，再按行从 1 编号。只保留较早的终点严格晚于较迟的起点的区间。",
)


def boundaries():
    a = [9, 1, 0, 0, 4, 0]
    b = [2, 1, 3, 4, 7, 0]
    c = [9, 2, 4, 7, 8, 16]
    n = 2**54
    yield "就绪即执行", [a, b], 9, 1, []
    yield "仅末尾一微秒", [a, b], 2, 1, [(1, 1)]
    yield "端点相接与同一任务两轮", [a, b, c], 9, 2, [(2, 3)]
    yield "等待中有空闲", [a, b, [8, 2, 2, 10, 11, 0]], 8, 2, [(1, 2), (2, 3)]
    yield "等待期间全为空闲", [a, [6, 1, 5, 9, 12, 0]], 6, 1, []
    yield "大整数时刻", [[0, 1, n, n, n+3, 0], [1, 1, n+2, n+3, n+9, 0]], 1, 1, [(1, 1)]
    yield "未找到目标", [a], 8, 1, ValueError
    yield "空轨迹", [], 0, 1, ValueError
    yield "轨迹须为列表", (a,), 9, 1, ValueError
    yield "浮点目标编号", [a], 9.0, 1, ValueError
    yield "布尔目标编号", [[0, 1, 0, 0, 1, 0]], False, 1, ValueError
    yield "布尔轮次", [a], 9, True, ValueError
    yield "相同任务轮次重复", [a, [9, 1, 4, 4, 7, 0]], 9, 1, ValueError
    yield "两轮倒置", [[9, 2, 0, 0, 4, 0], [9, 1, 4, 4, 5, 0]], 9, 1, ValueError
    for label, row in (
        ("行类型", tuple(b)), ("行长度", b[:-1]), ("负数", [2, 1, 3, 4, 7, -1]),
        ("布尔编号", [False, 1, 3, 4, 7, 0]), ("非整数时刻", [2, 1, 3.0, 4, 7, 0]),
        ("轮次越界", [2, 3, 3, 4, 7, 0]), ("首轮命中", [2, 1, 3, 4, 7, 1]),
        ("执行区间重叠", [2, 1, 3, 3, 7, 0]), ("尚未就绪", [2, 1, 5, 4, 7, 0]),
        ("零耗时", [2, 1, 3, 4, 4, 0]), ("第二轮过早就绪", [9, 2, 3, 4, 7, 0]),
    ):
        yield label, [a, row], 9, 1, ValueError


def random_case(seed):
    rng = random.Random(seed)
    tasks = rng.sample(range(30), rng.randint(1, 6)) * 2
    rng.shuffle(tasks)
    calls, ended, owner = [], {}, {}
    now = 0
    for key in tasks:
        start = now + rng.randrange(4)
        now = start + rng.randint(1, 8)
        turn = 2 if key in ended else 1
        ready = rng.randint(ended.get(key, 0), start)
        calls.append([key, turn, ready, start, now, rng.randrange(4) * 16 if turn == 2 else 0])
        ended[key] = now
        for tick in range(start, now):
            owner[tick] = len(calls)
    key, turn, ready, start, _, _ = rng.choice(calls)
    counts = Counter(owner[t] for t in range(ready, start) if t in owner)
    return calls, key, turn, list(counts.items())


def sweep(calls):
    """每当时钟推进，把这段时间记在所有等待者名下。相同时刻先结束，再就绪，再派发。"""
    events = []
    waits = [Counter() for _ in calls]
    for i, (_, _, ready, start, end, _) in enumerate(calls):
        events.extend(((end, 0, i), (ready, 1, i), (start, 2, i)))
    now, busy, waiting = 0, None, set()
    for time, event, i in sorted(events):
        if time > now and busy is not None:
            for j in waiting:
                waits[j][busy + 1] += time - now
        now = time
        if event == 0:
            busy = None
        elif event == 1:
            waiting.add(i)
        else:
            waiting.remove(i)
            busy = i
    return [list(w.items()) for w in waits]


def judge(fn, label, calls, key, turn, expected):
    rows = type(calls)(row[:] for row in calls)
    where = f"{label}，目标任务 {key}，第 {turn} 轮"
    raised = False
    try:
        got = fn(rows, key, turn)
    except NotImplementedError:
        raise SystemExit("请先在 practice/wait_starter.py 作答。可用 --hint 查看提示。")
    except ValueError:
        raised = True
        got = ValueError
    except Exception as exc:
        raise SystemExit(f"{where}，出现 {type(exc).__name__}　{exc}")
    if rows != calls:
        raise SystemExit(f"{where}，调用修改了输入轨迹。")
    if raised and expected is ValueError:
        return
    if (got == expected and type(got) is list
            and all(type(pair) is tuple and all(type(x) is int for x in pair) for pair in got)):
        return
    detail = f"\n输入 {calls!r}" if len(calls) <= 12 else ""
    raise SystemExit(f"{where}{detail}\n期望 {expected!r}\n得到 {got!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true", help="检验参考实现")
    parser.add_argument("--hint", type=int, nargs="?", const=1, choices=(1, 2, 3))
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seed", type=int, default=1701)
    args = parser.parse_args()
    if args.hint:
        print(HINTS[args.hint - 1])
        return
    if args.trials < 0:
        parser.error("随机试验次数须为非负整数")
    if args.solution:
        from .wait_solution import wait_segments
    else:
        from .wait_starter import wait_segments

    cases = list(boundaries())
    for case in cases:
        judge(wait_segments, *case)
    print(f"边界与非法输入　{len(cases)} 例通过")
    for seed in range(args.seed, args.seed + args.trials):
        judge(wait_segments, f"随机样本，可用 --seed {seed} --trials 1 复现", *random_case(seed))
    print(f"随机对照　{args.trials} 例通过")

    data = read(Path(__file__).resolve().parents[1] / "examples/dispatch.json")
    verify(data)
    total = 0
    for batch in data["records"]:
        for mode in ("whole", "trim"):
            calls = batch[mode]
            for i, (row, segments) in enumerate(zip(calls, sweep(calls), strict=True), 1):
                key, turn, ready, start, _, _ = row
                label = f"种子 {batch['seed']}，{mode} 第 {i} 次调用"
                if sum(t for _, t in segments) != start - ready:
                    raise SystemExit(f"{label} 的排队时间未被在先调用完整覆盖。")
                judge(wait_segments, label, calls, key, turn, segments)
                total += 1
    print(f"双轨迹归档　{len(data['records'])} 批，{total:,} 次调用全部通过")


if __name__ == "__main__":
    main()
