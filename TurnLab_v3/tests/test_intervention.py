"""Cross-check each single intervention against the original paired experiment."""
from copy import deepcopy
from pathlib import Path
import unittest

from turnlab.common import read
from turnlab.intervention import SEEDS, _first, build, verify
from turnlab.online import EMA
from turnlab.sim import Config, Task, simulate, workload


class InterventionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(__file__).resolve().parents[1] / "examples"
        cls.data = read(folder / "intervention.json")
        cls.dispatch = {r["seed"]: r for r in read(folder / "dispatch.json")["records"]}
        cls.retention = {r["seed"]: r for r in read(folder / "retention.json")["records"]}

    def test_default_seed_order_and_full_replay(self):
        self.assertEqual(SEEDS, (101, 108))
        self.assertEqual(build(), self.data)
        self.assertTrue(verify(self.data, seeds=SEEDS))

    def test_all_trials_reconstructed_from_dispatch_and_sparse_updates(self):
        for record in self.data["records"]:
            seed = record["seed"]
            base = self.dispatch[seed]
            self.assertEqual(record["baseline"], self.retention[seed]["whole"]["ontime"])
            admissions = [(j, c[0]) for j, c in enumerate(base["whole"], 1) if c[1] == 1]
            old = {i: (end, hit) for i, turn, _, _, end, hit in base["whole"] if turn == 2}
            deadline = base["deadlines"]
            before = {i for i, (end, _) in old.items() if end <= deadline[i]}
            self.assertEqual(len(before), record["baseline"])
            self.assertEqual(len(record["trials"]), 96)
            for k, trial in enumerate(record["trials"], 1):
                with self.subTest(seed=seed, k=k):
                    self.assertEqual(trial["k"], k)
                    self.assertEqual((trial["step"], trial["candidate"]), admissions[k - 1])
                    applied = old.copy()
                    previous = -1
                    for key, end, hit in trial["updates"]:
                        self.assertGreater(key, previous)
                        self.assertNotEqual(old[key], (end, hit))
                        applied[key] = end, hit
                        previous = key
                    after = {i for i, (end, _) in applied.items() if end <= deadline[i]}
                    self.assertEqual(trial["ontime"], len(after))
                    self.assertEqual(trial["flips"], sorted(before ^ after))
                    first = trial["first"]
                    if not trial["cut"]:
                        self.assertIsNone(first)
                        self.assertFalse(trial["updates"])
                    if first:
                        self.assertGreater(first["step"], trial["step"])
                        self.assertEqual(first["whole"], base["whole"][first["step"] - 1])

    def test_restore_every_call_from_changed_rows(self):
        for record in self.data['records']:
            seed = record['seed']
            config = Config(seed=seed, preset='shift')
            tasks = workload(config)
            for t in record['trials']:
                restored = self.dispatch[seed]['whole'].copy()
                previous = t['step']
                for n, *replacement in t['patches']:
                    self.assertGreater(n, previous)
                    previous = n
                    self.assertNotEqual(restored[n-1], replacement)
                    restored[n-1] = replacement
                events = simulate(config, tasks, 'value_edf', trim_at=t['k'], learner=EMA(.2))['calls']
                for row, event in zip(restored, events, strict=True):
                    self.assertEqual(row[:2], [event['id'],event['turn']])
                    self.assertEqual([v/1000 for v in row[2:5]],
                                     [event[x+'_ms'] for x in ('ready', 'start', 'end')])
                    self.assertEqual(row[5], event['cached_tokens'])

    def test_101_target_59_and_countervailing_gain_for_54(self):
        rows = self.data["records"][0]["trials"]
        self.assertEqual([t["k"] for t in rows if t["flips"]], [18, 53])
        self.assertEqual((rows[17]["flips"], rows[17]["ontime"]), ([41], 44))
        trial = rows[52]
        self.assertEqual((trial["step"], trial["candidate"]), (103, 52))
        self.assertEqual(trial["cut"], dict(id=51, released=32, remaining=96))
        self.assertEqual(trial["first"], dict(step=104,
            whole=[51, 2, 7396985, 7396985, 7483925, 0],
            single=[51, 2, 7396985, 7396985, 7453205, 1536]))
        self.assertIn([59, 8421745, 0], trial["updates"])
        self.assertIn([54, 8957125, 0], trial["updates"])
        self.assertEqual((trial["flips"], trial["ontime"]), ([54, 59], 45))
        # Trimming on every admission has a different hit count and completion time.
        full = next(c for c in self.dispatch[101]["trim"] if c[:2] == [59, 2])
        self.assertEqual(full[4:], [8391025, 1536])

    def test_108_target_35_and_countervailing_gain_for_30(self):
        rows = self.data["records"][1]["trials"]
        self.assertEqual([t["k"] for t in rows if t["flips"]], [6])
        trial = rows[5]
        self.assertEqual((trial["step"], trial["candidate"]), (7, 5))
        self.assertEqual(trial["cut"], dict(id=0, released=32, remaining=96))
        self.assertEqual(trial["first"], dict(step=15,
            whole=[0, 2, 1000550, 1046397, 1120917, 0],
            single=[0, 2, 1000550, 1046397, 1090197, 1536]))
        self.assertIn([30, 6116524, 0], trial["updates"])
        self.assertIn([35, 4942644, 0], trial["updates"])
        self.assertEqual((trial["flips"], trial["ontime"]), ([30, 35], 29))
        config = Config(seed=108, preset="shift")
        calls = simulate(config, workload(config), "value_edf", learner=EMA(.2), trim_at=6)["calls"]
        self.assertEqual([c["id"] for c in calls[61:66]], [31, 24, 26, 27, 35])
        target = calls[65]
        self.assertEqual((target["ready_ms"], target["start_ms"]), (4595.534, 4852.104))

    def test_only_the_selected_attempt_may_trim_even_after_a_rejection(self):
        config = Config(count=4, blocks=3, page=1)
        tasks = [Task(i, 0, pages, 1, 1, 1, "index", 100000, True, 200000)
                 for i, pages in enumerate([3, 4, 1, 1])]
        calls = simulate(config, tasks, "lru", trim_at=3)["calls"]
        self.assertEqual(calls[1]["outcome"], "skipped")
        self.assertEqual(calls[2]["trim"], dict(id=0, released=1, remaining=2))
        self.assertEqual(calls[3]["victims"], [0])
        self.assertEqual([i for i, c in enumerate(calls) if "trim" in c], [2])
        for k in (0, 5, True, 1.0):
            with self.subTest(k=k), self.assertRaises(ValueError):
                simulate(config, tasks, "lru", trim_at=k)
        with self.assertRaises(ValueError):
            simulate(config, tasks, "lru", trim_tail=True, trim_at=1)

    def test_trimming_need_not_change_the_dispatch_or_clock(self):
        trial = self.data["records"][0]["trials"][4]
        self.assertTrue(trial["cut"])
        self.assertIsNone(trial["first"])
        self.assertFalse(trial["updates"])
        # A ready timestamp alone is not an execution change.
        a = [[1, 2, 10, 20, 50, 0], [3, 1, 40, 50, 80, 0]]
        b = [[1, 2, 12, 20, 50, 0], [4, 1, 40, 50, 80, 0]]
        self.assertEqual(_first(a, b), dict(step=2, whole=a[1], single=b[1]))

    def test_custom_seeds_and_invalid_inputs(self):
        self.assertTrue(verify(build([7])))
        for seeds in ([], [-1], [True], [101.0], [3, 3]):
            with self.subTest(seeds=seeds), self.assertRaises(ValueError):
                build(seeds)
        for archive in (None, {}, {"schema": self.data["schema"], "records": []}):
            with self.subTest(archive=archive), self.assertRaises(ValueError):
                verify(archive)
        with self.assertRaises(ValueError):
            verify(self.data, seeds=[108, 101])

    def test_stale_values_are_rejected_even_when_total_score_is_unchanged(self):
        for field in ("cut", "first", "updates", "flips", "type"):
            changed = deepcopy(self.data)
            trial = changed["records"][0]["trials"][52]
            if field == "cut":
                trial["cut"]["remaining"] -= 1
            elif field == "first":
                trial["first"]["single"][4] += 1
            elif field == "updates":
                trial["updates"].pop()
            elif field == "flips":
                trial["flips"] = []
            else:
                trial["first"]["whole"][-1] = False
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "53"):
                verify(changed)


if __name__ == "__main__":
    unittest.main()
