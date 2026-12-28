"""Wall-time microbenchmark of one admission. All timed calls use fresh warm states."""
import argparse
import gc
import os
import platform
import random
import time
from statistics import median
from time import perf_counter_ns

from .common import quantile, save
from .sim import Pool, PRIOR


METHODS = ("timer", "lru", "value", "online")
# Keep the ranking unchanged. Measure the price of refreshing every resident
# entry without confounding it with a different outcome or victim count.
SCORES = {kind: valid / gap for kind, (gap, valid) in PRIOR.items()}


def initial(n, full, method):
    """Oldest item is a scan. All three policies evict it if the pool is full."""
    pool = Pool(n if full else n + 1, "lru" if method == "lru" else "value")
    for i in range(n):
        pool.admit(i, 1, "index" if i % 2 else "scan")
    return pool


def measure(n, full, method):
    if method == "timer":
        start = perf_counter_ns()
        return perf_counter_ns() - start
    pool = initial(n, full, method)
    if method == "online":
        start = perf_counter_ns()
        result = pool.admit(n, 1, "index", scores=SCORES)
        ns = perf_counter_ns() - start
    else:
        start = perf_counter_ns()
        result = pool.admit(n, 1, "index")
        ns = perf_counter_ns() - start
    if result != (True, [0] if full else []) or pool.used != pool.capacity:
        raise AssertionError(f"unequal admission outcomes for {method}")
    return ns


def describe(samples):
    return {"median_ns": median(samples), "p95_ns": quantile(samples, .95)}


def machine():
    clock = time.get_clock_info("perf_counter")
    return dict(implementation=platform.python_implementation(), python=platform.python_version(),
                os=platform.system(), arch=platform.machine(), logical_cpus=os.cpu_count(),
                clock=clock.implementation, clock_resolution_ns=round(clock.resolution*1e9, 3),
                cyclic_gc_during_benchmark=False)


def run(sizes=(4, 32, 256), repeats=1000, warmup=100, seed=278):
    """Each raw array is indexed by the same repetition, despite random call order."""
    if (type(repeats) is not int or repeats < 1 or type(warmup) is not int or warmup < 0 or
            type(seed) is not int or not sizes or any(type(n) is not int or n < 1 for n in sizes)
            or len(set(sizes)) != len(sizes)):
        raise ValueError("positive distinct sizes and repeats, nonnegative warmup, integer seed required")
    rng = random.Random(seed)
    cases = []
    enabled = gc.isenabled()
    gc.disable()
    try:
        for n in sizes:
            for full in (False, True):
                samples = {k: [] for k in METHODS}
                for i in range(-warmup, repeats):
                    order = list(METHODS)
                    rng.shuffle(order)
                    for method in order:
                        ns = measure(n, full, method)
                        if i >= 0:
                            samples[method].append(ns)
                stats = {k: describe(v) for k, v in samples.items()}
                stats["online_minus_value"] = describe([
                    a - b for a, b in zip(samples["online"], samples["value"])
                ])
                cases.append(dict(residents=n, path="full" if full else "spare",
                                  stats=stats, raw_ns=samples))
    finally:
        if enabled:
            gc.enable()
    return dict(kind="admit_microbenchmark", machine=machine(), cases=cases,
                config=dict(repeats=repeats, warmup=warmup, order_seed=seed, scores=SCORES,
                            sizes=list(sizes), unit="ns", pages_per_prefix=1,
                            incoming_kind="index", expected_victims_on_full=[0]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sizes", type=int, nargs="+", default=[4, 32, 256])
    p.add_argument("--repeats", type=int, default=1000)
    p.add_argument("--warmup", type=int, default=100)
    p.add_argument("--seed", type=int, default=278)
    p.add_argument("--out", default="runs/overhead.json")
    a = p.parse_args()
    result = run(a.sizes, a.repeats, a.warmup, a.seed)
    save(a.out, result)
    print("median / p95 (us per call), last column is a paired difference")
    print(f"{'n':>5} {'path':6}" + "".join(f"{k:>21}" for k in (*METHODS, "online - value")))
    for case in result["cases"]:
        fields = [f"{s['median_ns']/1000:.3f} / {s['p95_ns']/1000:.3f}"
                  for s in case["stats"].values()]
        print(f"{case['residents']:5d} {case['path']:6}" + "".join(f"{v:>21}" for v in fields))


if __name__ == "__main__":
    main()
