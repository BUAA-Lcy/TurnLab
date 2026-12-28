"""Check the transpose lesson without compiling or timing device code."""
from copy import deepcopy
import json
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from practice.warp_solution import bank_degree, segments
from turnlab import transpose as tr
from turnlab.common import read


class TransposeTraceTests(unittest.TestCase):
    def test_textbook_same_thread_or_same_value(self):
        a = tr.trace(64, 96, bx=1, warp=2, step=1)
        self.assertEqual((a["grid"], a["block"], a["r"]), ([3, 2], [1, 0], 10))
        self.assertEqual(a["load"]["words"][7], 999)       # A[10,39]
        self.assertEqual(a["direct"]["words"][7], 2506)    # B[39,10]
        self.assertEqual(a["tiled"]["words"][7], 2695)     # B[42,7]
        self.assertEqual(a["load"]["sectors"], [124, 125, 126, 127])
        self.assertEqual(a["direct"]["sectors"], list(range(257, 506, 8)))
        self.assertEqual(a["tiled"]["sectors"], [336, 337, 338, 339])
        self.assertEqual(tr.follow(a, 7), dict(warp=7, step=0, lane=10))
        other = tr.trace(64, 96, bx=1, warp=7, step=0)
        self.assertEqual(other["tiled"]["words"][10], 2506)
        self.assertEqual(other["tiled"]["sectors"], [312, 313, 314, 315])
        self.assertEqual(other["load"]["words"][10], 714)  # A[7,42]
        self.assertEqual(a["tile32"]["counts"], [0] * 10 + [32] + [0] * 21)
        self.assertEqual(a["tile33"]["counts"], [1] * 32)
        self.assertEqual(a["tile33"]["words"][31] % 32, 9)

    def test_rectangular_bottom_right_block(self):
        first = tr.trace(35, 37, bx=1, by=1)
        self.assertEqual(first["grid"], [2, 2])
        self.assertEqual(first["load"]["words"], list(range(1216, 1221)) + [None] * 27)
        self.assertEqual(first["tiled"]["words"], [1152, 1153, 1154] + [None] * 29)
        # 此束没有读入元素，仍须写出其他三束存入的三个元素。
        fourth = tr.trace(35, 37, bx=1, by=1, warp=3)
        for method in ("load", "direct"):
            self.assertEqual(fourth[method], dict(words=[None] * 32, lanes=0, sectors=[]))
        self.assertEqual(fourth["tiled"]["words"], [1257, 1258, 1259] + [None] * 29)
        self.assertEqual(fourth["tile32"]["words"], [3, 35, 67] + [None] * 29)
        self.assertEqual(fourth["tile33"]["words"], [3, 36, 69] + [None] * 29)
        self.assertEqual((fourth["tile32"]["degree"], fourth["tile33"]["degree"]), (3, 1))
        empty = tr.trace(35, 37, bx=1, by=1, warp=5)
        self.assertEqual((empty["tile32"]["degree"], empty["tile33"]["degree"]), (0, 0))

    def test_unaligned_rows_and_instruction_totals(self):
        a = tr.trace(35, 37, warp=1)
        self.assertEqual(a["load"]["sectors"], [4, 5, 6, 7, 8])
        self.assertEqual(a["tiled"]["sectors"], [4, 5, 6, 7, 8])
        b = tr.trace(64, 96, bx=2, by=1, warp=5, step=2)
        self.assertEqual(b["load"]["words"][11], 53 * 96 + 75)
        self.assertEqual(tr.follow(b, 11), dict(warp=3, step=1, lane=21))
        direct = tiled = 0
        for bx in range(3):
            for by in range(2):
                for r in range(32):
                    a = tr.trace(64, 96, bx, by, r % 8, r // 8)
                    reads = len(a["load"]["sectors"])
                    direct += reads + len(a["direct"]["sectors"])
                    tiled += reads + len(a["tiled"]["sectors"])
        self.assertEqual((direct, tiled), (6912, 1536))

    def check_matrix(self, rows, cols):
        # 由矩阵定义生成映射，不使用线程编号或块内坐标。
        expected = {r * cols + c: c * rows + r for r in range(rows) for c in range(cols)}
        observed = {}
        for by in range((rows + 31) // 32):
            for bx in range((cols + 31) // 32):
                calls = {(w, s): tr.trace(rows, cols, bx, by, w, s)
                         for w in range(8) for s in range(4)}
                for (w, s), a in calls.items():
                    for key in ("load", "direct", "tiled"):
                        words = a[key]["words"]
                        addresses = [None if x is None else 4 * x for x in words]
                        self.assertEqual(a[key]["sectors"], sorted(segments(addresses)))
                        self.assertEqual(a[key]["lanes"], 32 - words.count(None))
                    for key in ("tile32", "tile33"):
                        self.assertEqual(a[key]["degree"], bank_degree(a[key]["words"]))
                    for lane, src in enumerate(a["load"]["words"]):
                        dest = tr.follow(a, lane)
                        b = calls[dest["warp"], dest["step"]]
                        j = dest["lane"]
                        self.assertEqual(tr.follow(b, j), dict(warp=w, step=s, lane=lane))
                        out = b["tiled"]["words"][j]
                        self.assertEqual(a["direct"]["words"][lane], out)
                        if src is None:
                            self.assertIsNone(out)
                            continue
                        self.assertNotIn(src, observed)
                        observed[src] = out
                        for pitch in (32, 33):
                            self.assertEqual(b[f"tile{pitch}"]["words"][j], a["r"] * pitch + lane)
        self.assertEqual(observed, expected)

    def test_full_coverage_and_inverse_for_every_lane(self):
        for rows, cols in ((1, 1), (1, 65), (33, 1), (2, 3), (35, 37), (37, 35), (64, 96)):
            with self.subTest(rows=rows, cols=cols):
                self.check_matrix(rows, cols)

    def test_coordinate_boundaries(self):
        a = tr.trace(8192, 8192, 255, 255, 7, 3)
        self.assertEqual(a["load"]["words"][31], 8192**2 - 1)
        for field, limit in (("bx", 2), ("by", 2), ("warp", 8), ("step", 4)):
            for bad in (-1, limit, False, 1.0):
                with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                    tr.trace(35, 37, **{field: bad})
        for lane in (-1, 32, True, 1.0):
            with self.assertRaises(ValueError):
                tr.follow(a, lane)


def synthetic(backend="cuda"):
    """Each ms list is in execution order and already normalized per inner call."""
    d = dict(schema=tr.SCHEMA, rows=35, cols=37, backend=backend, repeat=6, inner=17,
             source_sha256=tr.source_id(), compiler="synthetic", system="test",
             flags=tr.FLAGS[backend].copy(), utc="2026-01-01T00:00:00+00:00",
             checks=dict(direct=1295, tile32=1295, tile33=1295),
             warmup=0, device=None, rounds=[])
    if backend == "cuda":
        d.update(warmup=6, device=dict(name="synthetic", major=8, minor=0,
                                       driver=12000, runtime=12000))
        d["rounds"] = [
            dict(order=["direct", "tile32", "tile33"], ms=[1, 2, 5]),
            dict(order=["direct", "tile33", "tile32"], ms=[2, 6, 3]),
            dict(order=["tile32", "direct", "tile33"], ms=[4, 3, 7]),
            dict(order=["tile32", "tile33", "direct"], ms=[100, 2, 4]),
            dict(order=["tile33", "direct", "tile32"], ms=[4, 5, 1]),
            dict(order=["tile33", "tile32", "direct"], ms=[1, 1, 20]),
        ]
    return d


class TransposeReportTests(unittest.TestCase):
    def test_reorder_before_pairing_and_no_second_inner_division(self):
        data = synthetic()
        stats = tr.statistics(data)
        for key, median, p95 in (("direct", 3.5, 20), ("tile32", 2.5, 100), ("tile33", 4.5, 7)):
            self.assertEqual(stats[key]["median_ms"], median)
            self.assertEqual(stats[key]["p95_ms"], p95)
            self.assertAlmostEqual(stats[key]["effective_gbs"], 8 * 1295 / (1e6 * median))
        # 各轮差分别为 [1,1,1,96,-4,-19] 与 [3,3,3,-98,3,0]。中位数之差为 -1 和 2。
        self.assertEqual(stats["paired_ms"], {"tile32-direct": 1, "tile33-tile32": 3})
        data["repeat"] = 12
        data["rounds"] *= 2
        self.assertEqual(tr.statistics(data), stats)

    def test_host_has_no_timing(self):
        data = synthetic("host")
        self.assertEqual(tr.statistics(data), {})
        self.assertNotIn("GB/s", tr.report(data))
        for key in ("warmup", "device", "rounds"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                tr.statistics(dict(data, **{key: synthetic()[key]}))

    def test_reject_incomplete_and_inconsistent_reports(self):
        data = synthetic()
        for key, value in (("rounds", data["rounds"][:-1]), ("warmup", 5),
                           ("source_sha256", "changed"), ("compiler", ""), ("flags", []),
                           ("checks", dict(data["checks"], tile32=1294)),
                           ("device", dict(data["device"], major=5)), ("device", None)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                tr.validate(dict(data, **{key: value}))
        for key, value in (("order", data["rounds"][1]["order"]), ("ms", [1, 2]),
                           *(("ms", [x, 2, 3]) for x in (0, -1, float("nan"), float("inf"), True))):
            bad = deepcopy(data)
            bad["rounds"][0][key] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                tr.validate(bad)

    def test_configuration_limits(self):
        tr.configuration(1, 8192, "host", 300, 100)
        cfg = tr.configuration(35, 37, "cuda", 6, 1)
        for key, bad in (("rows", 0), ("rows", True), ("cols", 8193), ("cols", 2.0),
                         ("repeat", 0), ("repeat", 7), ("repeat", 306), ("inner", 0),
                         ("inner", True), ("inner", 101), ("backend", "cpu")):
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                tr.configuration(**dict(cfg, **{key: bad}))

    def test_failed_execution_never_publishes_success(self):
        config = tr.configuration(35, 37, "cuda", 6, 17)
        version = CompletedProcess([], 0, "synthetic compiler", "")
        ok = CompletedProcess([], 0, "", "")
        broken = dict(synthetic(), rounds=[])
        for label, compiler, responses in (
            ("missing", None, []),
            ("compile", "fake", [version, CompletedProcess([], 1, "", "bad compile")]),
            ("timeout", "fake", [version, ok, TimeoutExpired("binary", 600)]),
            ("truncated", "fake", [version, ok, CompletedProcess([], 0, "{", "")]),
            ("partial", "fake", [version, ok, CompletedProcess([], 0, json.dumps(broken), "")]),
        ):
            with self.subTest(label=label), TemporaryDirectory() as tmp:
                dest = Path(tmp) / "experiment"
                with (patch.object(tr.shutil, "which", return_value=compiler) as which,
                      patch.object(tr.subprocess, "run", side_effect=responses) as run,
                      self.assertRaises((ValueError, TimeoutExpired))):
                    tr.execute(config, dest)
                which.assert_called_once_with("nvcc")
                self.assertEqual(run.call_count, len(responses))
                failure = read(dest / "failure.json")
                self.assertEqual(failure["config"], config)
                self.assertTrue(failure["error"])
                self.assertFalse((dest / "summary.json").exists())
                self.assertFalse((dest / "report.txt").exists())

    def test_summary_write_failure_rolls_back_report(self):
        config = tr.configuration(35, 37, "host", 6, 17)
        responses = [CompletedProcess([], 0, text, "")
                     for text in ("synthetic compiler", "", json.dumps(synthetic("host")))]
        save = tr.save

        def fail_summary(path, data):
            if path.name == "summary.json":
                raise OSError("simulated summary write failure")
            save(path, data)

        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "experiment"
            with (patch.object(tr.shutil, "which", return_value="fake"),
                  patch.object(tr.subprocess, "run", side_effect=responses),
                  patch.object(tr, "save", side_effect=fail_summary),
                  self.assertRaisesRegex(OSError, "simulated summary")):
                tr.execute(config, dest)
            self.assertIn("simulated summary", read(dest / "failure.json")["error"])
            self.assertFalse((dest / "report.txt").exists())
            self.assertFalse((dest / "summary.json").exists())

    def test_existing_run_is_not_altered(self):
        with TemporaryDirectory() as tmp:
            old = Path(tmp) / "report.txt"
            old.write_text("earlier experiment", encoding="utf-8")
            with patch.object(tr.subprocess, "run") as run, self.assertRaises(FileExistsError):
                tr.execute(tr.configuration(1, 1, "host", 6, 1), tmp)
            run.assert_not_called()
            self.assertEqual(old.read_text(encoding="utf-8"), "earlier experiment")
            self.assertFalse((Path(tmp) / "failure.json").exists())


if __name__ == "__main__":
    unittest.main()
