"""Reference arithmetic and counterexamples for the advanced course labs."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest

from turnlab.extensions_lab import (
    DEVELOPMENT, HOLDOUT, attention, audit, evaluate, int4, kv, rollout, spec,
)


class LowPrecisionKV(unittest.TestCase):
    def test_scale_rounding_and_zero(self):
        self.assertEqual(int4([0, 0, -7, 0.5, 3], 2)[:4], [0, 0, -7, 0])
        self.assertEqual(len(int4([1, 2, 3], 2)), 3)
        self.assertAlmostEqual(attention([3, -3], [2, 4], 0), 3)
        with self.assertRaises(ValueError):
            kv(float("nan"))

    def test_metadata_and_query_dependence(self):
        result = kv()
        self.assertAlmostEqual(result["reference"], 0.2909727241)
        self.assertEqual(result["fp16_bytes"], 32)
        rows = result["int4"]
        self.assertEqual([r["total_bytes"] for r in rows], [12, 16, 24, 40])
        self.assertAlmostEqual(rows[0]["abs_error"], 0.07389189486)
        self.assertGreater(rows[2]["abs_error"], rows[1]["abs_error"])
        self.assertLess(kv(-1)["int4"][0]["abs_error"], 0.001)
        self.assertTrue(all(r["keys_only_error"] == 0 for r in kv(0)["int4"]))


class GreedyVerification(unittest.TestCase):
    def test_trace_and_short_final_block(self):
        trace = spec()
        self.assertEqual([r["emitted"] for r in trace["rounds"]], ["ABCDE", "FG", "HIJK", "L"])
        self.assertEqual([r["accepted"] for r in trace["rounds"]], [4, 1, 3, 0])
        self.assertEqual((trace["serial_cost"], trace["cost"]), (60, 45))
        self.assertLess(spec(draft="X" * 12)["speedup"], 1)
        with self.assertRaises(ValueError):
            spec(k=0)

    def test_all_binary_drafts_match_target_including_last_token(self):
        for tokens in itertools.product("AB", repeat=5):
            for k in (1, 2, 4, 5, 6):
                out = spec("ABABA", "".join(tokens), k)
                self.assertEqual(out["output"], "ABABA")
                self.assertTrue(all(r["emitted"] for r in out["rounds"]))


class RolloutAndAudit(unittest.TestCase):
    def test_worker_time_conserved_even_for_uneven_splits(self):
        for trace in (DEVELOPMENT, HOLDOUT, (1,), (1, 2, 7), (2, 2, 2, 2)):
            data = rollout(trace)
            for policy in ("static", "dynamic"):
                row = data[policy]
                self.assertEqual(sum(trace) + row["idle"], 2 * row["elapsed"])
                self.assertAlmostEqual(row["trajectories_per_tick"], len(trace) / row["elapsed"])
        self.assertEqual(rollout()["static"]["loads"], [17, 3])
        self.assertEqual(rollout()["dynamic"]["loads"], [10, 10])
        self.assertEqual(rollout(HOLDOUT)["dynamic"]["elapsed"], 9)
        with self.assertRaises(ValueError):
            rollout((2, 0))

    def test_contract_before_performance(self):
        for bad in ([[0], [2, 3]], [[0, 1], [0, 3]], [[-1, 1], [2, 3]], [[0, 1, 2, 3]]):
            self.assertFalse(evaluate(DEVELOPMENT, bad)["valid"])
            self.assertNotIn("elapsed", evaluate(DEVELOPMENT, bad))
        self.assertEqual(audit([[0, 1], [2, 3]])["verdict"],
                         {"drop": "invalid", "dynamic": "regression", "paired": "pass",
                          "proposal": "no_gain"})
        self.assertEqual(audit([[0, 2], [1, 3]])["verdict"]["proposal"], "regression")
        self.assertEqual(audit([[0, 3], [1, 2]])["verdict"]["proposal"], "pass")
        unseen = rollout((9, 1, 1, 9), [[0, 3], [1, 2]])
        self.assertEqual(unseen["static"]["elapsed"], 10)
        self.assertEqual(unseen["proposal"]["elapsed"], 18)

    def test_cli_without_site_packages(self):
        command = [sys.executable, "-B", "-S", "-m", "turnlab.extensions_lab"]
        root = Path(__file__).resolve().parents[1]
        output = subprocess.check_output(command + ["all", "--plan", "0,3|1,2"], cwd=root)
        report = json.loads(output)
        self.assertEqual(set(report), {"model", "kv", "spec", "rollout", "audit"})
        self.assertEqual(report["audit"]["verdict"]["proposal"], "pass")
        bad = subprocess.run(command + ["spec", "--k", "-1"], cwd=root, capture_output=True)
        self.assertEqual(bad.returncode, 2)
        self.assertNotIn(b"Traceback", bad.stderr)


if __name__ == "__main__":
    unittest.main()
