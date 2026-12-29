"""Checks for observation isolation, scoring and bench provenance."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from turnlab import bench, diagnose as d
from turnlab.common import read, save


class EvidenceTests(unittest.TestCase):
    def test_packaged_samples_reproduce_both_hypotheses(self):
        source, groups = d.packaged()
        result = d.replay(source, groups, 1)
        self.assertEqual(source, "mock")
        self.assertEqual(result["summary"]["ref"]["c2"]["median_ms"], 42.64)
        self.assertEqual(result["hypotheses"]["A"]["adaptive"]["answer"], "queue")
        self.assertEqual(result["hypotheses"]["B"]["adaptive"]["answer"], "delay")
        data = read(d.SAMPLE)
        data["intro"]["A"]["c1"][0] += 1
        with patch.object(d, "read", return_value=data), self.assertRaises(ValueError):
            d.packaged()

    def test_real_bench_format_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            paths = []
            for c in (2, 1):
                for name in ("ref", "test"):
                    path = Path(tmp) / f"{name}-c{c}-r1.json"
                    bench.main(["--mock", "--concurrency", str(c), "--mock-first-ms", "0",
                                "--max-tokens", "1", "--requests", "2", "--warmup", "0",
                                "--mock-fail-every", "2" if name == "test" else "0",
                                "--out", str(path)])
                    paths.append(path)
            source, groups = d.load_bench(paths)
            self.assertEqual((source, groups), d.load_bench([Path(tmp)]))
            self.assertEqual(d.load_bench(paths[:1])[1]["ref"]["c2"], groups["ref"]["c2"])
            result = d.replay(source, groups, 1)
            self.assertEqual(result["summary"]["test"]["c2"]["failures"], 1)
            self.assertEqual(result["hypotheses"]["test"]["adaptive"]["answer"], "unknown")
            raw = read(paths[0])
            mismatched = {**raw["config"], "mock": {**raw["config"]["mock"], "slots": 4}}
            save(paths[0], {**raw, "config": mismatched})
            with self.assertRaises(ValueError):
                d.load_bench(paths)
            save(paths[0], {**raw, "backend": "server"})
            with self.assertRaises(ValueError):
                d.load_bench(paths)
            raw["records"][0]["ttft_ms"] += 100
            with self.assertRaises(ValueError):
                d.extract(raw)
            paths[0].unlink()
            with self.assertRaises(ValueError):
                d.load_bench([Path(tmp)])


class BlindTests(unittest.TestCase):
    def test_cost_coverage_and_no_probe_ablation(self):
        for split, n, probes in (("dev", 7, 5), ("holdout", 9, 6)):
            for policy in (d.fixed, d.rule):
                score = d.evaluate(d.synthetic(split), policy, 1)
                self.assertEqual(score["probes"], n if policy is d.fixed else probes)
                self.assertEqual(score["correct_coverage"], 4 / n)
                self.assertEqual(score["wrong"], int(policy is d.rule and split == "holdout"))
                zero = d.evaluate(d.synthetic(split), policy, 0)
                self.assertEqual(zero["probes"], 0)
                self.assertTrue(all(row["c1"] is None for row in zero["rows"]))
                self.assertEqual(zero["correct_coverage"], 1 / n)

    def test_no_label_leak_and_no_second_probe(self):
        seen = []

        def spy(high, low, can_probe):
            seen.append((high, low, can_probe))
            return "probe"

        high, low = d.Pair(31, 95), d.Pair(40, 43)
        row = d.evaluate([(high, low, "queue")], spy, 1)["rows"][0]
        self.assertEqual(seen, [(high, None, True), (high, low, False)])
        self.assertEqual(row["probes"], 1)
        self.assertEqual(row["answer"], "unknown")
        self.assertIsNotNone(row["error"])
        self.assertEqual(d.trial(high, low, spy, 0)["probes"], 0)

    @patch("turnlab.diagnose.http.client.HTTPConnection")
    def test_model_sees_only_current_observations(self, client):
        with self.assertRaises(ValueError):
            d.local_model("test", "https://example.com/v1")
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.side_effect = [json.dumps({"choices": [{"message": {"content": answer}}]})
                                     for answer in ("probe", "queue", "nonsense")]
        model = d.local_model("test", bench.DEFAULT_URL)
        high, low = d.Pair(31, 95), d.Pair(40, 43)
        self.assertEqual(d.trial(high, low, model, 1)["answer"], "queue")
        calls = client.return_value.request.call_args_list
        first = json.loads(json.loads(calls[0].args[2])["messages"][1]["content"])
        self.assertEqual(first, {"c2": {"ref_ms": 31, "test_ms": 95, "failures": 0},
                                 "c1": None, "can_probe": True})
        self.assertIsNotNone(d.trial(high, low, model, 1)["error"])
        response.status = 503
        self.assertEqual(d.trial(high, low, model, 1)["answer"], "unknown")

    def test_verify_reports_and_failed_model_exit(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp) / "report.json"
            for budget in ("0", "1"):
                self.assertEqual(d.main(["--verify", "--budget", budget, "--out", str(path)]), 0)
                self.assertEqual(len(read(path)["synthetic"]["holdout"]["fixed"]["rows"]), 9)
            with patch.object(d, "local_model", return_value=lambda *_: "invalid"):
                self.assertEqual(d.main(["--model", "unavailable", "--verify"]), 1)


class CustomCasesTests(unittest.TestCase):
    row = {"c2": {"ref_ms": 35, "test_ms": 100, "failures": 0},
           "c1": {"ref_ms": 33, "test_ms": 36, "failures": 0}, "expected": "queue"}

    def test_custom_scores_are_independent_and_student_only_sees_pairs(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            cases = Path(tmp) / "private-name.json"
            report = Path(tmp) / "report.json"
            save(cases, [self.row])
            args = ["--cases", str(cases), "--verify", "--out", str(report)]
            with patch("practice.diagnose_starter.decide", side_effect=["probe", "delay"]) as decide:
                self.assertEqual(d.main(args), 0)
                decide.assert_not_called()
                self.assertNotIn("student", read(report)["synthetic"]["custom"])
                self.assertEqual(d.main([*args, "--student"]), 0)
                high, low = d.Pair(35, 100), d.Pair(33, 36)
                self.assertEqual([call.args for call in decide.call_args_list],
                                 [(high, None, True), (high, low, False)])
            scores = read(report)["synthetic"]
            self.assertEqual(list(scores), ["custom"])
            self.assertEqual(scores["custom"]["fixed"]["correct_coverage"], 1)
            self.assertEqual(scores["custom"]["student"]["wrong"], 1)
            self.assertNotIn("private-name", report.read_text())

    def test_custom_invalid_schema_nonfinite_missing_and_duplicate_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            invalid = [[], {}, [None], [{**self.row, "label": "extra"}],
                       [{**self.row, "expected": "probe"}]]
            for change in ({"failures": True}, {"failures": -1}, {"failures": 0.5},
                           {"test_ms": None}, {"test_ms": float("inf")}, {"ref_ms": -1},
                           {"ref_ms": False}, {"ref_ms": "10"}, {"id": "queue"}):
                invalid.append([{**self.row, "c2": {**self.row["c2"], **change}}])
            for data in invalid:
                with self.subTest(data=data), self.assertRaises(ValueError):
                    path.write_text(json.dumps(data))
                    d.load_cases(path)
            duplicate = json.dumps([self.row]).replace('"failures": 0', '"failures": 0, "failures": 1')
            path.write_text(duplicate)
            with self.assertRaises(ValueError):
                d.load_cases(path)
            failed = {**self.row["c2"], "test_ms": None, "failures": 24}
            save(path, [{**self.row, "c2": failed, "expected": "unknown"}])
            self.assertIsNone(d.load_cases(path)[0][0].difference())

    def test_budget_and_protect_case_file(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp) / "cases.json"
            save(path, [self.row])
            args = ["--cases", str(path), "--student", "--verify", "--budget", "0"]
            with patch("practice.diagnose_starter.decide", return_value="probe"):
                self.assertEqual(d.main(args), 1)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                d.main([*args, "--out", str(path)])
            self.assertEqual(read(path), [self.row])
