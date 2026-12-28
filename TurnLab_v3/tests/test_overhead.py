import gc
import unittest
from unittest.mock import patch

from turnlab import overhead


class BenchmarkTests(unittest.TestCase):
    def test_equal_operations(self):
        for full in (False, True):
            for n in (1, 4, 7):
                for method in ("lru", "value", "online"):
                    p = overhead.initial(n, full, method)
                    self.assertEqual(list(p.items), list(range(n)))
                    self.assertEqual(p.used, n)
                    self.assertEqual(p.capacity, n + int(not full))
                    self.assertEqual(p.evicted, 0)
                    self.assertGreaterEqual(overhead.measure(n, full, method), 0)

    def test_summary_and_paired_difference(self):
        self.assertEqual(overhead.describe(list(range(1,21))), dict(median_ns=10.5,p95_ns=19))
        d = overhead.run([4, 5], repeats=7, warmup=2)
        self.assertEqual(len(d["cases"]), 4)
        for c in d["cases"]:
            raw = c["raw_ns"]
            for name in overhead.METHODS:
                self.assertEqual(len(raw[name]), 7)
                self.assertEqual(c["stats"][name], overhead.describe(raw[name]))
            delta = [raw["online"][i] - raw["value"][i] for i in range(7)]
            self.assertEqual(c["stats"]["online_minus_value"], overhead.describe(delta))

    def test_invalid_sampling(self):
        for kwargs in (dict(repeats=0),dict(warmup=-1),dict(sizes=[]),dict(sizes=[4,4]),
                       dict(sizes=[1.2]),dict(sizes=[0]),dict(seed=True)):
            with self.assertRaises(ValueError):
                overhead.run(**kwargs)

    def test_restore_gc_even_on_error(self):
        previous = gc.isenabled()
        try:
            for state in (True, False):
                gc.enable() if state else gc.disable()
                with patch.object(overhead, "measure", side_effect=RuntimeError):
                    with self.assertRaises(RuntimeError):
                        overhead.run([1], 1, 0)
                self.assertEqual(gc.isenabled(), state)
        finally:
            gc.enable() if previous else gc.disable()


if __name__=="__main__":
    unittest.main()
