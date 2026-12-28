"""Run the bundled offline experiment suite from the repository root."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import platform
import subprocess
import sys

from . import __version__
from .capacity import budget
from .online import study, compact
from .decision import explain
from dataclasses import replace
from .common import read, save, write_text
from .sim import Config, compare, spans_from_agent
from .sweep import run, export
from .report import render, markdown


def make_report(dest, seed=7, count=96, blocks=288, seeds=16, repeat=5, lite=False,
                no_http=False):
    dest = Path(dest)
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise ValueError("choose a new or empty output directory")
    if not lite:
        try:
            import numpy  # noqa: F401
        except ImportError as ex:
            raise SystemExit("Install requirements.txt or use python -m turnlab --lite") from ex
    dest.mkdir(parents=True,exist_ok=True)
    started=datetime.now(timezone.utc).isoformat()
    c=Config(seed=seed,count=count,blocks=blocks)
    log = []
    def trial(module, name, *args):
        path=dest/(name+".json")
        cmd=[sys.executable, "-m", "turnlab."+module, *args, "--out", str(path.resolve())]
        print("  •", name, flush=True)
        log.append(["python", *cmd[1:-1], name+".json"])
        env=os.environ.copy()
        # The built-in demo never needs account credentials.
        for key in ("TURNLAB_API_KEY","OPENAI_API_KEY","VLLM_API_KEY"):
            env.pop(key,None)
        subprocess.run(cmd, stdout=subprocess.DEVNULL, check=True, env=env)
        return read(path)
    att = None if lite else trial("attention","attention")
    resume = None if lite else trial("resume","resume")
    agent=trial("agent","agent","--repeat",str(repeat))
    conflict=trial("agent","fault","--case","prefill","--fault","conflict")
    if not all(r["ok"] for r in agent["runs"]):
        raise RuntimeError("unexpected task failure; inspect agent.json")
    if any(r["status"]!="inconclusive" for r in conflict["runs"]):
        raise RuntimeError("accepted a contradictory observation; inspect fault.json")
    bench = None if no_http else trial("bench","bench","--mock")
    print("  • discrete events + paired trials",flush=True)
    sim=compare(c)
    save(dest/"sim.json",sim)
    replay={}
    for mode in ("serial","parallel"):
        observed = spans_from_agent(dest/"agent.json",mode)
        report=compare(c,spans=observed)
        report["source_policy"]=mode
        save(dest/f"replay_{mode}.json",report)
        replay[mode]={k:v["summary"] for k,v in report["results"].items()}
    sweep=run(c,seeds)
    export(sweep,dest/"sweep.json")
    online = divergence = None
    if c.count > 1:
        print("  • adaptive admission · fixed development and evaluation sets", flush=True)
        study_result = study(c)
        export(study_result,dest/"online.json")
        online = compact(study_result)
        example = explain(replace(c,seed=study_result["heldout"][0]),"shift")
        save(dest/"decision.json",example)
        divergence = {k:example[k] for k in ("seed","preset","divergence","changes")}
    metadata=dict(version=__version__,started_utc=started,python=platform.python_version(),
                  system=platform.system(),machine=platform.machine(),seed=seed,count=count,
                  blocks=blocks,seeds=seeds,repeat=repeat,lite=lite,no_http=no_http,
                  child_commands=log)
    save(dest/"manifest.json",metadata)
    result={"schema":"turnlab/1","meta":metadata,"attention":att,"resume":resume,
            "agent":agent["summary"],"trace":[r for r in agent["runs"] if r["repeat"]==1],
            "fault":[r["status"] for r in conflict["runs"]],"bench":bench and bench["summary"],
            "sim":{k:{"stats":v["summary"],"sample":v["calls"][:48]} for k,v in sim["results"].items()},
            "sweep":sweep["comparisons"], "online":online, "case":divergence,"replay":replay,"budget":budget()}
    save(dest/"results.json",result)
    write_text(dest/"report.md",markdown(result))
    write_text(dest/"report.html",render(result))
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out",type=Path,help="new or empty directory")
    ap.add_argument("--lite",action="store_true",help="skip both NumPy labs")
    ap.add_argument("--no-http",action="store_true",help="skip loopback mock HTTP")
    for arg, val in (("seed",7),("seeds",16),("count",96),("blocks",288),("repeat",5)):
        ap.add_argument("--"+arg,type=int,default=val)
    args=vars(ap.parse_args())
    if args["seeds"]<2 or args["count"]<1 or args["blocks"]<0 or args["repeat"]<1:
        ap.error("seeds >= 2, blocks >= 0, count and repeat >= 1")
    dest=args.pop("out") or Path("runs")/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    try:
        doc=make_report(dest,**args)
    except ValueError as ex:
        ap.error(str(ex))
    print(markdown(doc))
    print("Open:", (dest/"report.html").resolve())


if __name__=="__main__":
    main()

