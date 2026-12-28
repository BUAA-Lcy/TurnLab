"""Cross-check the lesson 11 rotations, including mistakes that preserve lengths."""
import math
from types import SimpleNamespace
import unittest

import numpy as np

from practice import tensor_check as judge
from practice.tensor_solution import masked_mha, rope


def rejected_groups(candidate):
    target = SimpleNamespace(masked_mha=masked_mha, rope=candidate)
    failed = set()
    for name, check in judge.exercise(target)["rope"]:
        try:
            check()
        except AssertionError:
            failed.add(name)
    return failed


class RotationTests(unittest.TestCase):
    def test_reference_and_grading(self):
        groups = judge.exercise(SimpleNamespace(masked_mha=masked_mha, rope=rope))
        self.assertEqual([len(groups[key]) for key in ("mha", "rope")], [8, 8])
        self.assertFalse(rejected_groups(rope))

    def test_two_unit_vectors_at_position_one(self):
        x = np.array([[[[1, 0, 0, 1]]]], dtype=np.float16)
        y = judge.checked(rope, x, np.int64(1), np.float32(16))
        np.testing.assert_allclose(y[0, 0, 0], [math.cos(1), math.sin(1),
                                               -math.sin(.25), math.cos(.25)], atol=1e-7)

    def test_invalid_parameters_raise_value_error(self):
        x = np.ones((1, 1, 1, 2), dtype=np.float32)
        for offset in (-1, True, np.bool_(False), 1.0, np.float64(.5), None, np.timedelta64(1, "s")):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                judge.checked(rope, x, offset)
        for base in (0, -1, math.nan, math.inf, False, np.bool_(True), "16", None,
                     1j, [16], np.array([16]), np.timedelta64(1, "s")):
            with self.subTest(base=base), self.assertRaises(ValueError):
                judge.checked(rope, x, 0, base)

    def test_partial_implementations_fail(self):
        def reset_if(condition):
            def candidate(x, offset=0, base=10000.):
                return rope(x, 0 if condition(x) else offset, base)
            return candidate

        for name, fn in (
            ("单步从零编号", reset_if(lambda x: x.shape[2] == 1)),
            ("单批次从零编号", reset_if(lambda x: x.shape[0] == 1)),
            ("半精度漏转", lambda x, offset=0, base=10000.: x.astype(np.float32)
             if x.dtype == np.float16 else rope(x, offset, base)),
            ("偏移量取整", lambda x, offset=0, base=10000.: rope(x, int(offset), base)),
            ("接受空维", lambda x, offset=0, base=10000.: x.copy()
             if 0 in x.shape else rope(x, offset, base)),
            ("接受布尔基数", lambda x, offset=0, base=10000.:
             rope(x, offset, 1 if base is True else base)),
        ):
            with self.subTest(name=name):
                self.assertTrue(rejected_groups(fn))

    def test_invariants_alone_miss_direction_and_frequency(self):
        def clockwise(x, offset=0, base=10000.):
            reflected = x.copy()
            reflected[..., 1::2] *= -1
            y = rope(reflected, offset, base)
            y[..., 1::2] *= -1
            return y

        def same_frequency(x, offset=0, base=10000.):
            # Validate all arguments as usual, then discard the requested frequency.
            rope(x, offset, base)
            return rope(x, offset, 1.)

        for fn in (clockwise, same_frequency):
            with self.subTest(mistake=fn.__name__):
                failed = rejected_groups(fn)
                self.assertTrue(failed)
                self.assertNotIn("旋转保持范数", failed)
                self.assertNotIn("同时平移后点积不变", failed)


if __name__ == "__main__":
    unittest.main()
