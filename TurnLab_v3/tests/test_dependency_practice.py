"""Cross-check the linear solution against directly enumerated schedules."""
from collections import Counter
import unittest

from practice.dependency_check import exhaustive, judge, long_case, oracle, random_case, samples
from practice.dependency_solution import unprotected


class DependencyPracticeTests(unittest.TestCase):
    def test_examples_and_invalid_inputs(self):
        for name, args, expected in samples():
            with self.subTest(name=name):
                self.assertEqual(judge(unprotected, args, expected), "")
                if expected is not ValueError:
                    self.assertEqual(oracle(*args), expected)

    def test_every_four_node_graph_without_self_edges(self):
        counts = Counter()
        graphs = set()
        for args, expected in exhaustive():
            nodes, edges, reads, write = args
            self.assertEqual((nodes, reads, write), (("X", "Y", "E", "W"), ("Y", "X"), "W"))
            self.assertTrue(all(a != b for a, b in edges))
            graphs.add(frozenset(edges))
            counts[expected] += 1
            self.assertEqual(judge(unprotected, args, expected), "")
        self.assertEqual(len(graphs), 2**12)
        self.assertEqual(counts[ValueError], 4096 - 543)
        self.assertEqual(set(counts), {(), ("X",), ("Y",), ("Y", "X"), ValueError})
        self.assertEqual(counts[("X",)], counts[("Y",)])

    def test_random_orders_and_edge_reversal_in_input(self):
        for seed in range(1505, 2005):
            args, expected = random_case(seed)
            self.assertEqual(judge(unprotected, args, expected), "", seed)
            nodes, edges, reads, write = args
            changed = (nodes[::-1], edges[::-1], reads[::-1], write)
            answer = ValueError if expected is ValueError else expected[::-1]
            self.assertEqual(judge(unprotected, changed, answer), "", seed)

    def test_long_chain_and_cycle_beyond_write(self):
        args, expected = long_case(20_000)
        self.assertEqual(unprotected(*args), expected)
        nodes, edges, reads, write = args
        with self.assertRaises(ValueError):
            unprotected(nodes, edges + ((nodes[-1], nodes[-3]),), reads, write)

    def test_one_path_suffices_and_write_can_have_successors(self):
        # The X → F branch does not reach W. The X → E → W branch does.
        nodes = ("W", "X", "Y", "E", "F", "Z")
        edges = (("X", "F"), ("X", "E"), ("E", "W"), ("W", "Y"))
        self.assertEqual(unprotected(nodes, edges, ("Z", "X", "Y"), "W"), ("Z", "Y"))

    def test_reject_malformed_values_even_when_no_reads(self):
        nodes = ("W", "E", "F")
        for args in [
            (nodes, (([], "W"),), (), "W"),
            (nodes, (None,), (), "W"),
            (nodes, (("F", "E", "W"),), (), "W"),
            (nodes, (("F", "E"), ("F", "E")), (), "W"),
            (nodes, (), ([],), "W"),
            (nodes, (), (), None),
            (nodes + ("",), (), (), "W"),
        ]:
            with self.subTest(args=args):
                self.assertEqual(judge(unprotected, args, ValueError), "")

    def test_checker_identifies_wrong_decision_order_and_failure_mode(self):
        def direct(nodes, edges, reads, write):
            return tuple(r for r in reads if (r, write) not in edges)

        _, args, want = samples()[0]
        self.assertIn("期望", judge(direct, args, want))
        args = (("X", "Y", "W"), (), ("Y", "X"), "W")
        for faulty in [(), ("X", "Y"), ["Y", "X"]]:
            self.assertIn("期望", judge(lambda *unused: faulty, args, ("Y", "X")))
        cyclic = (args[0], (("X", "Y"), ("Y", "X")), (), "W")
        self.assertIn("应抛出", judge(lambda *unused: ValueError, cyclic, ValueError))

        def destructive(nodes, edges, reads, write):
            edges.clear()
            raise ValueError

        invalid = (args[0], [("X", "Y")], (), "W")
        self.assertIn("输入被改动", judge(destructive, invalid, ValueError))


if __name__ == "__main__":
    unittest.main()
