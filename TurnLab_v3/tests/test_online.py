"""Check information boundaries and the paired study, independent of the book."""
import unittest
from dataclasses import replace
from random import Random
from statistics import mean

from turnlab.decision import explain
from turnlab.online import EMA, GRID, LOADS, choose, materialize, study
from turnlab.sim import Config, Pool, Task, simulate, workload


class DelayedFeedback(unittest.TestCase):
    def test_units_floor_and_order(self):
        e = EMA(.2, record=True)
        e.observe(3, "scan", 84_700, 207_621, 240_999)
        self.assertAlmostEqual(e.ms["scan"], 904.5842)
        self.assertEqual(e.ms["index"], 110)
        with self.assertRaises(ValueError):
            e.observe(7, "index", 200, 900, 900)
        for a in (-1, 1.1, float("nan"), True, None):
            with self.assertRaises(ValueError):
                EMA(a)
        e = EMA(1)
        e.observe(7, "index", 333, 333, 333)
        self.assertEqual(e.ms["index"], 1)
        self.assertEqual(e.scores()["index"], 985)
        with self.assertRaises(ValueError):
            e.observe(8, "index", 333, 999, 900)

    def test_resident_refresh(self):
        p = Pool(3, "value")
        p.admit(1, 2, "index")
        p.admit(2, 1, "scan")
        self.assertEqual(p.admit(3, 1, "scan", scores=dict(index=.05, scan=.1)), (True, [1]))
        self.assertEqual(p.items[2][1], .1)
        self.assertEqual(p.kinds, {2:"scan",3:"scan"})
        with self.assertRaises(ValueError):
            p.admit(4, 1, "index", scores=dict(index=1,scan=float("nan")))
        self.assertEqual(p.used, 2)

    def test_while_busy_and_arrival_tie(self):
        # Calls cost 3000 us each. First tool returns mid-call or exactly
        # with its successor. Its observation changes admission at t=6000.
        cfg = Config(count=2, blocks=1, page=1, us_per_output=1000,
                     us_per_prompt=1000, start_us=2000)
        for gap in (1500, 3000, 3001):
            items = [Task(0,0,1,1,1,1,"scan",gap,True,60000),
                     Task(1,0,1,1,1,1,"index",20000,True,70000)]
            e = EMA(1, record=True)
            r = simulate(cfg, items, "value_edf", learner=e)
            self.assertEqual(r["calls"][1]["end_ms"],6)
            self.assertEqual(r["calls"][1]["outcome"], "skipped" if gap <= 3000 else "retained")
            self.assertEqual(e.events[0]["observed_ms"], gap/1000)
            self.assertEqual(e.events[0]["drained_ms"], max(6000,3000+gap)/1000)

    def test_future_invariance(self):
        for name in LOADS:
            for seed in range(3):
                cfg, tasks = materialize(Config(seed=seed,count=48), name)
                learner = EMA(record=True)
                r = simulate(cfg, tasks, "value_edf", learner=learner)
                for cutoff in (800, 1400, 3100):
                    late = {v["key"] for v in learner.events if v["release_ms"] > cutoff}
                    self.assertTrue(late)
                    alt = [replace(t,gap=t.gap+2_000_000,valid=not t.valid) if t.key in late
                           else t for t in tasks]
                    other = EMA(record=True)
                    s = simulate(cfg,alt,"value_edf",learner=other)
                    def before(rows, key):
                        return [row for row in rows if row[key] <= cutoff]
                    self.assertEqual(before(r["calls"], "end_ms"), before(s["calls"], "end_ms"))
                    self.assertEqual(before(learner.events, "drained_ms"),
                                     before(other.events, "drained_ms"))
                    self.assertEqual([(q["id"], q["turn"], q["start_ms"]) for q in before(r["calls"],"start_ms")],
                                     [(q["id"], q["turn"], q["start_ms"]) for q in before(s["calls"],"start_ms")])

    def test_zero_alpha_restores_entire_baseline(self):
        for name in LOADS:
            cfg, tasks = materialize(Config(),name)
            self.assertEqual(simulate(cfg,tasks,"value_edf",learner=EMA(0)),
                             simulate(cfg,tasks,"value_edf"))

    def test_update_ledger_against_raw_clock(self):
        rng = Random(81)
        for seed in range(25):
            c=Config(seed=seed,count=24,blocks=rng.randrange(340),arrival_ms=rng.randrange(120))
            tasks=workload(c,spans=[0,150.789,0,389,3000])
            e=EMA(.2,record=True)
            result=simulate(c,tasks,"value_edf",learner=e)
            starts={r["id"]:r["end_ms"] for r in result["calls"] if r["turn"]==1}
            self.assertEqual(sorted(ev["key"] for ev in e.events),list(range(c.count)))
            feedback={k:[] for k in ("index","scan")}
            for event in e.events:
                tid=event["key"]
                kind=tasks[tid].kind
                ms=tasks[tid].gap/1000
                self.assertAlmostEqual(event["release_ms"],starts[tid]+ms)
                self.assertEqual(event["observed_ms"],ms)
                self.assertGreaterEqual(event["drained_ms"],event["release_ms"])
                feedback[kind].append(ms)
                # Independent expansion. In this fixture the floor is inactive.
                values=feedback[kind]
                predicted=(110 if kind=="index" else 1100)*.8**len(values)
                predicted+=sum(.2*.8**i*v for i,v in enumerate(reversed(values)))
                self.assertAlmostEqual(event[kind],predicted)


class PairedStudy(unittest.TestCase):
    def test_switch_only_changes_tail(self):
        c=Config(count=95)
        orig=workload(c)
        _,actual=materialize(c,"switch")
        self.assertEqual(actual[:47],orig[:47])
        self.assertEqual(sorted(t.gap for t in orig),sorted(t.gap for t in actual))
        self.assertTrue(all(replace(a,gap=b.gap)==b for a,b in zip(orig,actual)))
        self.assertNotEqual(actual,orig)

    def test_development_ties_and_invalid_splits(self):
        rows=[{"alpha":a,"ontime":5,"n":7} for a in GRID]
        self.assertEqual(choose(rows)[1],.2)
        for dev,test in [([7,7],[9,10]), ([7,8],[8,9]), ([7],[9,10])]:
            with self.assertRaises(ValueError):
                study(dev=dev,test=test)

    def test_paired_differences_and_controls(self):
        d=study(Config(count=14),dev=(7,8),test=(101,102,103),samples=100)
        self.assertEqual(len(d["records"]),2*len(GRID)+3*4*len(LOADS))
        test={(r["seed"],r["preset"],r["policy"]):r for r in d["records"] if r["split"]=="test"}
        for row in d["comparisons"]:
            for k,s in row["effects"].items():
                delta=[test[i,row["preset"],row["test"]][k]-test[i,row["preset"],row["base"]][k]
                       for i in d["heldout"]]
                self.assertAlmostEqual(mean(delta),s["delta"])
                if row["preset"]=="roomy":
                    self.assertEqual(delta,[0]*3)
                self.assertEqual(s["positive"]+s["negative"]+s["ties"],3)

    def test_divergence_and_downstream_changes(self):
        ref=explain(Config(seed=101),"shift")
        d=ref["divergence"]
        self.assertEqual((d["updates"],d["step"],d["candidate"]),(15,35,14))
        self.assertEqual((d["fixed"]["victims"],d["ema"]["victims"]),([19],[22]))
        self.assertEqual(sum(1 if a["ema"] else -1 for a in ref["changes"]),3)
        self.assertIsNone(explain(Config(seed=101),"shift",0)["divergence"])
        self.assertIsNone(explain(Config(),"roomy")["divergence"])
