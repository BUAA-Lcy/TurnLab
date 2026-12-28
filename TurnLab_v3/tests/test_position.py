"""RoPE experiment checked by a separate dense FP64 calculation."""
import copy
import json
import unittest

try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import checkpoint, page_task, position
    from turnlab.resume import Decoder


def oracle(model, positions):
    """Process every prompt as a five-row matrix. Rotate by complex multiplication.

    Physical order determines the causal triangle even when two positions
    in that triangle were assigned the same rotary angle by mistake.
    """
    x = model.embedding[[page_task.prompt(*pair) for pair in page_task.cases()]].astype(np.float64)
    rotation = np.exp(1j * np.outer(positions, [1., .1, .01, .001]))[:, None, :]

    def norm(x):
        return x / np.sqrt(np.mean(x ** 2, axis=-1, keepdims=True) + 1e-6)

    def rotate(rows):
        pairs = (rows[..., ::2] + 1j * rows[..., 1::2]) * rotation
        return np.stack((pairs.real, pairs.imag), axis=-1).reshape(rows.shape)

    for layer, (wq, wk, wv, wo, up, down) in enumerate(model.weights):
        h = norm(x)
        q = rotate((h @ wq).reshape(-1, 5, 4, 8))
        k = rotate((h @ wk).reshape(-1, 5, 2, 8))
        v = (h @ wv).reshape(-1, 5, 2, 8)
        scores = np.einsum('bihd,bjhd->bhij', q, k.repeat(2, axis=2))
        if layer == 0:
            dots = scores[:, 0, -1].copy()
        scores = np.where(np.tri(5), scores / np.sqrt(8), -np.inf)
        weights = np.exp(scores - scores.max(axis=-1, keepdims=True))
        weights /= weights.sum(axis=-1, keepdims=True)
        result = np.einsum('bhij,bjhd->bihd', weights, v.repeat(2, axis=2))
        x += result.reshape(x.shape) @ wo
        x += np.maximum(norm(x) @ up, 0) @ down
    return norm(x[:, -1]) @ model.output, dots


@unittest.skipUnless(np is not None, 'NumPy is required for model checks')
class PositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = checkpoint.load()
        cls.report = position.material()

    def test_positions_logits_and_unscaled_dots_against_dense_oracle(self):
        for group in self.report['groups']:
            r = group['reuse']
            rows = position.logits(r)
            self.assertEqual(set(rows), {'full', 'resume', 'shift', 'reset'})
            for name, matrix in rows.items():
                positions = {'shift':[7,8,9,10,11], 'reset':list(range(r))+list(range(5-r))}
                positions = positions.get(name, [0,1,2,3,4])
                logits, dots = oracle(self.model, positions)
                self.assertEqual(matrix.shape, (224,64))
                self.assertEqual(matrix.dtype, np.float32)
                np.testing.assert_allclose(matrix, logits, atol=3e-5, rtol=3e-5)
                np.testing.assert_array_equal(matrix.argmax(1), logits.argmax(1))
                for sample in group['examples']:
                    pair = sample['page'], sample['pos']
                    i = page_task.cases().index(pair)
                    self.assertEqual(sample['ids'], list(page_task.prompt(*pair)))
                    row = sample['rows'][name]
                    self.assertEqual(row['positions'], positions)
                    self.assertEqual(row['choice'], int(logits[i].argmax()))
                    np.testing.assert_allclose(row['dots'], dots[i], atol=3e-5, rtol=3e-5)

    def test_all_questions_and_fixed_modes(self):
        self.assertEqual(self.report['checkpoint_sha256'], self.model.checkpoint_sha256)
        self.assertEqual(self.report['shift'], 7)
        self.assertEqual([g['reuse'] for g in self.report['groups']], [4,2])
        for group in self.report['groups']:
            self.assertEqual(group['count'], 224)
            self.assertEqual([(q['page'], q['pos']) for q in group['examples']], [(4,13),(2,13)])
            for name in ('shift', 'resume'):
                s = group['stats'][name]
                self.assertEqual((s['passed'], s['same'], s['stop']), (224,224,0))
            s = group['stats']['reset']
            expected = (0,0,221) if group['reuse'] == 4 else (0,17,183)
            self.assertEqual((s['passed'],s['same'],s['stop']), expected)

    def test_choice_can_hide_error_only_old_dot_products_change(self):
        for page, r, before, after in [(4,4,3,35), (2,2,6,6)]:
            sample = position.example(page, 13, r)
            self.assertEqual(sample['rows']['full']['choice'], before)
            wrong = sample['rows']['reset']
            self.assertEqual((wrong['choice'],wrong['failed']), (after,64))
            diff = np.abs(np.subtract(wrong['dots'], sample['rows']['full']['dots']))
            self.assertTrue(np.all(diff[:r] > 1))
            self.assertTrue(np.all(diff[r:] < 3e-5))

    def test_isolated_snapshots_and_shifted_keys(self):
        models = position._models()
        self.assertIs(type(models['resume']), Decoder)
        ids = page_task.prompt(4,13)
        normal = models['resume'].pause(ids[:4],page=4)[0]
        with self.assertRaises(ValueError):
            models['shift'].resume(ids,normal)
        shifted = models['shift'].pause(ids[:4],page=4)[0]
        self.assertFalse(np.allclose(normal.layers[0].k, shifted.layers[0].k))
        np.testing.assert_array_equal(normal.layers[0].v, shifted.layers[0].v)

    def test_invalid_cases(self):
        for reuse in (0,3,5,True,2.0):
            with self.assertRaises(ValueError):
                position.logits(reuse)
        for page, pos in [(1,0),(9,31),(5,-1),(8,32)]:
            with self.assertRaises(ValueError):
                position.example(page,pos)

    def test_record_round_trip_and_corruption(self):
        record = json.loads(json.dumps(self.report, allow_nan=False))
        position.verify(record)
        for k, bad in [('choice', 0), ('choice', True), ('max_error', 1.0),
                       ('max_error', float('nan')), ('max_error', -1e-7),
                       ('dots', [1.0]), ('fake', 1)]:
            clone = copy.deepcopy(record)
            clone['groups'][0]['examples'][0]['rows']['resume'][k] = bad
            with self.assertRaises(ValueError):
                position._check(clone, self.report)


if __name__ == '__main__':
    unittest.main()
