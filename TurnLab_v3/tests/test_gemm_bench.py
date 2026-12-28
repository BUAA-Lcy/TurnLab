"""Synthetic timing and failure tests. No GPU, driver, nvcc, torch or Triton needed."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from turnlab import gemm_bench as gb
from turnlab.common import read, save

try:
    import numpy as np
except ImportError:
    np = None


def synthetic(triton=False):
    """In both designs median(shared-direct)=1, but the two medians coincide."""
    cfg = gb.configuration(17, 19, 23, triton=triton)
    methods = gb.TRITON_METHODS if triton else gb.METHODS
    data = dict(schema=gb.SCHEMA, **cfg, methods=list(methods), seed=7, warmup=6,
                source_sha256=gb.source_id(), runner_sha256=gb.runner_id(),
                compiler="synthetic", system="test", flags=gb.FLAGS.copy(),
                utc="2026-01-01T00:00:00+00:00",
                device=dict(name="synthetic", index=0, major=8, minor=0, driver=12000,
                            memory_bytes=2**30),
                runtime=dict(python="3", torch="test", cuda="12", numpy="2",
                             cublas=12000, triton="test" if triton else None),
                checks=dict.fromkeys(methods, 17*19), rounds=[])
    direct = [1, 2, 3, 4, 5]*2 + [2, 4]
    shared = [2, 3, 4, 100, 1]*2 + [3, 5]
    for i, order in enumerate(gb.orders(methods, cfg['repeat'])):
        times = dict(direct=direct[i], shared=shared[i], register=2, wmma=.5, cublas=.25, triton=.75)
        data['rounds'].append(dict(order=order, ms=[times[k] for k in order]))
    return data


class Reports(unittest.TestCase):
    def test_balanced_positions_and_pairwise_precedence(self):
        for names in (gb.METHODS, gb.TRITON_METHODS):
            rows = gb.orders(names, 120)
            self.assertEqual(rows[0], list(names))
            self.assertEqual(rows[1], list(reversed(names)))
            self.assertEqual(rows[2], [*names[1:], names[0]])
            for offset in range(0, 120, 2*len(names)):
                cycle = rows[offset:offset+2*len(names)]
                for pos in zip(*cycle, strict=True):
                    self.assertEqual(Counter(pos), dict.fromkeys(names, 2))
                for a, b in combinations(names, 2):
                    self.assertEqual(sum(row.index(a) < row.index(b) for row in cycle), len(names))

    def test_axis_and_work_limits(self):
        self.assertEqual(gb.configuration(), dict(m=512, n=512, k=512, inner=5, repeat=10, triton=False))
        self.assertEqual(gb.configuration(1, 1, 1, triton=True)['repeat'], 12)
        gb.configuration(4096, 4096, 4096, triton=True)
        gb.configuration(1, 1, 1, 120, 50)
        for cfg in (dict(m=0), dict(n=4097), dict(k=True), dict(k=3.0), dict(triton=1),
                    dict(repeat=0), dict(repeat=130), dict(repeat=12), dict(repeat=10, triton=True),
                    dict(inner=0), dict(inner=51), dict(m=4096, n=4096, k=4096, repeat=120)):
            with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                gb.configuration(**cfg)

    def test_restore_order_before_pairing_and_no_second_division(self):
        for enabled in (False, True):
            stats = gb.statistics(synthetic(enabled))
            self.assertEqual(stats['direct']['median_ms'], 3)
            self.assertEqual(stats['shared']['median_ms'], 3)
            self.assertEqual(stats['shared']['p95_ms'], 100)
            self.assertAlmostEqual(stats['direct']['effective_tflops'], 2*17*19*23 / 3e9, places=15)
            self.assertEqual(stats['paired_ms']['shared-direct'], 1)
            self.assertEqual(stats['paired_ms']['cublas-wmma'], -.25)
            self.assertEqual('triton' in stats, enabled)
            if enabled:
                self.assertEqual(stats['paired_ms']['triton-cublas'], .5)
        data = synthetic()
        data['repeat'] = 20
        data['rounds'] += deepcopy(data['rounds'])
        data['rounds'][0]['ms'][0] = 1000
        self.assertEqual(gb.statistics(data)['direct']['p95_ms'], 5)

    def test_no_partial_or_changed_record(self):
        data = synthetic()
        for key in data:
            broken = deepcopy(data)
            del broken[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                gb.statistics(broken)
        for path, bad in [
            (('schema',), 'turnlab/transpose/1'), (('m',), 18), (('triton',), 0),
            (('warmup',), 6.0), (('seed',), 8), (('device', 'major'), 7),
            (('runtime', 'cuda'), ''), (('device', 'driver'), False), (('system',), 'bad\nname'),
            (('runtime', 'triton'), 'extra'), (('utc',), '2026-12-10'), (('runtime', 'cublas'), 0),
            (('flags', 0), '-O0'), (('checks', 'shared'), 322), (('checks', 'extra'), 323),
            (('source_sha256',), 'old'), (('runner_sha256',), 'old'), (('methods', 1), 'wmma'),
            (('rounds',), data['rounds'][:-1]), (('rounds', 3, 'ms'), [1]*4),
            (('rounds', 1, 'order'), data['rounds'][0]['order']),
            *((('rounds', 2, 'ms', 0), x) for x in (True, 0, -1, '1', None, float('nan'), float('inf'))),
        ]:
            broken = deepcopy(data)
            parent = broken
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = bad
            with self.subTest(path=path, bad=bad), self.assertRaises(ValueError):
                gb.report(broken)
        d = synthetic(True)
        d['runtime']['triton'] = None
        with self.assertRaises(ValueError):
            gb.validate(d)

    def test_read_without_site_packages(self):
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp) / name for name in ('five.json', 'six.json')]
            for enabled, file in enumerate(paths):
                save(file, synthetic(bool(enabled)))
            command = [sys.executable, '-B', '-S', '-m', 'turnlab.gemm_bench', 'read', *paths]
            proc = subprocess.run(command, cwd=gb.SOURCE.parents[1], capture_output=True, text=True, check=True)
            self.assertEqual(proc.stdout.count('shared-direct'), 2)
            self.assertEqual(proc.stdout.count('triton-cublas'), 1)


class Runner(unittest.TestCase):
    def test_event_scope_and_inner_normalization(self):
        start, stop, torch, stream = Mock(), Mock(), Mock(), Mock()
        torch.cuda.Event.side_effect = [start, stop]
        calls = []
        start.elapsed_time.return_value = 21.
        rounds = gb._measure(torch, stream, gb.METHODS, 10, 7, calls.append)
        self.assertEqual(calls, [k for row in gb.orders(gb.METHODS, 10) for k in row for _ in range(7)])
        self.assertEqual([row['ms'] for row in rounds], [[3.]*5]*10)
        for event in (start, stop):
            self.assertEqual(event.record.call_count, 51)
            self.assertTrue(all(call.args == (stream,) for call in event.record.call_args_list))
        self.assertEqual(stop.synchronize.call_count, 50)
        stream.synchronize.assert_called_once()

    @unittest.skipUnless(np is not None, 'NumPy required for the reference and mismatch tests')
    def test_cpu_reference_tail_shapes_and_bad_element(self):
        a, b, ref = gb._inputs(np, 17, 19, 23)
        for x in (a, b):
            self.assertTrue(x.flags.c_contiguous and x.dtype == np.float16)
            self.assertTrue(np.isin(x, range(-2, 3)).all())
        self.assertTrue(np.array_equal(ref, a.astype(np.int32) @ b.astype(np.int32)))
        self.assertEqual(ref.dtype, np.float32)
        output = Mock()
        output.cpu.return_value.numpy.return_value = ref.copy()
        self.assertEqual(gb._check({'direct': output}, ref), {'direct': 323})
        for x in (np.nan, ref[-1, -1] + 1):
            output.cpu.return_value.numpy.return_value[-1, -1] = x
            with self.assertRaisesRegex(ValueError, r'direct.*C\[16,18\]'):
                gb._check({'direct': output}, ref)

    @unittest.skipUnless(np is not None, 'NumPy required for checking offsets and masks')
    def test_triton_index_expressions_without_device_compilation(self):
        # Evaluate the Python expressions with arrays to check masks and indices.
        # This says nothing about generated GPU instructions or their performance.
        class Pointer:
            def __init__(self, array, index=0):
                self.data, self.index = array.ravel(), index

            def __add__(self, offset):
                return Pointer(self.data, self.index + offset)

        def load(ptr, mask, other):
            values = np.full(mask.shape, other, dtype=ptr.data.dtype)
            self.assertTrue(np.all(ptr.index[mask] >= 0))
            values[mask] = ptr.data[ptr.index[mask]]
            return values

        def store(ptr, values, mask):
            indices = ptr.index[mask]
            self.assertTrue(np.all(indices >= 0))
            np.add.at(visits, indices, 1)
            ptr.data[indices] = values[mask]

        ops = SimpleNamespace(program_id=lambda axis: block[axis], cdiv=lambda x, y: (x+y-1)//y,
                              arange=np.arange, zeros=np.zeros, float32=np.float32,
                              load=load, store=store,
                              dot=lambda a, b, c: a.astype(np.float32) @ b.astype(np.float32) + c)
        with patch.object(gb, 'tl', ops, create=True):
            for m, n, k in ((1, 1, 1), (16, 16, 16), (17, 19, 23), (11, 33, 32)):
                a, b, ref = gb._inputs(np, m, n, k)
                result = np.full_like(ref, np.nan)
                visits = np.zeros(m*n, dtype=int)
                for block in np.ndindex((m+15)//16, (n+15)//16):
                    gb._gemm16(Pointer(a), Pointer(b), Pointer(result), m, n, k)
                self.assertTrue(np.all(visits == 1))
                self.assertTrue(np.array_equal(result, ref))

    def test_no_gpu_or_nvcc_does_not_fall_back(self):
        with TemporaryDirectory() as tmp, patch.object(gb.shutil, 'which', return_value=None):
            for system in ('Darwin', 'Linux'):
                dest = Path(tmp) / system
                with patch.object(gb.platform, 'system', return_value=system), self.assertRaises(ValueError):
                    gb.execute(gb.configuration(triton=True), dest)
                self.assertEqual([p.name for p in dest.iterdir()], ['failure.json'])
                failure = read(dest/'failure.json')
                self.assertIn('--triton', failure['command'])
                self.assertIn('nvcc' if system == 'Linux' else 'Linux', failure['error'])
            with self.assertRaises(FileExistsError):
                gb.execute({}, dest)

    def test_compile_flags_and_failed_command_log(self):
        calls = [subprocess.CompletedProcess([], code, out, err) for code, out, err in
                 [(0, 'synthetic release', ''), (1, '', 'compilation failed')]]
        with TemporaryDirectory() as tmp, patch.object(gb.subprocess, 'run', side_effect=calls) as run:
            dest = Path(tmp)
            with self.assertRaises(ValueError):
                gb._compile('nvcc', dest/'gemm.so', dest)
            self.assertIn('compilation failed', (dest/'compiler.log').read_text())
            self.assertEqual(run.call_args.args[0], ['nvcc', '-O3', '-std=c++17', '-arch=native',
                             '-shared', '-Xcompiler=-fPIC', str(gb.SOURCE), '-lcublas', '-o', str(dest/'gemm.so')])

    def test_library_error_message_and_no_partial_publication(self):
        lib = Mock()
        lib.turnlab_error.return_value = b'cublasGemmEx failed'
        with self.assertRaisesRegex(RuntimeError, 'cublasGemmEx'):
            gb._checked(lib, 2)
        with TemporaryDirectory() as tmp, patch.object(gb, '_run', return_value=synthetic()):
            dest = Path(tmp) / 'fresh'
            def fail_summary(path, obj):
                if path.name == 'summary.json':
                    path.write_text('partial')
                    raise OSError('disk')
                save(path, obj)
            with patch.object(gb, 'save', side_effect=fail_summary), self.assertRaises(OSError):
                gb.execute(gb.configuration(17, 19, 23), dest)
            self.assertEqual([p.name for p in dest.iterdir()], ['failure.json'])
            self.assertIn('disk', read(dest/'failure.json')['error'])


if __name__ == '__main__':
    unittest.main()
