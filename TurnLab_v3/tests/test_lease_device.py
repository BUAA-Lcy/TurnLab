"""A paper reconstruction, negative controls, and an optional PyTorch run."""
from copy import deepcopy
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import call, Mock, patch

from turnlab import lease_device as lab


def example():
    """Small, independent fixture so offline checks need no device or archive."""
    unsafe = dict(tables=dict(A=[0, 1], B=[0, 2], C=[1]),
                  after_drop=dict(refs=[1, 0, 1], holds=[0, 0, 0], free=1),
                  admitted=True,
                  values=dict(A=[1., 2., 7.], B=[1., 2., 3., 4.], C=[7., 8.]),
                  outputs=dict(A=3.3333334922790527, B=2.5, C=7.5))
    held = deepcopy(unsafe)
    held.update(after_drop=dict(refs=[2, 1, 1], holds=[1, 1, 0], free=0), admitted=False)
    held['values']['A'] = [1., 2., 3.]
    held['outputs']['A'] = 2.
    return dict(schema='turnlab/lease-device/1', hardware='fixture', device='cpu',
                torch='example', dtype='float32', sync='cpu', unsafe=unsafe, held=held)


class DeviceLeaseTests(unittest.TestCase):
    def test_record_and_device_contract(self):
        for device, sync in [('cpu', 'cpu'), ('cuda', 'cuda_event'), ('mps', 'mps_synchronize')]:
            data = dict(example(), device=device, sync=sync)
            lab.verify(data)
            with self.subTest(device=device), self.assertRaises(ValueError):
                lab.verify(dict(data, sync='cpu' if device != 'cpu' else 'cuda_event'))
        for invalid in [None, [], {}, dict(example(), schema='old'), dict(example(), torch=' '),
                        dict(example(), device=[]), dict(example(), device='auto'),
                        dict(example(), dtype='float16'), dict(example(), extra=1)]:
            with self.assertRaises(ValueError):
                lab.verify(invalid)

    def test_wrong_owner_count_or_reuse(self):
        for key, value in [('refs', [2, 1, 2]), ('holds', [0, 0, 0]), ('free', False)]:
            data = example()
            data['held']['after_drop'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                lab.verify(data)
        for name, wrong in [('A', [0, True]), ('B', [0, 1]), ('C', [2])]:
            data = example()
            data['unsafe']['tables'][name] = wrong
            with self.subTest(name=name), self.assertRaises(ValueError):
                lab.verify(data)
        for bad in [True, 0]:
            data = example()
            data['held']['admitted'] = bad
            with self.assertRaises(ValueError):
                lab.verify(data)

    def test_wrong_contents_even_if_the_mean_agrees(self):
        for name, value in [('A', [1., 3., 2.]), ('B', [1., 2., 4., 3.]),
                            ('C', [6., 9.]), ('A', [True, 2., 3.]), ('B', [1., 2., 3.])]:
            data = example()
            data['held']['values'][name] = value
            with self.subTest(name=name), self.assertRaises(ValueError):
                lab.verify(data)
        data = example()
        data['held']['values'] = data['unsafe']['values']
        data['held']['outputs'] = data['unsafe']['outputs']
        with self.assertRaises(ValueError):
            lab.verify(data)

    def test_malformed_or_wrong_attention_results(self):
        for bad in [None, {'A': 2.}, {'A': 2., 'B': 2.5, 'C': 7.5, 'D': 3.}]:
            data = example()
            data['held']['outputs'] = bad
            with self.assertRaises(ValueError):
                lab.verify(data)
        for bad in [float('nan'), float('inf'), '10/3', True, 2., 3.333, 10/3 + 2e-6]:
            data = example()
            data['unsafe']['outputs']['A'] = bad
            with self.assertRaises(ValueError):
                lab.verify(data)

    def test_cuda_and_mps_wait_protocol_without_hardware(self):
        # This is a call-order assertion only. Real device checks require PyTorch.
        torch = Mock()
        lab._wait(torch, 'cuda')
        stream = torch.cuda.current_stream.return_value
        self.assertEqual(torch.mock_calls, [call.cuda.Event(), call.cuda.current_stream(),
                                            call.cuda.Event().record(stream),
                                            call.cuda.Event().synchronize()])
        torch.reset_mock()
        lab._wait(torch, 'mps')
        self.assertEqual(torch.mock_calls, [call.mps.synchronize()])

    def test_offline_cli_no_torch_duplicate_fields_and_no_overwrite(self):
        def run(*args):
            return subprocess.run([sys.executable, '-B', '-S', '-m', 'turnlab.lease_device', *args],
                                  cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.json'
            raw = json.dumps(example())
            path.write_text(raw, encoding='utf8')
            checked = run('--read', path)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            self.assertIn('7.5', checked.stdout)
            self.assertNotEqual(run('--read', path, '--out', path).returncode, 0)
            self.assertIn('已存在', run('--device', 'cpu', '--out', path).stderr)
            self.assertEqual(path.read_text(encoding='utf8'), raw)
            path.write_text('{"device":"cpu",' + raw[1:], encoding='utf8')
            self.assertIn('重复字段', run('--read', path).stderr)

    @unittest.skipUnless(find_spec('torch') and find_spec('numpy'), 'PyTorch device run')
    def test_real_cpu_attention_and_finish_order(self):
        log = []

        class ObservedPool(lab.PagePool):
            def ensure(self, name, length):
                if name == 'C':
                    log.append(('try', self.free))
                return super().ensure(name, length)

            def finish(self, lease):
                log.append(('finish', lease.table))
                super().finish(lease)

        with patch.object(lab, 'PagePool', ObservedPool), patch.object(
                lab, '_wait', side_effect=lambda _, device: log.append(('wait', device))):
            data = lab.capture('cpu')
        self.assertEqual(log, [('wait', 'cpu'), ('try', 1), ('wait', 'cpu'),
                               ('wait', 'cpu'), ('try', 0), ('wait', 'cpu'),
                               ('finish', (0, 1)), ('try', 1)])
        for method in ('unsafe', 'held'):
            self.assertEqual(data[method]['values'], example()[method]['values'])
            for name in 'ABC':
                self.assertAlmostEqual(data[method]['outputs'][name],
                                       example()[method]['outputs'][name], delta=1e-6)
        with patch.dict('os.environ', PYTORCH_ENABLE_MPS_FALLBACK='1'):
            with self.assertRaisesRegex(ValueError, '回退'):
                lab.capture('mps')
