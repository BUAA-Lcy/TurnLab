"""首段等待盲测。默认只读随书回环样本，另用合成题比较补测策略。"""
import argparse
from contextlib import redirect_stdout
from dataclasses import asdict, dataclass
import http.client
import io
import json
import math
import os
from pathlib import Path
import re
import sys
from statistics import median
import time

from . import bench
from .common import read, save

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "diagnose.json"
FIXTURES = {"ref": (2, 25), "A": (1, 25), "B": (2, 98)}
LABELS = ("stable", "queue", "delay", "both", "unknown")


def collect(folder):
    """Rotate conditions and load order. Do not mix measurements with an old run."""
    folder.mkdir(parents=True, exist_ok=False)
    names = list(FIXTURES)
    for r in range(3):
        for j, name in enumerate(names[r:] + names[:r]):
            slots, first = FIXTURES[name]
            for c in ((2, 1) if (r + j) % 2 == 0 else (1, 2)):
                path = folder / f"{name}-c{c}-r{r + 1}.json"
                print(f"采集 {path.name}", flush=True)
                # Keep failed requests in the file. They matter for diagnosis.
                with redirect_stdout(io.StringIO()):
                    bench.main(["--mock", "--concurrency", str(c), "--requests", "24",
                                "--warmup", "2", "--max-tokens", "12", "--mock-step-ms", "4",
                                "--mock-slots", str(slots), "--mock-first-ms", str(first),
                                "--out", str(path)])


def packaged():
    data = read(SAMPLE)
    groups = data["first_event_ms"]
    if (data["schema"] != "turnlab/diagnose/1" or data["source"] != "mock"
            or groups.keys() != FIXTURES.keys()):
        raise ValueError("随书样本格式不匹配")
    for name, group in groups.items():
        for c in ("c2", "c1"):
            runs = group[c]
            if (len(runs) != 3 or any(len(run) != 24 for run in runs)
                    or any(not valid_ms(t) for run in runs for t in run)
                    or [round(bench.dist(run)["p95"], 2) for run in runs] != data["intro"][name][c]):
                raise ValueError(f"{name} {c} 的样本数或 P95 不匹配")
    return "mock", groups


def valid_ms(t):
    return type(t) in (float, int) and 0 <= t < math.inf


def extract(raw):
    """Recompute first-content latency from successful formal requests only."""
    cfg = raw["config"]
    records = raw["records"]
    warmup = raw["warmup_records"]
    if (len(records) != cfg["requests"] or not records or len(warmup) != cfg["warmup"]
            or {row["id"] for row in records} != set(range(1, len(records) + 1))
            or raw["backend"] not in ("mock", "server")
            or (raw["backend"] == "mock") != ("mock" in cfg)):
        raise ValueError("请求数、预热数或来源异常")
    times = []
    for row in records:
        if row["ok"] is False:
            times.append(None)
            continue
        events = row["event_ms"]
        if (row["ok"] is not True or not events or not all(map(valid_ms, events))
                or sorted(events) != events or row["ttft_ms"] != events[0]
                or not valid_ms(row["e2e_ms"]) or events[-1] > row["e2e_ms"]):
            raise ValueError("成功请求时间戳异常")
        times.append(events[0])
    summary = raw["summary"]
    if (summary["requests"] != len(records)
            or summary["ttft_ms"]["p95"] != bench.dist(times)["p95"]
            or summary["failures"] != times.count(None)
            or summary["successes"] != len(times) - times.count(None)):
        raise ValueError("原始记录与摘要不符")
    if any(row["ok"] is not True for row in warmup):
        raise ValueError("预热失败，无法建立可比条件")
    return times


def load_bench(paths):
    """Directory: ref-c2-r1.json etc. Loose files: ref2, test2, ref1, test1."""
    indexed = {}
    directory = len(paths) == 1 and paths[0].is_dir()
    if directory:
        for path in paths[0].glob("*.json"):
            match = re.fullmatch(r"(.+)-(c[12])-r([1-9][0-9]*)\.json", path.name)
            if match:
                indexed[match.groups()] = path
        if len(indexed) < 2:
            raise ValueError("目录中需要 ref-c2-r1.json 和待测文件")
    elif len(paths) in (1, 2, 4):
        for (name, c), path in zip((("ref", "c2"), ("test", "c2"),
                                    ("ref", "c1"), ("test", "c1")), paths):
            indexed[name, c, "1"] = path
    else:
        raise ValueError("提供一个目录、单文件或按顺序提供 2 / 4 个 bench 文件")
    if len({p.resolve() for p in indexed.values()}) != len(indexed):
        raise ValueError("请勿重复使用同一文件")

    groups, controls, signature = {}, {}, None
    keys = ("requests", "warmup", "max_tokens", "prefix_mode", "prefix_lines", "model", "timeout")
    for (name, c, r), path in sorted(indexed.items(), key=lambda item: int(item[0][2])):
        raw = read(path)
        cfg = raw["config"]
        if len(indexed) == 1:
            c = f"c{cfg['concurrency']}"
        # Only the harness checks that each group held its controls fixed.
        control = (cfg["base_url"], cfg.get("mock"))
        if controls.setdefault(name, control) != control:
            raise ValueError("同组不同轮次或并发档位的服务配置不一致")
        current = (raw["backend"], *(cfg[k] for k in keys))
        if c != f"c{cfg['concurrency']}" or (signature and signature != current):
            raise ValueError("负载、模型、来源或并发条件不匹配")
        signature = current
        groups.setdefault(name, {}).setdefault(c, {})[r] = extract(raw)

    if len(indexed) > 1:
        if "c2" not in groups.get("ref", {}) or len(groups) < 2:
            raise ValueError("需要并发 2 的 ref 和至少一组待测数据")
        rounds = groups["ref"]["c2"].keys()
        for group in groups.values():
            if group.keys() != groups["ref"].keys() or any(g.keys() != rounds for g in group.values()):
                raise ValueError("各组并发或轮次不齐")
    return signature[0], {n: {c: list(g.values()) for c, g in group.items()}
                          for n, group in groups.items()}


def summarize(runs):
    values = [bench.dist(run)["p95"] for run in runs]
    return {"requests": sum(map(len, runs)), "failures": sum(run.count(None) for run in runs),
            "p95_ms": [None if x is None else round(x, 2) for x in values],
            "median_ms": None if None in values else round(median(values), 2)}


@dataclass(frozen=True)
class Pair:
    """Only these aggregate values reach a planner. No file, case ID or config."""
    ref_ms: float | None
    test_ms: float | None
    failures: int = 0

    def difference(self):
        if self.failures or self.ref_ms is None or self.test_ms is None:
            return None
        return self.test_ms - self.ref_ms


def rule(high, low, can_probe):
    d2 = high.difference()
    if d2 is None:
        return "unknown"
    if low is None:
        if abs(d2) <= 15:
            return "stable"
        return "probe" if can_probe and d2 >= 30 else "unknown"
    d1 = low.difference()
    if d1 is None:
        return "unknown"
    if abs(d1) <= 15 and abs(d2) <= 15:
        return "stable"
    if d2 >= 30:
        if abs(d1) <= 15:
            return "queue"
        if d1 >= 30 and abs(d2 - d1) <= 15:
            return "delay"
        if d1 >= 30 and d2 - d1 >= 30:
            return "both"
    return "unknown"


def local_model(model, url):
    """Optional loopback decision maker for synthetic exercises only."""
    port = bench.local_port(url)

    def decide(high, low, can_probe):
        observations = {"c2": asdict(high), "c1": asdict(low) if low else None,
                        "can_probe": can_probe}
        prompt = (
            "Compare test vs reference TTFT P95 in ms. Return just one word: "
            "stable (no change), queue (extra wait only under concurrency), "
            "delay (similar increase at both loads), both (delay plus queue), "
            "unknown (failure or insufficient evidence), or probe (reveal c1 if can_probe). "
            "c2 means concurrency two, c1 means one. Treat <=15 ms absolute changes as noise, "
            ">=30 ms increases as meaningful. Avoid unsupported diagnoses and needless probes."
        )
        payload = {"model": model, "temperature": 0, "max_tokens": 32, "stream": False,
                   "messages": [{"role": "system", "content": prompt},
                                {"role": "user", "content": json.dumps(observations)}]}
        headers = {"Content-Type": "application/json"}
        if token := os.environ.get("TURNLAB_API_KEY"):
            headers["Authorization"] = "Bearer " + token
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        try:
            conn.request("POST", "/v1/chat/completions", json.dumps(payload), headers)
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("model HTTP error")
            result = json.loads(response.read(bench.MAX_FRAME))
            return result["choices"][0]["message"]["content"].strip()
        finally:
            conn.close()
    return decide


def fixed(high, low, can_probe):
    return "probe" if can_probe else rule(high, low, False)


def trial(high, low, policy, budget):
    # Only reveal the second pair after an authorized probe. Failed probes
    # still cost one. Both policies receive the same observation budget.
    seen = error = None
    try:
        can_probe = bool(budget and low is not None)
        action = policy(high, None, can_probe)
        if action == "probe" and can_probe:
            seen = low
            action = policy(high, seen, False)
        if action not in LABELS:
            raise ValueError("invalid or over-budget action")
    except (ValueError, OSError, http.client.HTTPException, KeyError, IndexError,
            TypeError, AttributeError) as exc:
        error = type(exc).__name__
        action = "unknown"
    return {"answer": action, "probes": int(seen is not None), "error": error}


def replay(source, groups, budget):
    stats = {n: {c: summarize(runs) for c, runs in group.items()} for n, group in groups.items()}
    hints = {}
    for name in sorted(stats):
        if "ref" not in stats or name == "ref":
            continue
        pairs = {}
        for c, row in stats[name].items():
            ref = stats["ref"][c]
            pairs[c] = Pair(ref["median_ms"], row["median_ms"], ref["failures"] + row["failures"])
        hints[name] = {label: trial(pairs["c2"], pairs.get("c1"), policy, budget)
                       for label, policy in (("fixed", fixed), ("adaptive", rule))}
    return {"source": source, "summary": stats, "hypotheses": hints}


def synthetic(split):
    """Handwritten counterexamples, independent of recorded HTTP timings."""
    base, extra, wait = (35, 72, 65) if split == "dev" else (64, 43, 109)
    rows = [(0, 0, "stable"), (wait, 0, "queue"), (extra, extra, "delay"),
            (extra + wait, extra, "both"), (wait, 22, "unknown")]
    if split == "holdout":
        # Low-load regression masked at high load. Early stopping can be wrong.
        rows += [(10, extra, "unknown"), (extra + 18, extra, "delay")]
    for d2, d1, expected in rows:
        yield Pair(base, base + d2), Pair(base - 2, base - 2 + d1), expected
    yield Pair(base, None, 24), Pair(base, base), "unknown"
    yield Pair(base, base + extra), Pair(base, base + extra, 1), "unknown"


def load_cases(path):
    """Parse data only. Keep expected labels on the evaluator side of trial()."""
    def unique_keys(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("题目有重复字段")
        return obj

    def pair(obj, index):
        if not isinstance(obj, dict) or obj.keys() != {"ref_ms", "test_ms", "failures"}:
            raise ValueError(f"第 {index} 题需要 ref_ms、test_ms、failures")
        failures = obj["failures"]
        if type(failures) is not int or failures < 0:
            raise ValueError(f"第 {index} 题失败数需为非负整数")
        for value in (obj["ref_ms"], obj["test_ms"]):
            if value is None and failures:
                continue
            if not valid_ms(value) or value > sys.float_info.max:
                raise ValueError(f"第 {index} 题时间需为有限非负数，失败时可用 null")
        return Pair(**obj)

    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    if not isinstance(data, list) or not data:
        raise ValueError("自定义题集需为非空 JSON 数组")
    cases = []
    for index, row in enumerate(data, 1):
        if (not isinstance(row, dict) or row.keys() != {"c2", "c1", "expected"}
                or row["expected"] not in LABELS):
            raise ValueError(f"第 {index} 题需要 c2、c1 和有效的 expected")
        cases.append((pair(row["c2"], index), pair(row["c1"], index), row["expected"]))
    return cases


def evaluate(cases, policy, budget):
    start = time.perf_counter()
    rows = []
    for high, low, expected in cases:
        result = trial(high, low, policy, budget)
        rows.append({**result, "expected": expected, "c2": asdict(high),
                     "c1": asdict(low) if result["probes"] else None})
    n = len(rows)
    covered = sum(row["answer"] != "unknown" for row in rows)
    wrong = sum(row["answer"] not in ("unknown", row["expected"]) for row in rows)
    return {"n": n, "coverage": covered / n, "correct_coverage": (covered - wrong) / n,
            "wrong": wrong, "abstain": n - covered, "probes": sum(r["probes"] for r in rows),
            "errors": sum(r["error"] is not None for r in rows),
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 3), "rows": rows}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group()
    src.add_argument("--mock", type=Path, help="在新目录采集 18 轮回环数据")
    src.add_argument("--read", nargs="+", type=Path, help="目录或 bench 文件，顺序 ref2 test2 ref1 test1")
    p.add_argument("--verify", action="store_true", help="验收随书数据、规则盲测及可选模型调用状态")
    p.add_argument("--budget", type=int, choices=(0, 1), default=1, help="各策略每题最多补测次数")
    tests = p.add_mutually_exclusive_group()
    tests.add_argument("--split", choices=("dev", "holdout", "all"), default="all")
    tests.add_argument("--cases", type=Path, help="用新的带标签 JSON 题集替代内置盲题")
    p.add_argument("--student", action="store_true", help="盲题加跑 practice/diagnose_starter.py")
    p.add_argument("--out", type=Path)
    p.add_argument("--model", help="仅在合成题中额外测试本机模型")
    p.add_argument("--base-url", default=bench.DEFAULT_URL)
    args = p.parse_args(argv)
    try:
        policies = {"fixed": fixed, "adaptive": rule}
        if args.cases:
            suites = {"custom": load_cases(args.cases)}
        else:
            splits = ("dev", "holdout") if args.split == "all" else [args.split]
            suites = {split: list(synthetic(split)) for split in splits}
        if args.student:
            from practice.diagnose_starter import decide
            policies["student"] = decide
        if args.model:
            policies["model"] = local_model(args.model, args.base_url)
        paths = [args.mock] if args.mock else args.read
        if args.out:
            target = args.out.resolve()
            inputs = [SAMPLE, *(paths or [])]
            if args.cases:
                inputs.append(args.cases)
            if any(path.resolve() in (target, target.parent) for path in inputs):
                raise ValueError("请将报告写到原始数据之外")
        if args.mock:
            collect(args.mock)
        source, groups = load_bench(paths) if paths else packaged()
        report = replay(source, groups, args.budget)
        report["budget"] = args.budget
        report["synthetic"] = {}
        print(f"来源 {source}，首段 P95（ms），规则候选仅用于比较现象")
        for name, group in report["summary"].items():
            for c, s in group.items():
                print(name, c, s["p95_ms"], "中位数", s["median_ms"],
                      f"失败 {s['failures']}/{s['requests']}")
        for name, hints in report["hypotheses"].items():
            for label, result in hints.items():
                print(name, label, result["answer"], "补测", result["probes"])
        passed = True
        for split, cases in suites.items():
            scores = report["synthetic"][split] = {}
            for name, policy in policies.items():
                score = scores[name] = evaluate(cases, policy, args.budget)
                print(f"合成 {split} {name}  n={score['n']}  覆盖 {score['coverage']:.1%}  "
                      f"正确覆盖 {score['correct_coverage']:.1%}  错归 {score['wrong']}  "
                      f"补测 {score['probes']}  调用错误 {score['errors']}  评测 {score['elapsed_ms']} ms")
                passed &= score["errors"] == 0
                passed &= all(row["probes"] <= args.budget for row in score["rows"])
            if split == "custom":
                continue
            baseline = scores["fixed"]
            expected_correct = 4 if args.budget else 1
            expected_wrong = int(split == "holdout" and args.budget == 0)
            passed &= baseline["wrong"] == expected_wrong
            passed &= baseline["correct_coverage"] == expected_correct / baseline["n"]
        if args.out:
            save(args.out, report)
        if args.verify:
            print("验收通过" if passed else "验收失败，请检查规则基线或策略调用")
            return int(not passed)
        return 0
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError) as err:
        p.error(f"请检查输入或采集目录。{err}")


if __name__ == "__main__":
    raise SystemExit(main())
