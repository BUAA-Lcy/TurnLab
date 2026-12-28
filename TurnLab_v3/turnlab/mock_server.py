"""Loopback-only, synthetic chat-completions fixture for the streaming lab.

The mock's token unit is one emitted nonempty chunk. No LLM or tokenizer runs.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import socket
import threading
import time


@dataclass(frozen=True)
class MockConfig:
    slots: int = 2
    first_ms: float = 25.0
    step_ms: float = 4.0
    fail_every: int = 0

    def __post_init__(self):
        if not 1 <= self.slots <= 128 or self.fail_every < 0:
            raise ValueError("slots must be 1..128 and fail_every >= 0")
        for value in (self.first_ms, self.step_ms):
            if not math.isfinite(value) or not 0 <= value <= 60_000:
                raise ValueError("delays must be 0..60000 ms")


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True

    def __init__(self, port: int, cfg: MockConfig):
        self.cfg = cfg
        self.slots = threading.BoundedSemaphore(cfg.slots)
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: LocalServer

    def setup(self):
        super().setup()
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.connection.settimeout(10)

    def log_message(self, *_):
        pass  # Do not persist headers, request text or generated text.

    def reply(self, body, status=200):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            self.reply({"status": "ok", "backend": "mock"})
        elif self.path == "/v1/models":
            self.reply({"object": "list", "data": [
                {"id": "turnlab-local", "object": "model", "owned_by": "mock"}
            ]})
        else:
            self.reply({"error": "unknown path"}, 404)

    def do_POST(self):
        try:
            self.handle_chat()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            # A cancelled client cannot receive further chunks.
            self.close_connection = True

    def handle_chat(self):
        if self.path != "/v1/chat/completions":
            self.reply({"error": "unknown path"}, 404)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 1 <= n <= 2**20:
                raise ValueError
            data = json.loads(self.rfile.read(n))
            if not isinstance(data, dict) or not data.get("messages"):
                raise ValueError
            size = data.get("max_tokens", 12)
            if type(size) is not int or not 1 <= size <= 512:
                raise ValueError
            rid = int(self.headers.get("X-Turnlab-Request", "0"))
            options = data.get("stream_options") or {}
            if not isinstance(options, dict):
                raise ValueError
        except (ValueError, TypeError):
            self.reply({"error": "invalid request"}, 400)
            return
        if data.get("model") != "turnlab-local":
            self.reply({"error": "unknown model"}, 404)
            return
        config = self.server.cfg
        # Client request numbers are one-based; negative numbers denote warmup.
        if config.fail_every and rid > 0 and rid % config.fail_every == 0:
            self.reply({"error": "injected overload"}, 503)
            return

        def event(payload):
            raw = ("data: " + payload + "\n\n").encode("utf-8")
            self.wfile.write(f"{len(raw):x}\r\n".encode() + raw + b"\r\n")

        stream = bool(data.get("stream"))
        common = {"id": f"chatcmpl-lab-{rid}", "model": data["model"],
                  "created": int(time.time()), "object": "chat.completion.chunk"}
        symbols = "合成数据仅用于检验流式计时。"
        parts = [symbols[i % len(symbols)] for i in range(size)]
        usage = {"completion_tokens": size}
        if stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()

            def emit(delta=None, finish=None, report=False):
                obj = dict(common)
                if report:
                    obj.update(choices=[], usage=usage)
                else:
                    obj["choices"] = [{"index": 0, "delta": delta or {},
                                       "finish_reason": finish}]
                event(json.dumps(obj, ensure_ascii=False))

            # Role metadata precedes admission. A first-byte timer misses the queue.
            emit({"role": "assistant", "content": ""})
        with self.server.slots:
            time.sleep(config.first_ms / 1000)
            for i, token in enumerate(parts):
                if i:
                    time.sleep(config.step_ms / 1000)
                if stream:
                    emit({"content": token})
        if stream:
            emit(finish="length")
            if options.get("include_usage"):
                emit(report=True)
            event("[DONE]")
            self.wfile.write(b"0\r\n\r\n")
        else:
            msg = {"content": "".join(parts), "role": "assistant"}
            self.reply(dict(common, object="chat.completion", usage=usage,
                            choices=[{"index": 0, "message": msg, "finish_reason": "length"}]))


@contextmanager
def temporary_mock(config: MockConfig):
    with LocalServer(0, config) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join(timeout=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--slots", type=int, default=2)
    parser.add_argument("--first-ms", type=float, default=25.0)
    parser.add_argument("--step-ms", type=float, default=4.0)
    parser.add_argument("--fail-every", type=int, default=0)
    args = parser.parse_args()
    cfg = MockConfig(args.slots, args.first_ms, args.step_ms, args.fail_every)
    with LocalServer(args.port, cfg) as srv:
        print(f"Mock only: http://127.0.0.1:{srv.server_port}/v1", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

