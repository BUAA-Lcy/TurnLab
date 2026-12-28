"""Cross-check the §27.7 exercise with the book and TurnLab's capacity model."""
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
import unittest

from turnlab.capacity import budget
from turnlab.recovery import costs, main, prefix_bytes, resume


class RecoveryTest(unittest.TestCase):
    def test_section_27_7(self):
        case = (90, 20, 1, 25, 65)
        self.assertEqual(costs(*case), {"local": 90, "recompute": 85, "move": 68})
        self.assertEqual(resume(*case), ("move", 68))
        self.assertEqual(resume(*case, overlap=True), ("move", 48))
        self.assertEqual(resume(*case, space=False), ("local", 90))
        self.assertEqual(resume(90, 20, 1, 12.5, 65), ("recompute", 85))
        self.assertEqual(resume(85, 20, 1, 0, 65), ("local", 85))

    def test_unavailable_and_ties(self):
        self.assertEqual(costs(90, 20, 1, 25, 65, space=False, overlap=True), {"local": 90})
        self.assertEqual(costs(90, 20, 1, 0, 65), {"local": 90, "recompute": 85})
        self.assertEqual(resume(68, 20, 1, 25, 48), ("local", 68))
        self.assertEqual(resume(90, 20, 1, 25, 48), ("recompute", 68))
        self.assertEqual(resume(90, 55, 1, 25, 65, overlap=True), ("move", 55))

    def test_shape_matches_capacity_model(self):
        self.assertEqual(prefix_bytes()["valid_bytes"], 2**30)
        self.assertEqual(prefix_bytes(160 * 16)["valid_bytes"], 320 * 2**20)
        for t in (1, 511, 512, 513, 8192):
            for p in (16, 32, 64):
                self.assertEqual(prefix_bytes(t, page=p)["allocated_bytes"],
                                 budget(context=t, page=p)["per_request_gib"] * 2**30)
        self.assertEqual(prefix_bytes(513, page=32, layers=1, kv_heads=2, dim=64),
                         dict(layer_token_bytes=512, token_bytes=512, pages=17, tail_slots=31,
                              valid_bytes=262656, allocated_bytes=278528))

    def test_rejects_invalid_inputs(self):
        for name in ("tokens", "layers", "kv_heads", "dim", "kv_bytes", "page"):
            for bad in (True, 0, -1, 0.25):
                with self.assertRaises(ValueError):
                    prefix_bytes(**{name: bad})
        for bad in (float("nan"), float("inf"), -1, False):
            with self.assertRaises(ValueError):
                resume(90, 20, 1, bad, 65)
        with self.assertRaises(ValueError):
            resume(90, 20, 1, 25, 65, space="false")

    def test_cli_transfer_policy(self):
        for flags, payload in (([], 262656), (["--whole-pages"], 278528)):
            args = ["recovery", "--tokens", "513", "--page", "32", "--layers", "1",
                    "--kv-heads", "2", "--dim", "64", *flags]
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                main()
            self.assertIn(f"每请求传 {payload} B", output.getvalue())


if __name__ == "__main__":
    unittest.main()
