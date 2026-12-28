"""Check the two-connection experiment against a paper trace of all linear orders."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

from turnlab import commit_race as lab


# Each character describes the visible result after one event, not the active
# version. A dash means that no result is visible.
PAPER = {
    'ABCD': ('--12', '---2'),
    'ABDC': ('--21', '--22'),
    'ACBD': ('-1-2', '-1-2'),
    'BACD': ('---2', '---2'),
    'BADC': ('--22', '--22'),
    'BDAC': ('-222', '-222'),
}


class CommitRaceTests(unittest.TestCase):
    def test_each_committed_step(self):
        result = lab.material()
        self.assertEqual(result['schema'], 'turnlab/commit-race/1')
        self.assertEqual(result['task'], 'R57')
        self.assertEqual([case['order'] for case in result['cases']], list(PAPER))
        for case in result['cases']:
            order = case['order']
            for mode, visible in zip(('split', 'guarded'), PAPER[order]):
                rows = case[mode]['steps']
                self.assertEqual(''.join(step['event'] for step in rows), order)
                for i, (step, char) in enumerate(zip(rows, visible)):
                    with self.subTest(order=order, mode=mode, event=step['event']):
                        active = 1 if i < order.index('B') else 2
                        self.assertEqual(step['active'], active)
                        self.assertEqual(step['visible'], None if char == '-' else int(char))
                        self.assertEqual(step['answer'], {'-': None, '1': 'queue', '2': 'prefill'}[char])
                        self.assertIs(step['stale'], active == 2 and char == '1')
                        a = order[0] == 'A'
                        race = order in ('ABCD', 'ABDC')
                        accepted = dict(A=a, B=True, C=a and (mode == 'split' or not race), D=True)
                        reason = dict(A='current' if a else 'outdated', B='advance', D='published',
                                      C='skipped' if not a else 'published' if not race else
                                      'stale_write' if mode == 'split' else 'guard_rejected')
                        self.assertIs(step['accepted'], accepted[step['event']])
                        self.assertEqual(step['reason'], reason[step['event']])

    def test_temporary_failure_is_not_a_final_failure(self):
        result = lab.material()
        for key, expected in [('ever_stale', ['ABCD','ABDC']), ('final_stale', ['ABDC']), ('missed', ['ABCD'])]:
            for mode, orders in [('split', expected), ('guarded', [])]:
                self.assertEqual([c['order'] for c in result['cases'] if c[mode][key]], orders)
                self.assertEqual(result['summary'][mode][key], len(orders))
        lab.verify(result)
        step = result['cases'][0]['split']['steps'][2]
        for field, bad in [('visible', None), ('visible', True), ('active', 1), ('answer', 'prefill'),
                           ('stale', False), ('reason', 'published'), ('accepted', False)]:
            original = step[field]
            step[field] = bad
            with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                lab.verify(result)
            step[field] = original

    def test_connection_boundaries_and_cleanup(self):
        # Observe SQLite itself, including which connection issued each statement.
        original = sqlite3.connect
        connections, log, paths = [], [], []

        def observe(path, **kwargs):
            con = original(path, **kwargs)
            number = len(connections)
            connections.append(con)
            paths.append(Path(path))
            con.set_trace_callback(lambda sql: log.append((number, ' '.join(sql.upper().split()))))
            return con

        with patch.object(sqlite3, 'connect', side_effect=observe):
            lab.replay('ABCD', 'guarded')
        self.assertEqual(len(connections), 2)
        self.assertEqual(paths[0], paths[1])
        self.assertFalse(paths[0].exists())
        for con in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                con.execute('SELECT 1')
        writes = [(i, n, sql) for i, (n, sql) in enumerate(log) if sql.startswith('UPDATE')]
        self.assertEqual([n for _, n, _ in writes], [1, 0, 1])
        for i, n, sql in writes:
            self.assertIn('ACTIVE', sql.split(' WHERE ')[1])
            self.assertEqual(log[i+1][0], 1 - n)
            self.assertTrue(log[i+1][1].startswith('SELECT'))

    def test_invalid_order_or_method(self):
        for bad in ('ABCDX', 'AC', 'ADBC', 'BCAA', 'CDAB', 'ABBC', True, ['A','C','B','D']):
            with self.subTest(order=bad), self.assertRaises(ValueError):
                lab.replay(bad, 'split')
        with self.assertRaises(ValueError):
            lab.replay('ABCD', 'other')

    def test_isolated_runs_and_stdlib_cli(self):
        first = lab.material()
        root = Path(__file__).resolve().parents[1]
        cmd = [sys.executable, '-B', '-S', '-m', 'turnlab.commit_race']
        proc = subprocess.run(cmd + ['--json'], cwd=root, capture_output=True, check=True)
        self.assertEqual(json.loads(proc.stdout), first)
        first['cases'][0]['split']['steps'].clear()
        self.assertEqual(len(lab.replay('ABCD', 'split')['steps']), 4)


if __name__ == '__main__':
    unittest.main()
