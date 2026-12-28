"""Tests for numerical invariants and physical addresses. Runs without a GPU."""
import json
import unittest

import numpy as np

from turnlab.attention import (
    ATOL, RTOL, PagedKV, benchmark, dense, inputs, online, parser, reference,
)


class AttentionTests(unittest.TestCase):
    def check(self, q, k, v, block, page):
        truth = reference(q, k, v)
        paged = PagedKV.pack(k, v, page)
        for output in [dense(q, k, v), online(q, k, v, block), paged.decode(q)]:
            self.assertTrue(np.isfinite(output).all())
            np.testing.assert_allclose(output, truth, atol=ATOL, rtol=RTOL)

    def test_mha_gqa_mqa_boundaries(self):
        for kv in (1, 2, 8):
            for length in (1, 15, 16, 17, 32, 33, 513):
                with self.subTest(kv=kv, length=length):
                    self.check(*inputs(length, 8, kv, 13, seed=length), block=7, page=16)

    def test_head_mapping(self):
        # All logits are 0. Four heads in each group obtain the group's constant.
        q, k, v = inputs(length=17)
        q.fill(0)
        v[0].fill(11)
        v[1].fill(-9)
        out = PagedKV.pack(k, v, page=4).decode(q)
        np.testing.assert_allclose(out[:4], 11)
        np.testing.assert_allclose(out[4:], -9)

    def test_max_changes_inside_sequence(self):
        # Overflows a naive exponential. Wrong rescaling also fails at the second block.
        q = np.ones((2, 1), dtype=np.float32)
        k = np.array([[[1000], [1001], [1003], [995], [-500]]], np.float32)
        v = np.array([[[2], [1], [0], [-2], [200]]], np.float32)
        with np.errstate(over="raise", invalid="raise"):
            self.check(q, k, v, block=2, page=2)
            self.check(q, k[:, ::-1], v[:, ::-1], block=1, page=3)

    def test_layout_and_lookup(self):
        q, k, v = inputs(513, 8, 2, 64)
        cache = PagedKV.pack(k, v)
        self.assertFalse(np.array_equal(cache.table, np.arange(17)))
        for i in (0, 1, 30, 31, 32, 33, 511, 512):
            a, b = cache.token(i)
            np.testing.assert_array_equal(a, k[:, i])
            np.testing.assert_array_equal(b, v[:, i])
            self.assertTrue(np.shares_memory(a, cache.k))
        with self.assertRaises(IndexError):
            cache.token(513)
        for a, b in cache.chunks():
            self.assertTrue(np.shares_memory(a, cache.k))
            self.assertTrue(np.shares_memory(b, cache.v))
        tail = cache.table[-1]
        self.assertTrue(np.isnan(cache.v[tail, :, 1:]).all())
        stats = cache.storage()
        self.assertEqual((stats["valid_bytes"], stats["allocated_bytes"],
                          stats["tail_tokens"], stats["table_bytes"]),
                         (525312, 557056, 31, 68))
        self.assertTrue(np.isfinite(cache.decode(q)).all())

    def test_permutation_invariance_does_not_prove_correct_mapping(self):
        q, k, v = inputs(8, 4, 2, 7)
        cache = PagedKV.pack(k, v, 4, shuffle=False)
        wrong = PagedKV(cache.k, cache.v, np.array([1, 0]), length=8)
        np.testing.assert_allclose(wrong.decode(q), reference(q, k, v),
                                   atol=ATOL, rtol=RTOL)
        self.assertFalse(np.array_equal(wrong.token(0)[0], k[:, 0]))
        np.testing.assert_array_equal(wrong.token(0)[0], k[:, 4])

    def test_invalid_config(self):
        q, k, v = inputs(9, 8, 2, 7)
        with self.assertRaises(ValueError):
            online(q, k, v, 0)
        with self.assertRaises(ValueError):
            dense(q[:-1], k, v)
        with self.assertRaises(ValueError):
            reference(q, k[:, :0], v[:, :0])
        with self.assertRaises(ValueError):
            PagedKV.pack(k, v, page=0)
        cache = PagedKV.pack(k, v, 5)
        with self.assertRaises(ValueError):
            PagedKV(cache.k, cache.v, np.array([1, 1]), 9)
        with self.assertRaises(ValueError):
            PagedKV(cache.k, cache.v, np.array([1, -1]), 9)

    def test_json_contract(self):
        a = parser().parse_args(["--repeat", "3"])
        report = benchmark(a)
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["score_tile_elements"],
                         {"dense": 4104, "online": 512, "paged": 256})
        self.assertEqual([m["name"] for m in report["methods"]],
                         ["dense", "online", "paged"])
        for m in report["methods"]:
            self.assertTrue(m["passed"])
            self.assertEqual(len(m["samples_ms"]), 3)
            self.assertGreaterEqual(m["p95_ms"], m["median_ms"])


if __name__ == "__main__":
    unittest.main()

