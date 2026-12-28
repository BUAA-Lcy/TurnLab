"""Audit the partial-eviction experiment without assuming higher hit rates help."""
from dataclasses import replace
from statistics import mean
import unittest

from turnlab.online import EMA
from turnlab.retention import DEFAULT, study
from turnlab.sim import PRESETS, Config, Pool, simulate, workload


class TailEviction(unittest.TestCase):
    def test_exact_fit_keeps_age_and_partial_can_be_trimmed_again(self):
        p = Pool(10, "value", trim_tail=True)
        p.admit(1, 2, "scan")
        p.admit(2, 6, "index")
        p.admit(3, 2, "index")
        old = p.items[2]
        self.assertEqual(p.admit(4, 4, "index"), (True, [1]))
        self.assertEqual(p.last_trim, dict(id=2, released=2, remaining=4))
        self.assertEqual(p.items[2], (4, *old[1:]))
        self.assertEqual(p.admit(5, 1, "index"), (True, []))
        self.assertEqual(p.last_trim["remaining"], 3)
        self.assertEqual(p.used, 10)
        self.assertEqual(p.admit(6, 3, "index"), (True, [2]))
        self.assertIsNone(p.last_trim)
        self.assertEqual(p.evicted, 2)
        self.assertEqual(p.release(2), 0)
        self.assertEqual(sum(p.release(k) for k in (3, 4, 5, 6)), 10)
        self.assertEqual(p.used, 0)

    def test_reject_no_partial_mutation(self):
        p = Pool(5, "value", trim_tail=True)
        p.admit(1, 2, "scan")
        p.admit(2, 3, "index")
        before = p.items.copy()
        for pages in (6, 0, 3):
            self.assertEqual(p.admit(3, pages, "scan"), (False, []))
            self.assertIsNone(p.last_trim)
            self.assertEqual(p.items, before)
            self.assertEqual(p.used, 5)
        with self.assertRaises(ValueError):
            Pool(4, "value", trim_tail="false")

    def test_trace_reconstructs_contiguous_prefix_and_conserves_pages(self):
        for preset in PRESETS:
            for capacity in (0, 127, 191, 288):
                c = Config(preset=preset, blocks=capacity, seed=101)
                tasks = workload(c)
                d = simulate(c, tasks, "value_edf", learner=EMA(), trim_tail=True)
                cap = d["summary"]["capacity"]
                live = {}
                for call in d["calls"]:
                    k = call["id"]
                    t = tasks[k]
                    if call["turn"] == 2:
                        self.assertNotIn("trim", call)
                        p = live.pop(k, 0)
                        self.assertEqual(call["cached_tokens"], p*c.page if t.valid else 0)
                    elif call["outcome"] == "retained":
                        pages = t.prefix // c.page
                        expected = min(cap, sum(live.values()) + pages)
                        for victim in call["victims"]:
                            del live[victim]
                        if "trim" in call:
                            trim = call["trim"]
                            v = trim["id"]
                            self.assertGreater(min(trim["remaining"], trim["released"]), 0)
                            self.assertEqual(live[v], trim["remaining"] + trim["released"])
                            live[v] = trim["remaining"]
                        live[k] = pages
                        self.assertEqual(sum(live.values()), expected)
                    self.assertEqual(call["pool_after"], sum(live.values()))
                self.assertFalse(live)

    def test_cannot_see_future_returns(self):
        c = replace(DEFAULT, count=16)
        a = [replace(t, gap=5_000_000) for t in workload(c)]
        b = [replace(t, valid=not t.valid, gap=t.gap+t.key*1000) for t in a]
        starts = [simulate(c, ts, "value_edf", learner=EMA(), trim_tail=True)["calls"][:c.count]
                  for ts in (a, b)]
        self.assertTrue(all(call["turn"] == 1 for call in starts[0]))
        self.assertEqual(*starts)


class Experiment(unittest.TestCase):
    def test_roomy_capacity_follows_each_batch_even_when_requested_budget_is_zero(self):
        c = replace(DEFAULT, preset="roomy", blocks=0)
        d = study(c, seeds=3, samples=100)
        self.assertEqual(d["config"]["blocks"], 0)
        for row in d["records"]:
            tasks = workload(replace(c, seed=row["seed"]))
            self.assertEqual(row["capacity"], sum(t.prefix // c.page for t in tasks))
            self.assertGreater(row["capacity"], 0)

    def test_endpoints(self):
        for c in (replace(DEFAULT, blocks=0), replace(DEFAULT, preset="roomy")):
            d = study(c, seeds=2, samples=100)
            self.assertIsNone(d["first_difference"])
            self.assertTrue(all(r["whole"] == r["trim"] for r in d["records"]))
            self.assertTrue(all(e["ties"] == 2 for e in d["effects"].values()))
        for kwargs in (dict(samples=2), dict(seeds=1)):
            with self.assertRaises(ValueError):
                study(**kwargs)

    def test_replay_and_paired_estimates(self):
        d = study()
        case, first = d["case"], d["first_difference"]
        self.assertEqual((case["step"], case["candidate"], case["victim"]), (35, 14, 22))
        self.assertEqual(case["whole"], dict(released=192, remaining=0, pool_after=128))
        self.assertEqual(case["trim"], dict(released=32, remaining=160, pool_after=288))
        self.assertEqual((first["step"], first["trim"]["trim"]["id"]), (6, 1))
        self.assertEqual([r["seed"] for r in d["records"]], list(range(101, 133)))
        self.assertTrue(all(r["capacity"] == 288 for r in d["records"]))
        for name, e in d["effects"].items():
            diffs = [r["trim"][name]-r["whole"][name] for r in d["records"]]
            self.assertAlmostEqual(e["delta"], mean(diffs))
            self.assertEqual(e["positive"], sum(x > 0 for x in diffs))
            self.assertEqual(e["negative"], sum(x < 0 for x in diffs))
            self.assertEqual(e["ties"], diffs.count(0))
        self.assertAlmostEqual(d["effects"]["ontime_rate"]["delta"], 78/3072)
        self.assertEqual(d["effects"]["saved_tokens"]["delta"], 8512)

    def test_changed_deadlines_reconcile_to_each_batch_difference(self):
        d = study(samples=100)
        for r in d["records"]:
            net = 0
            for t in r["changes"]:
                for key in ("whole", "trim"):
                    call = t[key]
                    self.assertLessEqual(t["arrival_ms"], call["ready_ms"])
                    self.assertLessEqual(call["ready_ms"], call["start_ms"])
                    self.assertLess(call["start_ms"], call["end_ms"])
                before, after = (t[k]["end_ms"] <= t["deadline_ms"] for k in ("whole", "trim"))
                self.assertNotEqual(before, after)
                net += after - before
            self.assertEqual(net, r["trim"]["ontime"] - r["whole"]["ontime"])
        task, = next(r["changes"] for r in d["records"] if r["seed"] == 108)
        self.assertEqual(task["id"], 35)
        self.assertAlmostEqual(task["trim"]["end_ms"] - task["deadline_ms"], 1.893)

    def test_deadline_counterexample(self):
        c = replace(DEFAULT, seed=108)
        tasks = workload(c)
        a, b = [simulate(c, tasks, "value_edf", learner=EMA(), trim_tail=trim)
                for trim in (False, True)]
        self.assertGreater(b["summary"]["saved_tokens"], a["summary"]["saved_tokens"])
        self.assertLess(b["summary"]["ontime"], a["summary"]["ontime"])
        changes = [r["id"] for r, s in zip(a["tasks"], b["tasks"]) if r["ontime"] != s["ontime"]]
        self.assertEqual(changes, [35])
        self.assertEqual(a["tasks"][35]["saved_tokens"], b["tasks"][35]["saved_tokens"])
        self.assertAlmostEqual(b["tasks"][35]["e2e_ms"], 601.893)


if __name__ == "__main__":
    unittest.main()
