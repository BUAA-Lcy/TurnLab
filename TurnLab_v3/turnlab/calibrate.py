"""Estimate a client TTFT slope, validate on unseen lengths, then stress the simulator.

Only --server uses an existing endpoint, restricted to loopback. --fixture
generates mathematical data. --mock shows why a missing prompt count matters.
"""
import argparse
import asyncio
from contextlib import nullcontext
from datetime import datetime, timezone
from itertools import combinations
import json
import math
import os
from pathlib import Path
import random
from statistics import mean, median
import time
from types import SimpleNamespace

from . import bench
from .common import save
from .mock_server import MockConfig, temporary_mock
from .sim import Config, simulate, workload
from .sweep import estimate

TRAIN = (4, 16, 48, 96)
HOLDOUT = (8, 32, 72)
LIMIT = 0.10  # Teaching threshold, frozen before running the protocol.


def schedule(train, holdout, repeats, seed):
    """One warm-up block; shuffle all lengths independently inside each block."""
    rng = random.Random(seed)
    levels = list(train) + list(holdout)
    rid = 0
    for block in range(repeats + 1):
        rng.shuffle(levels)
        for n in levels:
            rid += 1
            split = "warmup" if not block else "fit" if n in train else "holdout"
            yield dict(id=rid, block=block, lines=n, split=split)


def fixture(plan):
    """A known linear curve plus an isolated outlier. No HTTP, tokenizer or LLM."""
    for row in plan:
        tokens = 64 + 32 * row["lines"]
        delay = 80 if row["block"] == 2 and row["lines"] == 16 else 0
        yield {**row, "ok": True, "error": None, "prompt_tokens": tokens,
               "ttft_ms": 8 + 0.020 * tokens + delay}


async def collect(plan, model, timeout, port, key):
    cfg = SimpleNamespace(prefix_mode="unique", model=model, timeout=timeout, max_tokens=4)
    records = []
    origin = time.perf_counter()
    for row in plan:
        cfg.prefix_lines = row["lines"]
        attempt = await bench.request(row["id"], origin, cfg, port, key)
        records.append({**row, **{k: attempt[k] for k in (
            "start_ms", "ok", "error", "ttft_ms", "e2e_ms", "prompt_tokens",
            "completion_tokens")}})
        if row["split"] == "warmup" and not attempt["ok"]:
            break  # Stop a broken deployment before repeating a long timeout.
    return records


def fit(points):
    """Median pair slope, then median residual intercept. Input in tokens, ms."""
    if len(points) < 3 or len({x for x, _ in points}) != len(points):
        raise ValueError("need at least three distinct fit lengths")
    slope = median((b - a) / (y - x) for (x, a), (y, b) in combinations(points, 2))
    return slope, median(t - slope * n for n, t in points)


def analyze(records):
    formal = [r for r in records if r["split"] != "warmup"]
    errors = sum(not r["ok"] for r in records)
    missing = sum(r["ok"] and (type(r["prompt_tokens"]) is not int
                  or r["prompt_tokens"] <= 0) for r in formal)
    info = dict(attempts=len(records), measured=len(formal), failed_including_warmup=errors,
                missing_prompt_tokens=missing, allowed_error=LIMIT, accepted=False)
    if errors:
        return dict(info, reason="failed_attempts")
    if missing:
        return dict(info, reason="missing_prompt_tokens")
    if any(type(r["ttft_ms"]) not in (float, int) or not math.isfinite(r["ttft_ms"])
           or r["ttft_ms"] <= 0 for r in formal):
        return dict(info, reason="invalid_ttft")

    groups = []
    for n in sorted({r["lines"] for r in formal}):
        group = [r for r in formal if r["lines"] == n]
        xs = [r["prompt_tokens"] for r in group]
        ys = [r["ttft_ms"] for r in group]
        if len({r["split"] for r in group}) != 1 or len(group) < 3:
            return dict(info, reason="invalid_group")
        center = median(ys)
        groups.append(dict(lines=n, split=group[0]["split"], n=len(xs), tokens=median(xs),
                           min_tokens=min(xs), max_tokens=max(xs), ttft_ms=center,
                           mad_ms=median(abs(v - center) for v in ys)))
    info["groups"] = groups
    if any(x["max_tokens"] >= y["min_tokens"] for x, y in zip(groups, groups[1:])):
        return dict(info, reason="overlap_or_nonmonotone_lengths")
    points = [(g["tokens"], g["ttft_ms"]) for g in groups if g["split"] == "fit"]
    if len(points) < 3 or len(points) == len(groups) or any(
            groups[i]["split"] != "fit" for i in (0, -1)):
        return dict(info, reason="need_fit_span_and_interpolation")
    slope, intercept = fit(points)
    for g in groups:
        g["pred_ms"] = slope * g["tokens"] + intercept
        g["error_ms"] = g["ttft_ms"] - g["pred_ms"]
    loss = max(abs(g["error_ms"]) / g["ttft_ms"] for g in groups if g["split"] == "holdout")
    info.update(slope_us_per_token=1000 * slope, intercept_ms=intercept,
                fit_range_tokens=[points[0][0], points[-1][0]], holdout_max_relative_error=loss)
    if slope <= 0:
        return dict(info, reason="nonpositive_slope")
    if loss > LIMIT:
        return dict(info, reason="holdout_error")
    nominal = round(1000 * slope)
    if nominal < 2:
        return dict(info, reason="insufficient_simulator_resolution")
    return dict(info, accepted=True, reason="sensitivity_only", nominal_us_per_token=nominal)


def sensitivity(nominal, span):
    """A conditional simulation, never an estimated speedup on the measured device."""
    rows = []
    for cost in (nominal // 2, nominal, nominal * 2):
        for preset in ("mixed", "shift"):
            paired = []
            for seed in range(7, 23):
                c = Config(seed=seed, preset=preset, us_per_prompt=cost)
                tasks = workload(c)
                row = {"seed": seed}
                for policy in ("value_edf", "lru_edf"):
                    result = simulate(c, tasks, policy)
                    outside = sum(not span[0] <= call["prefill"] <= span[1]
                                  for call in result["calls"])
                    row[policy] = result["summary"]["ontime"]
                    row[policy + "_outside"] = outside
                paired.append(row)
            deltas = [100 * (r["value_edf"] - r["lru_edf"]) / c.count for r in paired]
            coverage = {p: mean(r[p + "_outside"] / (2*c.count) for r in paired)
                        for p in ("value_edf", "lru_edf")}
            rows.append(dict(us_per_prompt=cost, preset=preset, tasks_per_seed=c.count,
                             delta_pp=estimate(deltas), outside_fraction=coverage, counts=paired))
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    for name in ("fixture", "mock", "server"):
        mode.add_argument("--" + name, dest="backend", action="store_const", const=name)
    p.add_argument("--train", nargs="+", type=int, default=list(TRAIN), help="prefix line counts")
    p.add_argument("--holdout", nargs="+", type=int, default=list(HOLDOUT))
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--model", default="turnlab-local")
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--base-url", default=bench.DEFAULT_URL)
    p.add_argument("--sensitivity", action="store_true")
    p.add_argument("--out", type=Path, default=Path("runs/calibration.json"))
    a = p.parse_args(argv)
    lengths = a.train + a.holdout
    if (len(a.train) < 3 or len(lengths) != len(set(lengths)) or len(lengths) > 24
            or min(lengths) < 0 or max(lengths) > 1024 or not 3 <= a.repeats <= 51
            or min(lengths) not in a.train or max(lengths) not in a.train
            or not math.isfinite(a.timeout) or a.timeout <= 0):
        p.error("use 3+ fit levels, 1+ interior holdouts, <=24 distinct levels [0,1024], "
                "3..51 repeats and positive finite timeout")
    if a.backend != "server" and (a.base_url != bench.DEFAULT_URL or a.model != "turnlab-local"):
        p.error("--model and --base-url require --server")
    if a.out.suffix.lower() != ".json":
        p.error("--out must end with .json")
    plan = schedule(a.train, a.holdout, a.repeats, a.seed)
    doc = dict(kind="calibration", backend=a.backend, train=a.train, holdout=a.holdout,
               repeats=a.repeats, seed=a.seed, units="ms, tokens; client proxy only")
    if a.backend == "fixture":
        records = list(fixture(plan))
        doc["source"] = "constructed arithmetic example; no HTTP or GPU"
    else:
        key = os.environ.get("TURNLAB_API_KEY", "") if a.backend == "server" else ""
        if key and (not key.isascii() or not key.isprintable() or " " in key):
            p.error("TURNLAB_API_KEY must contain printable non-space ASCII characters")
        try:
            bench.local_port(a.base_url)
        except ValueError as err:
            p.error(str(err))
        mock = a.backend == "mock"
        manager = temporary_mock(MockConfig(first_ms=3, step_ms=1)) if mock else nullcontext(a.base_url)
        doc.update(model=a.model, timeout_s=a.timeout, max_tokens=4, concurrency=1,
                   prefix_mode="unique", base_url="temporary_loopback" if mock else a.base_url,
                   created_utc=datetime.now(timezone.utc).isoformat())
        with manager as url:
            records = asyncio.run(collect(plan, a.model, a.timeout, bench.local_port(url), key))
    summary = analyze(records)
    doc.update(records=records, summary=summary)
    if summary["accepted"] and a.sensitivity:
        doc["sensitivity"] = sensitivity(summary["nominal_us_per_token"], summary["fit_range_tokens"])
    save(a.out, doc)
    print(a.backend, a.out, json.dumps({k: v for k, v in summary.items() if k != "groups"}))
    for row in doc.get("sensitivity", []):
        d = row["delta_pp"]
        print(f"{row['us_per_prompt']:>4} us/token {row['preset']:5} "
              f"{d['delta']:+.2f} pp [{d['lo']:+.2f}, {d['hi']:+.2f}]")
    return int(not summary["accepted"])


if __name__ == "__main__":
    raise SystemExit(main())
