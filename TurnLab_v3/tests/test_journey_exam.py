"""Recompute the twelve numeric blanks without using any other blank as an input."""
from itertools import product
import json
import math
from pathlib import Path
import re
import unittest

from turnlab.sim import Config, Task, simulate


COURSE = Path(__file__).resolve().parents[1] / "course"
EXAM = json.loads((COURSE / "journey_exam.json").read_text(encoding="utf-8"))
ITEMS = [item for group in EXAM["groups"] for item in group["items"]]
SCORES = [math.log(x) for x in (3, 6, 24, 3)]
VALUES = [-2, 8, 7, -4]
PAGE = 8
TABLE = [5, 1, 7, 3]
HISTORY = list(range(26))


def reusable_tokens(new):
    """Try complete pages in order, leaving the new final position uncomputed."""
    kept = 0
    for stop in range(PAGE, len(new), PAGE):
        if HISTORY[kept:stop] != new[kept:stop]:
            break
        kept = stop
    return kept


def replay(trim):
    """Replay both rounds in the project simulator, using its integer µs clock."""
    cfg = Config(count=2, page=8, blocks=5, start_us=1500,
                 us_per_prompt=125, us_per_output=750)
    # Four generated tokens in each first round reproduce the given 8 ms and
    # 15 ms finish times. The older prefix is the only eviction candidate.
    tasks = [
        Task(0, 0, 32, 4, 4, 2, "index", 9000, True, 22500),
        Task(1, 0, 24, 4, 4, 2, "index", 4000, True, 28000),
    ]
    calls = simulate(cfg, tasks, "lru", trim_tail=trim)["calls"]
    return {(call["id"], call["turn"]): call for call in calls}


class JourneyExam(unittest.TestCase):
    def check_answer(self, number, expected):
        item = ITEMS[number - 1]
        self.assertEqual(item["id"], f"e{number:02d}")
        # The learner's tolerance must not hide a mistake in the answer key.
        self.assertAlmostEqual(item["answer"], expected, places=12)
        if float(expected).is_integer():
            self.assertEqual(item["tolerance"], 0)
        else:
            self.assertGreater(item["tolerance"], 0)

    def test_exam_structure_and_review_destinations(self):
        self.assertEqual(EXAM["minutes"], 25)
        self.assertEqual([len(g["items"]) for g in EXAM["groups"]], [4, 4, 4])
        for group in EXAM["groups"]:
            self.assertTrue(group["title"].strip() and group["given"].strip())
        for item in ITEMS:
            with self.subTest(question=item["id"]):
                for field in ("prompt", "unit", "solution"):
                    self.assertTrue(item[field].strip())
                for field in ("answer", "tolerance"):
                    self.assertIn(type(item[field]), (int, float))
                    self.assertTrue(math.isfinite(item[field]))
                anchor = re.fullmatch(r"c(\d{2})s([1-9]\d*)", item["ref"])
                self.assertIsNotNone(anchor)
                lesson = (COURSE / f"{anchor[1]}.md").read_text(encoding="utf-8")
                body = lesson.split("## 本课小结", 1)[0]
                self.assertLessEqual(int(anchor[2]), len(re.findall(r"^## ", body, re.M)))

    def test_e01_weight_sum(self):
        first = SCORES[:2]
        self.check_answer(1, sum(math.exp(s - max(first)) for s in first))

    def test_e02_weighted_values(self):
        base = max(SCORES[:2])
        self.check_answer(2, sum(v * math.exp(s - base)
                                 for v, s in zip(VALUES, SCORES[:2])))

    def test_e03_change_of_basis(self):
        # Re-evaluate an old position in both frames and divide its weights.
        old = math.exp(SCORES[0] - max(SCORES[:2]))
        new = math.exp(SCORES[0] - max(SCORES))
        self.check_answer(3, new / old)

    def test_e04_output_against_unblocked_attention(self):
        # Direct exponentiation is safe for the small scores in this exercise.
        weights = [math.exp(s) for s in SCORES]
        direct = sum(w * v for w, v in zip(weights, VALUES)) / sum(weights)
        self.check_answer(4, direct)

    def test_e05_allocated_payload(self):
        pages = {position // PAGE for position in range(len(HISTORY))}
        self.assertEqual(len(pages), len(TABLE))
        layers, arrays, heads, dim, width = 3, 2, 3, 16, 2
        total = layers * arrays * len(pages) * heads * PAGE * dim * width
        self.check_answer(5, total)

    def test_e06_physical_byte_offset(self):
        logical, slot = divmod(19, PAGE)
        target = TABLE[logical], 1, slot, 6
        # Enumerate the dense storage order independently of the row formula.
        layout = product(range(max(TABLE) + 1), range(3), range(PAGE), range(16))
        index = next(i for i, address in enumerate(layout) if address == target)
        self.check_answer(6, 2 * index)

    def test_e07_edited_history(self):
        edited = HISTORY.copy()
        edited[15] = 100
        self.check_answer(7, len(edited) - reusable_tokens(edited))

    def test_e08_truncated_history_requires_final_position(self):
        self.check_answer(8, reusable_tokens(HISTORY[:-2]))

    def test_e09_tool_completion_gap(self):
        calls = replay(trim=True)
        self.assertEqual([calls[k, 1]["end_ms"] for k in (0, 1)], [8, 15])
        self.check_answer(9, calls[1, 2]["ready_ms"] - calls[0, 2]["ready_ms"])

    def test_e10_prefill_after_trimming(self):
        calls = replay(trim=True)
        self.assertEqual(calls[1, 1]["trim"]["id"], 0)
        self.check_answer(10, calls[0, 2]["prefill"])

    def test_e11_wait_for_second_round_only(self):
        call = replay(trim=True)[1, 2]
        self.check_answer(11, call["start_ms"] - call["ready_ms"])

    def test_e12_inclusive_deadlines(self):
        trimmed = replay(trim=True)
        whole = replay(trim=False)
        deadlines = (22.5, 28)
        self.assertEqual(trimmed[0, 2]["end_ms"], deadlines[0])
        self.assertEqual(whole[1, 2]["end_ms"], deadlines[1])

        def on_time(calls):
            return sum(calls[key, 2]["end_ms"] <= limit
                       for key, limit in enumerate(deadlines))

        self.check_answer(12, on_time(trimmed) - on_time(whole))
