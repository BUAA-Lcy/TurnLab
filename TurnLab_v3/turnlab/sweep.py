"""Paired simulation comparisons. Unit of resampling = an entire workload seed."""
import argparse
import csv
import io
import random
from dataclasses import replace, asdict
from pathlib import Path
from statistics import mean

from .common import quantile, save, write_text
from .sim import Config, compare, PRESETS

PAIRS = (("lru","drop"),("value","lru"),("lru_edf","lru"),
         ("value_edf","lru_edf"),("value_edf","value"))
METRICS = ("ontime_rate","p95_ms","goodput","hit_rate")


def estimate(delta, samples=1000):
    if len(delta) < 2 or samples < 100:
        raise ValueError("need at least two seeds and 100 bootstrap replicates")
    rng = random.Random(278)
    boot = [sum(rng.choices(delta,k=len(delta)))/len(delta) for _ in range(samples)]
    return dict(delta=mean(delta), lo=quantile(boot,.025), hi=quantile(boot,.975),
                positive=sum(x>0 for x in delta), negative=sum(x<0 for x in delta),
                ties=sum(x==0 for x in delta))


def run(c, seeds, samples=1000):
    """Use a common workload per seed. Keep absolute levels and paired differences."""
    records, comparisons = [], []
    for name in PRESETS:
        summaries=[]
        for seed in range(c.seed, c.seed+seeds):
            result = compare(replace(c, seed=seed, preset=name), trace=False)["results"]
            summaries.append({k:v["summary"] for k,v in result.items()})
            for k,s in summaries[-1].items():
                records.append(dict(seed=seed, preset=name, policy=k, **s))
        for test, base in PAIRS:
            effects = {m:estimate([s[test][m]-s[base][m] for s in summaries],samples)
                       for m in METRICS}
            comparisons.append(dict(preset=name, test=test, base=base, effects=effects))
    return dict(kind="sweep", config=asdict(c), seeds=seeds, samples=samples,
                comparisons=comparisons, records=records)


def export(result,path):
    p=Path(path)
    if p.suffix.lower() != ".json":
        raise ValueError("--out path must end in .json")
    save(p, result)
    buf=io.StringIO()
    w=csv.DictWriter(buf,fieldnames=result["records"][0])
    w.writeheader()
    w.writerows(result["records"])
    write_text(p.with_suffix(".csv"),buf.getvalue())


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seeds",type=int,default=16)
    p.add_argument("--start",type=int,default=7)
    p.add_argument("--blocks",type=int,default=288)
    p.add_argument("--count",type=int,default=96)
    p.add_argument("--arrival-ms",type=int,default=120)
    p.add_argument("--samples",type=int,default=1000)
    p.add_argument("--out",default="runs/sweep.json")
    a=p.parse_args()
    d=run(Config(seed=a.start,blocks=a.blocks,count=a.count,arrival_ms=a.arrival_ms),a.seeds,a.samples)
    export(d,a.out)
    print("Δ on-time rate in percentage points. 95% paired bootstrap interval.")
    for row in d["comparisons"]:
        e=row["effects"]["ontime_rate"]
        print(f"{row['preset']:6} {row['test']:10} - {row['base']:8} {100*e['delta']:+6.2f} "
              f"[{e['lo']*100:+6.2f}, {e['hi']*100:+6.2f}]")

