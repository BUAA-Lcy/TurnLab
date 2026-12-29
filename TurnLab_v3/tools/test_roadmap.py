"""Check the published plan against the same source used by the CLI and both HTML files."""
from copy import deepcopy
import json
import unittest

from tools.catalog import COURSE, compile_catalog, load
from tools.roadmap import GUIDE, guide_table, next_lesson, timeline


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.data = load()

    def test_order_and_links(self):
        stages = list(timeline(self.data))
        self.assertEqual([s["span"] for s in stages], ["1", "2–3", "4–5", "6–7", "8–9", "10–12"])
        self.assertEqual(stages[0]["lessons"], ["00", "03", "08", "09"])
        lessons = [z for s in stages for z in s["lessons"]]
        self.assertEqual(lessons, self.data["paths"][0]["order"])
        self.assertEqual(lessons[-1], "12")
        self.assertEqual([next_lesson(self.data, k) for k in lessons], lessons[1:] + [None])
        for stage in stages:
            for key in ("local", "gpu", "question", "links"):
                self.assertTrue(stage[key])
            self.assertNotEqual(stage["local"], stage["gpu"])

    def test_reject_bad_plan(self):
        course = json.loads((COURSE / "catalog.json").read_text(encoding="utf-8"))
        for change in ({"lessons": ["00", "08", "09"]}, {"lessons": ["03", "00", "08", "09"]},
                       {"weeks": 0}, {"weeks": 3}, {"review": ["17"]}):
            raw = deepcopy(course)
            raw["stages"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                compile_catalog(raw)

    def test_writable_guide_is_current(self):
        self.assertIn(guide_table(self.data), GUIDE.read_text(encoding='utf-8'))

    def test_lab_anchors(self):
        text = (COURSE / "textbook.html").read_text(encoding="utf-8")
        for anchor in ("ch7-4", "ch8-5", "ch13-4", "ch16-4"):
            self.assertIn('id="' + anchor + '"', text)
