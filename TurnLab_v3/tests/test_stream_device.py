"""CPU exercises use actual worker threads. Mock calls check the device submission order only."""
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import current_thread
import unittest
from unittest.mock import Mock, call, patch

from turnlab import stream_device as lab


class StreamTests(unittest.TestCase):
    def test_one_lease_and_two_readers(self):
        data = lab.capture('cpu')
        for key in ('direct', 'join'):
            row = data[key]
            self.assertEqual(row['first'], dict(E=False, F=key == 'direct', released=False))
            self.assertEqual(row['after_drop'], dict(refs=[2, 1, 1], holds=[1, 1, 0], free=0, pending=1))
            self.assertEqual(row['after_poll'], dict(refs=[1, 0, 1], holds=[0, 0, 0], free=1, pending=0))
            self.assertEqual(row['tables'], dict(A=[0, 1], B=[0, 2], C=[1]))
            self.assertEqual(row['values'], dict(X=[1, 2, 3], Y=[1, 2, 3], B=[1, 2, 3, 4], C=[7, 8]))
            self.assertEqual(row['final_free'], 3)

    def test_host_waits_on_exactly_the_sealed_set(self):
        host = current_thread()
        wait, seal = lab._Signal.synchronize, lab.CompletionQueue.seal

        def observe_wait(event):
            if current_thread() is host and event in sealed:
                waited.append(event)
            return wait(event)

        def observe_seal(queue, token, events):
            sealed.extend(events)
            seal(queue, token, events)

        for join in (False, True):
            sealed, waited = [], []
            with patch.object(lab.CompletionQueue, 'seal', observe_seal), \
                    patch.object(lab._Signal, 'synchronize', observe_wait):
                lab._trial(join, 'cpu')
            self.assertEqual(len(sealed), 1 if join else 2)
            self.assertEqual(waited, sealed)

    def test_timeout_cannot_release_protection(self):
        with patch.object(lab._Signal, 'wait', return_value=False), \
                patch.object(lab.PagePool, 'finish') as finish:
            for join in (False, True):
                with self.assertRaises(TimeoutError):
                    lab._trial(join, 'cpu')
            finish.assert_not_called()

    def test_record_after_each_read_and_join_before_f(self):
        for join in (False, True):
            log = Mock()
            backend = Mock()
            backend.Stream.side_effect = [log.x, log.y]
            backend.current_stream.side_effect = [log.x, log.y]
            backend.Event.side_effect = [log.e, log.f]
            backend.stream.side_effect = nullcontext
            with lab._streams(backend, log.read, join, {}) as (events, inspect):
                self.assertIsNone(inspect)
                self.assertEqual(events, {'E': log.e, 'F': log.f})
            calls = [call.read(), call.e.record(), call.read()]
            if join:
                calls.append(call.e.wait(log.y))
            self.assertEqual(log.mock_calls, calls + [call.f.record()])
            self.assertEqual(backend.stream.call_args_list, [call(log.x), call(log.y)])
            backend.synchronize.assert_not_called()

    def test_partial_submission_does_not_publish_events(self):
        backend = Mock()
        x, y = Mock(), Mock()
        backend.Stream.side_effect = [x, y]
        backend.current_stream.side_effect = [x, y]
        backend.stream.side_effect = nullcontext
        read = Mock(side_effect=[[1, 2, 3], RuntimeError('failed second submission')])
        with self.assertRaisesRegex(RuntimeError, 'failed second'):
            with lab._streams(backend, read, True, {}):
                self.fail('Partial results must not be published.')
        backend.synchronize.assert_called_once_with()

    def test_strict_record(self):
        data = lab.capture('cpu')
        for bad in ([], {}, dict(data, device='auto'), dict(data, python=''), dict(data, torch='1'),
                    dict(data, cuda='1'), dict(data, extra=0), dict(data, dtype='float32')):
            with self.assertRaises(ValueError):
                lab.verify(bad)
        for key, field, value in [
                ('direct', 'required', ['F']), ('join', 'wait_e', False),
                ('join', 'first', data['direct']['first']), ('direct', 'first', None),
                ('direct', 'tables', dict(A=[0, True], B=[0, 2], C=[1])),
                ('direct', 'after_drop', dict(data['direct']['after_drop'], pending=True)),
                ('join', 'after_poll', dict(data['join']['after_poll'], holds=[1, 1, 0])),
                ('join', 'complete', dict(E=False, F=True, released=True)),
                ('direct', 'values', dict(data['direct']['values'], Y=[1, 2, 7])),
                ('join', 'values', dict(data['join']['values'], C=[7, float('nan')])),
                ('direct', 'final_free', 3.0)]:
            changed = deepcopy(data)
            changed[key][field] = value
            with self.subTest(key=key, field=field), self.assertRaises(ValueError):
                lab.verify(changed)

    def test_device_record_requires_distinct_metadata_and_no_intermediate_claim(self):
        # A schema fixture, not an accelerator run.
        for target in ('mps', 'cuda'):
            data = dict(lab.capture('cpu'), device=target, hardware='fixture', torch='fixture',
                        cuda='fixture' if target == 'cuda' else None, dtype='float32')
            for key in ('direct', 'join'):
                row = data[key]
                row['first'] = None
                row['values'] = {k: list(map(float, v)) for k, v in row['values'].items()}
            lab.verify(data)
            with self.assertRaises(ValueError):
                lab.verify(dict(data, cuda=None if target == 'cuda' else 'fixture'))
            data['direct']['first'] = dict(E=False, F=True, released=False)
            with self.assertRaises(ValueError):
                lab.verify(data)

    def test_offline_cli_and_exclusive_output(self):
        def run(*args):
            return subprocess.run([sys.executable, '-BS', '-m', 'turnlab.stream_device', *args],
                                  cwd=Path(lab.__file__).resolve().parents[1],
                                  capture_output=True, timeout=15)

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'nested' / 'result.json'
            command = ('--device', 'cpu', '--out', path)
            result = run(*command)
            self.assertEqual(result.returncode, 0, result.stderr)
            raw = path.read_text(encoding='utf-8')
            self.assertEqual(lab.load(path), json.loads(raw))
            self.assertEqual(run('--read', path).returncode, 0)
            self.assertNotEqual(run(*command).returncode, 0)
            self.assertNotEqual(run('--read', path, '--out', path).returncode, 0)
            self.assertEqual(path.read_text(encoding='utf-8'), raw)
            path.write_text('{"schema":"turnlab/streams/1",' + raw[1:], encoding='utf-8')
            self.assertNotEqual(run('--read', path).returncode, 0)


if __name__ == '__main__':
    unittest.main()
