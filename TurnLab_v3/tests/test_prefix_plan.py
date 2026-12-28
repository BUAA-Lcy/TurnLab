from contextlib import redirect_stdout
import io
import unittest
from unittest.mock import patch

from turnlab import prefix_plan
from turnlab.prefix_plan import groups, plan


class PrefixPlanTests(unittest.TestCase):
    def test_three_edits_and_nine_retention_choices(self):
        cases = groups()
        self.assertEqual(tuple(cases), ('stable', 'position', 'page'))
        work = {0: (5, 7, 28, 38), 2: (3, 5, 25, 28), 4: (1, 3, 18, 18)}
        for key, p, pos, common, reuse in (
                ('stable', 4, 13, 4, (0, 2, 4)),
                ('position', 4, 14, 3, (0, 2, 2)),
                ('page', 5, 13, 1, (0, 0, 0))):
            case = cases[key]
            self.assertEqual(case, dict(old=(32, 4, 33, 13), new=(32, p, 33, pos, 34), page=2))
            for keep, reused in enumerate(reuse):
                with self.subTest(key=key, keep=keep):
                    row = plan(**case, keep=keep)
                    prefill, rows, pairs, dense = work[reused]
                    self.assertEqual(row, dict(common=common, saved=2*keep, reused=reused,
                                               prefill=prefill, rows=rows, pairs=pairs, dense=dense))
                    self.assertTrue(all(type(v) is int for v in row.values()))

    def test_identical_input_or_shorter_prefix_still_needs_logits(self):
        old = (1, 2, 3, 4)
        for n, reused in ((1, 0), (2, 0), (3, 2), (4, 2)):
            row = plan(old, old[:n], page=2, keep=2, outputs=1)
            self.assertEqual((row['common'], row['saved'], row['reused']), (n, 4, reused))
            self.assertEqual(row['prefill'], row['rows'])
            self.assertEqual(row['dense'], n * (n-reused))
        self.assertEqual(plan(old, old, 1, 4)['reused'], 3)

    def test_only_complete_prefix_pages_survive(self):
        old = [0, 1, 2, 3, 4]
        new = old + [5]
        self.assertEqual(plan(old, tuple(new), page=2, keep=100)['saved'], 4)
        self.assertEqual(plan(tuple(old), new, page=3, keep=100)['reused'], 3)
        self.assertEqual(plan(old, new, page=6, keep=1)['saved'], 0)
        self.assertEqual(old, [0, 1, 2, 3, 4])
        self.assertEqual(new, [0, 1, 2, 3, 4, 5])
        # The second page still matches byte for byte. Its context has changed.
        new[1] = 9
        self.assertEqual(plan(old, new, 2, 2)['reused'], 0)

    def test_empty_snapshot_and_single_token_generation(self):
        self.assertEqual(plan([], [0], 1, 0, 1),
                         dict(common=0, saved=0, reused=0, prefill=1, rows=1, pairs=1, dense=1))
        self.assertEqual(plan((), [1, 2, 3], 2, 2, 1),
                         dict(common=0, saved=0, reused=0, prefill=3, rows=3, pairs=6, dense=9))

    def test_decode_steps_use_the_growing_prefix_including_the_partial_tail(self):
        first = plan([1, 2], [1, 2, 3, 4, 5], page=2, keep=1, outputs=1)
        later = plan([1, 2], [1, 2, 3, 4, 5], page=2, keep=1, outputs=4)
        self.assertEqual((first['pairs'], first['dense']), (3+4+5, 3*5))
        self.assertEqual(later['rows'] - first['rows'], 3)
        for key in ('pairs', 'dense'):
            self.assertEqual(later[key] - first[key], 6+7+8)

    def test_long_generation_uses_exact_integer_counts(self):
        n = 10**20 + 1
        row = plan([], [50_000], page=1, keep=0, outputs=n)
        self.assertEqual(row['rows'], n)
        self.assertEqual(row['pairs'], n*(n+1)//2)
        self.assertEqual(row['dense'], row['pairs'])

    def test_reject_invalid_tokens_even_beyond_the_first_mismatch(self):
        for field in ('old', 'new'):
            for bad in (None, '12', {1, 2}, range(2), b'12', [0, False], (0, -1), (0, 1.0), [0, None]):
                with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                    plan(**{**groups()['stable'], field: bad}, keep=0)
        for empty in ([], ()):
            with self.assertRaises(ValueError):
                plan((), empty, 1, 0)

    def test_reject_invalid_counts(self):
        for field in ('page', 'keep', 'outputs'):
            for bad in [True, False, -1, 1.0, None, '2'] + ([] if field == 'keep' else [0]):
                with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                    plan(**{**groups()['stable'], 'keep': 2, field: bad})

    def test_exhaustive_check_and_cli(self):
        with redirect_stdout(io.StringIO()) as output:
            prefix_plan.main(['--verify'])
        self.assertIn(str(31 * 30 * 4 * 4 * 2 + 9), output.getvalue())
        with patch.object(prefix_plan, 'reusable_prefix', return_value=0), self.assertRaises(ValueError):
            prefix_plan.verify()
