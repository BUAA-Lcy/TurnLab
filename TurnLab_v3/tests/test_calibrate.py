"""Calibration tests require only the standard library and loopback."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from turnlab import calibrate as cal


def sample():
    return list(cal.fixture(cal.schedule(cal.TRAIN, cal.HOLDOUT, 5, 17)))


class CalibrationTest(unittest.TestCase):
    def test_design_and_units(self):
        rows = sample()
        self.assertEqual(len(rows), 42)
        self.assertEqual(len({r["id"] for r in rows}), 42)
        for block in range(6):
            self.assertCountEqual([r["lines"] for r in rows if r["block"] == block],
                                  cal.TRAIN + cal.HOLDOUT)
        d = cal.analyze(rows)
        self.assertTrue(d["accepted"])
        self.assertAlmostEqual(d["slope_us_per_token"], 20)
        self.assertEqual(d["fit_range_tokens"], [192, 3136])
        self.assertAlmostEqual(d["intercept_ms"], 8)
        self.assertEqual(d["holdout_max_relative_error"], 0)
        self.assertEqual(d["measured"], 35)

    def test_holdouts_do_not_fit(self):
        rows = sample()
        for r in rows:
            if r["split"] == "holdout":
                r["ttft_ms"] *= 2
            if r["split"] == "warmup":
                r["ttft_ms"] *= 100
        d = cal.analyze(rows)
        self.assertAlmostEqual(d["slope_us_per_token"], 20)
        self.assertAlmostEqual(d["holdout_max_relative_error"], .5)
        self.assertFalse(d["accepted"])
        self.assertEqual(d["reason"], "holdout_error")

    def test_no_censoring(self):
        rows = sample()
        rows[0]["ok"] = False
        self.assertEqual(cal.analyze(rows)["reason"], "failed_attempts")
        rows[0]["ok"] = True
        rows[-1]["ttft_ms"] = float("nan")
        self.assertEqual(cal.analyze(rows)["reason"], "invalid_ttft")
        rows[-1]["prompt_tokens"] = True
        self.assertEqual(cal.analyze(rows)["reason"], "missing_prompt_tokens")

    def test_units_and_domains(self):
        rows = sample()
        for r in rows:
            r["ttft_ms"] = 100 - .01 * r["prompt_tokens"]
        self.assertEqual(cal.analyze(rows)["reason"], "nonpositive_slope")
        for r in rows:
            r["ttft_ms"] = 1 + .001 * r["prompt_tokens"]
        self.assertEqual(cal.analyze(rows)["reason"], "insufficient_simulator_resolution")
        rows[-1]["prompt_tokens"] = 192 if rows[-1]["lines"] != 4 else 3136
        self.assertEqual(cal.analyze(rows)["reason"], "overlap_or_nonmonotone_lengths")
        with self.assertRaises(ValueError):
            cal.fit([(10, 20), (10, 100), (50, 55)])

    def test_reject_bad_plan_before_network(self):
        for args in (["--fixture", "--holdout", "16"],
                     ["--fixture", "--holdout", "128"],
                     ["--fixture", "--repeats", "2"],
                     ["--server", "--base-url", "http://example.org:8000/v1"]):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cal.main(args)

    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            path = Path(d) / "runs" / "calibration.json"
            code = cal.main(["--out", str(path), *args])
            return code, json.loads(path.read_text(encoding="utf-8"))

    def test_mock_missing_tokens_refuses_sensitivity(self):
        code, doc = self.run_cli("--mock", "--sensitivity", "--repeats", "3")
        self.assertEqual(code, 1)
        self.assertEqual(doc["summary"]["reason"], "missing_prompt_tokens")
        self.assertEqual(doc["summary"]["missing_prompt_tokens"], 21)
        self.assertNotIn("sensitivity", doc)

    def test_fixture_reproduces_baseline(self):
        code, doc = self.run_cli("--fixture", "--sensitivity")
        self.assertEqual(code, 0)
        self.assertEqual([r["us_per_prompt"] for r in doc["sensitivity"]], [10,10,20,20,40,40])
        mixed, shift = doc["sensitivity"][2:4]
        self.assertAlmostEqual(mixed["delta_pp"]["delta"], 3.45, places=2)
        self.assertAlmostEqual(shift["delta_pp"]["delta"], -2.02, places=2)
        self.assertEqual([r["seed"] for r in mixed["counts"]], list(range(7, 23)))
        self.assertGreater(mixed["outside_fraction"]["value_edf"], 0.30)
