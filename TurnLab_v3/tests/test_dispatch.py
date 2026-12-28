"""Independent checks for EDF dispatch times and the paired deadline examples."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import unittest

from turnlab.common import read
from turnlab.dispatch import audit_calls, build, verify, verify_retention
from turnlab.sim import Config, Task


class DispatchArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(__file__).resolve().parents[1] / "examples"
        cls.archive = read(base / "dispatch.json")
        cls.retention = read(base / "retention.json")

    def test_complete_paired_replay(self):
        self.assertEqual(build(), self.archive)
        self.assertTrue(verify_retention(self.archive, self.retention))
        self.assertEqual(self.archive["fields"], ["id", "turn", "ready", "start", "end", "hit"])
        records = self.archive["records"]
        self.assertEqual([r["seed"] for r in records], list(range(101, 133)))
        flips = []
        for r in records:
            self.assertEqual((len(r["deadlines"]), len(r["whole"]), len(r["trim"])), (96, 192, 192))
            success = [{i for i, turn, _, _, end, _ in r[mode]
                        if turn == 2 and end <= r["deadlines"][i]} for mode in ("whole", "trim")]
            flips.append((len(success[1] - success[0]), len(success[0] - success[1])))
        self.assertEqual(tuple(map(sum, zip(*flips))), (86, 8))

    def test_paired_identity_and_slack_for_every_task(self):
        # Work with integer microseconds. A positive time difference is a delay.
        checked = 0
        for record in self.archive["records"]:
            calls = [{(r[0], r[1]): r for r in record[key]} for key in ("whole", "trim")]
            for task, deadline in enumerate(record["deadlines"]):
                p, q = (c[task, 1] for c in calls)
                a, b = (c[task, 2] for c in calls)
                self.assertEqual(p[2], q[2])
                self.assertEqual(p[4] - p[3], q[4] - q[3])
                self.assertEqual(a[2] - p[4], b[2] - q[4])
                def wait(c):
                    return c[3] - c[2]
                extra = wait(q) - wait(p) + wait(b) - wait(a)
                saved = (b[5] - a[5]) * self.retention["config"]["us_per_prompt"]
                self.assertEqual(b[4] - a[4], extra - saved)
                self.assertEqual(b[4] > deadline, extra > saved + deadline - a[4])
                checked += 1
        self.assertEqual(checked, 3072)

    def test_101_task_59_shorter_call_but_later_ready(self):
        r = self.archive["records"][0]
        self.assertEqual(r["deadlines"][59], 8_329_265)
        self.assertEqual(r["whole"][114], [59, 2, 8_146_364, 8_162_325, 8_294_285, 0])
        self.assertEqual(r["trim"][117], [59, 2, 8_245_704, 8_289_785, 8_391_025, 1536])
        # 工具时长相同，但首轮完成时刻不同，不能沿用另一组的就绪时刻。
        self.assertEqual(r["whole"][114][2] - r["whole"][111][4], 127_019)
        self.assertEqual(r["trim"][117][2] - r["trim"][112][4], 127_019)
        self.assertEqual(r["trim"][117][4] - r["deadlines"][59], 61_760)

    def test_108_task_35_identical_ready_and_hit_but_different_queue(self):
        r = self.archive["records"][7]
        self.assertEqual(r["seed"], 108)
        self.assertEqual(r["whole"][62], [35, 2, 4_595_534, 4_610_684, 4_701_224, 0])
        self.assertEqual(r["trim"][65], [35, 2, 4_595_534, 4_852_104, 4_942_644, 0])
        self.assertEqual(r["trim"][65][4] - r["deadlines"][35], 1893)

    def test_bad_schema_seed_deadline_and_hit(self):
        for field in ("schema", "seed", "deadline", "hit"):
            d = deepcopy(self.archive)
            row = d["records"][0]
            if field == "schema":
                d["fields"].reverse()
            elif field == "seed":
                row["seed"] = 101.0
            elif field == "deadline":
                row["deadlines"][59] += 1
            else:
                row["whole"][114][-1] = False
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(d)

    def test_legal_times_alone_do_not_prove_eviction_policy(self):
        d = deepcopy(self.archive)
        # 借用另一策略的完整轨迹，仍满足 EDF 和时钟约束。
        d["records"][0]["whole"] = d["records"][0]["trim"]
        with self.assertRaisesRegex(ValueError, "重放"):
            verify(d)

    def test_retention_counts_and_changes_are_independently_required(self):
        for field in ("trim", "changes", "positive"):
            old = deepcopy(self.retention)
            if field == "trim":
                old["records"][0]["trim"]["ontime"] += 1
            elif field == "changes":
                old["records"][7]["changes"][0]["trim"]["start_ms"] += .001
            else:
                old["effects"]["ontime_rate"]["positive"] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_retention(self.archive, old)


class DispatchBoundaryTests(unittest.TestCase):
    def setUp(self):
        # 一次调用需要 1 + 2 × 2 + 3 = 8 微秒。首轮恰在另一任务到达时结束。
        self.config = Config(count=2, page=2, start_us=1, us_per_prompt=2, us_per_output=3)
        self.tasks = [Task(0, 0, 3, 1, 1, 1, "index", 0, True, 30),
                      Task(1, 8, 3, 1, 1, 1, "scan", 5, True, 22)]
        self.calls = [[0, 1, 0, 0, 8, 0], [0, 2, 8, 8, 16, 2],
                      [1, 1, 8, 16, 24, 0], [1, 2, 29, 29, 37, 2]]

    def test_ties_zero_gap_and_necessary_idle(self):
        self.assertTrue(audit_calls(self.config, self.tasks, self.calls))
        # 同时就绪且同一截止时刻时，0 先于 1。若 1 提前一微秒就绪，则应先派发 1。
        self.tasks[1] = replace(self.tasks[1], arrival=7, budget=23)
        with self.assertRaisesRegex(ValueError, "EDF"):
            audit_calls(self.config, self.tasks, self.calls)

    def test_earlier_deadline_has_priority(self):
        self.tasks[1] = replace(self.tasks[1], budget=21)
        with self.assertRaisesRegex(ValueError, "EDF"):
            audit_calls(self.config, self.tasks, self.calls)

    def test_reject_bad_clock_gap_and_hit(self):
        for i, j, value, why in ((3, 2, 28, "就绪"), (3, 3, 28, "提前"),
                                 (1, 3, 9, "空闲"), (0, 4, 7, "执行时间"),
                                 (1, 5, 1, "命中"), (0, 5, 2, "命中")):
            calls = deepcopy(self.calls)
            calls[i][j] = value
            with self.subTest(i=i, j=j), self.assertRaisesRegex(ValueError, why):
                audit_calls(self.config, self.tasks, calls)

    def test_invalid_prefix_and_missing_last_logits(self):
        for task in (replace(self.tasks[0], valid=False),
                     replace(self.tasks[0], prefix=2, extra=0, first_output=1)):
            calls = deepcopy(self.calls)
            if task.prefix == 2:
                calls[0][4] = 6
                calls[1][2] = calls[1][3] = 6
            with self.subTest(task=task), self.assertRaisesRegex(ValueError, "命中"):
                audit_calls(self.config, [task, self.tasks[1]], calls)


if __name__ == "__main__":
    unittest.main()
