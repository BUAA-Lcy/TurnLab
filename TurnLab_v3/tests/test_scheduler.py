"""Independent checks of the scheduler's trace, admission and paired estimates.

The trace auditor scans ready times directly (no engine heap, Pool or quantile
helpers). It also integrates occupied page-time from admissions and removals.
"""
import csv
import json
import math
from dataclasses import replace
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from turnlab.sim import (Config, POLICIES, PRESETS, Pool, Task, compare,
                         simulate, spans_from_agent, workload)
from turnlab.sweep import METRICS, PAIRS, estimate, export, run


def us(ms):
    return round(1000 * ms)


def task(key, **changes):
    return replace(Task(key=key, arrival=0, prefix=13, first_output=2, extra=3,
                        last_output=2, kind="index", gap=100, valid=True,
                        budget=1000), **changes)


class PoolTests(unittest.TestCase):
    def test_failed_plan_keeps_all_previous_pages(self):
        # A one-page low-score victim alone is insufficient. Rejection must
        # not partially execute the plan before discovering the index entry.
        pool = Pool(5, "value")
        self.assertEqual(pool.admit(1, 1, "scan"), (True, []))
        self.assertEqual(pool.admit(2, 4, "index"), (True, []))
        snapshot = pool.items.copy()
        self.assertEqual(pool.admit(3, 2, "scan"), (False, []))
        self.assertEqual(pool.items, snapshot)
        self.assertEqual((pool.used, pool.peak, pool.evicted), (5, 5, 0))
        self.assertEqual(pool.admit(3, 1, "index"), (True, [1]))
        self.assertEqual(pool.release(1), 0)
        self.assertEqual(pool.release(2), 4)
        self.assertEqual(pool.release(3), 1)
        self.assertEqual(pool.used, 0)

    def test_reject_invalid_pool(self):
        for capacity, mode in [(-1, "value"), (2.1, "lru"), (1, "bad")]:
            with self.assertRaises((ValueError, TypeError)):
                Pool(capacity, mode)

    def test_lru_whole_prefix_and_oversize(self):
        pool = Pool(7, "lru")
        for k, n in ((12, 2), (11, 3), (10, 2)):
            self.assertEqual(pool.admit(k, n, "index"), (True, []))
        self.assertEqual(pool.admit(7, 8, "index"), (False, []))
        self.assertEqual(pool.admit(8, 0, "index"), (False, []))
        self.assertEqual(pool.admit(9, 4, "scan"), (True, [12, 11]))
        self.assertEqual(pool.used, 6)
        self.assertEqual(pool.evicted, 2)
        with self.assertRaises(ValueError):
            pool.admit(9, 1, "index")
        with self.assertRaises(ValueError):
            pool.admit(4, -1, "index")

    def test_randomized_stock_conservation(self):
        for policy in ("drop", "lru", "value"):
            rng = Random(317)
            pool = Pool(23, policy)
            live, peak = {}, 0
            for i in range(500):
                if live and rng.random() < .4:
                    k = rng.choice(list(live))
                    self.assertEqual(pool.release(k), live.pop(k))
                else:
                    n = rng.randrange(0, 28)
                    accepted, victims = pool.admit(i, n, rng.choice(["index", "scan"]))
                    if accepted:
                        self.assertNotEqual(policy, "drop")
                        for old in victims:
                            del live[old]
                        live[i] = n
                    else:
                        self.assertEqual(victims, [])
                peak = max(peak, sum(live.values()))
                self.assertEqual(set(pool.items), set(live))
                self.assertEqual(pool.used, sum(live.values()))
                self.assertLessEqual(peak, 23)
                self.assertEqual(pool.peak, peak)


class TraceTests(unittest.TestCase):
    def audit(self, c, tasks, policy, result):
        calls, s = result["calls"], result["summary"]
        by_id = {t.key: t for t in tasks}
        rows = {r["id"]: r for r in result["tasks"]}
        self.assertEqual(set(by_id), set(rows))
        self.assertEqual(len(calls), len(tasks) * 2)
        # Each pending entry is a call that has not yet started.
        pending = {(t.key, 1): t.arrival for t in tasks}
        live = {}
        first_arrival = min(pending.values())
        now = first_arrival
        busy = area = peak = saved = evicted = ontime = max_ready = 0
        for call in calls:
            begin = max(now, min(pending.values()))
            ready = [a for a, release in pending.items() if release <= begin]
            max_ready = max(max_ready, len(ready))

            def priority(a):
                t = by_id[a[0]]
                first = t.arrival + t.budget if policy.endswith("_edf") else pending[a]
                return first, pending[a], a

            chosen = min(ready, key=priority)
            self.assertEqual((call["id"], call["turn"]), chosen)
            key, turn = chosen
            t = by_id[key]
            release = pending.pop(chosen)
            self.assertEqual(us(call["ready_ms"]), release)
            self.assertEqual(us(call["start_ms"]), begin)
            # Existing prefixes count during idle gaps until turn 2 starts.
            area += sum(live.values()) * (begin - now)
            if turn == 1:
                prefill, output, hit = t.prefix - t.first_output, t.first_output, 0
            else:
                held = live.pop(key, 0)
                hit = held * c.page if t.valid else 0
                if hit and hit == t.prefix + t.extra:
                    hit -= c.page  # last logits were not cached
                prefill, output = t.prefix + t.extra - hit, t.last_output
            self.assertEqual((call["prefill"], call["output"], call["cached_tokens"]),
                             (prefill, output, hit))
            cost = c.start_us + prefill * c.us_per_prompt + output * c.us_per_output
            now = begin + cost
            self.assertEqual(us(call["end_ms"]), now)
            busy += cost
            area += sum(live.values()) * cost
            if turn == 1:
                pending[key, 2] = now + t.gap
                for victim in call["victims"]:
                    del live[victim]
                    evicted += 1
                if call["outcome"] == "retained":
                    live[key] = t.prefix // c.page
                else:
                    self.assertEqual(call["outcome"], "skipped")
                    self.assertFalse(call["victims"])
            else:
                saved += hit
                self.assertEqual(call["victims"], [])
                r = rows[key]
                self.assertEqual(r["saved_tokens"], hit)
                self.assertEqual(us(r["finish_ms"]), now)
                self.assertEqual(us(r["e2e_ms"]), now - t.arrival)
                self.assertEqual(us(r["wait_ms"]), begin - release)
                self.assertEqual(us(r["resume_ms"]), now - release)
                self.assertEqual(r["ontime"], now <= t.arrival + t.budget)
                ontime += r["ontime"]
            used = sum(live.values())
            peak = max(peak, used)
            self.assertEqual(call["pool_after"], used)
            self.assertLessEqual(used, s["capacity"])
        self.assertFalse(live)
        self.assertFalse(pending)
        span = now - first_arrival
        self.assertEqual(us(s["span_ms"]), span)
        self.assertAlmostEqual(s["utilization"], busy / span)
        self.assertAlmostEqual(s["avg_blocks"], area / span)
        self.assertAlmostEqual(s["goodput"], ontime * 1_000_000 / span)
        self.assertEqual((s["peak_blocks"], s["evicted"], s["saved_tokens"]),
                         (peak, evicted, saved))
        self.assertEqual((s["ontime"], s["max_ready"]), (ontime, max_ready))
        self.assertEqual(us(s["saved_service_ms"]), saved * c.us_per_prompt)
        rank = math.ceil(.95 * len(tasks)) - 1
        self.assertEqual(s["p95_ms"], sorted(r["e2e_ms"] for r in rows.values())[rank])

    def test_all_presets_reconstruct_time_and_pool(self):
        for preset in PRESETS:
            for policy in POLICIES:
                with self.subTest(preset=preset, policy=policy):
                    c = Config(preset=preset, seed=19, count=23, blocks=193)
                    tasks = workload(c)
                    result = simulate(c, tasks, policy)
                    self.audit(c, tasks, policy, result)
                    self.assertEqual(result["summary"], simulate(c, tasks, policy, False)["summary"])
                    self.assertEqual(result, simulate(c, list(reversed(tasks)), policy))

    def test_hand_calculated_timeline_and_deadline(self):
        c = Config(count=1, page=4, blocks=3, start_us=10, us_per_prompt=2, us_per_output=5)
        t = task(7, arrival=700, budget=170)
        # First call 10 + 2*11 + 5*2 = 42 us. Tool gap 100 us.
        # Second 10 + 2*(13-12+3) + 5*2 = 28 us. Exactly on the deadline.
        hit = simulate(c, [t], "value")
        self.audit(c, [t], "value", hit)
        self.assertEqual(hit["summary"]["ontime"], 1)
        self.assertAlmostEqual(hit["summary"]["avg_blocks"], 300 / 170)
        self.assertAlmostEqual(hit["summary"]["utilization"], 70 / 170)
        self.assertEqual(us(hit["summary"]["span_ms"]), 170)
        miss = simulate(c, [t], "drop")
        self.assertEqual(us(miss["summary"]["span_ms"]), 194)
        self.assertEqual(miss["summary"]["ontime"], 0)
        self.assertEqual(simulate(c, [replace(t, budget=169)], "lru")["summary"]["ontime"], 0)

    def test_edf_uses_absolute_deadline_without_preemption(self):
        c = Config(count=3, page=4, blocks=3, start_us=10, us_per_prompt=2, us_per_output=5)
        tasks = [task(0, budget=1000), task(1, arrival=5, budget=100),
                 task(2, arrival=30, budget=85)]
        # At t=42, task 1 has deadline 105 and task 2 has deadline 115.
        d = simulate(c, tasks, "lru_edf")
        self.assertEqual([r["id"] for r in d["calls"][:3]], [0, 1, 2])
        tasks[2] = replace(tasks[2], budget=60)
        d = simulate(c, tasks, "lru_edf")
        self.assertEqual([r["id"] for r in d["calls"][:3]], [0, 2, 1])
        self.assertEqual(us(d["calls"][0]["end_ms"]), 42)
        self.assertEqual([r["id"] for r in simulate(c, tasks, "lru")["calls"][:3]], [0, 1, 2])

    def test_admission_cannot_see_future_gap_or_success(self):
        # All first calls complete before any tool returns. Redistributing
        # hidden information must leave every first-call decision identical.
        c = Config(count=4, page=4, blocks=6)
        tasks = [task(i, kind="scan" if i % 2 else "index", gap=100_000 + i)
                 for i in range(4)]
        changed = [replace(t, valid=False, gap=500_000 - t.key) for t in tasks]
        for policy in POLICIES:
            a, b = [simulate(c, trace, policy) for trace in (tasks, changed)]
            self.assertEqual(a["calls"][:4], b["calls"][:4])
            self.assertEqual(b["summary"]["saved_tokens"], 0)

    def test_zero_capacity_and_roomy_endpoints(self):
        c = Config(count=39, blocks=0)
        rows = compare(c)["results"]
        self.assertEqual(rows["drop"], rows["lru"])
        self.assertEqual(rows["drop"], rows["value"])
        self.assertEqual(rows["lru_edf"], rows["value_edf"])
        d = compare(replace(c, preset="roomy"))
        rows = d["results"]
        self.assertEqual(rows["lru"], rows["value"])
        self.assertEqual(rows["lru_edf"], rows["value_edf"])
        expected = sum(t["prefix"] // c.page * c.page for t in d["workload"] if t["valid"])
        self.assertEqual(rows["lru"]["summary"]["saved_tokens"], expected)
        self.assertEqual(rows["lru"]["summary"]["evicted"], 0)

    def test_full_hit_still_requires_final_logits(self):
        c = Config(count=1, blocks=8, page=4)
        for prefix, extra, hit in [(12, 0, 8), (12, 1, 12), (13, 0, 12), (4, 0, 0)]:
            t = task(0, prefix=prefix, extra=extra)
            with self.subTest(prefix=prefix, extra=extra):
                d = simulate(c, [t], "lru")
                self.assertEqual(d["summary"]["saved_tokens"], hit)
                self.assertEqual(d["calls"][-1]["prefill"], prefix + extra - hit)
                self.audit(c, [t], "lru", d)

    def test_reject_implicit_float_or_string_flags(self):
        for kw in [dict(page=1.25), dict(blocks=1.0), dict(count=True)]:
            with self.assertRaises((TypeError, ValueError)):
                Config(**kw)
        for kw in [dict(valid="False"), dict(gap=1.5), dict(first_output=2.0)]:
            with self.assertRaises((TypeError, ValueError)):
                simulate(Config(count=1), [task(0, **kw)], "lru")

    def test_invalid_configuration_or_tasks(self):
        for kw in (dict(page=0), dict(count=0), dict(blocks=-1), dict(arrival_ms=-1),
                   dict(preset="bad"), dict(start_us=0), dict(us_per_prompt=-1)):
            with self.assertRaises(ValueError):
                Config(**kw)
        for tasks in ([], [task(1), task(1)], [task(0, gap=-1), task(1)],
                      [task(0, kind="other"), task(1)], [task(1), task(2, first_output=14)]):
            with self.assertRaises(ValueError):
                simulate(Config(count=2), tasks, "lru")
        with self.assertRaises(ValueError):
            simulate(Config(count=1), [task(0)], "unknown")
        with self.assertRaises(ValueError):
            workload(Config(count=1), [])


class ComparisonTests(unittest.TestCase):
    def test_shift_preserves_tasks_and_gap_multiset(self):
        c = Config(count=83, seed=5)
        mixed, shifted = workload(c), workload(replace(c, preset="shift"))
        self.assertEqual(sorted(t.gap for t in mixed), sorted(t.gap for t in shifted))
        self.assertEqual([replace(t, gap=0) for t in mixed], [replace(t, gap=0) for t in shifted])
        self.assertLessEqual(max(t.gap for t in shifted if t.kind == "scan"),
                             min(t.gap for t in shifted if t.kind == "index"))
        self.assertEqual(workload(replace(c, preset="roomy")), mixed)

    def test_shift_and_external_replay_are_mutually_exclusive(self):
        with self.assertRaises(ValueError):
            compare(Config(count=4, preset="shift"), spans=[1.0, 2.0])

    def test_agent_replay_only_replaces_gaps(self):
        c = Config(count=5)
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "source.json"
            rows = [{"policy": name, "ok": ok, "tool_span_ms": val} for name, ok, val in
                    (("serial", True, 1.25), ("serial", False, 77), ("parallel", True, 91),
                     ("serial", True, 2.75))]
            file.write_text(json.dumps({"runs": rows}), encoding="utf-8")
            spans = spans_from_agent(file, "serial")
            self.assertEqual(spans, [1.25, 2.75])
            observed = workload(c, spans)
            expected = [replace(t, gap=[1250, 2750][i % 2]) for i, t in enumerate(workload(c))]
            self.assertEqual(observed, expected)
            with self.assertRaises(ValueError):
                spans_from_agent(file, "unknown")
            rows[0]["tool_span_ms"] = -1
            file.write_text(json.dumps({"runs": rows}), encoding="utf-8")
            with self.assertRaises(ValueError):
                spans_from_agent(file, "serial")

    def test_paired_effects_can_be_reconstructed_from_absolute_rows(self):
        c = Config(seed=17, count=21, blocks=155)
        result = run(c, seeds=4, samples=100)
        by_key = {(r["seed"], r["preset"], r["policy"]): r for r in result["records"]}
        self.assertEqual(len(by_key), 4 * len(PRESETS) * len(POLICIES))
        self.assertEqual(len(result["comparisons"]), len(PRESETS) * len(PAIRS))
        for row in result["comparisons"]:
            for metric in METRICS:
                diff = [by_key[seed, row["preset"], row["test"]][metric]
                        - by_key[seed, row["preset"], row["base"]][metric]
                        for seed in range(17, 21)]
                e = row["effects"][metric]
                self.assertAlmostEqual(e["delta"], sum(diff) / 4)
                self.assertEqual(e["positive"], sum(d > 0 for d in diff))
                self.assertEqual(e["negative"], sum(d < 0 for d in diff))
                self.assertEqual(e["ties"], diff.count(0))
                self.assertTrue(min(diff) - 1e-12 <= e["lo"] <= e["hi"] <= max(diff) + 1e-12)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            export(result, path)
            self.assertEqual(result, json.loads(path.read_text(encoding="utf-8")))
            with path.with_suffix(".csv").open(encoding="utf-8", newline="") as f:
                self.assertEqual(len(list(csv.DictReader(f))), len(by_key))
            with self.assertRaises(ValueError):
                export(result, path.with_suffix(".txt"))

    def test_bootstrap_boundaries(self):
        for delta, samples in (([1.], 100), ([1., 0.], 2)):
            with self.assertRaises(ValueError):
                estimate(delta, samples)
        self.assertEqual(estimate([2., 2., 2.], 100),
                         dict(delta=2., lo=2., hi=2., positive=3, negative=0, ties=0))
        self.assertEqual(estimate([1., 0., -1.], 500), estimate([1., 0., -1.], 500))


if __name__ == "__main__":
    unittest.main()

