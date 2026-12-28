"""Bounded closed-loop streaming benchmark for a local chat-completions endpoint.

This lab creates one TCP connection per request. Only loopback HTTP is accepted.
It does not use a proxy, follow redirects, log response text or save credentials.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import nullcontext, suppress
from dataclasses import asdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import time
from urllib.parse import urlsplit

from .mock_server import MockConfig, temporary_mock

DEFAULT_URL = "http://127.0.0.1:8000/v1"
MAX_FRAME = 1 << 20


class StreamError(Exception):
    """A bounded diagnostic code, never raw data returned by the model."""


def local_port(url):
    u = urlsplit(url)
    if (u.scheme != "http" or u.hostname != "127.0.0.1" or u.username is not None
            or u.password is not None or u.query or u.fragment or not u.port
            or u.path.rstrip("/") != "/v1"):
        raise ValueError("use http://127.0.0.1:PORT/v1")
    return u.port


def dist(values):
    """Nearest-rank percentiles, excluding absent values rather than imputing 0."""
    ordered = sorted(x for x in values if x is not None)

    def quantile(q):
        return ordered[math.ceil(q * len(ordered)) - 1] if ordered else None

    return {"count": len(ordered), "p50": quantile(.50), "p95": quantile(.95),
            "p99": quantile(.99), "max": quantile(1.0)}


async def body_lines(reader: asyncio.StreamReader):
    """Split SSE lines after HTTP framing; transport chunks can split UTF-8."""
    status = (await reader.readline()).split()
    if len(status) < 2 or not status[1].isdigit() or len(status[1]) != 3:
        raise StreamError("invalid_status")
    if status[1] != b"200":
        raise StreamError("http_" + status[1].decode("ascii"))
    headers = {}
    for _ in range(128):
        line = await reader.readline()
        if line == b"\r\n":
            break
        key, sep, value = line.partition(b":")
        if not sep:
            raise StreamError("invalid_headers")
        headers[key.strip().lower()] = value.strip().lower()
    else:
        raise StreamError("header_limit")
    if b"text/event-stream" not in headers.get(b"content-type", b""):
        raise StreamError("not_sse")
    if headers.get(b"content-encoding", b"identity") != b"identity":
        raise StreamError("unexpected_encoding")

    if headers.get(b"transfer-encoding") == b"chunked":
        buf = b""
        while True:
            size = int((await reader.readline()).split(b";", 1)[0], 16)
            if not 0 <= size <= MAX_FRAME:
                raise StreamError("chunk_limit")
            if size == 0:
                break
            buf += await reader.readexactly(size)
            if await reader.readexactly(2) != b"\r\n":
                raise StreamError("chunk_frame")
            while b"\n" in buf:
                line, _, buf = buf.partition(b"\n")
                yield line.rstrip(b"\r")
            if len(buf) > MAX_FRAME:
                raise StreamError("line_limit")
    else:
        # The request explicitly asks the server to close the connection.
        while line := await reader.readline():
            yield line.rstrip(b"\r\n")


async def events(reader):
    parts = []
    size = 0
    async for line in body_lines(reader):
        if line.startswith(b"data:"):
            parts.append(line[5:].lstrip(b" "))
            size += len(line)
            if size > MAX_FRAME:
                raise StreamError("event_limit")
        elif not line and parts:
            payload = b"\n".join(parts)
            if payload.strip() == b"[DONE]":
                return
            yield json.loads(payload)
            parts.clear()
            size = 0
    raise StreamError("missing_done")


def prompt(index, lines, mode):
    # Only move the request ID: both variants have nearly the same input length.
    # Check prompt_tokens rather than assuming identical tokenization.
    marker = f"Request {index:08d}. "
    prefix = "The scheduler admits a fixed number of independent tasks.\n" * lines
    task = "Count from 1 to 100, separating numbers with spaces. Output only numbers."
    return (prefix + marker if mode == "shared" else marker + prefix) + task


def make_record(index, start_ms, elapsed_ms, times, usage, finish, error):
    n = usage.get("completion_tokens")
    if type(n) is not int or n < 1:
        n = None
    intervals = [t2 - t1 for t1, t2 in zip(times, times[1:])]
    # We can observe text frames, not exact token arrival times inside one frame.
    tpot = ((times[-1] - times[0]) / (n - 1)
            if n and n > 1 and len(times) > 1 else None)
    return {
        "id": index, "start_ms": start_ms, "ok": error is None, "error": error,
        "e2e_ms": elapsed_ms, "ttft_ms": times[0] if times else None,
        "tpot_ms": tpot, "event_ms": times, "itl_ms": intervals,
        "finish_reason": finish, "completion_tokens": n,
        "prompt_tokens": usage.get("prompt_tokens"),
        "events_equal_tokens": len(times) == n if n else None,
    }


async def request(index, origin, cfg, port, key):
    text = prompt(index, cfg.prefix_lines, cfg.prefix_mode)
    data = json.dumps({
        "model": cfg.model, "temperature": 0, "max_tokens": cfg.max_tokens,
        "messages": [{"role": "user", "content": text}],
        "stream": True, "stream_options": {"include_usage": True},
    }).encode()
    headers = [
        "POST /v1/chat/completions HTTP/1.1", f"Host: 127.0.0.1:{port}",
        "Content-Type: application/json", "Accept: text/event-stream",
        "Connection: close", f"Content-Length: {len(data)}",
        f"X-Turnlab-Request: {index}",
    ]
    if key:
        headers.append("Authorization: Bearer " + key)
    wire = ("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + data

    usage, times = {}, []
    writer = error = finish = None
    t0 = time.perf_counter()
    try:
        async with asyncio.timeout(cfg.timeout):
            reader, writer = await asyncio.open_connection("127.0.0.1", port, limit=MAX_FRAME)
            writer.write(wire)
            await writer.drain()
            async for obj in events(reader):
                if not isinstance(obj, dict) or obj.get("error"):
                    raise StreamError("api_error")
                if isinstance(obj.get("usage"), dict):
                    usage = obj["usage"]
                choices = obj.get("choices")
                if not choices:  # The final usage event often has an empty list.
                    continue
                choice = choices[0]
                if choice.get("finish_reason") is not None:
                    finish = choice["finish_reason"]
                delta = choice.get("delta") or {}
                if any(isinstance(delta.get(k), str) and delta[k]
                       for k in ("content", "reasoning", "reasoning_content")):
                    times.append((time.perf_counter() - t0) * 1000)
            if not times:
                raise StreamError("empty_output")
            if finish not in ("stop", "length"):
                raise StreamError("unexpected_finish")
    except TimeoutError:
        error = "timeout"
    except StreamError as exc:
        error = str(exc)
    except (OSError, asyncio.IncompleteReadError) as exc:
        error = type(exc).__name__
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        error = "malformed_stream"
    finally:
        end = time.perf_counter()
        if writer:
            writer.close()
            with suppress(OSError, TimeoutError):
                await asyncio.wait_for(writer.wait_closed(), 0.5)
    return make_record(index, (t0 - origin) * 1000, (end - t0) * 1000,
                       times, usage, finish, error)


def summarize(records, elapsed):
    good = [r for r in records if r["ok"]]
    tokens = [r["completion_tokens"] for r in good]
    measured = bool(tokens) and all(n is not None for n in tokens)
    return {
        "requests": len(records), "successes": len(good),
        "failures": len(records) - len(good),
        "timeouts": sum(r["error"] == "timeout" for r in records),
        "elapsed_s": elapsed,
        "requests_per_s": len(good) / elapsed,
        "tokens_per_s": sum(tokens) / elapsed if measured else None,
        "ttft_ms": dist(r["ttft_ms"] for r in good),
        "tpot_ms": dist(r["tpot_ms"] for r in good),
        "itl_ms": dist(x for r in good for x in r["itl_ms"]),
        "e2e_ms": dist(r["e2e_ms"] for r in good),
        "attempt_ms": dist(r["e2e_ms"] for r in records),
    }


async def measure(cfg, port, key):
    warm_start = time.perf_counter()
    warm = [await request(-i - 1, warm_start, cfg, port, key) for i in range(cfg.warmup)]
    pending = iter(range(1, cfg.requests + 1))
    records = []

    async def worker():
        for i in pending:
            records.append(await request(i, start, cfg, port, key))

    start = time.perf_counter()
    await asyncio.gather(*(worker() for _ in range(min(cfg.concurrency, cfg.requests))))
    elapsed = time.perf_counter() - start
    records.sort(key=lambda row: row["id"])
    return warm, records, summarize(records, elapsed)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mock", action="store_true", help="use a temporary loopback fixture")
    p.add_argument("--base-url", default=DEFAULT_URL)
    p.add_argument("--model", default="turnlab-local")
    p.add_argument("--requests", type=int, default=12)
    p.add_argument("--concurrency", type=int, default=3)
    p.add_argument("--warmup", type=int, default=2)
    p.add_argument("--timeout", type=float, default=15.0, help="seconds per request")
    p.add_argument("--max-tokens", type=int, default=12)
    p.add_argument("--prefix-mode", choices=("shared", "unique"), default="shared")
    p.add_argument("--prefix-lines", type=int, default=8)
    p.add_argument("--mock-slots", type=int, default=2)
    p.add_argument("--mock-first-ms", type=float, default=25)
    p.add_argument("--mock-step-ms", type=float, default=4)
    p.add_argument("--mock-fail-every", type=int, default=0)
    p.add_argument("--out", type=Path, default=Path("runs/bench.json"))
    args = p.parse_args(argv)
    if not (1 <= args.requests <= 10_000 and 1 <= args.concurrency <= 128 and
            0 <= args.warmup <= 1000 and 1 <= args.max_tokens <= 512 and
            0 <= args.prefix_lines <= 1024 and math.isfinite(args.timeout)
            and args.timeout > 0):
        p.error("check requests [1,10000], concurrency [1,128], warmup [0,1000], "
                "max tokens [1,512], prefix lines [0,1024] and timeout > 0")
    if args.mock and (args.base_url != DEFAULT_URL or args.model != "turnlab-local"):
        p.error("--mock uses its own temporary endpoint and turnlab-local")
    try:
        local_port(args.base_url)
        mock_cfg = MockConfig(args.mock_slots, args.mock_first_ms, args.mock_step_ms,
                              args.mock_fail_every)
    except ValueError as err:
        p.error(str(err))
    key = "" if args.mock else os.environ.get("TURNLAB_API_KEY", "")
    if key and (not key.isascii() or not key.isprintable() or " " in key):
        p.error("TURNLAB_API_KEY must contain printable non-space ASCII characters")
    manager = temporary_mock(mock_cfg) if args.mock else nullcontext(args.base_url)
    stamp = datetime.now(timezone.utc).isoformat()
    with manager as url:
        warm, records, summary = asyncio.run(measure(args, local_port(url), key))
    config = {k: v for k, v in vars(args).items() if k not in ("out", "base_url")
              and not k.startswith("mock")}
    config["base_url"] = "temporary_loopback" if args.mock else args.base_url
    if args.mock:
        config["mock"] = asdict(mock_cfg)
    result = {
        "backend": "mock" if args.mock else "server",
        "created_utc": stamp, "python": platform.python_version(), "config": config,
        "summary": summary, "warmup_records": warm, "records": records,
        "metric_notes": {
            "ttft_ms": "First nonempty text or reasoning frame, including connect.",
            "tpot_ms": "First-to-last text span / (usage.completion_tokens - 1).",
            "itl_ms": "Text frame gaps, approximate token gaps only if one token/frame.",
            "e2e_ms": "Through [DONE] for successes, failure observation for errors.",
            "tokens_per_s": "Synthetic tokens for mock. Null if usage unavailable.",
            "latency": "Nearest rank on successes except attempt_ms. No retries.",
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Raw measurements: {args.out}")
    return int(bool(summary["failures"] or any(not r["ok"] for r in warm)))


if __name__ == "__main__":
    raise SystemExit(main())

