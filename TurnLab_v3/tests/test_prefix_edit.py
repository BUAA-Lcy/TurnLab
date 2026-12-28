"""Check the two archived stale-cache controls without importing a tensor library."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from turnlab import prefix_edit as lab


class PrefixEditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cpu = lab.ROOT / 'prefix-edit-cpu.json'
        cls.mps = lab.ROOT / 'prefix-edit-mps.json'

    def test_fixed_inputs_and_hidden_mismatches(self):
        cases = [(p,x) for p in range(2,9) for x in range(32) if (x+3*p) % 7 == 0]
        choices = []
        for device, path in [('cpu', self.cpu), ('mps', self.mps)]:
            data = lab.load(path)
            self.assertEqual(data['device'], device)
            rows = data['rows']
            self.assertEqual([(r['page'],r['new']) for r in rows], cases)
            for i, (row, (p,x)) in enumerate(zip(rows, cases, strict=True)):
                self.assertEqual((row['question'], row['old'], row['target']), (i+1, (x-1)%32, x//p))
                self.assertEqual(row['outside'], 64)
                self.assertEqual(row['max_error'], abs(row['reference']-row['observed']))
            pairs = [(r['correct_path'], r['stale_path']) for r in rows]
            self.assertEqual(sum(x == y for x,y in pairs), 16)
            self.assertEqual(pairs[:2], [(1,0), (3,3)])
            choices.append(pairs)
        self.assertEqual(*choices)

    def test_strict_device_model_and_question_order(self):
        data = lab.load(self.cpu)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.json'
            for fields in [dict(device='other'), dict(hardware=''), dict(torch=None), dict(extra=1),
                           dict(model='0'*64), dict(rows=data['rows'][:-1]), dict(rows=data['rows'][::-1])]:
                path.write_text(json.dumps({**data, **fields}), encoding='utf-8')
                with self.assertRaises(ValueError):
                    lab.load(path)
            raw = '{"device":"cpu",' + json.dumps(data)[1:]
            path.write_text(raw, encoding='utf-8')
            with self.assertRaises(ValueError):
                lab.load(path)

    def test_reject_wrong_components_even_if_difference_is_preserved(self):
        data = lab.load(self.cpu)
        row = data['rows'][0]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.json'
            for fields in [dict(old=False), dict(target=False), dict(correct_path=0), dict(stale_path=1),
                           dict(outside=63), dict(index=0), dict(max_error=0.0), dict(extra=1),
                           dict(observed=float('inf')), dict(reference=float('nan')),
                           dict(reference=row['reference']+1, observed=row['observed']+1)]:
                data['rows'][0] = {**row, **fields}
                path.write_text(json.dumps(data), encoding='utf-8')
                with self.subTest(fields=fields), self.assertRaises(ValueError):
                    lab.load(path)

    def test_cli_offline_and_exclusive_output(self):
        def run(*args):
            return subprocess.run([sys.executable, '-BS', '-m', 'turnlab.prefix_edit', *args],
                                  cwd=lab.ROOT.parent, capture_output=True, timeout=15)
        result = run('--read', self.mps)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b'16', result.stdout)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'kept.json'
            path.write_bytes(b'keep')
            self.assertNotEqual(run('--device', 'cpu', '--out', path).returncode, 0)
            self.assertNotEqual(run('--read', self.cpu, '--out', path).returncode, 0)
            self.assertEqual(path.read_bytes(), b'keep')


if __name__ == '__main__':
    unittest.main()
