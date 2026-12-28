"""Offline checks for the archived prefix experiment. No tensor library is required."""
from base64 import b64decode, b64encode
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from turnlab import prefix_bench as bench


def replace_float(trace, row, col, value):
    binary = bytearray(b64decode(trace, validate=True))
    struct.pack_into('<f', binary, (64*row + col)*4, value)
    return b64encode(binary).decode('ascii')


class PrefixArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = bench.book_reference()
        cls.records = {dev: bench.load(bench.ROOT / f'prefix-{dev}.json', cls.ref)
                       for dev in ('cpu', 'mps')}
        cls.cpu = cls.records['cpu']

    def test_checkpoint_and_independent_order_of_held_out_questions(self):
        questions = [[p, i] for p in range(2, 9) for i in range(32) if (i+3*p) % 7 == 0]
        self.assertEqual(bench.QUESTIONS, questions)
        self.assertEqual(self.ref['questions'], questions)
        digest = sha256((bench.ROOT / 'page_model/model.npz').read_bytes()).hexdigest()
        self.assertEqual(self.ref['model'], digest)
        for changed in (dict(self.ref, model='0'*64), dict(self.ref, questions=questions[::-1])):
            with patch.object(bench, '_read', return_value=changed), self.assertRaises(ValueError):
                bench.book_reference()

    def test_all_three_paths_on_both_devices_match_the_full_forward(self):
        reference = list(struct.iter_unpack('<64f', b64decode(self.ref['data'], validate=True)))
        self.assertEqual(len(reference), 32*14)
        for device, data in self.records.items():
            self.assertEqual(data['device'], device)
            proof = bench.audit(data, self.ref)
            self.assertEqual((proof['components'], proof['exact']), (73_728, 3))
            for r, blob in zip((0, 2, 4), data['traces'], strict=True):
                rows = list(struct.iter_unpack('<64f', b64decode(blob, validate=True)))
                self.assertEqual(len(rows), 32*(14-r))
                guesses, correct = [], []
                for i, (page, pos) in enumerate(data['questions']):
                    got = rows[i*(14-r):(i+1)*(14-r)]
                    expected = reference[i*14+r:(i+1)*14]
                    # All new logit rows and all seven cache rows, including the prefix.
                    for x, y in zip(got, expected, strict=True):
                        self.assertTrue(all(abs(a-b) <= 3e-5*(1+abs(b)) for a,b in zip(x,y)))
                    choice = [row.index(max(row)) for row in got[4-r:7-r]]
                    guesses.append(choice)
                    if choice == [pos//page, pos%page, 35]:
                        correct.append((page, pos))
                self.assertEqual(guesses, proof['choices'])
                self.assertEqual(correct, [(3, 19), (4, 2), (7, 0)])

    def test_counterbalanced_order_and_same_round_comparisons(self):
        for data in self.records.values():
            blocks = data['blocks']
            self.assertEqual(len(blocks), 48)
            orders = []
            for i in range(24):
                a, b = blocks[2*i:2*i+2]
                modes = ('split', 'end') if i % 2 == 0 else ('end', 'split')
                self.assertEqual((a['mode'], b['mode']), modes)
                orders.append(tuple(x['reuse'] for x in a['runs']))
                self.assertEqual(orders[-1], tuple(x['reuse'] for x in b['runs']))
            self.assertEqual(Counter(orders), {p: 4 for p in permutations((0, 2, 4))})
            for metric in ('first', 'split', 'end'):
                method = 'end' if metric == 'end' else 'split'
                field = 'first_ns' if metric == 'first' else 'end_ns'
                for r in (2, 4):
                    times = [sorted(b['runs'], key=lambda x: x['reuse'])
                             for b in blocks if b['mode'] == method]
                    pairs = [(t[0][field], t[r//2][field]) for t in times]
                    delta = [a-b for a,b in pairs]
                    result = bench.compare(data, r, metric)
                    self.assertEqual(result['pairs'], pairs)
                    self.assertEqual(result['delta'], delta)
                    self.assertEqual(result['paired'], sum(sorted(delta)[11:13])/2)
                    self.assertEqual(result['earlier'], sum(x > 0 for x in delta))
                    self.assertEqual(result['later'], sum(x < 0 for x in delta))

    def test_difference_of_column_medians_would_give_the_wrong_answer(self):
        data = deepcopy(self.cpu)
        for i, block in enumerate(b for b in data['blocks'] if b['mode'] == 'end'):
            for run in block['runs']:
                if run['reuse'] in (0, 4):
                    run['end_ns'] = ([3,4,11] if run['reuse'] == 0 else [8,3,4])[i % 3]
        # Both columns have median 4. Their paired differences have median 1.
        result = bench.compare(data, 4, 'end')
        self.assertEqual(result['delta'], [-5, 1, 7]*8)
        self.assertEqual(result['paired'], 1)
        for r, metric in ((0,'first'), (True,'split'), (2.0,'end'), (4,'start')):
            with self.assertRaises(ValueError):
                bench.compare(data, r, metric)

    def test_invalid_metadata_order_and_clocks(self):
        d = self.cpu
        for changes in [dict(schema='old'), dict(unknown=1), dict(model='0'*64),
                        dict(questions=d['questions'][::-1]), dict(device='other'), dict(torch=' '),
                        dict(threads=True), dict(cuda='12'), dict(device='cuda'), dict(warmups=1),
                        dict(blocks=d['blocks'][:-1]), dict(traces=d['traces'][1:])]:
            with self.assertRaises(ValueError):
                bench.audit({**d, **changes}, self.ref)
        altered = deepcopy(d)
        next(pair for pair in altered['questions'] if pair[1] == 0)[1] = False
        with self.assertRaises(ValueError):
            bench.audit(altered, self.ref)
        for changes in [dict(first_ns=None), dict(first_ns=True), dict(first_ns=-1),
                        dict(first_ns=4, end_ns=3), dict(end_ns=0), dict(end_ns=2.0),
                        dict(end_ns=10**14+1), dict(extra=1)]:
            altered = deepcopy(d)
            altered['blocks'][0]['runs'][0].update(changes)
            with self.assertRaises(ValueError):
                bench.audit(altered, self.ref)
        for i in range(4):
            altered = deepcopy(d)
            blocks = altered['blocks']
            if i == 0:
                blocks[0], blocks[1] = blocks[1], blocks[0]
            elif i == 1:
                blocks[0]['runs'].reverse()
            elif i == 2:
                blocks[1]['runs'][0]['first_ns'] = 1
            else:
                next(row for row in blocks[0]['runs'] if row['reuse'] == 0)['reuse'] = False
            with self.assertRaises(ValueError):
                bench.audit(altered, self.ref)

    def test_mutated_scores_prefix_keys_values_and_bad_encoding(self):
        blob = self.cpu['traces'][2]
        # R=4 stores three logits, then seven rows with K in columns 0…31 and V in 32…63.
        for changed in [blob[:-4], '?'+blob[1:], replace_float(blob, 0, 63, 999.0),
                        replace_float(blob, 3, 0, 999.0), replace_float(blob, 3, 32, 999.0),
                        replace_float(blob, 319, 63, float('nan')),
                        replace_float(blob, 9, 12, float('inf'))]:
            data = dict(self.cpu, traces=[*self.cpu['traces'][:2], changed])
            with self.assertRaises(ValueError):
                bench.audit(data, self.ref)
        for bad in (float('nan'), float('inf')):
            ref = dict(self.ref, data=replace_float(self.ref['data'], 0, 0, bad))
            with self.assertRaises(ValueError):
                bench.audit(self.cpu, ref)

    def test_near_tie_can_pass_tolerance_but_change_the_choice(self):
        tied = replace_float(replace_float(self.ref['data'], 4, 0, 100.), 4, 1, 100.)
        changed = replace_float(tied, 4, 1, 100.0001)
        with self.assertRaisesRegex(ValueError, '贪心'):
            bench._trace(changed, 0, bench.unpack(tied, 0))

    def test_cli_reads_with_standard_library_and_never_overwrites(self):
        def cli(*args):
            return subprocess.run([sys.executable, '-BS', '-m', 'turnlab.prefix_bench', *args],
                                  cwd=bench.ROOT.parent, capture_output=True, timeout=20)

        for device in self.records:
            result = cli('--read', bench.ROOT / f'prefix-{device}.json')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b'73,728', result.stdout)
            self.assertIn(b'3/32', result.stdout)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'record.json'
            raw = '{"schema":"turnlab/prefix-bench/1",' + json.dumps(self.cpu)[1:]
            path.write_text(raw, encoding='utf-8')
            for args in [('--read', path), ('--read', path, '--out', path),
                         ('--device', 'cpu', '--out', path), ('--read', path, '--verify')]:
                self.assertNotEqual(cli(*args).returncode, 0)
            self.assertEqual(path.read_text(encoding='utf-8'), raw)


if __name__ == '__main__':
    unittest.main()
