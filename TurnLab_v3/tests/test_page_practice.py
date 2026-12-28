"""Check the lesson 17 planner and its independent judge with the standard library."""
import unittest

from practice.page_check import judge, random_case, samples
from practice.page_solution import plan_append


class PagePlanTests(unittest.TestCase):
    def test_fixtures(self):
        for name, args, want in samples():
            with self.subTest(name=name):
                self.assertEqual(judge(plan_append, args, want), "")

    def test_random_slot_oracle(self):
        for seed in range(1701, 2201):
            with self.subTest(seed=seed):
                self.assertEqual(judge(plan_append, *random_case(seed)), "")

    def test_large_counts_depend_on_pages_not_tokens(self):
        page = 10**18
        self.assertEqual(
            plan_append(page - 1, page, [1], [0, 2, 0], page + 1),
            ([0, 2], (1, 0, page - 1), [(0, page - 1, 1), (2, 0, page)]),
        )
        with self.assertRaises(MemoryError):
            plan_append(0, 1, [], [0], 10**18)

    def test_invalid_types_and_surplus_pages(self):
        for args in ((True, 4, [0], [1], 0), (0, True, [], [], 0),
                     (0, 4, [], [False], 1), (1, 4, [[]], [1], 0),
                     (0, 4, [0], [1], 0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                plan_append(*args)

    def test_judge_rejects_mutation_and_bools(self):
        def destructive(length, page, table, refs, append):
            refs[0] = 1
            raise MemoryError

        self.assertIn("输入被改动", judge(destructive, (0, 4, [], [0], 5), MemoryError))
        self.assertIn("期望", judge(lambda *args: ([False], None, []),
                                    (1, 4, [0], [1], 0), ([0], None, [])))

    def test_page_boundary_and_shared_tail(self):
        table = list(range(16))
        refs = [1] * 15 + [2, 0]
        self.assertEqual(plan_append(512, 32, table, refs, 1),
                         (table + [16], None, [(16, 0, 1)]))
        self.assertEqual(plan_append(511, 32, table, refs, 1),
                         (table[:-1] + [16], (15, 16, 31), [(16, 31, 1)]))


if __name__ == "__main__":
    unittest.main()
