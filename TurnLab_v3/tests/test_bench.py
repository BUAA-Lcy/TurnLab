"""Run from the repository root: python -m unittest discover -s tests -p test_bench.py."""
import asyncio
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from turnlab.bench import (
    StreamError, dist, events, local_port, main, make_record, summarize,
)


class BenchTest(unittest.TestCase):
    def test_percentiles(self):
        self.assertIsNone(dist([None])["p50"])
        self.assertEqual(dist(range(1, 13))["p95"], 12)
        self.assertEqual(dist(range(1, 21))["p95"], 19)

    def test_url(self):
        self.assertEqual(local_port("http://127.0.0.1:8000/v1/"), 8000)
        for text in ("https://example.org/v1", "http://127.0.0.1:8000/v1?data=1",
                     "http://user@127.0.0.1:8000/v1", "http://127.0.0.1:8000/v2"):
            with self.assertRaises(ValueError):
                local_port(text)

    def test_intervals_and_rate(self):
        row = make_record(1, 0, 100, [20, 35, 75], {"completion_tokens": 6}, "stop", None)
        self.assertEqual(row["itl_ms"], [15, 40])
        self.assertEqual(row["tpot_ms"], 11)
        self.assertFalse(row["events_equal_tokens"])
        broken = make_record(2, 0, 200, [111], {}, None, "timeout")
        summary = summarize([row, broken], .2)
        self.assertEqual(summary["tokens_per_s"], 30)
        self.assertEqual(summary["requests_per_s"], 5)
        self.assertEqual(summary["e2e_ms"]["p95"], 100)
        self.assertEqual(summary["attempt_ms"]["p95"], 200)
        self.assertEqual(summary["ttft_ms"]["count"], 1)
        no_usage = make_record(3, 0, 50, [2], {}, "stop", None)
        self.assertIsNone(summarize([row, no_usage], .5)["tokens_per_s"])
        self.assertIsNone(no_usage["tpot_ms"])

    def scratch(self, *args):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            out = Path(folder) / "sub" / "test.json"
            code = main(["--mock", "--out", str(out), *args])
            return code, json.loads(out.read_text(encoding="utf-8"))

    def test_stream(self):
        code, run = self.scratch("--requests", "4", "--concurrency", "2",
                                 "--warmup", "1", "--max-tokens", "3")
        self.assertEqual(code, 0)
        self.assertEqual(run["backend"], "mock")
        self.assertEqual(run["summary"]["successes"], 4)
        self.assertEqual(len(run["warmup_records"]), 1)
        for row in run["records"]:
            self.assertEqual(len(row["event_ms"]), 3)  # role-only and usage skipped
            self.assertLessEqual(row["ttft_ms"], row["e2e_ms"])
            self.assertAlmostEqual(row["tpot_ms"], sum(row["itl_ms"]) / 2)
        self.assertEqual(run["summary"]["itl_ms"]["count"], 8)

    def test_http_error_and_single_token(self):
        code, run = self.scratch("--requests", "6", "--warmup", "0",
                                 "--mock-fail-every", "3", "--max-tokens", "1")
        self.assertEqual(code, 1)
        self.assertEqual(run["summary"]["failures"], 2)
        self.assertEqual(run["records"][2]["error"], "http_503")
        self.assertEqual(run["summary"]["tpot_ms"]["count"], 0)
        self.assertIsNone(run["summary"]["tpot_ms"]["p95"])

    def test_timeout(self):
        code, run = self.scratch("--mock-first-ms", "500", "--max-tokens", "1",
                                 "--timeout", "0.03", "--requests", "1", "--warmup", "0")
        self.assertEqual(code, 1)
        self.assertEqual(run["summary"]["timeouts"], 1)
        self.assertEqual(run["summary"]["requests_per_s"], 0)


class FrameTest(unittest.IsolatedAsyncioTestCase):
    async def test_utf8_and_chunk_boundaries(self):
        stream = asyncio.StreamReader()
        stream.feed_data(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                         b"Transfer-Encoding: chunked\r\n\r\n")
        body = ': key\n\ndata: {"text":\ndata: "流"}\n\ndata: [DONE]\n\n'.encode()
        for byte in body:
            stream.feed_data(b"1\r\n" + bytes([byte]) + b"\r\n")
        stream.feed_data(b"0\r\n\r\n")
        stream.feed_eof()
        self.assertEqual([item async for item in events(stream)], [{"text": "流"}])

    async def test_missing_done(self):
        stream = asyncio.StreamReader()
        stream.feed_data(b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream\r\n\r\n"
                         b"data: {}\r\n\r\n")
        stream.feed_eof()
        with self.assertRaisesRegex(StreamError, "missing_done"):
            async for _ in events(stream):
                pass


if __name__ == "__main__":
    unittest.main()

