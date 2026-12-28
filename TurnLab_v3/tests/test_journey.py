"""Cross-check the two-request exercise against analytical cases and the decoder."""
from copy import deepcopy
from itertools import product
import math
from pathlib import Path
import unittest
from unittest.mock import patch

from turnlab.common import read
from turnlab.journey import build, verify
from turnlab.resume import Decoder


class JourneyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = build()
        cls.cases = {(c["blocks"], c["gap_ms"], c["valid"], c["trim"]): c
                     for c in cls.data["cases"]}

    def test_archive_replays(self):
        archived = read(Path(__file__).resolve().parents[1] / "examples/journey.json")
        self.assertTrue(verify(archived))

    def test_snapshots_and_prompts(self):
        model = Decoder(seed=7)
        self.assertEqual(self.data["bytes_per_token"], 256)
        self.assertEqual(self.data["page"], 4)
        for row, size, pages in zip(self.data["inputs"], (13, 8), (4, 2), strict=True):
            output = model.full(row["prompt"]).logits.argmax()
            self.assertEqual(row["output"], int(output))
            self.assertEqual(len(row["prompt"]) + 1, size)
            self.assertEqual(row["valid_bytes"], size * 256)
            self.assertEqual(row["k_bytes"], pages * 4 * 128)
            self.assertEqual(row["v_bytes"], pages * 4 * 128)
            self.assertEqual(row["kv_bytes"], pages * 4 * 256)
            self.assertEqual(row["table_bytes"], 2 * pages * 4)
            self.assertEqual(len(row["tables"]), 2)
            for table in row["tables"]:
                self.assertEqual(sorted(table), list(range(pages)))

    def test_online_attention_in_four_blocks(self):
        example = self.data["inputs"][0]["attention"]
        scores, values = example["scores"], example["values"]
        self.assertEqual((len(scores), len(values)), (13, 13))
        m, z, acc = -math.inf, 0., 0.
        for start in range(0, 13, 4):
            s = scores[start:start+4]
            v = values[start:start+4]
            new = max(m, max(s))
            alpha = math.exp(m - new)
            weights = [math.exp(x - new) for x in s]
            z = alpha * z + sum(weights)
            acc = alpha * acc + sum(w * x for w, x in zip(weights, v, strict=True))
            m = new
        self.assertAlmostEqual(acc / z, example["output"], places=12)

    def test_complete_grid_and_admission(self):
        expected = set(product((2, 3, 4, 5), (2, 8, 9), (True, False), (False, True)))
        self.assertEqual(set(self.cases), expected)
        self.assertEqual(len(self.data["cases"]), 48)
        for (blocks, gap, valid, trim), case in self.cases.items():
            with self.subTest(blocks=blocks, gap=gap, valid=valid, trim=trim):
                calls = case["calls"]
                self.assertEqual(len(calls), 4)
                self.assertEqual([c["end_ms"] for c in calls[:2]], [5, 8.75])
                self.assertTrue(all(0 <= c["pool_after"] <= blocks for c in calls))
                self.assertEqual(calls[-1]["pool_after"], 0)
                second = {c["id"]: c for c in calls if c["turn"] == 2}
                # 甲需三页，乙需两页。容量仅两页时甲从未入池。
                kept = blocks - 2 if trim else (3 if blocks == 5 else 0)
                hit = kept * 4 if valid else 0
                self.assertEqual(second[0]["ready_ms"], 5 + gap)
                self.assertEqual(second[1]["ready_ms"], 13.75)
                self.assertEqual([c["hit"] for c in case["checks"]], [hit, 8])
                for check, task, n in zip(case["checks"], case["tasks"], (15, 10), strict=True):
                    self.assertEqual(task["id"], check["id"])
                    self.assertEqual(check["hit"], task["saved_tokens"])
                    self.assertEqual(second[task["id"]]["prefill"], n - check["hit"])
                    self.assertTrue(check["passed"])
                    self.assertTrue(0 <= check["max_abs"] < 3e-5)
                if not valid:
                    self.assertEqual(second[0]["outcome"], "invalid")

    def test_one_trim_changes_both_deadlines(self):
        whole, trim = [self.cases[4, 8, True, t] for t in (False, True)]
        self.assertEqual(whole["calls"][1]["victims"], [0])
        self.assertEqual(trim["calls"][1]["trim"], {"id": 0, "released": 1, "remaining": 2})
        self.assertEqual([t["finish_ms"] for t in whole["tasks"]], [18.75, 21.25])
        self.assertEqual([t["finish_ms"] for t in trim["tasks"]], [16.75, 19.25])
        self.assertEqual([t["ontime"] for t in whole["tasks"]], [False, False])
        self.assertEqual([t["ontime"] for t in trim["tasks"]], [True, True])

    def test_nonpreemption_and_late_return(self):
        early = self.cases[3, 2, True, False]["calls"]
        self.assertEqual(early[2]["ready_ms"], 7)
        self.assertEqual(early[2]["start_ms"], 8.75)
        self.assertEqual(early[2]["outcome"], "evicted")
        late = self.cases[5, 9, True, True]["calls"]
        self.assertEqual([c["id"] for c in late], [0, 1, 1, 0])
        self.assertEqual(late[3]["ready_ms"], 14)
        self.assertEqual(late[3]["start_ms"], 16.25)

    def test_corrupt_suffix_and_logits_fail(self):
        resume = Decoder.resume
        for field in ("k", "v", "logits"):
            def corrupted(*args, **kwargs):
                trace = resume(*args, **kwargs)
                getattr(trace, field).flat[0] += 0.1
                return trace
            with self.subTest(field=field), patch.object(Decoder, "resume", corrupted):
                with self.assertRaisesRegex(ValueError, "恢复结果"):
                    build()

    def test_tolerance_applies_only_to_decoder_numbers(self):
        other = deepcopy(self.data)
        other["inputs"][0]["attention"]["output"] += 1e-6
        other["cases"][0]["checks"][1]["max_abs"] += 1e-6
        with patch("turnlab.journey.build", return_value=self.data):
            self.assertTrue(verify(other))
            case = other["cases"][0]
            sample = other["inputs"][0]["attention"]
            for row, key, bad in ((case["checks"][0], "max_abs", -1e-9),
                                  (case["checks"][0], "max_abs", math.nan),
                                  (case["checks"][0], "passed", 1),
                                  (case["calls"][0], "end_ms", 5.0000001),
                                  (case["tasks"][0], "saved_tokens", 4),
                                  (sample, "output", 1), (sample, "values", 0),
                                  (sample, "scores", [0.] * 13)):
                with self.subTest(field=key), patch.dict(row, {key: bad}):
                    with self.assertRaisesRegex(ValueError, key):
                        verify(other)
            other["cases"].pop()
            with self.assertRaisesRegex(ValueError, "cases"):
                verify(other)


if __name__ == "__main__":
    unittest.main()
