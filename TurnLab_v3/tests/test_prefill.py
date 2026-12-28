"""Independent checks of causal tile visits, numerical stability and decoder reuse."""
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from weakref import ref

import numpy as np

from turnlab import prefill
from turnlab.resume import Decoder, HQ, LAYERS, VOCAB


class CausalTiles(unittest.TestCase):
    def test_book_example_all_positions_and_partitions(self):
        expected = np.array([[2, 4, 1, -2], [4, 4/3, 5/3, 2], [5, 9/4, 2, 7/4],
                             [205/3, 3/4, 14/3, 23/12]])
        for p, r, c, rev in product(range(4), range(1, 5), range(1, 5), (False, True)):
            with self.subTest(prefix=p, rows=r, cols=c, reverse=rev):
                y = prefill.tiled(*prefill.example(p), p, r, c, rev)
                self.assertEqual(y.dtype, np.float32)
                np.testing.assert_allclose(y[0], expected[p:], atol=1e-6, rtol=1e-6)
        self.assertEqual(prefill.demo()['stats'], dict(tiles=4, skipped=1, visited=3, full=1,
                         partial=2, empty_rows=0, pairs=10, computed=12, max_score_elements=4))

    def test_actual_dot_products_match_cell_enumeration(self):
        # Give each query and each key a unique row label. Observe the operands
        # of the score matmul instead of trusting counters in the implementation.
        hq, hk, length, prefix, rows, cols = 6, 2, 7, 3, 4, 3
        total = length + prefix
        q = np.arange(hq*length, dtype=np.float32).reshape(hq, length, 1)
        k = np.arange(hk*total, dtype=np.float32).reshape(hk, total, 1)
        matmul = np.matmul
        for rev in (False, True):
            calls, live = [], []
            def observe(left, right):
                if live:
                    self.assertIsNone(live[-1](), 'a previous score tile is still live')
                calls.append((left[:, 0].tolist(), right[0].tolist()))
                score = matmul(left, right)
                live.append(ref(score))
                return score

            with patch.object(prefill.np, 'matmul', side_effect=observe):
                _, stats = prefill.tiled(q, k, k, prefix, rows, cols, rev, return_stats=True)
            expected = []
            full = partial = skipped = empty = pairs = computed = 0
            for h in range(hq):
                for i in range(0, length, rows):
                    query = range(i, min(i+rows, length))
                    for j in sorted(range(0, total, cols), reverse=rev):
                        keys = range(j, min(j+cols, total))
                        per_row = [sum(b <= prefix+a for b in keys) for a in query]
                        if not sum(per_row):
                            skipped += 1
                            continue
                        expected.append(([h*length+a for a in query],
                                         [(h//3)*total+b for b in keys]))
                        if min(per_row) == len(keys):
                            full += 1
                        else:
                            partial += 1
                        empty += per_row.count(0)
                        pairs += sum(per_row)
                        computed += len(query)*len(keys)
            self.assertEqual(calls, expected)
            self.assertEqual(stats, dict(tiles=len(calls)+skipped, visited=len(calls), skipped=skipped,
                                        full=full, partial=partial, empty_rows=empty, pairs=pairs,
                                        computed=computed, max_score_elements=rows*cols))

    def test_empty_rows_first_or_last_and_large_score_changes(self):
        q = np.ones((2, 5, 1), dtype=np.float32)
        q[1] = -1
        k = np.array([1000, -1200, 1400, -1600, 1800], np.float32).reshape(1, 5, 1)
        v = np.arange(5, dtype=np.float32).reshape(1, 5, 1)
        expected = np.array([[0, 0, 2, 2, 4], [0, 1, 1, 3, 3]])
        for reverse in (False, True):
            with np.errstate(all='raise'):
                out, stats = prefill.tiled(q, k, v, rows=5, cols=1, reverse=reverse, return_stats=True)
            self.assertEqual(stats['empty_rows'], 20)
            np.testing.assert_array_equal(out[:, :, 0], expected)

    def test_random_noncontiguous_grouped_heads_and_short_tails(self):
        rng = np.random.default_rng(614)
        for hkv, group, dtype in product((1, 2, 3), (1, 2, 4), (np.float16, np.float32)):
            for p, length, d in ((0, 1, 3), (0, 13, 5), (5, 7, 16), (17, 2, 9)):
                def values(heads, n):
                    a = rng.normal(size=(heads, n, d*2)).astype(dtype)[:, :, ::2]
                    a.flags.writeable = False
                    return a
                q = values(hkv*group, length)
                k, v = values(hkv, length+p), values(hkv, length+p)
                truth = prefill.reference(q, k, v, p)
                self.assertEqual(truth.dtype, np.float64)
                for rev in (False, True):
                    out, stats = prefill.tiled(q, k, v, p, 4, 3, rev, return_stats=True)
                    np.testing.assert_allclose(out, truth, atol=3e-6, rtol=3e-6)
                    self.assertEqual(stats['pairs'], len(q)*sum(range(p+1, p+length+1)))
                    self.assertLessEqual(stats['max_score_elements'], 12)

    def test_future_changes_cannot_cross_the_causal_boundary(self):
        rng = np.random.default_rng(5)
        q, k, v = [rng.normal(size=(h, 9, 8)).astype(np.float32) for h in (4, 2, 2)]
        full = prefill.tiled(q, k, v, rows=5, cols=4)
        # The boundary cuts through a key tile. Compare all suffix positions first.
        original = prefill.tiled(q[:, 3:], k, v, 3, 4, 4, True)
        np.testing.assert_allclose(original, full[:, 3:], atol=1e-6, rtol=1e-6)
        k[:, 6:] *= -11
        v[:, 6:] += 100
        edited = prefill.tiled(q[:, 3:], k, v, 3, 4, 4, True)
        np.testing.assert_array_equal(edited[:, :3], original[:, :3])
        self.assertFalse(np.allclose(edited[:, 3:], original[:, 3:]))

    def test_bad_shapes_and_inputs(self):
        q, k, v = prefill.example()
        bad = q.copy()
        bad[0, -1, 0] = np.nan
        cases = [(bad, k, v), (q[0], k, v), (q, k[:, :-1], v), (q[:, :-1], k, v),
                 (q[:, :, :-1], k, v), (q, k[:0], v[:0]), (q, k.repeat(2, 0), v.repeat(2, 0)),
                 (q[:, :0], k[:, :0], v[:, :0]), (q.astype(complex), k, v)]
        for args in cases:
            for fn in (prefill.tiled, prefill.reference):
                with self.assertRaises(ValueError):
                    fn(*args)
        for cfg in (dict(prefix=True), dict(prefix=-1), dict(prefix=1), dict(rows=0), dict(cols=-1),
                    dict(rows=1.), dict(cols=False), dict(reverse='yes'), dict(return_stats=1)):
            with self.assertRaises(ValueError):
                prefill.tiled(q, k, v, **cfg)
        for p in (-1, 4, True):
            with self.assertRaises(ValueError):
                prefill.example(p)

    def test_finite_input_can_overflow_before_normalization(self):
        x = np.ones((1, 3, 2), dtype=np.float32)
        v = np.full_like(x, np.finfo(np.float32).max)
        # The normalized result fits. The FP32 running numerator does not.
        np.testing.assert_allclose(prefill.reference(x, x, v), v, rtol=1e-14)
        with np.errstate(all='ignore'):
            for cols in (1, 3):  # across tiles or within a single tile
                with self.assertRaisesRegex(ValueError, 'FP32'):
                    prefill.tiled(x, x, v, cols=cols)
            with self.assertRaisesRegex(ValueError, 'FP32'):
                prefill.tiled(v, v, x)
            huge = np.full(x.shape, np.finfo(np.float64).max)
            with self.assertRaisesRegex(ValueError, 'FP64'):
                prefill.reference(huge, huge, x)
        # A BLAS backend may return nonfinite data without setting a status flag.
        with patch.object(prefill.np, 'matmul', return_value=np.full((2, 2), np.inf, np.float32)):
            with self.assertRaisesRegex(ValueError, 'FP32'):
                prefill.tiled(x, x, x)


class DecoderComparison(unittest.TestCase):
    def test_multiple_physical_pages_and_an_edited_token(self):
        model = Decoder(seed=23)
        ids = tuple(range(18))
        snapshot, _, _ = model.pause(ids[:13], page=4)
        for sequence, prefix in [(ids, 12), (ids[:5]+(41,)+ids[6:], 4), ((42,)+ids[1:], 0)]:
            for rev in (False, True):
                result = prefill.check_decoder(model, sequence, snapshot, rows=4, cols=5, reverse=rev)
                n = len(sequence)-prefix
                self.assertEqual(result['prefix'], prefix)
                self.assertEqual(result['checked_logits'], VOCAB*n)
                self.assertEqual(len(result['layers']), LAYERS)
                for layer in result['layers']:
                    self.assertEqual(layer['stats']['pairs'], HQ*sum(range(prefix+1, len(ids)+1)))
        with self.assertRaises(ValueError):
            prefill.check_decoder(Decoder(seed=23), ids, snapshot)

    def test_cli_verifies_full_and_resumed_sequences(self):
        command = [sys.executable, '-B', '-m', 'turnlab.prefill', '--prefix', '2', '--rows', '2',
                   '--cols', '2', '--reverse', '--verify', '--json']
        proc = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                              check=True, text=True, capture_output=True)
        report = json.loads(proc.stdout)
        np.testing.assert_allclose(report['first'], [5, 205/3], rtol=1e-6)
        self.assertEqual(report['stats']['pairs'], 7)
        check = report['verify']
        self.assertEqual(check['examples'], 128)
        self.assertEqual([(x['prefix'], x['length'], x['reverse']) for x in check['decoder']],
                         [(0, 9, False), (0, 9, True), (4, 5, False), (4, 5, True)])
        self.assertTrue(all(x['passed'] for x in check['decoder']))


if __name__ == '__main__':
    unittest.main()
