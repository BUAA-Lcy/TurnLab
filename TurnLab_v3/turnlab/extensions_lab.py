"""CPU arithmetic and deterministic toy traces for the four advanced exercises."""
import argparse
import json
import math
import struct


# One scalar key and value per position. The query is a scalar, so sqrt(d) = 1.
KEYS = (0.25, 0.5, 0.75, 1, 0, -0.25, 0.125, -7)
VALUES = (1, 2, 0.5, -1, 0.75, 0, -0.5, 3)
DEVELOPMENT = (9, 8, 2, 1)
HOLDOUT = (1, 4, 2, 6)


def int4(xs, group):
    """Simulate symmetric signed INT4 with one binary16 scale per group."""
    if group < 1:
        raise ValueError("group must be positive")
    restored = []
    for start in range(0, len(xs), group):
        block = xs[start:start + group]
        exact = max(map(abs, block)) / 7
        scale = struct.unpack('e', struct.pack('e', exact))[0] or 2**-24
        for x in block:
            code = max(-7, min(7, round(x / scale)))
            restored.append(code * scale)
    return restored


def attention(keys, values, query):
    scores = [k * query for k in keys]
    peak = max(scores)
    weights = [math.exp(x - peak) for x in scores]
    return sum(w * v for w, v in zip(weights, values)) / sum(weights)


def kv(query=1):
    if not math.isfinite(query) or not math.isfinite(query * min(KEYS)):
        raise ValueError("query must produce finite scores")
    ref = attention(KEYS, VALUES, query)
    rows = []
    for group in (8, 4, 2, 1):
        keys = int4(KEYS, group)
        values = int4(VALUES, group)
        payload = (len(KEYS) + len(VALUES)) // 2  # Dense packing across groups.
        scales = 2 * (len(KEYS) + len(VALUES)) // group
        out = attention(keys, values, query)
        rows.append(dict(group=group, data_bytes=payload, scale_bytes=scales,
                         total_bytes=payload + scales, output=out, abs_error=abs(out - ref),
                         keys_only_error=abs(attention(keys, VALUES, query) - ref),
                         values_only_error=abs(attention(KEYS, values, query) - ref)))
    return dict(query=query, fp16_bytes=2 * (len(KEYS) + len(VALUES)),
                reference=ref, int4=rows)


def spec(target="ABCDEFGHIJKL", draft="ABCDXFYHIJXX", k=4, draft_cost=1,
         verify_cost=8, serial_cost=5):
    """Replay scripted greedy proposals. One character represents one token."""
    if not target or len(target) != len(draft):
        raise ValueError("target and draft must have equal, nonzero length")
    if k < 1 or min(draft_cost, verify_cost, serial_cost) <= 0:
        raise ValueError("k and costs must be positive")
    output, rounds = "", []
    while len(output) < len(target):
        i = len(output)
        block = draft[i:i+k]
        accepted = 0
        for j, token in enumerate(block):
            if target[i+j] != token:
                break
            accepted += 1
        extra = target[i+accepted:i+accepted+1]
        emitted = block[:accepted] + extra
        output += emitted
        rounds.append(dict(proposed=block, accepted=accepted, emitted=emitted,
                           cost=len(block) * draft_cost + verify_cost))
    cost = sum(r['cost'] for r in rounds)
    serial = serial_cost * len(target)
    return dict(target=target, output=output, rounds=rounds,
                serial_cost=serial, cost=cost, speedup=serial / cost)


def dispatch(times):
    workers = [[], []]
    finish = [0, 0]
    for i, duration in enumerate(times):
        worker = 0 if finish[0] <= finish[1] else 1
        workers[worker].append(i)
        finish[worker] += duration
    return workers


def evaluate(times, plan):
    if len(plan) != 2 or sorted(i for lane in plan for i in lane) != list(range(len(times))):
        return dict(valid=False, reason="each task must appear exactly once on two workers")
    loads = [sum(times[i] for i in lane) for lane in plan]
    elapsed = max(loads)
    return dict(valid=True, plan=plan, loads=loads, elapsed=elapsed,
                idle=2 * elapsed - sum(loads), trajectories_per_tick=len(times) / elapsed)


def rollout(times=DEVELOPMENT, plan=None):
    if not times or min(times) <= 0:
        raise ValueError("durations must be positive")
    split = (len(times) + 1) // 2
    ids = list(range(len(times)))
    result = dict(times=times, static=evaluate(times, [ids[:split], ids[split:]]),
                  dynamic=evaluate(times, dispatch(times)))
    if plan is not None:
        result["proposal"] = evaluate(times, plan)
    return result


def audit(plan=None):
    """Recompute work from task IDs. Never execute a proposal or use reported times."""
    results = {}
    for name, times in (("development", DEVELOPMENT), ("holdout", HOLDOUT)):
        cases = rollout(times)
        baseline = cases["static"]["elapsed"]
        plans = {"drop": [[0], [2, 3]], "dynamic": cases["dynamic"]["plan"],
                 "paired": [[0, 3], [1, 2]]}
        if plan is not None:
            plans["proposal"] = plan
        results[name] = dict(baseline=baseline,
                             candidates={k: evaluate(times, v) for k, v in plans.items()})
    verdict = {}
    for name in results["development"]["candidates"]:
        dev, test = (r["candidates"][name] for r in results.values())
        if not dev["valid"] or not test["valid"]:
            verdict[name] = "invalid"
        elif dev["elapsed"] >= results["development"]["baseline"]:
            verdict[name] = "no_gain"
        elif test["elapsed"] > results["holdout"]["baseline"]:
            verdict[name] = "regression"
        else:
            verdict[name] = "pass"
    return dict(**results, verdict=verdict)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", nargs="?", choices=("kv", "spec", "rollout", "audit", "all"),
                        default="all")
    parser.add_argument("--query", type=float, default=1, help="kv: scalar query")
    parser.add_argument("--draft", default="ABCDXFYHIJXX", help="spec: 12 proposed tokens")
    parser.add_argument("--k", type=int, default=4, help="spec: draft block length")
    parser.add_argument("--times", default="9,8,2,1", help="rollout: comma-separated durations")
    parser.add_argument("--plan", help="rollout/audit: worker task IDs, e.g. '0,3|1,2'")
    args = parser.parse_args()
    try:
        plan = None
        if args.plan is not None:
            plan = [list(map(int, lane.split(","))) if lane else []
                    for lane in args.plan.split("|")]
        labs = {
            "kv": lambda: kv(args.query),
            "spec": lambda: spec(draft=args.draft, k=args.k),
            "rollout": lambda: rollout(tuple(map(int, args.times.split(","))), plan),
            "audit": lambda: audit(plan),
        }
        report = {name: run() for name, run in labs.items() if args.experiment in (name, "all")}
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(dict(model="teaching_simulation", **report), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
