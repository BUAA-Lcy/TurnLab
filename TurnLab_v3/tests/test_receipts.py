"""Replay the nine classroom scenes, then change one fact at a time."""
import asyncio
from copy import deepcopy
import json
import unittest

from turnlab.receipts import Controlled, capture, verify


def event(run, kind, **fields):
    return next(e for e in run["trace"] if e["event"] == kind
                and all(e.get(k) == v for k, v in fields.items()))


def move_before(run, source, target):
    """Preserve the ordered clock readings so only causal order is tested."""
    trace = run["trace"]
    times = [e["t_ms"] for e in trace]
    trace.remove(source)
    trace.insert(trace.index(target), source)
    for e, t in zip(trace, times):
        e["t_ms"] = t


class BarrierTests(unittest.IsolatedAsyncioTestCase):
    async def test_repeated_runs_wait_for_the_current_release(self):
        for scene in ("before", "after"):
            with self.subTest(scene=scene):
                owner = Controlled(scene)
                for repeat in (1, 2):
                    previous = owner.resume_old, owner.discarded
                    run = await owner.run(repeat)
                    self.assertIsNot(previous[0], owner.resume_old)
                    self.assertIsNot(previous[1], owner.discarded)
                    self.assertTrue(owner.discarded.is_set())
                    order = [e["event"] for e in run["trace"]
                             if e["event"] in ("commit", "stale_dropped")]
                    expected = ["stale_dropped", "commit"]
                    self.assertEqual(order, expected if scene == "before" else expected[::-1])
                    self.assertEqual(run["answer"], "prefill")
                    self.assertTrue(all("/v2/" in item for item in run["evidence"]))

    def test_unknown_scene_does_not_fall_back_to_normal_parallel_run(self):
        with self.assertRaises(ValueError):
            Controlled("befroe")


class VerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Read a fresh, JSON-compatible copy on every test. No GPU or archive needed.
        cls.recording = json.dumps(asyncio.run(capture()), allow_nan=False)

    def setUp(self):
        self.data = json.loads(self.recording)
        self.runs = self.data["runs"]

    def test_replay_covers_all_outcomes(self):
        self.assertEqual({k: r["status"] for k, r in self.runs.items()}, {
            "before": "accepted", "after": "accepted",
            "serial": "accepted", "parallel": "accepted", "repair": "accepted",
            "optional": "degraded", "timeout": "insufficient",
            "swapped": "insufficient", "conflict": "inconclusive",
        })
        self.assertEqual(self.runs["serial"]["evidence"], self.runs["parallel"]["evidence"])
        verify(self.data)

    def test_independent_parallel_replies_may_arrive_in_either_order(self):
        run = self.runs["parallel"]
        replies = [e for e in run["trace"] if e["event"] == "tool_end"]
        move_before(run, replies[1], replies[0])
        verify(self.data)

    def test_malformed_or_incomplete_records(self):
        for invalid in (None, [], {}, {"schema": "unknown"}, {"runs": []}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                verify(invalid)
        del self.runs["after"]
        with self.assertRaises(ValueError):
            verify(self.data)

    def test_summary_and_boolean_type_confusion(self):
        for field, bad_value in (("repeat", True), ("repeat", 0), ("version", True),
                                 ("ok", 1), ("expected", "tool"), ("answer", "tool")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                data = deepcopy(self.data)
                data["runs"]["parallel"][field] = bad_value
                verify(data)

    def test_stale_reply_must_respect_both_barriers(self):
        for kind, fields in (("observe", {"version": 2}), ("commit", {})):
            with self.subTest(target=kind), self.assertRaises(ValueError):
                data = deepcopy(self.data)
                run = data["runs"]["before"]
                move_before(run, event(run, "stale_dropped"), event(run, kind, **fields))
                verify(data)

    def test_after_scene_cannot_drop_the_reply_before_publication(self):
        run = self.runs["after"]
        move_before(run, event(run, "stale_dropped"), event(run, "commit"))
        with self.assertRaises(ValueError):
            verify(self.data)

    def test_matching_summary_cannot_hide_stale_citations(self):
        run = self.runs["before"]
        old = event(run, "stale_dropped")["row"]["id"]
        run["evidence"][0] = event(run, "commit")["evidence"][0] = old
        with self.assertRaises(ValueError):
            verify(self.data)

    def test_faults_and_corrections_need_their_own_evidence(self):
        for scene, kind, change in (
            ("repair", "rejected", {"reason": "unknown_stage"}),
            ("repair", "decide_end", {"attempt": 1}),
            ("swapped", "invalid_row", {"row": {"id": "extra"}}),
            ("optional", "error", {"event": "timeout"}),
            ("timeout", "abstain", {"evidence": ["extra"]}),
            ("conflict", "decide_end", {"proposal": {"stage": "tool", "evidence": "bogus"}}),
            ("before", "stale_dropped", {"active_version": 1}),
        ):
            with self.subTest(scene=scene, kind=kind), self.assertRaises(ValueError):
                data = deepcopy(self.data)
                event(data["runs"][scene], kind).update(change)
                verify(data)

    def test_overlapping_serial_reads_are_invalid(self):
        run = self.runs["serial"]
        move_before(run, event(run, "tool_start", tool="prefill"), event(run, "tool_end"))
        with self.assertRaises(ValueError):
            verify(self.data)

    def test_clock_and_durations_have_to_agree(self):
        for field, value in (("latency_ms", float("nan")), ("drain_ms", -1),
                             ("tool_span_ms", 0), ("evidence_span_ms", float("inf"))):
            with self.subTest(field=field), self.assertRaises(ValueError):
                data = deepcopy(self.data)
                data["runs"]["serial"][field] = value
                verify(data)
        event(self.runs["parallel"], "decide_end")["t_ms"] = -1
        with self.assertRaises(ValueError):
            verify(self.data)
