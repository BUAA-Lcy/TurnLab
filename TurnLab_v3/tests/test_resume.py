"""Regression tests for prefix reuse with two actual causal attention layers."""
import unittest

import numpy as np

from turnlab.resume import ATOL, RTOL, Decoder, common_length, parser, run


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.model = Decoder(seed=19)
        self.old = tuple(range(18))
        self.snapshot, _, _ = self.model.pause(self.old, page=4)

    def assert_same(self, seq, expected):
        full = self.model.full(seq)
        resumed = self.model.resume(seq, self.snapshot)
        self.assertEqual(resumed.start, expected)
        np.testing.assert_allclose(full.logits, resumed.logits, atol=ATOL, rtol=RTOL)
        for orig, inc in ((full.k, resumed.k), (full.v, resumed.v)):
            np.testing.assert_allclose(orig[:, :, expected:], inc, atol=ATOL, rtol=RTOL)

    def test_append_and_edit_each_position(self):
        seq = self.old + (31, 32, 33)
        self.assert_same(seq, 16)
        for i in range(len(self.old)):
            changed = list(seq)
            changed[i] = 40
            with self.subTest(position=i):
                self.assert_same(changed, i // 4 * 4)

    def test_empty_suffix_still_computes_last_logits(self):
        # No logits stored in Snapshot. At least one token must be processed.
        for n, reused in ((1, 0), (4, 0), (5, 4), (12, 8), (17, 16), (18, 16)):
            with self.subTest(length=n):
                self.assert_same(self.old[:n], reused)

    def test_causal_and_contextual(self):
        first = self.model.full(self.old)
        longer = self.model.full(self.old + (27, 28))
        different = self.model.full((23,) + self.old[1:])
        # A future input cannot affect already-written K and V in either layer.
        np.testing.assert_array_equal(first.k, longer.k[:, :, :len(self.old)])
        np.testing.assert_array_equal(first.v, longer.v[:, :, :len(self.old)])
        # At later positions layer one's input embedding is unchanged.
        np.testing.assert_array_equal(first.k[0, :, 1:], different.k[0, :, 1:])
        # Layer two has already received contextual states.
        self.assertFalse(np.allclose(first.k[1, :, 1:], different.k[1, :, 1:]))

    def test_reuse_guards(self):
        with self.assertRaises(ValueError):
            Decoder(seed=19).resume(self.old, self.snapshot)
        for n in (-1, 1, 20):
            with self.assertRaises(ValueError):
                self.model.resume(self.old, self.snapshot, require_tokens=n)
        with self.assertRaises(ValueError):
            self.model.resume((9,) + self.old, self.snapshot, require_tokens=4)
        first = self.snapshot.layers[0]
        with self.assertRaises(ValueError):
            first.v[0] = 1

    def test_ids_and_prefix(self):
        self.assertEqual(common_length([], []), 0)
        self.assertEqual(common_length([1, 2, 3], [1, 2, 4]), 2)
        for bad in [[], [3, -1], [3, 64], [1.25]]:
            with self.assertRaises(ValueError):
                self.model.full(bad)

    def test_default_report_and_negative_control(self):
        report = run(parser().parse_args(["--repeat", "1"]))
        self.assertEqual(report["cache"]["bytes"], 10240)
        self.assertEqual(report["cache"]["table_bytes"], 40)
        self.assertTrue(report["stale_rejected"])
        self.assertGreater(report["stale_logits_error"], 1e-3)
        self.assertEqual([(r["reused_tokens"], r["recomputed_tokens"])
                          for r in report["cases"]], [(32, 14), (8, 38)])
        self.assertTrue(all(r["passed"] for r in report["cases"]))

    def test_edited_tail_requires_no_extra_rejection(self):
        report = run(parser().parse_args(["--change-at", "36", "--repeat", "1"]))
        self.assertIsNone(report["stale_rejected"])
        self.assertIsNone(report["stale_logits_error"])
        self.assertEqual(report["cases"][1]["reused_tokens"], 32)
        self.assertTrue(report["cases"][1]["passed"])


if __name__ == "__main__":
    unittest.main()

