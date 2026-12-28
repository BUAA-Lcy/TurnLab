"""Tests for the event-time exercise, independent of the serving simulator."""
import unittest
from itertools import permutations

from practice.stream_check import judge, random_prefixes, samples
from practice.stream_solution import CallbackBuffer


class CallbackTests(unittest.TestCase):
    def test_public_examples(self):
        for name, lag, checks in samples():
            with self.subTest(name=name):
                self.assertEqual(judge(CallbackBuffer, lag, checks), "")

    def test_random_history_oracle(self):
        for seed in range(81, 181):
            with self.subTest(seed=seed):
                self.assertEqual(judge(CallbackBuffer, *random_prefixes(seed)), "")

    def test_permute_identical_time_groups(self):
        records = [(i, "index", 3 * i, 17) for i in range(4)]
        for order in permutations(records):
            model = CallbackBuffer(2)
            for event in order:
                self.assertEqual(model.tick(19, [event]), ([], 0, 0))
            updates, dup, late = model.tick(20)
            self.assertEqual([r[1] for r in updates], list(range(4)))
            self.assertEqual((dup, late), (0, 0))
            self.assertEqual(model.tick(80, records), ([], 4, 0))

    def test_bad_record_does_not_age_valid_history(self):
        model = CallbackBuffer(10)
        item = (3, "scan", 5, 6)
        model.tick(6, [item])
        with self.assertRaises(ValueError):
            model.tick(21, [(5, "index", 4, 14), (3, "index", 5, 6)])
        self.assertEqual(model.tick(14, [(5, "index", 4, 14)]), ([], 0, 0))
        self.assertEqual([e[1] for e in model.tick(25)[0]], [3, 5])

    def test_checker_flags_wrong_boundary(self):
        class Shifted(CallbackBuffer):
            def __init__(self, lag_ms=20):
                super().__init__(lag_ms - 1)
        self.assertTrue(judge(Shifted, *samples()[1][1:]))


if __name__ == "__main__":
    unittest.main()
