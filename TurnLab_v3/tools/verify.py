"""Offline reproducibility and report contract checks. Run from the project root."""
from pathlib import Path
import sys
import math


ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from turnlab.sim import Config, compare, spans_from_agent
from turnlab.common import read
from turnlab.journey import verify as verify_journey
from turnlab.dispatch import verify_retention
from turnlab.intervention import SEEDS, verify as verify_interventions
from turnlab.sweep import run
from turnlab.report import render
from turnlab.online import study, compact
from turnlab.decision import explain
from turnlab.retention import study as retention_study
from tools.catalog import load as load_catalog
from turnlab.sweep import export
from tempfile import TemporaryDirectory


def equivalent(a, b):
    """Python versions can differ in the last bits of a floating-point sum."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys()==b.keys() and all(equivalent(a[k],b[k]) for k in a)
    if isinstance(a, list):
        return len(a)==len(b) and all(equivalent(x,y) for x,y in zip(a,b))
    if isinstance(a, float):
        return math.isclose(a,b, rel_tol=1e-12, abs_tol=1e-12)
    return a==b


def main():
    load_catalog()
    verify_journey(read(ROOT/'examples/journey.json'))
    print("Verified joint experiment: 48 scheduler cases and 96 CPU resumes.")
    retention = read(ROOT/'examples/retention.json')
    assert equivalent(retention_study(), retention)
    verify_retention(read(ROOT/'examples/dispatch.json'), retention)
    verify_interventions(read(ROOT/'examples/intervention.json'), seeds=SEEDS)
    print("Verified 12,288 dispatches and 192 single-admission trials.")
    for order in ("asc","desc"):
        folder=ROOT/"examples/boundary"/order
        d=read(folder/"summary.json")
        assert d["schema"]=="turnlab/boundary/1" and d["backend"]=="cpu"
        assert d["config"]["order"]==order and [r["length"] for r in d["rows"]]==[511,512,513]
        for row in d["rows"]:
            raw=read(folder/row["raw"])
            stats=next(m for m in raw["methods"] if m["name"]=="paged")
            assert all(row[k]==v for k,v in stats.items()) and row["passed"]
            assert len(row["samples_ms"])==d["config"]["repeat"]
            assert row["allocated_bytes"]==row["pages"]*32*1024
    print("Verified the course graph, paired retention experiment and both archived CPU sweeps.")
    p=ROOT/'examples/reference'
    d=read(p/'results.json')
    assert d['schema']=='turnlab/1'
    assert all(r['passed'] for r in d['attention']['methods'])
    assert all(r['passed'] for r in d['resume']['cases'])
    assert d['resume']['stale_rejected']
    assert d['fault']==['inconclusive']*2
    assert set(d['agent'])=={'serial','parallel'}
    assert d['bench']['successes']==12
    for k in [1,2,4,8]:
        q=read(ROOT/'examples'/f'slots-{k}.json')
        assert q['config']['concurrency']==k and q['summary']['successes']==24
    assert all(r['ok'] for r in read(p/'agent.json')['runs'])
    assert compare(Config())==read(p/'sim.json')
    sweep=run(Config(),16)
    assert equivalent(sweep,read(p/'sweep.json')) and equivalent(d['sweep'],sweep['comparisons'])
    for mode in ('serial','parallel'):
        r=compare(Config(),spans=spans_from_agent(p/'agent.json',mode))
        r['source_policy']=mode
        assert r==read(p/f'replay_{mode}.json')
    assert '<script id="data"' in render(d)
    online = study()
    assert equivalent(compact(online),d["online"]) and equivalent(online,read(p/"online.json"))
    with TemporaryDirectory() as temp:
        export(online,Path(temp)/"online.json")
        assert (Path(temp)/"online.csv").read_bytes()==(p/"online.csv").read_bytes()
    example=explain(Config(seed=101),"shift")
    assert example==read(p/"decision.json")
    assert all(v==example[k] for k,v in d["case"].items())
    assert online["traces"]["shift"]==example["feedback"]
    print('Verified the reference workload, 4 slot runs, 2 replays and all seed pairs, including the online trials and decision trace.')


if __name__=='__main__':
    main()
