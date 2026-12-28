"""离线核对两进程实验，按头还原同一题的 K、V。单测不启动任何进程组。"""
from base64 import b64decode, b64encode
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from turnlab import prefix_bench as bench, tp_run as run

try:
    import torch
    import torch.distributed as dist
    import numpy
except ImportError:
    torch = None


def replace_float(blob, index, value):
    raw = bytearray(b64decode(blob, validate=True))
    struct.pack_into('<f', raw, index*4, value)
    return b64encode(raw).decode('ascii')


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = bench.book_reference()
        cls.sample = run.load(run.SAMPLE)

    def test_reassemble_both_kv_heads_and_check_both_logit_copies(self):
        d = self.sample
        ref = list(struct.iter_unpack('<64f', b64decode(self.ref['data'], validate=True)))
        proof = run.audit(d, self.ref)
        self.assertEqual((proof['components'], proof['exact']), (86_016, 3))
        errors = [0., 0., 0.]
        for mode in range(2):
            rows = [list(struct.iter_unpack('<96f', b64decode(r['runs'][mode]['data'], validate=True)))
                    for r in d['ranks']]
            correct = []
            for q, (page, pos) in enumerate(d['questions']):
                choices = []
                for j in range(7):
                    pair = [rank[7*q+j] for rank in rows]
                    logits, kv = ref[14*q+j], ref[14*q+7+j]
                    for local in pair:
                        for x, y in zip(local[:64], logits, strict=True):
                            self.assertLessEqual(abs(x-y), 3e-5*(1+abs(y)))
                            errors[0] = max(errors[0], abs(x-y))
                        if j >= 4:
                            self.assertEqual(local[:64].index(max(local[:64])), logits.index(max(logits)))
                    if j >= 4:
                        choices.append(logits.index(max(logits)))
                    # 每层先接上进程 0 的头，再接进程 1 的头。先两层 K，再两层 V。
                    whole = [x for offset in (64, 72, 80, 88) for r in pair for x in r[offset:offset+8]]
                    for i, (x, y) in enumerate(zip(whole, kv, strict=True)):
                        self.assertLessEqual(abs(x-y), 3e-5*(1+abs(y)))
                        errors[1+i//32] = max(errors[1+i//32], abs(x-y))
                if choices == [pos//page, pos%page, 35]:
                    correct.append((page, pos))
            self.assertEqual(correct, [(3, 19), (4, 2), (7, 0)])
        self.assertEqual(proof['errors'], errors)

    def test_step_shapes_two_projections_and_counterbalanced_order(self):
        self.assertEqual(self.sample['backend'], 'gloo')
        self.assertEqual(self.sample['warmups'], 2)
        self.assertEqual(self.sample['orders'], [['gather', 'reduce'], ['reduce', 'gather']]*10)
        for rank, item in enumerate(self.sample['ranks']):
            self.assertEqual(item['rank'], rank)
            for record, (mode, width, params, sent) in zip(item['runs'],
                    [('gather', 16, 14_336, 86_016), ('reduce', 32, 11_264, 114_688)], strict=True):
                self.assertEqual((record['mode'], record['parameters']), (mode, params))
                self.assertEqual(record['events'], [[layer, site, [32, tokens, channels]]
                                 for tokens in (5, 1, 1) for layer in (0, 1)
                                 for site, channels in (('attn', width), ('ffn', 32))])
                self.assertEqual(sum(m*n*k*4 for _, _, (m,n,k) in record['events']), sent)
                self.assertEqual(len(record['ns']), 20)

    def test_max_first_then_subtract_within_round_including_ties(self):
        d = deepcopy(self.sample)
        pairs = [[3, 8], [4, 3], [11, 4], [4, 4]] * 5
        for rank, item in enumerate(d['ranks']):
            for mode, record in enumerate(item['runs']):
                record['ns'] = [p[mode] - ((i + rank + mode) % 2) for i, p in enumerate(pairs)]
        # 两列中位数都是 4，但逐行相减后得到的中位数为 0.5。相等的 5 对单列。
        self.assertEqual(run.compare(d), dict(pairs=pairs, paired=0.5, earlier=10, later=5))

    def test_reject_wrong_experiment_orders_and_rank_numbers(self):
        d = self.sample
        for edit in [dict(schema='v0'), dict(extra=True), dict(model='0'*64),
                     dict(questions=d['questions'][::-1]), dict(backend='mpi'), dict(cuda='12'),
                     dict(backend='nccl'), dict(torch=' '), dict(python=None), dict(warmups=2.0),
                     dict(orders=d['orders'][::-1]), dict(ranks=d['ranks'][:1]),
                     dict(ranks=d['ranks'][::-1])]:
            with self.assertRaises(ValueError):
                run.audit(d | edit, self.ref)
        rank = d['ranks'][0]
        for edit in [dict(rank=False), dict(hardware='\n'), dict(runs=rank['runs'][::-1])]:
            with self.assertRaises(ValueError):
                run.audit(d | dict(ranks=[rank | edit, d['ranks'][1]]), self.ref)

    def test_reject_wrong_width_shape_stage_and_clock(self):
        record = self.sample['ranks'][0]['runs'][0]
        events = record['events']
        edits = [dict(parameters=14_336.0), dict(parameters=11_264), dict(mode='reduce'),
                 dict(events=events[:-1]), dict(events=events[::-1]), dict(ns=record['ns'][:-1])]
        for event in [[0, 'attn', [32, 5, 32]], [False, 'attn', [32, 5, 16]],
                      [0, 'attn', [32, 5.0, 16]], [0, 'ffn', [32, 5, 16]]]:
            edits.append(dict(events=[event, *events[1:]]))
        for bad in (0, True, 1.5, -1, None, 10**14+1):
            edits.append(dict(ns=[*record['ns'][:-1], bad]))
        for edit in edits:
            d = deepcopy(self.sample)
            d['ranks'][0]['runs'][0].update(edit)
            with self.assertRaises(ValueError):
                run.audit(d, self.ref)

    def test_reject_swapped_heads_broken_payload_and_nonfinite_values(self):
        d = deepcopy(self.sample)
        blob = d['ranks'][0]['runs'][0]['data']
        bad = [blob[:-4], '?'+blob[1:], d['ranks'][1]['runs'][0]['data'],
               replace_float(blob, 63, 999.), replace_float(blob, 64, float('nan')),
               replace_float(blob, 80, float('inf')), replace_float(blob, 32*7*96-1, 999.)]
        for wrong in bad:
            d['ranks'][0]['runs'][0]['data'] = wrong
            with self.assertRaises(ValueError):
                run.audit(d, self.ref)
        # 第二种做法、第二个进程的重复分数也必须核对。
        d = deepcopy(self.sample)
        last = d['ranks'][1]['runs'][1]
        last['data'] = replace_float(last['data'], 0, 999.)
        with self.assertRaises(ValueError):
            run.audit(d, self.ref)

    def test_near_tie_must_preserve_the_selected_token(self):
        truth = list(bench.unpack(self.ref['data'], 0))
        truth[4*64:4*64+2] = [100., 100.]
        blob = self.sample['ranks'][0]['runs'][0]['data']
        tied = replace_float(replace_float(blob, 4*96, 100.), 4*96+1, 100.)
        self.assertEqual(run.check_trace(tied, 0, truth)['choices'][0][0], 0)
        with self.assertRaisesRegex(ValueError, '贪心'):
            run.check_trace(replace_float(tied, 4*96+1, 100.0001), 0, truth)

    def test_cli_standard_library_and_reject_overwrite_before_capture(self):
        proc = subprocess.run([sys.executable, '-BS', '-m', 'turnlab.tp_run', '--read', run.SAMPLE],
                              cwd=bench.ROOT.parent, capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(b'3/32', proc.stdout)
        self.assertIn(b'114,688', proc.stdout)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'existing.json'
            raw = '{"schema":"turnlab/tp/1",' + json.dumps(self.sample)[1:]
            path.write_text(raw, encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '重复'):
                run.load(path)
            with patch.object(run, 'capture') as capture:
                for args in (['--device', 'cpu', '--out', str(path)],
                             ['--read', str(run.SAMPLE), '--out', str(path.with_suffix('.new'))]):
                    with patch.object(sys, 'argv', ['tp_run', *args]), redirect_stderr(StringIO()):
                        with self.assertRaises(SystemExit) as exc:
                            run.main()
                        self.assertEqual(exc.exception.code, 2)
                capture.assert_not_called()
            self.assertEqual(path.read_text(encoding='utf-8'), raw)
            self.assertFalse(path.with_suffix('.new').exists())
            path.write_bytes(b' ' * (1024*1024+1))
            with self.assertRaisesRegex(ValueError, 'MiB'):
                run.load(path)


@unittest.skipUnless(torch is not None and dist.is_available(), "模拟计时需要 PyTorch 分布式接口")
class MeasurementTests(unittest.TestCase):
    def test_instrumentation_and_warmups_are_outside_the_twenty_pairs(self):
        events = []
        scores = [torch.zeros(32, n, 64) for n in (5, 1, 1)]
        cache = (torch.zeros(32, 2, 1, 7, 8),) * 2
        choices = [torch.zeros(32, 1, dtype=torch.long)] * 3

        def generate(weights, ids, mode, trace=None):
            events.append(('trace' if trace else 'run', mode))
            return scores, cache, choices

        def clock():
            events.append('clock')
            return len(events)**2

        with patch.object(run, '_generate', generate), patch.object(run, 'perf_counter_ns', clock), \
                patch.object(dist, 'barrier', lambda: events.append('barrier')):
            item = run._measure(0, 'gloo')
        expected = [('trace', 'gather'), ('trace', 'reduce')]
        times = {'gather': [], 'reduce': []}
        for i, mode in enumerate(['gather', 'reduce', 'reduce', 'gather'] * 11):
            start = len(expected) + 2
            expected.extend(['barrier', 'clock', ('run', mode), 'clock'])
            if i >= 4:
                times[mode].append((start+2)**2 - start**2)
        self.assertEqual(events, expected)
        self.assertEqual({r['mode']: r['ns'] for r in item['runs']}, times)


if __name__ == '__main__':
    unittest.main()
