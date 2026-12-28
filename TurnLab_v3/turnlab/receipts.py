"""Record and audit the local diagnostic agent at the boundary between versions.

python -m turnlab.receipts --out runs/receipts.json
python -m turnlab.receipts --verify examples/receipts.json

Only synthetic snapshots and the built-in planner are used. Two asyncio events
place the delayed reply on either side of publication without relying on sleeps.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
from pathlib import Path

from .agent import Config, Diagnosis, Planner
from .agent_data import CASES, OVERVIEW, STAGES, record
from .common import read

SCHEMA = "turnlab/receipts/1"
# These expected outcomes belong to the audit, never to the planner.
EXPECTED = {
    "before": "accepted",
    "after": "accepted",
    "serial": "accepted",
    "parallel": "accepted",
    "optional": "degraded",
    "timeout": "insufficient",
    "conflict": "inconclusive",
    "swapped": "insufficient",
    "repair": "accepted",
}


class Misquote(Planner):
    async def propose(self, rows, feedback):
        # The target is correct, but the first citation refers to another tool.
        choice = await super().propose(rows, feedback)
        if not feedback:
            choice["evidence"] = rows["prefill"]["id"]
        return choice


class Controlled(Diagnosis):
    """A classroom barrier controls only the simulated old reply, not publication."""

    def __init__(self, scene):
        if not isinstance(scene, str) or scene not in EXPECTED:
            raise ValueError("未知实验场景")
        self.scene = scene
        case = "revision" if scene in ("before", "after") else "queue"
        policy = "serial" if scene == "serial" else "parallel"
        fault = {"optional": "error", "timeout": "slow", "conflict": "conflict"}.get(scene, "none")
        # Long guards for ordinary runs. Only the deliberate timeout has a short bound.
        cfg = Config(case=case, policy=policy, fault=fault,
                     timeout_ms=200 if fault == "slow" else 3000)
        super().__init__(cfg, case, policy, Misquote(cfg) if scene == "repair" else None)

    def _reset_run(self) -> None:
        super()._reset_run()
        # Event.set() persists. A new trial must wait for its own two signals.
        self.resume_old = asyncio.Event()
        self.discarded = asyncio.Event()

    def emit(self, event, version, **details):
        super().emit(event, version, **details)
        if self.scene == "before" and event == "observe" and version == 2:
            self.resume_old.set()
        if self.scene == "after" and event in ("commit", "abstain"):
            self.resume_old.set()
        if event == "stale_dropped":
            self.discarded.set()

    async def fetch(self, window, name):
        if self.case == "revision":
            if window.version == 1 and name == "queue":
                # The parent launches this read under shield before cancelling its waiter.
                await self.resume_old.wait()
            if self.scene == "before" and name.startswith("probe/"):
                await self.discarded.wait()
        row = await super().fetch(window, name)
        if self.scene == "swapped" and name == "queue":
            row["metric"] = "prefill_ms"
        return row


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def same(actual, expected):
    """Type-strict comparison, so True cannot stand in for version 1."""
    if type(expected) is not type(actual):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            same(actual[k], v) for k, v in expected.items()
        )
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(same(a, b) for a, b in zip(actual, expected))
    return actual == expected


_EVENT_FIELDS = {
    "observe": set(),
    "supersede": {"previous"},
    "tool_start": {"tool"},
    "tool_end": {"tool", "row"},
    "cancelled": {"tool"},
    "timeout": {"tool"},
    "error": {"tool"},
    "invalid_row": {"tool", "reason"},
    "stale_dropped": {"tool", "row", "active_version"},
    "decide_start": {"attempt"},
    "rejected": {"attempt", "reason"},
    "decide_end": {"attempt", "proposal"},
    "commit": {"status", "answer", "evidence"},
    "abstain": {"status", "answer", "evidence"},
}


def _outcomes(scene, final, probe):
    """Each local waiter terminates once. The remote reply is checked separately."""
    results = {(final, name): "tool_end" for name in OVERVIEW}
    if final == 2:
        results.update({(1, name): "cancelled" for name in OVERVIEW})
    if scene == "optional":
        results[final, "release"] = "error"
    if scene == "timeout":
        results[final, "prefill"] = "timeout"
    if scene == "swapped":
        results[final, "queue"] = "invalid_row"
    if EXPECTED[scene] != "insufficient":
        results[final, probe] = "tool_end"
    return results


def _check_times(run, terminal):
    """Use event bounds, never a prescribed wall-clock delay or speedup."""
    times = [run[k] for k in ("tool_span_ms", "evidence_span_ms", "latency_ms", "drain_ms")]
    require(all(type(x) in (float, int) and math.isfinite(x) and x >= 0 for x in times),
            "耗时应为有限非负数")
    tools, span, latency, drain = times
    trace = run["trace"]
    # Each clock reading or duration was rounded independently to 0.0001 ms.
    tolerance = 0.0003
    require(tools <= span <= latency and trace[terminal]["t_ms"] <= latency
            and trace[-1]["t_ms"] <= latency + drain + tolerance,
            "结论或清理用时与事件不相符")
    first = next(e["t_ms"] for e in trace if e["event"] == "tool_start")
    ends = [e["t_ms"] for e in trace if e["event"] in ("tool_end", "timeout", "error", "invalid_row")]
    require(ends[-1] - first <= span + tolerance and span <= trace[terminal]["t_ms"] + tolerance,
            "证据跨度与工具事件不符")
    probe = next((e["t_ms"] for e in trace if e["event"] == "tool_start"
                  and e["tool"].startswith("probe/")), None)
    if probe is None:
        require(span == tools, "未决策时不应扣除提案耗时")
    else:
        start = next(e["t_ms"] for e in trace if e["event"] == "decide_start")
        end = next(e["t_ms"] for e in trace if e["event"] == "decide_end")
        # The decision is between the last overview response and the probe.
        require(end - start - tolerance <= span - tools <= probe - ends[-2] + tolerance,
                "工具跨度与决策事件不符")


def _check_run(scene, run):
    """Check the partial order and reconstruct the evidence available at publication."""
    revision = scene in ("before", "after")
    case, final, stage = ("revision", 2, "prefill") if revision else ("queue", 1, "queue")
    probe = "probe/" + stage
    status = EXPECTED[scene]
    answer = stage if status in ("accepted", "degraded") else None
    policy = "serial" if scene == "serial" else "parallel"
    require(run["case"] == case and run["policy"] == policy and same(run["version"], final)
            and run["expected"] == stage and type(run["repeat"]) is int and run["repeat"] > 0,
            "任务、策略、轮次、评分标签或最终版本错误")
    trace = run["trace"]
    require(type(trace) is list and trace, "缺少事件")

    expected = _outcomes(scene, final, probe)
    now, active, observed = 0, 1, 0
    pending, done, seen = set(), set(), {}
    terminal, stale = None, False
    attempts, rejected, selected = 0, 0, False
    for i, event in enumerate(trace):
        t, k, v = event["t_ms"], event["event"], event["version"]
        require(k in _EVENT_FIELDS and event.keys() == {"t_ms", "event", "version"} | _EVENT_FIELDS[k],
                "未知事件或事件字段错误")
        require(type(t) in (int, float) and math.isfinite(t) and t >= now, "时钟倒退或时间无效")
        now = t
        require(type(v) is int and 1 <= v <= final, "非法版本")
        require(terminal is None or k == "stale_dropped", "发布后仍有影响结论的事件")

        if k == "observe":
            require(v == active == observed + 1, "观察次序有误")
            observed = v
        elif k == "supersede":
            require(v == 2 and active == observed == 1 and same(event["previous"], 1)
                    and (1, "queue") in pending, "版本切换应在第一版查询发出后")
            active = 2
            seen.clear()
        elif k == "stale_dropped":
            require(v == 1 and active == observed == 2 and same(event["active_version"], 2)
                    and event["tool"] == "queue" and not stale
                    and same(event["row"], record(case, CASES[case][0], "queue")),
                    "过期回执身份、次数或观察次序有误")
            require((terminal is None) == (scene == "before"), "旧回执与提交次序不符")
            stale = True
        elif "tool" in event:
            name = event["tool"]
            key = (v, name)
            require(key in expected, "工具与任务不符")
            if k == "tool_start":
                require(v == active == observed and key not in pending | done,
                        "工具重复派发或版本无效")
                require(selected == (name == probe), "核查与提案次序错误")
                if policy == "serial":
                    require(not pending, "串行组不应存在重叠查询")
                pending.add(key)
                continue

            require(key in pending and k == expected[key], "没有对应的本地等待任务或工具结果有误")
            pending.remove(key)
            done.add(key)
            if k == "cancelled":
                require(v < active, "取消的不是旧版本")
                continue
            require(v == active == observed == final, "过期回复进入有效结果")
            if policy == "parallel" and name in OVERVIEW:
                require(all((v, x) in pending | done for x in OVERVIEW), "并发组尚未完成派发")
            if k == "tool_end":
                if scene == "before" and name == probe:
                    require(stale, "核查完成前尚未丢弃旧回执")
                row = record(case, CASES[case][v - 1], name)
                if scene == "conflict" and name == probe:
                    row["now"] = row["before"]
                require(same(event["row"], row), "回执编号、指标或读数有误")
                seen[name] = row["id"]
            elif k == "invalid_row":
                require(event["reason"] == "wrong_metric", "错配原因不符")
        elif k in ("decide_start", "rejected", "decide_end"):
            require(v == active == observed == final and all(n in seen for n in STAGES)
                    and all((v, n) in done for n in OVERVIEW) and not selected,
                    "观测尚未收齐或重复决策")
            if k == "decide_start":
                require(attempts == rejected and attempts < 2, "重复开始提案")
                attempts += 1
            elif k == "rejected":
                require(scene == "repair" and attempts == 1 and not rejected
                        and event["reason"] == "invalid_evidence_id", "拒绝原因不符")
                rejected = 1
            else:
                proposal = {"stage": stage, "evidence": seen[stage]}
                require(attempts == rejected + 1 and same(event["proposal"], proposal),
                        "提案或证据编号不符")
                selected = True
            require(same(event["attempt"], attempts), "提案序号错误")
        elif k in ("commit", "abstain"):
            require(v == observed == active == final and k == ("commit" if answer else "abstain"),
                    "提交版本或结论错误")
            require(not pending and done == expected.keys() and selected == (probe in seen),
                    "工具结果或决策次数不符")
            evidence = [seen[n] for n in (*STAGES, probe)] if answer else []
            for key, value in (("status", status), ("answer", answer), ("evidence", evidence)):
                require(same(event[key], value) and same(run[key], value), "提交的证据或摘要错误")
            terminal = i

    require(terminal is not None and run["ok"] is (answer is not None), "未记录发布或评分错误")
    require(stale == revision and rejected == int(scene == "repair"), "旧回执或拒绝次数不符")
    _check_times(run, terminal)


def verify(data):
    try:
        require(data["schema"] == SCHEMA and type(data["runs"]) is dict
                and data["runs"].keys() == EXPECTED.keys(), "实验清单不完整")
        for scene in EXPECTED:
            _check_run(scene, data["runs"][scene])
    except (KeyError, TypeError, IndexError, OverflowError) as exc:
        raise ValueError("记录字段缺失或类型有误") from exc


async def capture():
    runs = {}
    for scene in EXPECTED:
        async with asyncio.timeout(10):
            runs[scene] = await Controlled(scene).run()
    result = {"schema": SCHEMA, "runs": runs}
    verify(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify", type=Path)
    group.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        if args.verify:
            verify(read(args.verify))
            print("Verified 9 receipt traces, including both orders of publication and stale reply.")
            return
        data = asyncio.run(capture())
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
                f.write("\n")
        for name, run in data["runs"].items():
            print(f"{name:9s} {run['status']:13s} {str(run['answer']):8s} "
                  f"结论 {run['latency_ms']:.3f} ms   清理 {run['drain_ms']:.3f} ms")
    except (OSError, ValueError, TimeoutError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
