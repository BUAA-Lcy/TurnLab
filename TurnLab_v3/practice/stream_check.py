"""Judge for lesson 16. The independent oracle rebuilds each prefix from scratch."""
import argparse
import math
import random

EMPTY = ([], 0, 0)


def samples():
    a = (2, "index", 5, 35)
    b = (1, "index", 15, 25)
    s = (3, "scan", 5, 35)
    ra = (35, 2, "index", 30, 94.0)
    rb = (25, 1, "index", 10, 90.0)
    rs = (35, 3, "scan", 30, 886.0)
    conflict = (2, "index", 4, 35)
    return [
        ("空批次与负水位", 20, [(0, [], EMPTY), (1, [], EMPTY)]),
        ("跨批乱序与边界", 20, [
            (40, [a], EMPTY), (45, [b], EMPTY), (46, [], ([rb], 0, 0)),
            (55, [], EMPTY), (56, [], ([(35, 2, "index", 30, 78.0)], 0, 0))]),
        ("同一毫秒分两批", 0, [
            (35, [s], EMPTY), (35, [a], EMPTY), (36, [], ([ra, rs], 0, 0))]),
        ("同类同刻以 ID 排序", 20, [
            (35, [a, (1, "index", 25, 35)], EMPTY),
            (56, [], ([(35, 1, "index", 10, 90.0), (35, 2, "index", 30, 78.0)], 0, 0))]),
        ("重复优先于迟到", 20, [
            (36, [a, a], ([], 1, 0)), (45, [a], ([], 1, 0)),
            (56, [a, a], ([ra], 2, 0)), (90, [a], ([], 1, 0))]),
        ("迟到也记住 ID", 20, [
            (56, [a, a], ([], 1, 1)), (60, [a], ([], 1, 0)), (70, [conflict], ValueError)]),
        ("已提交后冲突", 20, [
            (40, [a], EMPTY), (60, [], ([ra], 0, 0)), (61, [conflict], ValueError)]),
        ("批内冲突原子性", 20, [
            (50, [s, a, conflict], ValueError), (35, [a, s], EMPTY),
            (56, [], ([ra, rs], 0, 0))]),
        ("批间冲突不推进水位", 20, [
            (40, [a], EMPTY), (100, [s, conflict], ValueError),
            (50, [s], EMPTY), (56, [], ([ra, rs], 0, 0))]),
        ("非法时钟与类型", 20, [
            (40, [a], EMPTY), (39, [], ValueError), (True, [], ValueError),
            (42.5, [], ValueError), (56, [], ([ra], 0, 0))]),
        ("非法记录", 20, [
            (40, [row], ValueError) for row in [
                (-1, "scan", 0, 9), (0, "index", -1, 9), (0, "index", 8, 7),
                (0, "index", 8, 41), (0, "other", 9, 9), (0, "index", False, 4),
                (False, "index", 1, 3), (0, "scan", 1, 2.0), (0, "scan"), list(a), None]
        ] + [(10**15+1, [(1, "scan", 0, 10**15+1)], ValueError)]),
        ("非法窗口", -1, ValueError), ("布尔窗口", False, ValueError),
        ("零时长与估计下限", 0, [
            (0, [(k, "index", 0, 0) for k in reversed(range(23))], EMPTY),
            (1, [], ([(0, k, "index", 0, max(1.0, 110 * 0.8**(k+1))) for k in range(23)], 0, 0))]),
        ("稀疏时间轴", 20, [
            (10**15, [(10**10, "index", 10**15-5, 10**15)], EMPTY),
            (10**15+21, [], ([(10**15, 10**10, "index", 5, 89.0)], 0, 0))]),
    ]


def random_prefixes(seed):
    """Generate only valid inputs. Reconstruct from first arrival and sorted history."""
    rng = random.Random(seed)
    lag = rng.choice([0, 1, 4, 20, 500])
    now = 0
    steps, source = [], []
    for _ in range(rng.randint(3, 25)):
        now += rng.randrange(0, 11)
        rows = []
        for _ in range(rng.randrange(5)):
            if source and rng.random() < .35:
                rows.append(rng.choice(source))
            else:
                release = rng.randint(max(0, now - lag - 6), now)
                event = (len(source), rng.choice(["index", "scan"]), rng.randint(0, release), release)
                source.append(event)
                rows.append(event)
        rng.shuffle(rows)
        steps.append((now, rows))
    steps.append((now + lag + 1, []))

    first, accepted, committed = set(), [], 0
    checks = []
    for now, rows in steps:
        repeats = expired = 0
        for event in rows:
            if event in first:
                repeats += 1
            elif now - event[-1] > lag:
                expired += 1
            else:
                accepted.append(event)
            first.add(event)
        # No heap or mutable EMA state carried across ticks.
        estimate = {"index": 110.0, "scan": 1100.0}
        history = []
        for key, kind, start, release in sorted(accepted, key=lambda e: (e[-1], e[0])):
            if release + lag >= now:
                break
            gap = release - start
            estimate[kind] = max(1., (4 * estimate[kind] + gap) / 5)
            history.append((release, key, kind, gap, estimate[kind]))
        checks.append((now, rows, (history[committed:], repeats, expired)))
        committed = len(history)
    return lag, checks


def matches(got, expected):
    if type(got) is not tuple or len(got) != 3 or got[1:] != expected[1:]:
        return False
    if type(got[0]) is not list or len(got[0]) != len(expected[0]):
        return False
    if any(type(n) is not int for n in got[1:]):
        return False
    for row, want in zip(got[0], expected[0]):
        if type(row) is not tuple or len(row) != 5 or row[:4] != want[:4]:
            return False
        if any(type(v) is not type(e) for v, e in zip(row[:4], want[:4])):
            return False
        if type(row[4]) not in (float, int) or not math.isclose(row[4], want[4], rel_tol=1e-12, abs_tol=1e-9):
            return False
    return True


def judge(factory, lag, checks):
    try:
        buffer = factory() if lag == 20 else factory(lag_ms=lag)
    except ValueError:
        return "" if checks is ValueError else "构造函数意外抛出 ValueError"
    except Exception as e:
        return f"{type(e).__name__} {e}"
    if checks is ValueError:
        return "构造函数应拒绝非法参数"
    for step, (now, rows, expected) in enumerate(checks, 1):
        where = f"第 {step} 批 now={now} events={str(rows)[:200]}"
        try:
            got = buffer.tick(now, iter(rows)) if rows else buffer.tick(now)
        except ValueError:
            if expected is not ValueError:
                return f"{where} 意外抛出 ValueError"
        except Exception as e:
            return f"{where} {type(e).__name__} {e}"
        else:
            if expected is ValueError or not matches(got, expected):
                return f"{where} 得到 {str(got)[:300]}，期望 {str(expected)[:300]}"
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true")
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seed", type=int, default=1601)
    args = parser.parse_args()
    if args.trials < 0:
        parser.error("trials must be nonnegative")
    if args.solution:
        from .stream_solution import CallbackBuffer
    else:
        from .stream_starter import CallbackBuffer
    cases = samples()
    failed = 0
    for name, lag, checks in cases:
        error = judge(CallbackBuffer, lag, checks)
        if error:
            print(f"  × {name}  {error}")
            failed += 1
    print(f"定例 {len(cases) - failed}/{len(cases)}")
    if failed:
        return 1
    for seed in range(args.seed, args.seed + args.trials):
        error = judge(CallbackBuffer, *random_prefixes(seed))
        if error:
            print(f"  × 随机流 seed={seed}  {error}")
            print(f"复现时加 --seed {seed} --trials 1")
            return 1
    print(f"随机流 {args.trials}/{args.trials}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
