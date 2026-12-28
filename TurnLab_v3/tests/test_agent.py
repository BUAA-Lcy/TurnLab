"""Acceptance tests. All services are local, including the test chat endpoint."""

import asyncio
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from turnlab.agent import Config, Diagnosis, experiment, main, rejection
from turnlab.agent_data import CASES, EXPECTED, STAGES, record


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rows = {stage: record("queue", CASES["queue"][0], stage) for stage in STAGES}
        self.candidate = {"stage": "queue", "evidence": self.rows["queue"]["id"]}

    def test_trace_integrity(self):
        self.assertEqual(rejection(self.candidate, self.rows, 1), "")
        for malformed in (None, 7, [], {}, {"stage": "delete", "evidence": "bad"},
                          self.candidate | {"side_effect": "yes"},
                          self.candidate | {"evidence": "invented"}):
            self.assertTrue(rejection(malformed, self.rows, 1))
        self.assertEqual(rejection(self.candidate, self.rows, 2), "missing_or_stale_rows")

    def test_ties_do_not_trigger_a_probe(self):
        self.rows["prefill"]["now"] = self.rows["prefill"]["before"] + 75
        self.assertEqual(rejection(self.candidate, self.rows, 1),
                         "need_unique_positive_maximum")


class ReplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_paired_outcomes_and_elapsed_time(self):
        data = await experiment(Config(timeout_ms=1000))
        for p in ("serial", "parallel"):
            self.assertEqual(data["summary"][p]["accuracy"], 1)
            self.assertEqual(data["summary"][p]["n"], len(EXPECTED))
        for row in data["runs"]:
            self.assertEqual(row["answer"], EXPECTED[row["case"]])
            self.assertEqual(row["status"], "accepted")
            ids = [e["row"]["id"] for e in row["trace"] if e["event"] == "tool_end"]
            self.assertEqual(len(set(row["evidence"])), 4)
            self.assertLessEqual(set(row["evidence"]), set(ids))
            times = [e["t_ms"] for e in row["trace"]]
            self.assertEqual(times, sorted(times))
            self.assertGreater(row["tool_span_ms"], 0)
            self.assertLessEqual(row["tool_span_ms"], row["evidence_span_ms"])
            self.assertLessEqual(row["evidence_span_ms"], row["latency_ms"])

    async def test_parallelism_without_flaky_stopwatch_thresholds(self):
        data = await experiment(Config(timeout_ms=1000, case="tool"))
        for row in data["runs"]:
            names = [e["tool"] for e in row["trace"]
                     if e["event"] in ("tool_start", "tool_end")]
            if row["policy"] == "parallel":
                self.assertEqual(len(set(names[:4])), 4)
            else:
                self.assertEqual(names[::2], names[1::2])
            self.assertEqual(names[-2:], ["probe/tool", "probe/tool"])

    async def test_stale_reply_cannot_publish(self):
        data = await experiment(Config(timeout_ms=1000, case="revision"))
        for row in data["runs"]:
            events = row["trace"]
            self.assertTrue(any(e["event"] == "cancelled" for e in events))
            self.assertEqual([e["version"] for e in events if e["event"] == "commit"], [2])
            stale = [e for e in events if e["event"] == "stale_dropped"]
            self.assertEqual(len(stale), 1)
            self.assertNotIn(stale[0]["row"]["id"], row["evidence"])
            self.assertEqual(stale[0]["active_version"], 2)
            self.assertEqual(row["answer"], "prefill")

    async def test_missing_essential_measurement_abstains(self):
        # A missing prefill measurement prevents a reliable ranking, even on queue.
        row = await Diagnosis(Config(timeout_ms=100, fault="slow"), "queue", "parallel").run()
        self.assertFalse(row["ok"])
        self.assertEqual(row["status"], "insufficient")
        self.assertFalse(row["evidence"])
        self.assertTrue(any(e["event"] == "timeout" and e["tool"] == "prefill"
                            for e in row["trace"]))
        self.assertFalse(any(e["event"] == "decide_start" for e in row["trace"]))

    async def test_contradictory_probe_is_not_trusted(self):
        cfg = Config(timeout_ms=1000, fault="conflict")
        row = await Diagnosis(cfg, "prefill", "parallel").run()
        self.assertEqual(row["status"], "inconclusive")
        self.assertIsNone(row["answer"])
        self.assertFalse(row["ok"])

    async def test_metadata_failure_still_verifies(self):
        row = await Diagnosis(Config(timeout_ms=1000, fault="error"), "queue", "parallel").run()
        self.assertTrue(row["ok"])
        self.assertEqual(row["status"], "degraded")

    async def test_invalid_planner_stops_after_two_attempts(self):
        class Invalid:
            async def propose(self, rows, feedback):
                return {"stage": "write", "evidence": "invented"}

        row = await Diagnosis(Config(timeout_ms=1000), "queue", "parallel", Invalid()).run()
        names = [e["event"] for e in row["trace"]]
        self.assertEqual(names.count("rejected"), 2)
        self.assertEqual(row["status"], "unverified")
        self.assertNotIn("commit", names)

    async def test_local_chat_api_repairs_bad_id(self):
        requests = []

        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                msg = json.loads(payload["messages"][-1]["content"])
                requests.append((self.path, msg))
                eid = msg["observations"]["queue"]["id"]
                decision = {"stage": "queue", "evidence": eid if len(requests) == 2 else "bad"}
                body = json.dumps({"choices": [{"message": {"content": json.dumps(decision)}}]})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body.encode())

        with HTTPServer(("127.0.0.1", 0), Endpoint) as srv:
            thread = threading.Thread(target=srv.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                cfg = Config(timeout_ms=1000, backend="openai",
                             base_url=f"http://127.0.0.1:{srv.server_port}/v1")
                with patch.dict(os.environ, {"no_proxy": "127.0.0.1", "TURNLAB_API_KEY": ""}):
                    row = await Diagnosis(cfg, "queue", "parallel").run()
            finally:
                await asyncio.to_thread(srv.shutdown)
                thread.join()
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0][0], "/v1/chat/completions")
        self.assertEqual(requests[1][1]["previous_rejection"], "invalid_evidence_id")
        self.assertNotIn("expected", requests[0][1])
        self.assertTrue(row["ok"])


class CLITests(unittest.TestCase):
    def test_cli_and_nested_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "nested" / "test.json"
            with patch("sys.argv", ["turnlab.agent", "--case", "tool", "--out", str(p),
                                     "--timeout-ms", "500", "--policy", "parallel"]), patch("builtins.print"):
                main()
            self.assertEqual(json.loads(p.read_text(encoding="utf-8"))["runs"][0]["answer"], "tool")
