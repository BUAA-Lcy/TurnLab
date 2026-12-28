"""Independent checks for the three business questions in the self-study book §24.2."""
from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from practice import book_check as check, book_solution as solution


class BookPracticeTests(TestCase):
    def test_public_examples_and_boundaries(self):
        for key, cases in check.samples().items():
            fn = getattr(solution, check.NAMES[key])
            for title, args, want in cases:
                with self.subTest(task=key, case=title):
                    self.assertEqual(check.judge(fn, args, want), "")

    def test_small_independent_oracles(self):
        for key, name in check.NAMES.items():
            for seed in range(500):
                self.assertEqual(check.judge(getattr(solution, name), *check.random_case(key, seed)),
                                 "", (key, seed))

    def test_result_type_and_greedy_counterexample(self):
        bids = [(1, 2, 1, 50, 10), (1, 3, 1, 80, 9), (2, 2, 1, 90, 9)]
        self.assertEqual(solution.accept(bids, 1, 50), [0])
        self.assertEqual(solution.accept(bids, 1, 51), [1, 2])
        for answer in ([False], (0,), [1, 2]):
            self.assertIn("期望", check.judge(lambda: answer, (), [0]))

    def test_only_one_task_and_hints(self):
        out = StringIO()
        with redirect_stdout(out), patch("sys.argv", ["book_check", "--task", "B", "--hint", "1"]):
            self.assertEqual(check.main(), 0)
        self.assertIn(check.HINTS["B"][0], out.getvalue())
        self.assertNotIn("audit", out.getvalue())
        out = StringIO()
        with redirect_stdout(out), patch("sys.argv", ["book_check", "--solution", "--task", "C",
                                                       "--seed", "3", "--trials", "1"]):
            self.assertEqual(check.main(), 0)
        self.assertIn("C replay", out.getvalue())
        self.assertIn("随机对照 1/1", out.getvalue())

    def test_unanswered_task_does_not_pass(self):
        with patch("practice.book_starter.audit", side_effect=NotImplementedError), \
                redirect_stdout(StringIO()), patch("sys.argv", ["book_check", "--task", "A"]):
            self.assertEqual(check.main(), 1)
