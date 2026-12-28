"""生成轨迹题。分别检查选择、容差、有效比较范围和模型调用。"""
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from practice import greedy_check as check
from practice.greedy_solution import first_diff


class GreedyTests(unittest.TestCase):
    def test_classroom_example_and_full_validation(self):
        for label, args, expected in check.fixed():
            with self.subTest(label=label):
                check.judge(first_diff, label, args, expected)
        for args in check.invalid():
            with self.subTest(args=args), self.assertRaises(ValueError):
                first_diff(*args)

    def test_tie_breaking_and_feedback_boundary(self):
        # 两个词元时，只有第二个分数严格较大才选择编号 1。
        # 如果第 0 步选择不同，第 1 步故意增大的分数不再算作同一输入上的数值误差。
        for a, b, c, d in product(range(-2, 3), repeat=4):
            i, j = int(b > a), int(d > c)
            expected = ((1, 0), None) if i == j else (None, (0, i, j))
            self.assertEqual(first_diff([[a, b], [0, 0]], [[c, d], [10, 0]], 4, 0), expected)
        with self.assertRaises(ValueError):
            first_diff([[0, 1], [0, 0]], [[1, 0], [1]])

    def test_first_and_last_steps_and_tolerance(self):
        a = [[2, 0], [0, 1], [0, 2]]
        b = [[2, 0], [.5, 1], [2, 2]]
        self.assertEqual(first_diff(a, b, 0.5, 1), ((2, 0), (2, 1, 0)))
        self.assertEqual(first_diff(a, b, 0.25, 1), ((1, 0), (2, 1, 0)))
        self.assertEqual(first_diff(a, b, 2, 0), (None, (2, 1, 0)))
        # 两侧同时溢出，仍应区分 2 与 1.9 倍的相对误差。
        self.assertEqual(first_diff([[1e308]], [[-1e308]], 0, 1.9), ((0, 0), None))
        self.assertEqual(first_diff([[1e308]], [[-1e308]], 0, 2), (None, None))

    def test_integer_oracle_and_case_diversity(self):
        seen = set()
        for seed in range(500):
            args, expected = check.random_case(seed)
            self.assertEqual(first_diff(*args), expected, seed)
            seen.add(tuple(item is None for item in expected))
        self.assertEqual(len(seen), 4)

    def test_judge_detects_bad_types_and_mutation(self):
        def overwrite(ref, other):
            ref[0][0] = 5
            return None, None

        args = ([[1]], [[1]])
        with self.assertRaisesRegex(SystemExit, "输入被改动"):
            check.judge(overwrite, "改值", args, (None, None))
        self.assertEqual(args, ([[1]], [[1]]))
        with self.assertRaisesRegex(SystemExit, "期望"):
            check.judge(lambda *_: ((False, 0), None), "编号类型", ([[0]], [[2]]), ((0, 0), None))
        with self.assertRaisesRegex(SystemExit, "作答"):
            check.judge(lambda *_: self._blank(), "未作答", args, (None, None))

    @staticmethod
    def _blank():
        raise NotImplementedError

    def test_replay_and_hints(self):
        for i, hint in enumerate(check.HINTS, 1):
            with patch("sys.argv", ["greedy_check", "--hint", str(i)]), redirect_stdout(StringIO()) as f:
                check.main()
                self.assertEqual(f.getvalue().strip(), hint)
        args = ["greedy_check", "--solution", "--seed", "711", "--trials", "1"]
        with patch("sys.argv", args), redirect_stdout(StringIO()) as f:
            check.main()
        self.assertIn("独立对照　1 例通过", f.getvalue())

    def test_two_layer_decoder(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("两层模型需要 NumPy")
        from turnlab import checkpoint
        from turnlab.resume import Decoder

        # 用临时模型重新加载。此项独立于随书训练产物。
        with TemporaryDirectory() as name:
            path = Path(name) / "model.npz"
            checkpoint.save(path, checkpoint.arrays(Decoder(7)))
            traces = []
            for weights in (None, path):
                with redirect_stdout(StringIO()) as f:
                    check.model_check(first_diff, weights)
                traces.append(f.getvalue())
            self.assertEqual(traces[0], traces[1])
            self.assertIn("共同输入 3 步", traces[0])
            self.assertIn("首次超差 (1,", traces[0])


if __name__ == "__main__":
    unittest.main()
