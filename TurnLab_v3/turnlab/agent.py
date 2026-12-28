"""A checkable diagnostic agent with real asyncio tasks and simulated read-only RPCs.

Run from the repository root: python -m turnlab.agent --out runs/agent.json
No API call is made by default. See course/03.md and course/04.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import http.client
import math
import os
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from .agent_data import (
    CASES, DELAY_MS, EXPECTED, OVERVIEW, PROBES, SNAPSHOT_ID, STAGES, Window, record,
)


@dataclass(frozen=True)
class Config:
    case: str = "all"
    policy: str = "both"
    repeat: int = 1
    timeout_ms: int = 100
    fault: str = "none"
    backend: str = "rule"
    base_url: str = "http://127.0.0.1:8000/v1"
    model: str = "turnlab-local"
    model_timeout_s: float = 30.0


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_decision(config: Config, rows: dict, feedback: str) -> dict:
    """Only synthetic measurements and rejection codes leave this process."""
    system = (
        'Choose exactly one probe to diagnose the largest absolute increase in ms '
        '(now minus before, not a ratio) among queue, prefill and tool. '
        'Ignore release. Return only JSON with two string fields: '
        '{"stage":"queue|prefill|tool","evidence":"exact id of that stage"}. '
        'Choose a single stage name. Copy the exact evidence ID from the observation.'
    )
    payload = {
        "model": config.model,
        "temperature": 0,
        "max_tokens": 512,
        "stream": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(
                {"observations": rows, "previous_rejection": feedback}
            )},
        ],
    }
    headers = {"Content-Type": "application/json"}
    token = os.getenv("TURNLAB_API_KEY")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        config.base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode(), headers=headers, method="POST",
    )
    handlers = [NoRedirect()]
    if urllib.parse.urlsplit(config.base_url).hostname in ("127.0.0.1", "localhost", "::1"):
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    with opener.open(req, timeout=config.model_timeout_s) as response:
        msg = json.load(response)["choices"][0]["message"]["content"]
    return json.loads(msg)


def delta(row: dict) -> int:
    return row["now"] - row["before"]


def observation_error(row, snapshot: str, version: int, tool: str) -> str:
    """Bind a reply to its request. Every accepted field is a scalar."""
    if type(row) is not dict or row.keys() != {"id", "version", "metric", "before", "now"}:
        return "invalid_schema"
    if type(row["version"]) is not int or row["version"] != version:
        return "wrong_version"
    if type(row["id"]) is not str or row["id"] != f"{snapshot}/v{version}/{tool}":
        return "wrong_id"
    if tool in STAGES:
        metric = tool + "_ms"
    elif tool == "release":
        metric = "release"
    else:
        metric = PROBES.get(tool.removeprefix("probe/"))
    if type(row["metric"]) is not str or row["metric"] != metric:
        return "wrong_metric"
    for value in (row["before"], row["now"]):
        if tool == "release":
            if type(value) is not str or not value.strip():
                return "invalid_value"
        elif type(value) not in (float, int) or not 0 <= value < math.inf:
            return "invalid_value"
    return ""


class Planner:
    def __init__(self, config: Config):
        self.config = config

    async def propose(self, rows: dict, feedback: str) -> dict:
        if self.config.backend == "rule":
            name = max(STAGES, key=lambda s: delta(rows[s]))
            return {"stage": name, "evidence": rows[name]["id"]}
        return await asyncio.to_thread(request_decision, self.config, rows, feedback)


def rejection(proposal, rows: dict, version: int) -> str:
    """Do not trust the model to validate its own trace or choose arbitrary tools."""
    if (type(proposal) is not dict or proposal.keys() != {"stage", "evidence"}
            or any(type(value) is not str for value in proposal.values())):
        return "invalid_schema"
    stage = proposal["stage"]
    if stage not in STAGES:
        return "unknown_stage"
    # A standalone check can test agreement across rows. Diagnosis.read also
    # binds their common snapshot to the requested case before accepting them.
    first = rows.get(STAGES[0])
    eid = first.get("id") if type(first) is dict else None
    snapshot = eid.partition("/")[0] if type(eid) is str else ""
    if not snapshot or any(observation_error(rows.get(s), snapshot, version, s) for s in STAGES):
        return "missing_or_stale_rows"
    if proposal["evidence"] != rows[stage]["id"]:
        return "invalid_evidence_id"
    gap = delta(rows[stage])
    if gap <= 0 or any(delta(rows[s]) >= gap for s in STAGES if s != stage):
        return "need_unique_positive_maximum"
    return ""


class Diagnosis:
    """Single owner of the current version and commit point, on one event loop."""

    def __init__(self, config: Config, case: str, policy: str, planner=None):
        self.config, self.case, self.policy = config, case, policy
        self.planner = planner or Planner(config)
        self.windows = CASES[case]
        self._running = False
        self._reset_run()

    def _reset_run(self) -> None:
        # A returned report still owns the previous trace. Allocate fresh
        # containers rather than clearing objects referenced by that report.
        self.version = self.windows[0].version
        self.trace: list[dict] = []
        self._received: dict[tuple[int, str], dict] = {}
        self.issued = asyncio.Event()
        self.first_ms: float | None = None
        self.overview_ms = self.probe_ms = self.last_ms = 0.0

    def now(self) -> float:
        return (time.perf_counter_ns() - self.start) / 1_000_000

    def emit(self, event: str, version: int, **details) -> None:
        self.trace.append({"t_ms": round(self.now(), 4), "event": event,
                           "version": version, **details})

    async def fetch(self, window: Window, name: str) -> dict:
        """Read immutable data. Delay is a lab knob, not an accelerator benchmark."""
        delay = DELAY_MS[name.split("/")[0]]
        if self.config.fault == "slow" and name == "prefill":
            delay += self.config.timeout_ms
        await asyncio.sleep(delay / 1000)
        if self.config.fault == "error" and name == "release":
            raise OSError("simulated metadata failure")
        row = record(self.case, window, name)
        if self.config.fault == "conflict" and name.startswith("probe/"):
            # Construct a counterexample without altering the underlying snapshot.
            row["now"] = row["before"]
        return row

    async def remote_read(self, window: Window) -> dict:
        # In this replay the old, already-issued RPC cannot be stopped remotely.
        self.issued.set()
        row = await self.fetch(window, "queue")
        if window.version != self.version:
            why = observation_error(row, SNAPSHOT_ID[self.case], window.version, "queue")
            self.emit("stale_dropped", window.version, tool="queue", row=None if why else row.copy(),
                      active_version=self.version)
        return row

    async def read(self, window: Window, name: str) -> dict | None:
        v = window.version
        if self.first_ms is None:
            self.first_ms = self.now()
        self.emit("tool_start", v, tool=name)
        try:
            async with asyncio.timeout(self.config.timeout_ms / 1000):
                if self.case == "revision" and v == 1 and name == "queue":
                    request = self.lifecycle.create_task(self.remote_read(window))
                    # Keep ownership in the outer task group even after cancellation.
                    row = await asyncio.shield(request)
                else:
                    row = await self.fetch(window, name)
        except asyncio.CancelledError:
            self.emit("cancelled", v, tool=name)
            raise
        except TimeoutError:
            self.emit("timeout", v, tool=name)
            return None
        except OSError:
            self.emit("error", v, tool=name)
            return None
        if v != self.version:
            return None
        why = observation_error(row, SNAPSHOT_ID[self.case], v, name)
        if why:
            self.emit("invalid_row", v, tool=name, reason=why)
            return None
        # Keep the accepted readings private. Callers may reuse a reply buffer.
        self._received[v, name] = row.copy()
        self.emit("tool_end", v, tool=name, row=row.copy())
        return row.copy()

    async def overview(self, window: Window) -> dict:
        if self.policy == "serial":
            rows = {name: await self.read(window, name) for name in OVERVIEW}
        else:
            async with asyncio.TaskGroup() as tg:
                tasks = {name: tg.create_task(self.read(window, name)) for name in OVERVIEW}
            rows = {name: task.result() for name, task in tasks.items()}
        return {k: v for k, v in rows.items() if v is not None}

    async def decide(self, window: Window, rows: dict) -> dict | None:
        why = ""
        for attempt in (1, 2):
            self.emit("decide_start", window.version, attempt=attempt)
            try:
                inputs = {k: row.copy() for k, row in rows.items()}
                choice = await self.planner.propose(inputs, why)
                why = rejection(choice, rows, window.version)
            except (ValueError, TypeError, KeyError, IndexError):
                why = "invalid_json_response"
            except (OSError, http.client.HTTPException) as exc:
                self.emit("model_error", window.version, category=type(exc).__name__,
                          status=getattr(exc, "code", None))
                return None
            if not why:
                self.emit("decide_end", window.version, proposal=choice.copy(), attempt=attempt)
                return choice.copy()
            self.emit("rejected", window.version, reason=why, attempt=attempt)
        return None

    async def epoch(self, window: Window) -> tuple[str, str | None, list]:
        v = window.version
        self.emit("observe", v)
        rows = await self.overview(window)
        self.last_ms = self.now()
        self.overview_ms = self.last_ms - self.first_ms
        if not all(name in rows for name in STAGES):
            return "insufficient", None, []
        choice = await self.decide(window, rows)
        if choice is None:
            return "unverified", None, []
        stage = choice["stage"]
        started = self.now()
        probe = await self.read(window, "probe/" + stage)
        self.last_ms = self.now()
        self.probe_ms = self.last_ms - started
        if not probe or probe["metric"] != PROBES[stage] or delta(probe) <= 0:
            return "inconclusive", None, []
        evidence = [rows[k]["id"] for k in STAGES] + [probe["id"]]
        return ("accepted" if "release" in rows else "degraded"), stage, evidence

    def can_publish(self, status, answer, evidence) -> bool:
        """Recheck the candidate against this owner's accepted readings."""
        if answer not in STAGES:
            return False
        v = self.version
        rows = {name: row for (version, name), row in self._received.items() if version == v}
        probe = "probe/" + answer
        required = (*STAGES, probe)
        if any(name not in rows for name in required):
            return False
        if evidence != [rows[name]["id"] for name in required]:
            return False
        candidate = {"stage": answer, "evidence": rows[answer]["id"]}
        return (status == ("accepted" if "release" in rows else "degraded")
                and not rejection(candidate, rows, v)
                and delta(rows[probe]) > 0)

    async def run(self, repeat=1) -> dict:
        """Sequential runs may reuse this owner. Concurrent runs need distinct owners."""
        if self._running:
            raise RuntimeError("this Diagnosis already has an active run")
        self._running = True
        try:
            self._reset_run()
            return await self._run_once(repeat)
        finally:
            self._running = False

    async def _run_once(self, repeat: int) -> dict:
        self.start = time.perf_counter_ns()
        async with asyncio.TaskGroup() as lifecycle:
            self.lifecycle = lifecycle
            active = lifecycle.create_task(self.epoch(self.windows[0]))
            if len(self.windows) > 1:
                await self.issued.wait()  # scripted update at the first queued RPC
                self.version = self.windows[1].version
                self.emit("supersede", self.version, previous=1)
                active.cancel()
                active = lifecycle.create_task(self.epoch(self.windows[1]))
            status, answer, evidence = await active
            # No await between validation and publication in this event-loop owner.
            if answer is not None and not self.can_publish(status, answer, evidence):
                status, answer, evidence = "stale", None, []
            self.emit("commit" if answer else "abstain", self.version,
                      status=status, answer=answer, evidence=evidence.copy())
            latency_ms = self.now()
        gold = EXPECTED[self.case]
        seen = {e["row"]["id"] for e in self.trace
                if e["event"] == "tool_end" and e["version"] == self.version}
        evidence_ok = (len(set(evidence)) == 4 and set(evidence) <= seen)
        return {
            "case": self.case, "policy": self.policy, "repeat": repeat,
            "version": self.version, "answer": answer, "expected": gold,
            "status": status, "evidence": evidence, "ok": answer == gold and evidence_ok,
            "latency_ms": round(latency_ms, 4),
            "tool_span_ms": round(self.overview_ms + self.probe_ms, 4),
            "evidence_span_ms": (round(self.last_ms - self.first_ms, 4)
                                 if self.first_ms is not None else 0.0),
            "drain_ms": round(self.now() - latency_ms, 4),
            "trace": self.trace,
        }


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    correct = sum(r["ok"] for r in rows)
    times = sorted(r["latency_ms"] for r in rows)
    events = [e["event"] for r in rows for e in r["trace"]]
    return {
        "n": n, "correct": correct, "accuracy": correct / n,
        "median_ms": round(statistics.median(times), 4),
        "p95_ms": times[math.ceil(n * .95) - 1],
        "mean_ms": round(statistics.fmean(times), 4),
        "cancelled": events.count("cancelled"),
        "stale_dropped": events.count("stale_dropped"),
        "timeouts": events.count("timeout"),
        "errors": events.count("error") + events.count("model_error") + events.count("invalid_row"),
        "rejected": events.count("rejected"),
    }


async def experiment(config: Config) -> dict:
    policies = ["serial", "parallel"] if config.policy == "both" else [config.policy]
    cases = list(CASES) if config.case == "all" else [config.case]
    rows = []
    for rep in range(config.repeat):
        for j, case in enumerate(cases):
            # Alternate the order to reduce warm-up and drift bias.
            for policy in (policies if (rep + j) % 2 == 0 else policies[::-1]):
                rows.append(await Diagnosis(config, case, policy).run(rep + 1))
    return {
        "config": asdict(config),
        "summary": {p: summarize([r for r in rows if r["policy"] == p]) for p in policies},
        "runs": rows,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", choices=["all", *CASES], default="all")
    p.add_argument("--policy", choices=["both", "serial", "parallel"], default="both")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--timeout-ms", type=int, default=100, help="per-tool timeout in ms")
    p.add_argument("--fault", choices=["none", "slow", "error", "conflict"], default="none")
    p.add_argument("--backend", choices=["rule", "openai"], default="rule")
    p.add_argument("--base-url", default=Config.base_url)
    p.add_argument("--model", default=Config.model)
    p.add_argument("--model-timeout-s", default=30.0, type=float)
    p.add_argument("--out", type=Path)
    opts = vars(p.parse_args())
    dest = opts.pop("out")
    cfg = Config(**opts)
    if min(cfg.repeat, cfg.timeout_ms, cfg.model_timeout_s) <= 0 or not math.isfinite(cfg.model_timeout_s):
        p.error("repeat and timeouts must be finite and positive")
    url = urllib.parse.urlsplit(cfg.base_url)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or url.password is not None or url.query or url.fragment):
        p.error("use an HTTP(S) base URL without credentials, query or fragment")
    if (cfg.backend == "openai" and url.scheme == "http"
            and url.hostname not in ("127.0.0.1", "localhost", "::1") and os.getenv("TURNLAB_API_KEY")):
        p.error("send credentials only over HTTPS or a loopback connection")
    report = asyncio.run(experiment(cfg))
    if dest:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
