"""Delayed feedback for the paused KV pool. Run: python -m turnlab.online."""
import argparse
import math
from dataclasses import asdict, replace
from pathlib import Path
from statistics import mean

from .common import save
from .sim import Config, PRIOR, simulate, workload
from .sweep import estimate, export

# Fixed before evaluation. Development picks a challenger, not the primary arm.
ALPHA = 0.2
GRID = (0.05, 0.1, 0.2, 0.5, 1.0)
DEV = tuple(range(7, 23))
TEST = tuple(range(101, 133))
LOADS = ("mixed", "shift", "switch", "burst", "roomy")
ARMS = ("lru", "fixed", "ema", "selected")
PAIRS = (("fixed", "lru"), ("ema", "fixed"), ("ema", "lru"), ("selected", "ema"))
METRICS = ("ontime_rate", "early_rate", "late_rate", "hit_rate", "p95_ms", "goodput")


class EMA:
    """Update in release order. No Task or pending queue is visible here."""
    def __init__(self, alpha=ALPHA, record=False):
        if type(alpha) not in (int, float) or not 0 <= alpha <= 1:
            raise ValueError("expected 0 <= alpha <= 1")
        self.alpha = alpha
        self.ms = {k: float(v[0]) for k, v in PRIOR.items()}
        self.last = -1
        self.record = record
        self.events = []
        self.n = self.flips = 0
        self.first_flip = None
        self.prefer_scan = False

    def scores(self):
        return {k: PRIOR[k][1] / v for k, v in self.ms.items()}

    def observe(self, key, kind, start_us, release_us, drained_us):
        if kind not in PRIOR or not (0 <= start_us <= release_us <= drained_us
                                    and self.last <= release_us):
            raise ValueError("invalid timing or out-of-order release")
        observed = (release_us - start_us) / 1000
        self.last = release_us
        self.n += 1
        old = self.ms[kind]
        self.ms[kind] = max(1., (1 - self.alpha) * old + self.alpha * observed)
        score = self.scores()
        new = score["scan"] > score["index"]
        if new != self.prefer_scan:
            self.flips += 1
            self.first_flip = self.first_flip or self.n
        self.prefer_scan = new
        if self.record:
            self.events.append(dict(key=key, kind=kind, observed_ms=observed,
                old_ms=old, start_ms=start_us/1000, release_ms=release_us/1000,
                drained_ms=drained_us/1000, index=self.ms["index"], scan=self.ms["scan"],
                prefer_scan=new))


def materialize(c, name):
    """Only the back half of 'switch' is permuted, preserving its gap multiset."""
    if name not in LOADS:
        raise ValueError("unknown workload")
    cfg = replace(c, preset="mixed" if name == "switch" else name)
    tasks = workload(cfg)
    if name == "switch":
        tail = tasks[c.count//2:]
        gaps = sorted(t.gap for t in tail)
        for t, gap in zip(sorted(tail, key=lambda t: (t.kind == "index", t.gap)), gaps):
            tasks[t.key] = replace(t, gap=gap)
    return cfg, tasks


def trial(c, tasks, arm, alpha=ALPHA, record=False):
    if arm not in ARMS:
        raise ValueError("unknown trial arm")
    learner = EMA(alpha, record) if arm in ("ema", "selected") else None
    result = simulate(c, tasks, "lru_edf" if arm == "lru" else "value_edf",
                      trace=True, learner=learner)
    s = result["summary"]
    # Always group by input ID. Grouping by completion order changes cohorts.
    n = min(16, c.count//2)
    for field, group in [("early_rate", result["tasks"][:n]), ("late_rate", result["tasks"][n:])]:
        s[field] = mean(r["ontime"] for r in group) if group else None
    if learner:
        assert learner.n == c.count
    s.update(alpha=alpha if learner else None, flips=learner.flips if learner else None,
             first_flip=learner.first_flip if learner else None)
    return s, learner.events if learner else []


def choose(rows):
    """Maximize development shift mean on-time count. Resolve ties deterministically."""
    grid = [dict(alpha=a, total=sum(r["ontime"] for r in rows if r["alpha"] == a),
                 count=sum(r["n"] for r in rows if r["alpha"] == a)) for a in GRID]
    best = min(grid, key=lambda r: (-r["total"], abs(r["alpha"]-ALPHA), r["alpha"]))
    return grid, best["alpha"]


def study(c=Config(), dev=DEV, test=TEST, samples=1000):
    if (len(dev) < 2 or len(test) < 2 or len(set(dev) | set(test)) != len(dev)+len(test)
            or c.count < 2 or samples < 100):
        raise ValueError("disjoint seed sets, >=2 seeds per split, >=2 tasks and >=100 resamples required")
    records = []
    for seed in dev:
        cfg, tasks = materialize(replace(c, seed=seed), "shift")
        for a in GRID:
            stats, _ = trial(cfg, tasks, "selected", a)
            records.append(dict(split="dev", preset="shift", seed=seed, policy="grid", **stats))
    grid, winner = choose(records)
    results = []
    traces = {}
    for name in LOADS:
        scores = []
        for seed in test:
            cfg, tasks = materialize(replace(c, seed=seed), name)
            row = {}
            for arm in ARMS:
                record = seed == test[0] and arm == "ema" and name in ("shift", "switch")
                stats, events = trial(cfg, tasks, arm, winner if arm == "selected" else ALPHA, record)
                row[arm] = stats
                records.append(dict(split="test", preset=name, seed=seed, policy=arm, **stats))
                if record:
                    traces[name] = events
            scores.append(row)
        for arm, base in PAIRS:
            diffs = {m: estimate([r[arm][m]-r[base][m] for r in scores], samples)
                     for m in METRICS}
            results.append(dict(preset=name, test=arm, base=base, effects=diffs))
    config = asdict(c)
    for unused in ("seed", "preset"):
        config.pop(unused)
    return dict(kind="online", config=config, development=list(dev), heldout=list(test),
                alpha=ALPHA, grid=grid, winner=winner, early=min(16, c.count//2),
                samples=samples, comparisons=results, traces=traces, records=records)


def compact(d):
    return {k: v for k, v in d.items() if k != "records"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/online.json"))
    for k in ("count", "blocks", "arrival_ms", "us_per_prompt", "us_per_output", "start_us", "page"):
        parser.add_argument("--"+k.replace("_","-"), type=int, default=getattr(Config(), k))
    parser.add_argument("--samples", type=int, default=1000)
    args = vars(parser.parse_args())
    path, samples = args.pop("out"), args.pop("samples")
    if path.exists() or path.with_suffix(".csv").exists():
        parser.error("choose a new output name to preserve previous results")
    try:
        d = study(Config(**args), samples=samples)
        export(d, path)
    except ValueError as ex:
        parser.error(str(ex))
    print(f"EDF • predeclared alpha {ALPHA} • development winner {d['winner']}")
    print("Held-out on-time delta (pp), 95% seed bootstrap, +/=/−")
    for row in d["comparisons"]:
        e = row["effects"]["ontime_rate"]
        print(f"{row['preset']:7} {row['test']:9} − {row['base']:5}  "
              f"{100*e['delta']:+6.2f} [{100*e['lo']:+6.2f}, {100*e['hi']:+6.2f}] "
              f"{e['positive']:2}/{e['ties']:2}/{e['negative']:2}")
    print(path, path.with_suffix(".csv"))


if __name__ == "__main__":
    main()
