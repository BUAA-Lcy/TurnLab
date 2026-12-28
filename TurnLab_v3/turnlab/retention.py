"""Compare whole-prefix eviction with tail trimming in the paused-pool simulator."""
import argparse
from dataclasses import asdict, replace
from pathlib import Path

from .common import save
from .decision import explain
from .online import ALPHA, EMA, TEST
from .sim import PRESETS, Config, Pool, simulate, workload
from .sweep import estimate


METRICS = ("ontime_rate", "saved_tokens", "p95_ms", "hit_rate")
DEFAULT = Config(seed=TEST[0], preset="shift")


def frozen_case():
    """Replay the V2 fixed-vs-EMA divergence with one common EMA score vector."""
    d = explain(DEFAULT, DEFAULT.preset, ALPHA)["divergence"]
    estimator = EMA(ALPHA)
    estimator.ms.update({kind: d["last"][kind] for kind in estimator.ms})
    scores = estimator.scores()
    victim, = d["ema"]["victims"]
    case = {k: d[k] for k in ("step", "time_ms", "occupied", "capacity", "residents",
                                "candidate", "class_name", "pages")}
    case.update(seed=DEFAULT.seed, preset=DEFAULT.preset, page=DEFAULT.page,
                victim=victim, estimates_ms=estimator.ms, scores=scores)
    for name in ("whole", "trim"):
        pool = Pool(d["capacity"], "value", trim_tail=name == "trim")
        for r in d["residents"]:
            pool.admit(r["id"], r["pages"], r["kind"], scores=scores)
        before = pool.items[victim][0]
        accepted, full = pool.admit(d["candidate"], d["pages"], d["class_name"], scores=scores)
        assert accepted
        if name == "whole":
            assert full == [victim] and pool.used == d["ema"]["pool_after"]
        else:
            assert not full and pool.last_trim["id"] == victim
        remaining = pool.items[victim][0] if victim in pool.items else 0
        case[name] = dict(released=before-remaining, remaining=remaining, pool_after=pool.used)
    return case


def deadline_changes(tasks, runs):
    """Keep the two actual second calls only for tasks that cross a deadline."""
    outcomes = {k: {t["id"]: t for t in v["tasks"]} for k, v in runs.items()}
    calls = {k: {a["id"]: a for a in v["calls"] if a["turn"] == 2}
             for k, v in runs.items()}
    changes = []
    for t in tasks:
        if outcomes["whole"][t.key]["ontime"] == outcomes["trim"][t.key]["ontime"]:
            continue
        item = dict(id=t.key, arrival_ms=t.arrival/1000, deadline_ms=(t.arrival+t.budget)/1000)
        for key in ("whole", "trim"):
            call = calls[key][t.key]
            item[key] = {k: call[k] for k in ("ready_ms", "start_ms", "end_ms", "cached_tokens")}
        changes.append(item)
    return changes


def study(c=DEFAULT, seeds=len(TEST), samples=1000):
    """Compare paired, independent trajectories. V2 workloads are exploratory here."""
    if c.seed < 0 or type(seeds) is not int or seeds < 2 or type(samples) is not int or samples < 100:
        raise ValueError("nonnegative starting seed, >=2 seeds and >=100 resamples required")
    records = []
    first = None
    for seed in range(c.seed, c.seed + seeds):
        cfg = replace(c, seed=seed)
        tasks = workload(cfg)
        # A shared task list keeps exogenous inputs fixed, not the completion times.
        row = dict(seed=seed)
        runs = {}
        for name in ("whole", "trim"):
            result = simulate(cfg, tasks, "value_edf", learner=EMA(ALPHA),
                              trim_tail=name == "trim")
            # In the roomy control the effective pool size depends on the batch.
            capacity = result["summary"]["capacity"]
            if row.setdefault("capacity", capacity) != capacity:
                raise RuntimeError("paired runs must share the same effective page budget")
            row[name] = {m: result["summary"][m] for m in ("ontime", *METRICS)}
            runs[name] = result
        row["changes"] = deadline_changes(tasks, runs)
        if seed == c.seed:
            for step, (a, b) in enumerate(zip(runs["whole"]["calls"], runs["trim"]["calls"], strict=True), 1):
                if a != b:
                    first = dict(seed=seed, step=step, whole=a, trim=b)
                    break
        records.append(row)
    effects = {m: estimate([r["trim"][m] - r["whole"][m] for r in records], samples)
               for m in METRICS}
    return dict(schema="turnlab/retention/1", kind="simulation", config=asdict(c),
                policy="value_edf", alpha=ALPHA, seeds=seeds, samples=samples,
                scope="Exploratory synthetic replay. V2 seeds have already been examined.",
                assumptions=["Single non-preemptive server, separate paused KV pool",
                             "Full candidate admission, reusable contiguous prefix only",
                             "Linear prefill cost, no block sharing or trimming overhead"],
                case=frozen_case(), first_difference=first, effects=effects, records=records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default=Path("runs/retention.json"), type=Path)
    p.add_argument("--seeds", type=int, default=len(TEST))
    p.add_argument("--samples", type=int, default=1000)
    p.add_argument("--preset", choices=PRESETS, default=DEFAULT.preset)
    for key in ("seed", "count", "page", "blocks", "arrival_ms", "us_per_prompt"):
        p.add_argument("--" + key.replace("_", "-"), type=int, default=getattr(DEFAULT, key))
    args = vars(p.parse_args())
    path, seeds, samples = args.pop("out"), args.pop("seeds"), args.pop("samples")
    if path.suffix.lower() != ".json" or path.exists():
        p.error("choose an unused .json path")
    try:
        data = study(Config(**args), seeds, samples)
    except ValueError as e:
        p.error(str(e))
    save(path, data)
    print("离散事件仿真，探索性配对比较。默认种子在 V2 已查看。")
    print("固定教学快照（shift，种子 101，第 35 次调用）", data["case"]["trim"])
    first = data["first_difference"]
    print("本轮首个种子的首次分歧", first["step"] if first else "无")
    print("裁尾减整淘，95% 配对区间，按时率和命中率以百分点计")
    for key, e in data["effects"].items():
        scale = 100 if key.endswith("_rate") else 1
        print(f"{key:14} {scale*e['delta']:+8.2f} [{scale*e['lo']:+.2f}, {scale*e['hi']:+.2f}] "
              f"正/平/负 {e['positive']}/{e['ties']}/{e['negative']}")
    print(path)


if __name__ == "__main__":
    main()
