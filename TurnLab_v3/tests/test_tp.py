"""用逐项算式核对课文中的正确做法、三个错例和编程题判题器。仅需标准库。"""
from contextlib import redirect_stdout
from io import StringIO
import unittest

from practice import tp_check, tp_solution
from turnlab import tp


class ExampleTests(unittest.TestCase):
    def test_textbook_values(self):
        e = tp.example()
        self.assertEqual(e["z"], [[2, -1], [6, 1]])
        self.assertEqual(e["h"], [[2, 0], [6, 1]])
        self.assertEqual(e["parts"], [[[2, -4], [6, -12]], [[0, 0], [3, 4]]])
        self.assertEqual(e["y"], [[4, -5], [11, -9]])
        self.assertEqual(e["double_bias"], [[6, -6], [13, -10]])
        self.assertEqual(e["late_relu"], [[4, -1], [11, 3]])
        self.assertEqual(e["flat"], [[22, 19], [5, 3]])
        self.assertEqual(next(tp_check.fixed())[1:], (e["z"], e["u"], e["b2"]))

    def test_every_bias_including_a_coincidental_match(self):
        for bias in range(-30, 1):
            with self.subTest(bias=bias):
                e = tp.example(bias)
                p, q = 23 + bias, 27 + bias
                a, b = max(p, 0), max(q, 0)
                self.assertEqual(e["z"], [[p, -1], [q, 1]])
                self.assertEqual(e["h"], [[a, 0], [b, 1]])
                self.assertEqual(e["parts"], [[[a, -2*a], [b, -2*b]], [[0, 0], [3, 4]]])
                self.assertEqual(e["y"], [[a+2, -2*a-1], [b+5, 3-2*b]])
                self.assertEqual(e["double_bias"], [[a+4, -2*a-2], [b+7, 2-2*b]])
                self.assertEqual(e["late_relu"], [[a+2, max(-2*p, 0)-1], [b+5, max(-2*q, 0)+3]])
                self.assertEqual(e["flat"], [[a+3*b+2, -2*a+4*b-1], [5, 3]])
                # 当 H 的两个非对角元素相等时，错例三恰好给出相同答案。
                self.assertEqual(e["flat"] == e["y"], bias <= -27)

    def test_parameter_and_send_budgets(self):
        for mode, small, params, step, total in (
                ("gather", 8, 14336, 12288, 86016),
                ("reduce", 16, 11264, 16384, 114688)):
            self.assertEqual(tp.sent_bytes(mode, 2, 2, 2), small)
            self.assertEqual(tp.parameter_count(mode), params)
            sent = [sum(tp.sent_bytes(mode, 32*n, f, 32) for f in (32, 64)) * 2
                    for n in (5, 1, 1)]
            self.assertEqual(sent, [5*step, step, step])
            self.assertEqual(sum(sent), total)
        with redirect_stdout(StringIO()):
            tp.verify()

    def test_limits(self):
        for bias in (True, -21.0, -31, 1, None):
            with self.assertRaises(ValueError):
                tp.example(bias)
        for mode in ("sum", "allgather", None):
            with self.assertRaises(ValueError):
                tp.parameter_count(mode)
            with self.assertRaises(ValueError):
                tp.sent_bytes(mode, 2, 2, 2)
        for mode in ("gather", "reduce"):
            for args in ((1, 1, 2), (0, 2, 2), (1, -2, 2), (1, 2, True), (1.0, 2, 2)):
                with self.assertRaises(ValueError):
                    tp.sent_bytes(mode, *args)


class ExerciseTests(unittest.TestCase):
    def test_reference_solution(self):
        for case in tp_check.fixed():
            tp_check.judge(tp_solution.send, tp_solution.merge, *case)
        for seed in range(50):
            tp_check.random_case(tp_solution.send, tp_solution.merge, seed)

    def test_judge_checks_each_packet_and_rejects_boolean_zero(self):
        def wrong_send(z, rows):
            sent = tp_solution.send(z, rows)
            if rows is None and z[0][0] < 0:
                sent[0][0] = False
            return sent

        with self.assertRaisesRegex(SystemExit, "gather.*进程 1"):
            tp_check.judge(wrong_send, tp_solution.merge, *next(tp_check.fixed()))

    def test_judge_rejects_wrong_bias_even_when_packets_match(self):
        def wrong_merge(a, b, u, bias):
            return tp_solution.merge(a, b, u, [2*x for x in bias] if u is None else bias)

        with self.assertRaisesRegex(SystemExit, "reduce.*合并"):
            tp_check.judge(tp_solution.send, wrong_merge, *next(tp_check.fixed()))


if __name__ == "__main__":
    unittest.main()
