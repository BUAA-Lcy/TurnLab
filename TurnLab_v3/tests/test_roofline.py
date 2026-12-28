"""Independent checks of units, crossover cases, traffic assumptions and the record reader."""
from fractions import Fraction
import json
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tests.test_gemm_bench import synthetic
from turnlab import roofline as roof


class Bounds(unittest.TestCase):
    def test_units_and_overlap(self):
        x = roof.model(240_000_000, 6_000_000)
        self.assertEqual((x['intensity'], x['ridge'], x['limit']), (40, 80, 'memory'))
        self.assertEqual((x['compute_us'], x['memory_us'], x['lower_us']), (2, 4, 4))
        self.assertEqual(x['ceiling_tflops'], 60)
        self.assertTrue(all(x[k] is None for k in ('time_us', 'observed_tflops', 'effective_gbs', 'above')))
        x = roof.model(240_000_000, 6_000_000, time_us=5)
        self.assertEqual((x['observed_tflops'], x['effective_gbs']), (48, 1200))
        self.assertIs(x['above'], False)
        self.assertEqual(x['violations'], [])

    def test_exact_ridge_and_different_violation_modes(self):
        # In binary floating point, 0.3 / 0.1 is not exactly 3.
        x = roof.model(3, 1, '0.3', '0.1', '0.00001')
        self.assertEqual((x['limit'], x['ridge'], x['above']), ('ridge', 3, False))
        self.assertEqual(roof.model(3, 1, Fraction(1, 3), Fraction(1, 9))['limit'], 'ridge')
        for t, expected in [('4', []), ('3.999999999', ['memory']), ('2', ['memory']),
                            ('1.999999999', ['compute', 'memory'])]:
            x = roof.model(240_000_000, 6_000_000, time_us=t)
            self.assertEqual(x['violations'], expected)
            self.assertIs(x['above'], bool(expected))
        x = roof.model(600_000_000, 6_000_000, time_us=4)
        self.assertEqual(x['violations'], ['compute'])
        self.assertEqual(x['limit'], 'compute')

    def test_integer_cross_products(self):
        rng = random.Random(918)
        for _ in range(300):
            w, q = rng.randint(1, 10**9), rng.randint(1, 10**8)
            # p, b and t count tenths of TFLOP/s, TB/s and microseconds.
            p, b, t = rng.randint(1, 2000), rng.randint(1, 80), rng.randint(1, 800)
            x = roof.model(w, q, p/10, b/10, t/10)
            expected = 'memory' if w*b < q*p else 'compute' if w*b > q*p else 'ridge'
            self.assertEqual(x['limit'], expected)
            self.assertIs(x['above'], w > p*t*10_000 or q > b*t*10_000)
            self.assertAlmostEqual(x['lower_us'] * x['ceiling_tflops'], w/10**6)
            self.assertAlmostEqual(x['observed_tflops'], w/(t*100_000))
            self.assertAlmostEqual(x['effective_gbs'], q/(t*100))

    def test_square_reads_shift_the_ridge_size(self):
        x = roof.square(384, 1)
        self.assertEqual((x['work'], x['bytes'], x['intensity']), (113_246_208, 1_769_472, 64))
        self.assertEqual((x['limit'], x['ceiling_tflops']), ('memory', 96))
        for reads, n in ((1, 480), (2, 800), (4, 1440)):
            self.assertEqual(roof.square(n-1, reads)['limit'], 'memory')
            self.assertEqual(roof.square(n, reads)['limit'], 'ridge')
            self.assertEqual(roof.square(n+1, reads)['limit'], 'compute')

    def test_requests_and_traffic_can_lead_to_opposite_conclusions(self):
        x = roof.gemm(128, 17, 128, 16, time_us='0.04')
        self.assertEqual((x['once']['bytes'], x['tiled']['bytes']), (45_824, 109_056))
        self.assertEqual((x['once']['basis'], x['tiled']['basis']), ('once', 'requests'))
        self.assertFalse(x['once']['above'])
        # Treating block requests as DRAM traffic would incorrectly flag the same time.
        self.assertTrue(roof.model(x['tiled']['work'], x['tiled']['bytes'], time_us='0.04')['above'])
        self.assertEqual(set(x['tiled']), {'basis', 'work', 'bytes', 'intensity'})
        self.assertIn('不能把块请求字节数', roof.describe(x))
        for m, n, k, b in ((3, 5, 3, 2), (131, 17, 32, 16), (1, 1, 1, 4096)):
            x = roof.gemm(m, n, k, b)
            loads = sum(k * (min(b, m-i) + min(b, n-j))
                        for i in range(0, m, b) for j in range(0, n, b))
            self.assertEqual(x['tiled']['bytes'], loads*2 + m*n*4)
            self.assertEqual(x['once']['work'], 2*m*n*k)

    def test_reject_invalid_dimensions_and_unbounded_strings(self):
        roof.model(2**53-1, 1, '0.000000001', '1000000000000')
        roof.square(131072, 4)
        for arg in (True, 0, -1, 3.0, 2**53, '2', None):
            with self.assertRaises(ValueError):
                roof.model(arg, 1)
            with self.assertRaises(ValueError):
                roof.model(1, arg)
        for arg in (True, -1, 0, float('inf'), float('nan'), '1e5000', '1/3', '0.0000000001',
                    '1.0000000000', '1000000000001', '0.' + '0'*5000 + '1', ' 1', '１', 10**5000):
            for key in ('peak', 'bandwidth', 'time_us'):
                with self.assertRaises(ValueError):
                    roof.model(1, 1, **{key: arg})
        for cfg in ({'reads': True}, {'reads': 3}, {'n': 131073}):
            with self.assertRaises(ValueError):
                roof.square(**cfg)
        with self.assertRaises(ValueError):
            roof.gemm(block=0)


class Records(unittest.TestCase):
    def test_method_name_not_execution_slot_selects_the_median(self):
        for key, ms in [('shared', 3), ('wmma', .5), ('triton', .75)]:
            x = roof.from_record(synthetic(True), key)
            self.assertEqual((x['method'], x['median_ms'], x['time_us']), (key, ms, 1000*ms))
            self.assertEqual((x['work'], x['bytes'], x['basis']), (14_858, 2948, 'once'))
            self.assertAlmostEqual(x['observed_tflops'], 14_858/(ms*1e9), places=15)
            self.assertIn('两个输入各读一次', roof.describe(x))
        for invalid in ('triton', 'paired_ms', 'not-a-method'):
            with self.assertRaises(ValueError):
                roof.from_record(synthetic(), invalid)

    def test_user_given_traffic_one_byte_over_the_limit(self):
        data = synthetic()
        for extra in (-1, 0, 1):
            # One shared call takes 3 ms. Do not multiply the count by inner=5.
            x = roof.from_record(data, 'shared', traffic_bytes=4_500_000_000+extra)
            self.assertIs(x['above'], extra > 0)
            self.assertEqual(x['violations'], ['memory'] if extra > 0 else [])
            self.assertEqual(x['basis'], 'provided')
            self.assertIn('未核验计数器', roof.describe(x))
        with self.assertRaises(ValueError):
            roof.from_record(data, traffic_bytes=0)

    def test_invalid_bench_record_cannot_be_used(self):
        for field in ('checks', 'flags', 'source_sha256', 'runner_sha256', 'runtime', 'device'):
            data = synthetic()
            del data[field]
            with self.assertRaises(ValueError):
                roof.from_record(data)
        data = synthetic()
        data['rounds'][-1]['order'].reverse()
        with self.assertRaises(ValueError):
            roof.from_record(data)

    def test_script_read_preserves_precision_without_third_party_packages(self):
        data = synthetic()
        for row in data['rounds']:
            row['ms'][row['order'].index('shared')] = 0.000123456789012
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'summary.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            command = [sys.executable, '-B', '-S', '-m', 'turnlab.roofline', 'read', path,
                       '--method', 'shared', '--peak', '120', '--bandwidth', '1.5',
                       '--traffic-bytes', '3000', '--json']
            proc = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                                  capture_output=True, text=True, check=True)
            x = json.loads(proc.stdout)
            self.assertEqual(x['time_us'], 0.123456789012)
            self.assertEqual(x['bytes'], 3000)
            self.assertEqual(x, roof.from_record(data, traffic_bytes=3000))
            for bad in ('NaN', 'Infinity', '1e555', '0.'+'1'*5000):
                text = json.dumps(data).replace('0.000123456789012', bad)
                path.write_text(text, encoding='utf-8')
                with self.assertRaises(ValueError):
                    roof.read(path)


if __name__ == '__main__':
    unittest.main()
