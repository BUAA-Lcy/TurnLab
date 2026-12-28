"""Independent exact checks for the four-row causal attention lesson."""
from contextlib import redirect_stdout
from fractions import Fraction as F
from io import StringIO
from itertools import product
import json
import sys
import unittest
from unittest.mock import patch

from practice.tile_solution import tiles as visited_tiles
from turnlab import tiles

# 第 6.2 节例题。直接取未缩放的指数权重，先按整数求和，再换算基准。
WEIGHTS = (1, 2, 1, 8)
VALUES = (2, 5, 8, 100)
OUTPUT = [F(2), F(4), F(5), F(205, 3)]


def exact(indices):
    if not indices:
        return None
    scale = max(WEIGHTS[j] for j in indices)
    mass = sum(WEIGHTS[j] for j in indices)
    total = sum(WEIGHTS[j] * VALUES[j] for j in indices)
    return scale.bit_length()-1, F(mass, scale), F(total, scale)


def rectangles(prefix, rows, cols, reverse, wrong):
    """分配每个坐标，再按块归并。全未来块保留在清单中，计算量记为零。"""
    groups = {}
    for i, j in product(range(4-prefix), range(4)):
        groups.setdefault((i//rows, j//cols), []).append((i, j))
    result = []
    for key in sorted(groups, key=lambda k: (k[0], -k[1] if reverse else k[1])):
        cells = groups[key]
        ii, jj = zip(*cells)
        valid = sum(j <= (i if wrong else prefix+i) for i, j in cells)
        result.append(dict(i0=min(ii), i1=max(ii)+1, j0=min(jj), j1=max(jj)+1,
                           valid=valid, computed=len(cells) if valid else 0))
    return result


def layouts():
    return product(range(4), range(1, 5), range(1, 5), (False, True))


class ExactRowTests(unittest.TestCase):
    def test_hand_computation_and_rescaling(self):
        self.assertEqual(tiles.POWERS, (0, 1, 0, 3))
        self.assertEqual(tiles.VALUES, VALUES)
        left = (1, F(3, 2), F(6))
        right = (3, F(9, 8), F(101))
        merged = (3, F(3, 2), F(205, 2))
        self.assertEqual(tiles.summary((0, 1)), left)
        self.assertEqual(tiles.summary((2, 3)), right)
        self.assertEqual(tiles.merge(left, right), (F(1, 4), 1, merged))
        self.assertEqual(tiles.merge(right, left), (1, F(1, 4), merged))
        self.assertEqual([s['y'] for s in tiles.trace(3, 2, False)], [4, F(205, 3)])
        self.assertEqual([s['y'] for s in tiles.trace(3, 2, True)], [F(808, 9), F(205, 3)])

    def test_empty_before_and_after_visible_keys(self):
        self.assertIsNone(tiles.summary(()))
        self.assertEqual(tiles.merge(None, None), (None, None, None))
        first, second = tiles.trace(0, 2, True)
        self.assertEqual(first, dict(j0=2, indices=(), before=None, block=None,
                                     alpha=None, beta=None, after=None, y=None))
        self.assertEqual((second['alpha'], second['beta'], second['y']), (None, 1, 2))
        _, empty = tiles.trace(0, 2, False)
        self.assertEqual(empty['before'], empty['after'])
        self.assertEqual((empty['alpha'], empty['beta'], empty['y']), (1, None, 2))

    def test_all_rows_and_intermediate_sums(self):
        for end, width, rev in product(range(4), range(1, 5), (False, True)):
            with self.subTest(end=end, width=width, reverse=rev):
                trace = tiles.trace(end, width, rev)
                seen = ()
                order = sorted(range(0, 4, width), reverse=rev)
                for step, start in zip(trace, order, strict=True):
                    new = tuple(j for j in range(end+1) if j//width == start//width)
                    before, block, after = exact(seen), exact(new), exact(seen+new)
                    self.assertEqual((step['j0'], step['indices']), (start, new))
                    self.assertEqual((step['before'], step['block'], step['after']), (before, block, after))
                    for key, part in (('alpha', before), ('beta', block)):
                        factor = None if part is None else F(2**part[0], 2**after[0])
                        self.assertEqual(step[key], factor)
                    if after:
                        self.assertIsInstance(step['y'], F)
                        self.assertEqual(step['y'], after[2] / after[1])
                    else:
                        self.assertIsNone(step['y'])
                    seen += new
                self.assertEqual(trace[-1]['y'], OUTPUT[end])

    def test_exact_strings_in_offline_material_and_cli(self):
        data = tiles.material()
        self.assertEqual(len(data['traces']), 32)
        self.assertEqual(data['traces']['3-2-1'][0]['y'], '808/9')
        for wrong in (False, True):
            argv = ['tiles', '--prefix', '2', '--reverse', '--json'] + (['--wrong'] if wrong else [])
            with patch.object(sys, 'argv', argv), redirect_stdout(StringIO()) as stream:
                tiles.main()
            record = json.loads(stream.getvalue())
            ends = (0, 1) if wrong else (2, 3)
            self.assertEqual(record['output'], [str(OUTPUT[t]) for t in ends])
            self.assertEqual(record['traces'], [data['traces'][f'{t}-2-1'] for t in ends])


class TileScheduleTests(unittest.TestCase):
    def test_square_counts_and_space(self):
        for length, side in product([*range(1, 37), 512, 513, 8192], [1, 2, 3, 16, 64, 128]):
            if length >= 512 and side < 16:
                continue
            blocks = visited_tiles(0, length, side, side)
            sizes = [(z-a)*(x-b) for a, z, b, x, _ in blocks]
            self.assertEqual(tiles.scale(length, side), dict(
                length=length, side=side, dense=length*length, visited=len(blocks),
                pairs=sum(t[-1] for t in blocks), computed=sum(sizes), max_tile=max(sizes)))
        for bad in [False, 0, -2, 1.0, None]:
            with self.assertRaises(ValueError):
                tiles.scale(bad, 4)
            with self.assertRaises(ValueError):
                tiles.scale(5, bad)

    def test_missing_prefix_counterexample(self):
        for prefix, wrong, pairs, computed, output in (
                (0, False, 10, 12, OUTPUT),
                (2, False, 7, 8, [5, F(205, 3)]),
                (2, True, 3, 4, [2, 4])):
            run = tiles.schedule(prefix=prefix, wrong=wrong)
            self.assertEqual((run['pairs'], run['computed'], run['output']), (pairs, computed, output))

    def test_every_block_including_skipped_and_partial_blocks(self):
        for p, r, c, rev in layouts():
            for wrong in (False, True):
                args = p, r, c, rev, wrong
                with self.subTest(args=args):
                    got = tiles.schedule(*args)
                    blocks = rectangles(*args)
                    self.assertEqual(got['blocks'], blocks)
                    self.assertEqual(got['computed'], sum(b['computed'] for b in blocks))
                    self.assertEqual(got['pairs'], sum(1+i+(0 if wrong else p) for i in range(4-p)))
                    self.assertEqual(got['output'], OUTPUT[:4-p] if wrong else OUTPUT[p:])
                    if not wrong:
                        visited = sorted((b['i0'], b['i1'], b['j0'], b['j1'], b['valid'])
                                         for b in got['blocks'] if b['computed'])
                        self.assertEqual(visited, visited_tiles(p, 4-p, r, c))

    def test_prefill_first_component_and_all_counters(self):
        from turnlab import prefill
        for p, r, c, rev in layouts():
            with self.subTest(prefix=p, rows=r, cols=c, reverse=rev):
                result = prefill.demo(p, r, c, rev)
                run = tiles.schedule(p, r, c, rev)
                for y, exact_y in zip(result['first'], run['output'], strict=True):
                    self.assertAlmostEqual(y, float(exact_y), delta=2e-5)
                live = [b for b in run['blocks'] if b['valid']]
                full = sum(b['valid'] == b['computed'] for b in live)
                # 一块可能因后面的行而被访问，但前几行没有能读到的键。
                empty = sum(i+p < b['j0'] for b in live for i in range(b['i0'], b['i1']))
                total = len(run['blocks'])
                self.assertEqual(result['stats'], dict(
                    tiles=total, visited=len(live), skipped=total-len(live),
                    full=full, partial=len(live)-full, empty_rows=empty,
                    pairs=run['pairs'], computed=run['computed'],
                    max_score_elements=max(b['computed'] for b in live)))

    def test_schedule_rejects_integer_boolean_mixups_and_bad_bounds(self):
        for field in ('prefix', 'rows', 'cols', 'reverse', 'wrong'):
            if field in ('wrong', 'reverse'):
                invalid = (0, 1, 2, 'False', None)
            else:
                invalid = (False, True, 1.0, '2', None, -1, 4) if field == 'prefix' else (
                    False, True, 1.0, '2', None, 0, 5)
            for bad in invalid:
                with self.subTest(field=field, value=bad), self.assertRaises(ValueError):
                    tiles.schedule(**{field: bad})


if __name__ == '__main__':
    unittest.main()
