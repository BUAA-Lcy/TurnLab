from contextlib import redirect_stdout, redirect_stderr
import io
from unittest.mock import patch
import unittest

from turnlab import streams
from practice.dependency_solution import unprotected


class TestOrders(unittest.TestCase):
    def test_single_wait_one_counterexample(self):
        c = streams.scenario()
        self.assertEqual((len(c["orders"]), c["wrong"], c["witness"]), (10, 1, "YFWXE"))
        self.assertEqual(streams.replay("YFWXE"), [7, 3])
        self.assertEqual(streams.replay("YFXWE"), [3, 3])
        self.assertEqual(streams.replay("WXYEF"), [7, 7])
        self.assertEqual(streams.replay("XEWYF"), [3, 7])

    def test_three_safe_and_early_marker(self):
        direct = streams.scenario(wait="EF")
        join = streams.scenario(join=True)
        self.assertEqual(len(direct["orders"]), 6)
        self.assertEqual(set(join["orders"]), {"XYEFW", "XEYFW", "YXEFW"})
        self.assertEqual(join["orders"], streams.scenario(join=True, wait="EF")["orders"])
        self.assertEqual(join["paths"], {"X": "XEFW", "Y": "YFW"})
        early = streams.scenario(early=True, join=True, wait="EF")
        self.assertEqual({p for p in early["orders"] if 7 in streams.replay(p)}, {"YEFWX", "EYFWX"})
        self.assertEqual(early["paths"]["X"], "")

    def test_early_release_can_be_invisible_in_read_values(self):
        c = streams.scenario()
        early = [o for o, n in c['release'].items() if not set("XY") <= set(o[:n])]
        self.assertEqual(set(early), {"YFXEW", "YFXWE", "YFWXE"})
        self.assertEqual([streams.replay(o) for o in early].count([3, 3]), 2)
        data = streams.material()
        data["cases"][0]["release"]["YFXWE"] = 3
        with self.assertRaises(ValueError):
            streams.verify(data)

    def test_all_orders_match_reverse_graph_practice(self):
        data = streams.material()
        streams.verify(data)
        rows = data["cases"]
        self.assertEqual((len(rows), sum(len(c["orders"]) for c in rows),
                          sum(c["wrong"] == 0 for c in rows)), (16, 210, 3))
        for c in rows:
            edges = tuple(map(tuple, c["edges"]))
            missing = tuple(x for x in "XY" if not c["paths"][x])
            self.assertEqual(unprotected(tuple(streams.NODES), edges, ("X", "Y"), "W"), missing)

    def test_mistakes_are_detected(self):
        for key, value in (("wrong", True), ("witness", "YFXWE"), ("orders", ["YFWXE"]*10),
                           ("edges", ["XE", "YF", "EW"]), ("paths", {"X": "XEW", "Y": "YFW"}),
                           ("early", 0), ("wait", "")):
            data = streams.material()
            data["cases"][0][key] = value
            with self.assertRaises(ValueError, msg=key):
                streams.verify(data)
        with self.assertRaises(ValueError):
            streams.verify({"cases": []})

    def test_bad_options_and_forbidden_order(self):
        for args in [(None,), (False, 0), (True, True, "FE")]:
            with self.assertRaises(ValueError):
                streams.scenario(*args)
        for order in ("", "YFXWEW", "XYEWW", "abcde", None):
            with self.assertRaises(ValueError):
                streams.replay(order)
        with patch("sys.argv", ["streams", "--join", "--order", "YFWXE"]), redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as ctx:
                streams.main()
            self.assertEqual(ctx.exception.code, 2)
            self.assertIn("E → F", err.getvalue())
        with patch("sys.argv", ["streams", "--order", "YFWXE"]), redirect_stdout(io.StringIO()) as out:
            streams.main()
            self.assertIn("X 第三个值 7，Y 第三个值 3", out.getvalue())

