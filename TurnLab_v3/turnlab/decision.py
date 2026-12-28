"""Explain the first decision divergence, preserving both continuations."""
import argparse
from pathlib import Path

from .common import save
from .online import EMA, materialize
from .sim import Config, simulate


def explain(c, preset, alpha=0.2):
    cfg, tasks = materialize(c, preset)
    observer = EMA(alpha=alpha, record=True)
    fixed = simulate(cfg, tasks, "value_edf")
    online = simulate(cfg, tasks, "value_edf", learner=observer)
    detail = None
    live = {}
    for step, (a, b) in enumerate(zip(fixed["calls"], online["calls"]), start=1):
        if a != b:
            # No history has diverged yet: same pending queue, service and pool.
            assert a["id"] == b["id"] and a["turn"] == b["turn"] == 1
            assert a["end_ms"] == b["end_ms"]
            t = tasks[a["id"]]
            available = [e for e in observer.events if e["drained_ms"] <= a["end_ms"]
                         and e["key"] != t.key]
            detail = dict(step=step, time_ms=a["end_ms"], candidate=t.key,
                          class_name=t.kind, pages=t.prefix//cfg.page,
                          occupied=sum(live.values()), capacity=fixed["summary"]["capacity"],
                          residents=[dict(id=k, pages=v, kind=tasks[k].kind) for k,v in live.items()],
                          updates=len(available), last=available[-1] if available else None,
                          fixed=a, ema=b)
            break
        if a["turn"] == 1 and a["outcome"] == "retained":
            for key in a["victims"]:
                del live[key]
            live[a["id"]] = tasks[a["id"]].prefix // cfg.page
        elif a["turn"] == 2:
            live.pop(a["id"], None)
        assert sum(live.values()) == a["pool_after"]
    outcomes = [{"id":a["id"], "fixed":a["ontime"], "ema":b["ontime"]}
                for a, b in zip(fixed["tasks"], online["tasks"]) if a["ontime"] != b["ontime"]]
    return dict(kind="decision", seed=cfg.seed, preset=preset, alpha=alpha,
                divergence=detail, changes=outcomes, fixed=fixed, ema=online,
                feedback=observer.events)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preset", choices=("mixed","shift","switch","burst","roomy"), default="shift")
    p.add_argument("--seed", type=int, default=101)
    p.add_argument("--alpha", type=float, default=.2)
    p.add_argument("--out", type=Path, default=Path("runs/decision.json"))
    a=p.parse_args()
    if a.out.exists():
        p.error("choose an unused file path")
    doc=explain(Config(seed=a.seed),a.preset,a.alpha)
    save(a.out,doc)
    print("First differing admission:",doc["divergence"])
    print("Tasks crossing their deadline:",doc["changes"])
