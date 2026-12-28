"""The cancellation exercise and its independent set-difference oracle."""
import unittest

from practice.lease_check import exhaustive, judge, oracle, random_case, samples
from practice.lease_solution import reclaim


class LeasePracticeTests(unittest.TestCase):
    def test_examples_and_invalid_inputs(self):
        for label, args, expected in samples():
            with self.subTest(label=label):
                self.assertEqual(judge(reclaim, args, expected), "")
                if expected is not ValueError:
                    self.assertEqual(oracle(*args), expected)

    def test_two_pages_and_all_ordered_event_prefixes(self):
        sizes = [0] * 4
        seen = set()
        for args, expected in exhaustive():
            pages, requests, reads, events = args
            self.assertEqual(pages, 2)
            seen.add((requests["A"], requests["B"], reads["X"], tuple(events)))
            sizes[len(events)] += 1
            self.assertEqual(judge(reclaim, args, expected), "")
        self.assertEqual(sizes, [125, 375, 750, 750])
        self.assertEqual(len(seen), 2000)

    def test_random_releases_are_disjoint(self):
        for seed in range(1504, 2004):
            args, expected = random_case(seed)
            self.assertEqual(judge(reclaim, args, expected), "", seed)
            released = [p for step in expected for p in step]
            self.assertEqual(len(set(released)), len(released))

    def test_sparse_pages_and_two_owners_of_the_same_table(self):
        # Same object, two independent references. The pool need not be dense.
        pages = 10**18
        tables = {"Z": (pages - 1, 4)}
        events = [("finish", "Z"), ("cancel", "Z")]
        self.assertEqual(reclaim(pages, tables, tables, events), [(), (4, pages - 1)])
        self.assertEqual(tables, {"Z": (pages - 1, 4)})

    def test_invalid_shapes_and_repeated_events(self):
        for args in [
            (-1, {}, {}, []),
            (1.0, {}, {}, []),
            (2, {"A": ([],)}, {}, []),
            (2, {}, {"X": (0, 0)}, []),
            (1, {"": ()}, {}, []),
            (1, {}, {}, [None]),
            (1, {}, {"X": ()}, [([], "X")]),
            (1, {"A": (0,)}, {"A": (0,)}, [("cancel", "A")] * 2),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                reclaim(*args)

    def test_checker_rejects_early_late_and_repeated_returns(self):
        _, args, expected = samples()[0]
        for faulty in [
            [(1,), (), (0, 2)],         # released at cancel, while X still reads
            [(), (), (0, 1, 2)],        # delayed release despite correct final set
            [(), (1,), (0, 1, 2)],      # reports all free pages at every step
            [(), (1,), (2, 0)],         # acquisition order, not ascending order
            [(), (True,), (0, 2)],      # equal under Python's loose comparison
            [(), [1], (0, 2)],
        ]:
            with self.subTest(faulty=faulty):
                self.assertIn("期望", judge(lambda *inputs: faulty, args, expected))

    def test_checker_detects_mutation_on_success_and_failure(self):
        def changed(pages, requests, reads, events):
            result = reclaim(pages, requests, reads, events)
            requests["A"] = (False, 1)
            return result

        def removed(pages, requests, reads, events):
            events.pop()
            raise ValueError

        _, args, expected = samples()[0]
        self.assertIn("输入被改动", judge(changed, args, expected))
        invalid = (3, {}, {}, [("finish", "X")])
        self.assertIn("输入被改动", judge(removed, invalid, ValueError))
        self.assertIn("应抛出", judge(lambda *inputs: ValueError, invalid, ValueError))


if __name__ == "__main__":
    unittest.main()
