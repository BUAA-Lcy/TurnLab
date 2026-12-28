from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import io
from itertools import permutations
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from turnlab import sync_bench as bench


class Stub:
    hardware = '仅用于测试'
    torch_version = 'test'
    cuda_version = 'test'

    def __init__(self):
        self.closed = False
        self.log = []

    def trial(self, method, z_steps, poll_us):
        self.log.append((method, z_steps, poll_us))
        return dict(submit_ns=2, release_ns=5, reuse_ns=7, drain_ns=12,
                    z_done=method == 'all', checks=3 if method == 'poll' else 1)

    def close(self):
        self.closed = True


def fake():
    stub = Stub()
    with patch('turnlab.sync_cpu.ThreadBench', return_value=stub):
        data = bench.capture('cpu')
    return data, stub


class SyncBenchTests(unittest.TestCase):
    def test_order_within_each_load_and_initialization(self):
        data, worker = fake()
        self.assertTrue(worker.closed)
        self.assertEqual(len(worker.log), 16+192)
        self.assertEqual(len(data['blocks']), 48)
        for i in range(0, 48, 2):
            a, b = data['blocks'][i:i+2]
            self.assertEqual([a['z_steps'], b['z_steps']], [32, 0] if i % 4 else [0, 32])
            self.assertEqual(a['runs'], b['runs'])
        for z in (0, 32):
            order = [tuple(r['method'] for r in b['runs']) for b in data['blocks'] if b['z_steps'] == z]
            self.assertCountEqual(order, permutations(('direct','join','all','poll')))
        self.assertEqual(worker.log[16:], [(m,z,200) for z,order in bench.PLAN for m in order])

    def test_difference_of_medians_is_not_the_paired_difference(self):
        data = fake()[0]
        # 三组用时重复 8 次。全局 3、4、11；局部 8、3、4。
        for idx, b in enumerate(b for b in data['blocks'] if b['z_steps'] == 32):
            for r in b['runs']:
                if r['method'] in ('all', 'direct'):
                    r['release_ns'] = ([3,4,11] if r['method']=='all' else [8,3,4])[idx%3]
                    r['reuse_ns'] = 11
        comp = bench.compare(data,32)
        self.assertEqual(comp['delta'], [-5,1,7]*8)
        self.assertEqual((comp['paired'],comp['marginal'],comp['earlier'],comp['later']), (1,0,16,8))
        self.assertEqual(bench.compare(data,32,method='all',base='direct')['paired'],-1)
        self.assertEqual(bench.compare(data,0)['paired'],0)
        self.assertEqual(bench.compare(data,32,'drain_ns')['earlier'],0)

    def test_inconsistent_sample_rejected(self):
        good = fake()[0]
        for k, bad in [('schema','x'),('device','bad'),('torch','x'),('system',None),('cuda','1'),
                       ('warmups', True),('poll_us',0),('blocks',good['blocks'][:-1])]:
            with self.assertRaises(ValueError, msg=k):
                bench.verify({**good, k:bad})
        for k,bad in [('submit_ns', True),('release_ns',1),('drain_ns',-1),('reuse_ns',7.0),
                      ('method', 'poll'), ('z_done',False), ('checks',2), ('other',0)]:
            data = deepcopy(good)
            row = next(r for r in data['blocks'][0]['runs'] if r['method']=='all')
            row[k] = bad
            with self.assertRaises(ValueError, msg=k):
                bench.verify(data)
        for level in ('runs', 'blocks'):
            data = deepcopy(good)
            (data['blocks'] if level=='blocks' else data['blocks'][0]['runs']).reverse()
            with self.assertRaises(ValueError):
                bench.verify(data)

    def test_archive_and_duplicate_key(self):
        for device in ('cpu','mps'):
            path = Path(__file__).resolve().parents[1] / 'examples' / f'sync-{device}.json'
            data = bench.load(path)
            self.assertEqual(data['device'], device)
            for z in (0,32):
                for field in bench.TIMES:
                    comp = bench.compare(data,z,field)
                    ns = sorted(a-b for a,b in comp['pairs'])
                    self.assertEqual(comp['paired'],(ns[11]+ns[12])/2)
                    self.assertEqual(comp['earlier'],sum(x>0 for x in ns))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'wrong.json'
            path.write_text('{"blocks": [],'+json.dumps(data)[1:],encoding='utf-8')
            with self.assertRaises(ValueError):
                bench.load(path)

    def test_failure_retains_destination_and_closes_worker(self):
        for p in (0,-1,10_001,True,2.5):
            with self.assertRaises(ValueError):
                bench.capture('cpu',p)
        stub = Stub()
        with patch('turnlab.sync_device.DeviceBench', return_value=stub), \
                patch.object(stub,'trial',side_effect=RuntimeError('查询失败')):
            with self.assertRaisesRegex(RuntimeError,'查询失败'):
                bench.capture('cuda')
        self.assertTrue(stub.closed)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.json'
            path.write_bytes(b'keep')
            with patch('sys.argv',['sync_bench','--device','cpu','--out',str(path)]), \
                    redirect_stderr(io.StringIO()), patch.object(bench,'capture') as cap:
                with self.assertRaises(SystemExit):
                    bench.main()
                cap.assert_not_called()
                self.assertEqual(path.read_bytes(),b'keep')

    def test_valid_device_metadata_and_cli(self):
        for dev in ('mps','cuda'):
            with patch('turnlab.sync_device.DeviceBench', return_value=Stub()):
                data = bench.capture(dev,100)
            self.assertEqual(data['device'],dev)
            self.assertEqual(data['cuda'], 'test' if dev=='cuda' else None)
            with self.assertRaises(ValueError):
                bench.verify({**data,'torch':None})
        with patch('sys.argv',['sync_bench','--device','cpu']), \
                patch('turnlab.sync_cpu.ThreadBench',return_value=Stub()), redirect_stdout(io.StringIO()) as f:
            bench.main()
            self.assertIn('配对差中位数',f.getvalue())

