"""Independent checks for the pencil-and-paper products and layer-0 projections."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from itertools import product
import json
import sys
import unittest
from unittest.mock import patch

from turnlab import gemm


ANSWERS = {
    "basic": [[23, 6], [27, 8]],
    "edge": [[23, 6, 19, 12, 18], [27, 8, 22, 15, 20], [7, 5, 3, -1, -3]],
}


def enumerate_work(m, n, k, block, depth):
    """Enumerate actual operand uses, distinguishing local and global reuse."""
    rows = range(0, m, block)
    cols = range(0, n, block)
    starts = range(0, k, depth)
    all_a, all_b, out = set(), set(), set()
    loads_a = loads_b = useful = slots = additions = 0
    for y, x, start in product(rows, cols, starts):
        local_a, local_b = set(), set()
        for i, j, t in product(range(y, y+block), range(x, x+block), range(start, start+depth)):
            slots += 1
            if i < m and j < n and t < k:
                useful += 1
                additions += (i, j) in out  # 第一项直接写下，后续各项才需相加。
                out.add((i, j))
                local_a.add((i, t))
                local_b.add((t, j))
        all_a.update(local_a)
        all_b.update(local_b)
        loads_a += len(local_a)
        loads_b += len(local_b)
    write_bytes = 4 * len(out)
    return dict(m=m, n=n, k=k, block=block, depth=depth,
                gx=len(cols), gy=len(rows), rounds=len(starts),
                load_a=loads_a, load_b=loads_b, writes=len(out),
                useful=useful, slots=slots, flop=2*useful, pen=useful+additions,
                direct=2*(useful+useful)+write_bytes, tiled=2*(loads_a+loads_b)+write_bytes,
                once=2*(len(all_a)+len(all_b))+write_bytes)


class GemmTraceTests(unittest.TestCase):
    def check_trace(self, name, row, col, block, depth):
        a, b = gemm.EXAMPLES[name]
        m, n, k = len(a), len(b[0]), len(b)
        run = gemm.trace(name, row, col, block, depth)
        y, x = row - row % block, col - col % block
        self.assertEqual((run["origin"], run["row"], run["col"]), ([y, x], row, col))
        self.assertEqual(run["totals"], enumerate_work(m, n, k, block, depth))
        self.assertEqual([s["start"] for s in run["steps"]], list(range(0, k, depth)))

        def panel(matrix, i, j, height, width):
            # 将实际有数据的矩形截取出来，未填的位置保留 None。
            result = [[None] * width for _ in range(height)]
            for r, line in enumerate(matrix[i:i+height]):
                entries = line[j:j+width]
                result[r][:len(entries)] = entries
            return result

        for s in run["steps"]:
            start = s["start"]
            self.assertEqual(s["a"], panel(a, y, start, block, depth))
            self.assertEqual(s["b"], panel(b, start, x, depth, block))
            # 直接取原矩阵点积的前若干项。每轮均从头计算，不沿用上一轮的结果。
            expected = [[0] * block for _ in range(block)]
            for i in range(y, min(y+block, m)):
                for j in range(x, min(x+block, n)):
                    expected[i-y][j-x] = sum(a[i][t]*b[t][j] for t in range(min(k, start+depth)))
            self.assertEqual(s["partial"], expected)
            self.assertEqual(s["value"], expected[row-y][col-x])
        self.assertEqual(run["steps"][-1]["value"], ANSWERS[name][row][col])

    def test_each_entry_each_tile_each_prefix(self):
        self.assertEqual(set(gemm.EXAMPLES), set(ANSWERS))
        for name, answer in ANSWERS.items():
            for row, col, b, d in product(range(len(answer)), range(len(answer[0])), (1, 2, 3), (1, 2, 3)):
                with self.subTest(example=name, row=row, col=col, block=b, depth=d):
                    self.check_trace(name, row, col, b, d)

    def test_padding_and_actual_zero_in_the_same_panel(self):
        tail = gemm.trace("edge", 2, 2, 2, 2)["steps"][1]
        self.assertEqual(tail["b"], [[2, 0], [None, None]])
        self.assertIs(type(tail["b"][0][1]), int)
        self.assertEqual(tail["partial"], [[3, -1], [0, 0]])
        corner = gemm.trace("edge", 2, 4, 2, 2)["steps"]
        self.assertEqual([s["value"] for s in corner], [-5, -3])
        self.assertEqual(corner[1]["a"], [[2, None], [None, None]])
        self.assertEqual(corner[1]["b"], [[1, None], [None, None]])

    def test_counts_against_explicit_accesses(self):
        for m, n, k in ((1, 1, 1), (4, 2, 1), (2, 4, 3), (5, 7, 6), (17, 19, 13)):
            for b, d in ((1, 1), (2, 3), (3, 2), (4, 5), (16, 16)):
                with self.subTest(shape=(m, n, k), block=b, depth=d):
                    args = m, n, k, b, d
                    self.assertEqual(gemm.count(*args), enumerate_work(*args))

    def test_one_extra_column(self):
        keys = "gx load_a load_b useful slots direct tiled once".split()
        expected = {
            16: [1, 16384, 16384, 262144, 262144, 1056768, 73728, 45056],
            17: [2, 32768, 17408, 278528, 524288, 1122816, 109056, 45824],
        }
        for n, counts in expected.items():
            t = gemm.count(128, n, 128)
            self.assertEqual([t[key] for key in keys], counts)
            self.assertIn(t, gemm.material()["sizes"])

    def test_dimensions_and_indices(self):
        for i in range(5):
            for bad in (True, 1.5, -1, 0, 4097):
                args = [1]*5
                args[i] = bad
                with self.subTest(args=args), self.assertRaises(ValueError):
                    gemm.count(*args)
        for key, high in (("row", 2), ("col", 2), ("block", 17), ("depth", 17)):
            for bad in (False, 1.0, -1, high):
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    gemm.trace(**{key: bad})


class GemmCommandTests(unittest.TestCase):
    def command(self, *args, error=False):
        out, err = StringIO(), StringIO()
        with patch.object(sys, "argv", ["gemm", *args]), redirect_stdout(out), redirect_stderr(err):
            if error:
                with self.assertRaises(SystemExit) as exc:
                    gemm.main()
                self.assertEqual(exc.exception.code, 2)
                self.assertTrue(err.getvalue())
                self.assertEqual(out.getvalue(), "")
                return
            gemm.main()
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue()) if "--json" in args else out.getvalue()

    def test_command_outputs_and_limits(self):
        self.assertEqual(self.command("trace", "--json"), gemm.trace())
        run = self.command("trace", "--example", "edge", "--row", "2", "--col", "4",
                           "--block", "16", "--depth", "16", "--json")
        self.assertEqual(run["steps"][0]["value"], -3)
        self.assertIsNone(run["steps"][0]["b"][3][4])
        high = self.command("count", "--m", "4096", "--n", "4096", "--k", "4096", "--json")
        self.assertEqual(high["flop"], 2*4096**3)
        self.assertIn("73728", self.command("count"))
        self.assertIn("27", self.command("trace"))
        for args in ("", "trace --row -1", "trace --col 2", "trace --example missing",
                     "trace --block 0", "trace --depth 17", "count --m 1.5", "count --n 0",
                     "count --k 4097", "count --block 4097", "count --depth 0", "verify --m 2"):
            with self.subTest(args=args):
                self.command(*args.split(), error=True)

    def test_projection_errors_and_cache_extent(self):
        from turnlab.resume import ATOL
        rows = self.command("verify", "--json")
        self.assertCountEqual([(r["path"], r["projection"]) for r in rows],
                              product(("full", "resume"), "QKV"))
        for r in rows:
            start, n = (0, 9) if r["path"] == "full" else (4, 5)
            m = 32 if r["projection"] == "Q" else 16
            self.assertEqual((r["start"], r["m"], r["n"], r["k"], r["components"]),
                             (start, m, n, 32, m*n))
            for key in ("max_row_error", "max_scalar_error", "max_cache_error"):
                if key == "max_cache_error" and r["projection"] == "Q":
                    self.assertIsNone(r[key])
                else:
                    self.assertTrue(0 <= r[key] <= ATOL, (r, key))

    def test_corrupting_one_resumed_component_must_be_detected(self):
        from turnlab.resume import Decoder
        resume = Decoder.resume
        for field in ("k", "v", "logits"):
            def corrupted(*args, **kwargs):
                result = resume(*args, **kwargs)
                getattr(result, field).flat[0] += 1
                return result

            with self.subTest(field=field), patch.object(Decoder, "resume", corrupted):
                with self.assertRaises(AssertionError):
                    gemm.projections()


if __name__ == "__main__":
    unittest.main()
