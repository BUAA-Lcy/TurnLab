"""Cross-check the counterexample by reasoning about page 1, independent of page accounting."""
from copy import deepcopy
import json
import unittest

from turnlab import lease


class LeaseExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(json.dumps(lease.material()))

    def test_registered_readers_always_see_the_original_inputs(self):
        lease.verify(self.report)
        self.assertEqual(len(self.report["cases"]), 12)
        for case in self.report["cases"]:
            for k in ("held", "barrier"):
                observations = [f["observed"] for f in case[k]["frames"] if f["observed"]]
                self.assertEqual([o["values"] for o in observations[:-2]],
                                 [[1, 2, 3]] * case["readers"])
                self.assertEqual(observations[-2]["mean"], "5/2")
                self.assertEqual(observations[-1]["values"], [7, 8, 9, 10][:case["need"]*2])
                for f in case[k]["frames"]:
                    for j in range(case["pages"]):
                        self.assertGreaterEqual(f["holds"][j], sum(j in v for v in f["pending"].values()))
                self.assertEqual(case[k]["frames"][-1]["free"], case["pages"])

    def test_schedule_deadlines_are_derived_from_spare_pages(self):
        faster = same = overwritten = 0
        for case in self.report["cases"]:
            short = case["need"] - (case["pages"] - 3)
            a, b, c = (case[k]["wait"] for k in lease.POLICIES)
            self.assertEqual(a, 0 if short <= 1 else 3)
            self.assertEqual(b, 0 if short <= 0 else case["readers"] if short == 1 else 3)
            self.assertEqual(c, 0 if short <= 0 else 3)
            faster += b < c
            same += b == c
            overwritten += case["unsafe"]["frames"][5]["observed"]["mean"] != "2"
        self.assertEqual((faster, same, overwritten), (4, 8, 10))

    def test_full_capacity_can_hide_an_error(self):
        # C needs a pair of pages. The stale mapping still sees old list contents,
        # but page 1 had already been declared free at t=3.
        trace = lease.experiment(3, 1, 2, "unsafe")["frames"]
        self.assertEqual(trace[3]["refs"][1], 0)
        self.assertIn(1, trace[3]["pending"]["X"])
        self.assertEqual(trace[5]["observed"]["mean"], "2")
        self.assertEqual(trace[7]["tables"]["C"], [0, 1])

    def test_a_free_page_does_not_fix_the_first_fit_rule(self):
        case = lease.experiment(4, 1, 1, "unsafe")
        correct = lease.experiment(4, 1, 1, "held")
        self.assertEqual(case["admit"], correct["admit"])
        self.assertEqual(case["frames"][4]["tables"]["C"], [1])
        self.assertEqual(correct["frames"][4]["tables"]["C"], [3])
        self.assertNotEqual(case["frames"][5]["observed"], correct["frames"][5]["observed"])

    def test_a_record_is_not_accepted_on_the_basis_of_its_last_frame(self):
        for t, field, wrong in [(0, "free", True), (1, "cells", [[1, 2], [3, None], [0, 4]]),
                                (2, "pending", {}), (3, "holds", [0, 0, 0]), (4, "admitted", 4),
                                (5, "observed", {"name": "X", "values": [1, 1, 4], "mean": "2"}),
                                (6, "t", 5), (7, "tables", {}), (8, "refs", [0, 0, 1])]:
            broken = deepcopy(self.report)
            broken["cases"][0]["held"]["frames"][t][field] = wrong
            with self.subTest(t=t), self.assertRaises(ValueError):
                lease.verify(broken)

    def test_illegal_conditions(self):
        for args in ((2, 1, 1), (3, True, 1), (4, 3, 1), (5, 1, 0), (3, 1, 1.0)):
            with self.assertRaises(ValueError):
                lease.experiment(*args, "held")
        with self.assertRaises(ValueError):
            lease.experiment(3, 1, 1, "release")

