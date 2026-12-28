"""Numerical and isolation tests for caller-managed physical KV pages."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from turnlab.batch_model import BatchModel

try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import prefill
    from turnlab.page_pool import PagePool
    from turnlab.resume import ATOL, RTOL, Decoder, D, HKV, LAYERS, VOCAB, WIDTH


def part(name, history, table, start=0):
    return dict(name=name, start=start, tokens=history[start:], table=table, history=history)


class OptionalImport(unittest.TestCase):
    def test_can_import_without_numpy(self):
        code = "from turnlab.batch_model import BatchModel; import sys; assert 'numpy' not in sys.modules"
        subprocess.run([sys.executable, '-B', '-S', '-c', code],
                       cwd=Path(__file__).resolve().parents[1], check=True)


@unittest.skipUnless(np is not None, 'Numerical batch tests require NumPy')
class BatchModelTests(unittest.TestCase):
    def check_work(self, engine, work, seed=7):
        """Look up every output directly by page and offset, not via the engine's gather."""
        expected = Decoder(seed)
        answers = engine.step(work)
        for r in work:
            truth = expected.full(r['history'])
            self.assertEqual(answers[r['name']], int(np.argmax(truth.logits)))
            for pos in range(len(r['history'])):
                logical, offset = divmod(pos, engine.page)
                stored = engine._cache[r['table'][logical], offset]
                for plane, data in enumerate((truth.k, truth.v)):
                    np.testing.assert_allclose(stored[:, plane], data[:, :, pos], atol=ATOL, rtol=RTOL)
        return answers

    def test_mixed_rows_reordered_requests_and_recycled_page(self):
        engine = BatchModel(8, 4, seed=19, verify=True)
        a, b = (2, 5, 7, 9, 10, 11), (2, 5)
        first = [part('A', a, (5, 1)), part('B', b, (7,)), part('gone', (5, 4, 10, 12), (2,))]
        answers = self.check_work(engine, first, 19)
        # gone is cancelled. Its full page becomes a single-token page for D.
        continuation = [part('D', (43,), (2,)), part('B', b + (answers['B'],), (7,), 2),
                        part('A', a + (answers['A'], 21, 25), (5, 1, 3), 6)]
        next_answers = self.check_work(engine, continuation, 19)
        self.assertEqual(set(next_answers), {'A', 'B', 'D'})
        self.assertTrue(np.isnan(engine._cache[2, 1:]).all())
        with self.assertRaises(ValueError):
            engine.step([part('D', (43, 4, 10), (2,), 2)])
        stats = json.loads(json.dumps(engine.stats, allow_nan=False))
        self.assertEqual((stats['steps'], stats['rows'], stats['checked_rows']), (2, 17, 17))
        self.assertEqual((stats['logits'], stats['predictions']), (17*VOCAB, 6))
        self.assertEqual(stats['allocated_bytes'], 8*4*LAYERS*2*HKV*D*4)
        self.assertLess(stats['max_logits_error'], ATOL)
        self.assertLess(stats['max_kv_error'], ATOL)

    def test_two_forks_copy_a_partial_page_to_dirty_and_clean_destinations(self):
        engine = BatchModel(8, 4, verify=True)
        pool = PagePool(8, 4, copy_page=engine.copy_page)
        history = (1, 2, 3, 4, 5, 6)
        pool.ensure('A', 6)
        pool.ensure('old', 4)
        self.check_work(engine, [part('A', history, pool.table('A')),
                                 part('old', (12, 15, 18, 21), pool.table('old'))])
        original = engine._cache[:2].copy()
        pool.drop('old')
        pool.fork('A', 'B')
        pool.fork('A', 'C')
        pool.ensure('B', 8)
        pool.ensure('C', 9)
        pool.ensure('A', 7)
        pool.audit()
        self.assertEqual(pool.refs[:5], (3, 1, 1, 1, 1))
        for p in (2, 3):
            np.testing.assert_array_equal(engine._cache[p, :2], original[1, :2])
            self.assertTrue(np.isnan(engine._cache[p, 2:]).all())
        work = [part(name, history+suffix, pool.table(name), 6)
                for name, suffix in [('C', (17, 22, 20)), ('A', (11,)), ('B', (9, 13))]]
        self.check_work(engine, work)
        np.testing.assert_array_equal(engine._cache[0], original[0])
        self.assertEqual((engine.stats['copied_pages'], engine.stats['copied_slots']), (2, 4))

    def test_only_new_rows_projected_once_per_layer_without_oracle(self):
        engine = BatchModel(7, 3)
        a, b = (1, 2, 3, 4, 5), (8, 9, 10)
        engine.step([part('A', a, (4, 1)), part('B', b, (3,))])
        work = [dict(name='B', start=3, tokens=(2,), table=(3, 0)),
                dict(name='A', start=5, tokens=(11, 12, 13), table=(4, 1, 5))]
        sizes = []
        matmul = np.matmul
        def observe(left, right):
            if any(right is w for w in engine._qkv):
                sizes.append(left.shape)
            return matmul(left, right)
        with patch.object(engine.model, 'full', side_effect=AssertionError('unexpected full pass')), \
             patch.object(np, 'matmul', side_effect=observe), \
             patch.object(prefill, 'tiled', wraps=prefill.tiled) as attention:
            answers = engine.step(work)
        self.assertEqual(sizes, [(4, WIDTH)]*LAYERS)
        shapes = [(call.args[0].shape[1], call.args[1].shape[1], call.kwargs['prefix'])
                  for call in attention.call_args_list]
        self.assertEqual(shapes, [(1, 4, 3), (3, 8, 5)]*LAYERS)
        for key, seq in [('A', a+(11, 12, 13)), ('B', b+(2,))]:
            self.assertEqual(answers[key], int(np.argmax(Decoder().full(seq).logits)))
        self.assertEqual((engine.stats['checked_rows'], engine.stats['logits']), (0, 0))
        self.assertEqual(engine.stats['projection_batches'], 2*LAYERS)

    def test_failed_check_does_not_publish_a_partial_batch(self):
        engine = BatchModel(4, 3, verify=True)
        engine.step([part('A', (3, 7), (1,))])
        before, stats = engine._cache.copy(), engine.stats.copy()
        first = part('B', (42, 3), (2,))
        # The suffix is well formed, but the caller mislabeled its old history.
        with self.assertRaises(AssertionError):
            engine.step([first, part('A', (4, 7, 1), (1,), 2)])
        with patch.object(np, 'argmax', side_effect=[1, 2]), self.assertRaisesRegex(AssertionError, '贪心'):
            engine.step([first])
        np.testing.assert_array_equal(engine._cache, before)
        self.assertEqual(engine.stats, stats)
        self.check_work(engine, [first, part('A', (3, 7, 1), (1,), 2)])

    def test_invalid_and_conflicting_page_tables(self):
        for cfg in (dict(pages=0), dict(page=True), dict(seed=-1), dict(verify=1)):
            with self.assertRaises(ValueError):
                BatchModel(**dict({'pages': 4, 'page': 2}, **cfg))
        engine = BatchModel(4, 2, verify=True)
        base = part('A', (1, 3, 5), (2, 0))
        engine.step([base])
        shared = part('A', (1, 3, 5, 7), (2, 0), 3)
        writer = part('B', (4,), (2,))
        before, stats = engine._cache.copy(), engine.stats.copy()
        for work in ([], [None], [{}], [shared, shared], [shared, writer], [writer, shared],
                     [writer, dict(writer, name='C')], [dict(shared, table=(0, 2))],
                     [dict(shared, table=(2, 1))], [dict(shared, table=(2, 2))]):
            with self.assertRaises(ValueError):
                engine.step(work)
        for key, value in [('name', ''), ('start', -1), ('tokens', ()), ('tokens', (True,)),
                           ('tokens', (VOCAB,)), ('table', (2,)), ('table', (2, 4)),
                           ('table', (False, 1)), ('history', None), ('history', (1, 3, 5, 6))]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                engine.step([dict(shared, **{key: value})])
        for args in ((0, 0, 1), (0, 3, 2), (0, 3, 0), (4, 1, 1), (0, -1, 1), (2, 1, True)):
            with self.assertRaises(ValueError):
                engine.copy_page(*args)
        np.testing.assert_array_equal(engine._cache, before)
        self.assertEqual(engine.stats, stats)


if __name__ == '__main__':
    unittest.main()
