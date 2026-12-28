"""Fault injection at three boundaries: tool, planner and final publication."""
import asyncio
import json
import unittest

from turnlab.agent import Config, Diagnosis
from turnlab.agent_data import record


class LocalReads(Diagnosis):
    """Same synthetic observations, without a wall-clock delay."""
    def __init__(self, *, planner=None, policy="parallel"):
        super().__init__(Config(timeout_ms=1000), "queue", policy, planner)
        self.returned = {}

    async def fetch(self, window, name):
        row = self.returned.setdefault(name, record(self.case, window, name))
        return row


class IntegrityTests(unittest.IsolatedAsyncioTestCase):
    async def damaged(self, name, change, reason, policy="parallel"):
        owner = LocalReads(policy=policy)
        owner.returned[name] = record(owner.case, owner.windows[0], name) | change
        result = await owner.run()
        trace = result["trace"]
        faults = [(e["tool"], e["version"], e["reason"]) for e in trace
                  if e["event"] == "invalid_row"]
        self.assertEqual(faults, [(name, 1, reason)])
        self.assertFalse(any(e["event"] == "tool_end" and e["tool"] == name for e in trace))
        json.dumps(result, allow_nan=False)
        return result

    def abstained(self, result, reason):
        self.assertEqual(result["status"], reason)
        self.assertIsNone(result["answer"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["evidence"], [])
        terminal = [e["event"] for e in result["trace"] if e["event"] in ("commit", "abstain")]
        self.assertEqual(terminal, ["abstain"])

    async def test_required_observation_must_belong_to_the_requested_tool(self):
        for policy in ("serial", "parallel"):
            for change, reason in [
                ({"id": "A31/v1/other"}, "wrong_id"),
                ({"id": "K84/v1/queue"}, "wrong_id"),
                ({"id": "A31/v1/queue/copy"}, "wrong_id"),
                ({"version": True}, "wrong_version"),
                ({"version": 2}, "wrong_version"),
                ({"metric": "prefill_ms"}, "wrong_metric"),
            ]:
                with self.subTest(policy=policy, change=change):
                    run = await self.damaged("queue", change, reason, policy)
                    self.abstained(run, "insufficient")
                    self.assertNotIn("decide_start", [e["event"] for e in run["trace"]])

    async def test_bad_probe_cannot_be_published_even_with_a_correct_overview(self):
        for change, reason in [
            ({"version": 2}, "wrong_version"),
            ({"id": "A31/v1/queue"}, "wrong_id"),
            ({"id": "A31/v1/probe/tool"}, "wrong_id"),
            ({"metric": "rpc_service_ms"}, "wrong_metric"),
            ({"before": False}, "invalid_value"),
        ]:
            with self.subTest(change=change):
                run = await self.damaged("probe/queue", change, reason)
                self.abstained(run, "inconclusive")

    async def test_invalid_values_and_schema_fail_closed(self):
        for value in (None, True, -3, float("nan"), float("inf"), "85", [85]):
            with self.subTest(value=value):
                run = await self.damaged("queue", {"now": value}, "invalid_value")
                self.abstained(run, "insufficient")
        for malformed in (None, [], {}, {"id": "A31/v1/queue"}):
            with self.subTest(malformed=malformed):
                owner = LocalReads()
                owner.returned["queue"] = malformed
                self.abstained(await owner.run(), "insufficient")

    async def test_bad_optional_record_is_excluded(self):
        run = await self.damaged("release", {"now": ""}, "invalid_value")
        self.assertEqual((run["status"], run["answer"], run["ok"]), ("degraded", "queue", True))
        self.assertEqual(len(run["evidence"]), 4)

    async def test_planner_cannot_turn_a_small_increase_into_the_winner(self):
        class Changed:
            async def propose(self, rows, feedback):
                rows["prefill"]["now"] = 400
                return {"stage": "prefill", "evidence": rows["prefill"]["id"]}

        run = await LocalReads(planner=Changed()).run()
        self.abstained(run, "unverified")
        self.assertEqual([e["reason"] for e in run["trace"] if e["event"] == "rejected"],
                         ["need_unique_positive_maximum"] * 2)
        self.assertFalse(any(e.get("tool", "").startswith("probe/") for e in run["trace"]))

    async def test_repair_uses_new_copy_and_trace_owns_its_data(self):
        seen = []
        reply = {"stage": "queue", "evidence": "A31/v1/queue"}

        class Correction:
            async def propose(self, rows, feedback):
                seen.append((feedback, rows["queue"]["now"]))
                rows["queue"]["now"] = 0
                return reply if feedback else dict(reply, evidence="invented")

        owner = LocalReads(planner=Correction())
        run = await owner.run()
        self.assertTrue(run["ok"])
        self.assertEqual(seen, [("", 85), ("invalid_evidence_id", 85)])
        reply.clear()
        owner.returned["queue"].clear()
        run["evidence"].clear()
        self.assertEqual(next(e["evidence"][0] for e in run["trace"]
                              if e["event"] == "commit"), "A31/v1/queue")
        self.assertEqual(next(e["proposal"]["stage"] for e in run["trace"]
                              if e["event"] == "decide_end"), "queue")
        self.assertEqual(next(e["row"]["now"] for e in run["trace"]
                              if e["event"] == "tool_end" and e["tool"] == "queue"), 85)

    async def test_publisher_rechecks_the_actual_observations(self):
        class BrokenEpoch(LocalReads):
            async def epoch(self, window):
                if mode == "unread":
                    ids = ["A31/v1/" + name for name in ("queue", "prefill", "tool", "probe/queue")]
                    return "accepted", "queue", ids
                status, answer, ids = await super().epoch(window)
                if mode == "duplicate":
                    ids[-1] = ids[0]
                if mode == "irrelevant":
                    ids[-1] = "A31/v1/release"
                if mode == "wrong_stage":
                    answer = "tool"
                return status, answer, ids

        for mode in ("unread", "duplicate", "irrelevant", "wrong_stage"):
            with self.subTest(mode=mode):
                self.abstained(await BrokenEpoch().run(), "stale")

    async def test_post_commit_stale_reply_never_enters_the_read_set(self):
        published = asyncio.Event()
        late = {}

        class AfterCommit(Diagnosis):
            async def fetch(self, window, name):
                if window.version == 1:
                    await published.wait()
                    late.update(record(self.case, window, name))
                    return late
                return record(self.case, window, name)

            def emit(self, event, version, **details):
                super().emit(event, version, **details)
                if event in ("commit", "abstain"):
                    published.set()

        result = await asyncio.wait_for(
            AfterCommit(Config(timeout_ms=1000), "revision", "parallel").run(), 2)
        events = [e["event"] for e in result["trace"]]
        self.assertTrue(result["ok"])
        self.assertEqual(events.count("commit"), 1)
        self.assertGreater(events.index("stale_dropped"), events.index("commit"))
        self.assertTrue(all(e.startswith("R57/v2/") for e in result["evidence"]))
        late.clear()
        self.assertEqual(result["trace"][events.index("stale_dropped")]["row"]["id"],
                         "R57/v1/queue")

    async def test_serial_reuse_gets_new_version_clock_and_trace(self):
        owner = Diagnosis(Config(timeout_ms=1000), "revision", "parallel")
        first = await owner.run(1)
        snapshot = json.dumps(first)
        issued = owner.issued
        second = await owner.run(2)
        self.assertEqual(snapshot, json.dumps(first))
        self.assertIsNot(first["trace"], second["trace"])
        self.assertIsNot(owner.issued, issued)
        for i, result in enumerate((first, second), 1):
            self.assertTrue(result["ok"])
            self.assertEqual(result["repeat"], i)
            events = result["trace"]
            self.assertEqual([e["version"] for e in events if e["event"] == "observe"], [1, 2])
            self.assertEqual(sum(e["event"] == "commit" for e in events), 1)
            self.assertEqual(sum(e["event"] == "stale_dropped" for e in events), 1)
            self.assertLessEqual(result["evidence_span_ms"], result["latency_ms"])

    async def test_overlapping_runs_rejected_and_owner_released_on_cancel(self):
        started, unblock = asyncio.Event(), asyncio.Event()

        class Paused(LocalReads):
            async def fetch(self, window, name):
                started.set()
                await unblock.wait()
                return await super().fetch(window, name)

        owner = Paused()
        active = asyncio.create_task(owner.run())
        try:
            await asyncio.wait_for(started.wait(), 1)
            with self.assertRaisesRegex(RuntimeError, "active"):
                await owner.run()
            self.assertFalse(active.done())
        finally:
            active.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await active
        unblock.set()
        result = await owner.run()
        self.assertTrue(result["ok"])
        self.assertNotIn("cancelled", [e["event"] for e in result["trace"]])
