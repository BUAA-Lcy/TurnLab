"""The CPU experiment is real. Probe tests use synthetic device metadata only."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from turnlab import attention, boundary
from turnlab.common import read


class DoctorTest(unittest.TestCase):

    def test_no_site_packages_or_gpu_required(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            cmd = [sys.executable, "-X", "utf8", "-S", "-m", "turnlab.boundary", "doctor", "--out", str(path)]
            proc = subprocess.run(cmd, check=True, capture_output=True)
            report = read(path)
            self.assertEqual(json.loads(proc.stdout), report)
            self.assertEqual(report["schema"], "turnlab/doctor/1")
            self.assertIn("can_try_cuda", report)
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(read(path), report)

    def test_driver_visible_pytorch_not_usable(self):
        smi = SimpleNamespace(stdout='0, "Test, GPU", 12288, fixture\n')
        module = SimpleNamespace(__version__="fixture", version=SimpleNamespace(cuda=None))
        with patch("turnlab.boundary.subprocess.run", return_value=smi), \
             patch("turnlab.boundary.import_module", return_value=module):
            report = boundary.doctor()
        self.assertEqual(report["smi"]["cards"][0]["memory_mib"], 12288)
        self.assertFalse(report["can_try_cuda"])
        self.assertTrue(report["can_try_cpu"])

    def test_smi_absent_but_cuda_visible(self):
        props = SimpleNamespace(name="fixture", total_memory=123, major=1, minor=2)
        cuda = SimpleNamespace(is_available=lambda: True, device_count=lambda: 1,
                               current_device=lambda: 0, get_device_properties=lambda _: props)
        module = SimpleNamespace(__version__="fixture", version=SimpleNamespace(cuda="x"), cuda=cuda)
        with patch("turnlab.boundary.subprocess.run", side_effect=FileNotFoundError("missing")), \
             patch("turnlab.boundary.import_module", return_value=module):
            report = boundary.doctor()
        self.assertTrue(report["smi"]["error"])
        self.assertTrue(report["can_try_cuda"])
        self.assertEqual(report["torch_cuda"]["devices"][0]["memory_bytes"], 123)


class BoundaryTest(unittest.TestCase):

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "study"

    def test_cpu_evidence(self):
        with patch("turnlab.boundary.doctor", side_effect=AssertionError("CPU must skip CUDA")):
            boundary.run(self.dest, backend="cpu", repeat=2)
        data = read(self.dest / "summary.json")
        self.assertEqual((data["schema"], data["status"], data["backend"]),
                         ("turnlab/boundary/1", "ok", "cpu"))
        self.assertIn("513", (self.dest / "report.md").read_text(encoding="utf-8"))
        self.assertEqual([(r["length"], r["pages"], r["tail_tokens"]) for r in data["rows"]],
                         [(511, 16, 1), (512, 16, 0), (513, 17, 31)])
        for row in data["rows"]:
            raw = read(self.dest / row["raw"])
            stats = next(m for m in raw["methods"] if m["name"] == "paged")
            self.assertTrue(all(row[k] == v for k, v in stats.items()))
            self.assertTrue(row["passed"])
            self.assertEqual(len(row["samples_ms"]), 2)
            self.assertGreaterEqual(row["p95_ms"], row["median_ms"])
            self.assertEqual(row["allocated_bytes"] - row["valid_bytes"], row["tail_tokens"] * 1024)
        with self.assertRaises(FileExistsError):
            boundary.run(self.dest, backend="cpu", repeat=1)
        self.assertEqual(data, read(self.dest / "summary.json"))

    def test_inside_page_and_descending_execution(self):
        visits = []
        real = attention.benchmark

        def record(args):
            visits.append(args.length)
            return real(args)

        with patch("turnlab.attention.benchmark", side_effect=record):
            boundary.run(self.dest, backend="cpu", repeat=1, page=16, length=20,
                         order="desc", layout="identity")
        data = read(self.dest / "summary.json")
        self.assertEqual(visits, [21, 20, 19])
        self.assertEqual([r["length"] for r in data["rows"]], sorted(visits))
        self.assertEqual({r["pages"] for r in data["rows"]}, {2})
        self.assertEqual(read(self.dest / "20.json")["cache"]["table"], [0, 1])

    def test_numerical_failure_keeps_evidence_without_summary(self):
        real = attention.benchmark

        def bad(args):
            data = real(args)
            if args.length == 32:
                data["methods"][-1]["passed"] = False
            return data

        with patch("turnlab.attention.benchmark", side_effect=bad), self.assertRaises(RuntimeError):
            boundary.run(self.dest, backend="cpu", length=32, repeat=1)
        self.assertEqual({p.name for p in self.dest.iterdir()}, {"31.json", "32.json", "failure.json"})
        self.assertEqual(read(self.dest / "failure.json")["length"], 32)

    def test_cuda_unavailable_never_falls_back(self):
        probe = dict(can_try_cuda=False, guidance=["cannot run"])
        with patch("turnlab.boundary.doctor", return_value=probe), self.assertRaisesRegex(
                RuntimeError, "cannot run"):
            boundary.run(self.dest)
        self.assertEqual({p.name for p in self.dest.iterdir()}, {"doctor.json", "failure.json"})
        self.assertEqual(read(self.dest / "failure.json")["backend"], "cuda")

    def test_invalid_arguments(self):
        for kwargs in [dict(length=1), dict(page=0), dict(repeat=0), dict(page=8),
                       dict(backend="auto"), dict(order="shuffle"), dict(layout="asc")]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                boundary.run(self.dest, **kwargs)
            self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
