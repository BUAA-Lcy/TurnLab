"""Independent, deliberately small brute-force comparisons for the three drills."""

import argparse
import random

from .check import judge


def latest_reference(rows):
    result = {}
    for source, _, _ in rows:
        version = max(v for src, v, _ in rows if src == source)
        texts = {text for src, v, text in rows if src == source and v == version}
        if len(texts) != 1:
            return ValueError
        result[source] = (version, texts.pop())
    return result


def busy_reference(spans):
    # Only use for small nonnegative integer endpoints, never a long real trace.
    covered = set()
    for a, b in spans:
        covered.update(range(a, b))
    return len(covered)


def dispatch_reference(durations, slots):
    free = [0] * slots
    answer = []
    for length in durations:
        slot = min(range(slots), key=lambda j: free[j])
        answer.append((slot, free[slot], free[slot] + length))
        free[slot] += length
    return answer


def generated(seed, count):
    rng = random.Random(seed)
    for i in range(count):
        n = rng.randrange(10)
        rows = [(rng.choice("abc"), rng.randrange(5), rng.choice("xyz")) for _ in range(n)]
        yield i, 1, "latest_evidence", (rows,), latest_reference(rows)
        spans = [tuple(sorted([rng.randrange(30), rng.randrange(30)])) for _ in range(n)]
        yield i, 2, "busy_ms", (spans,), busy_reference(spans)
        durations = [rng.randrange(9) for _ in range(n)]
        slots = rng.randrange(1, 12)
        yield i, 3, "dispatch", (durations, slots), dispatch_reference(durations, slots)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", action="store_true")
    parser.add_argument("--task", type=int, choices=(1, 2, 3))
    parser.add_argument("--seed", type=int, default=715)
    parser.add_argument("--count", type=int, default=2000, help="cases per task")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be positive")
    if args.solution:
        from . import solution as target
    else:
        from . import starter as target
    passed = 0
    for i, task, name, inputs, expected in generated(args.seed, args.count):
        if args.task is not None and task != args.task:
            continue
        original = repr(inputs)
        error = judge(getattr(target, name), inputs, expected)
        if error:
            print(f"{name}, seed={args.seed}, iteration={i}, input={original}")
            print(error)
            return 1
        passed += 1
    print(f"{passed} cases passed, seed={args.seed}, module={target.__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
