"""重放暂停池实验中的两条调度轨迹。归档内的所有时刻都用整数微秒表示。"""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
from statistics import mean

from .common import quantile, read, write_text
from .online import ALPHA, EMA, TEST
from .retention import DEFAULT, METRICS
from .sim import simulate, workload


SCHEMA = "turnlab/dispatch/1"
FIELDS = ("id", "turn", "ready", "start", "end", "hit")
MODES = ("whole", "trim")
RETENTION = Path(__file__).resolve().parents[1] / "examples/retention.json"


def _us(ms):
    # 模拟器以整数微秒推进时钟，导出调用时除以 1000。直接截断会丢失末位。
    us = round(ms * 1000)
    if us / 1000 != ms:
        raise ValueError(f"不能精确还原为整数微秒的时刻 {ms}")
    return us


def compact_call(c):
    """压缩调用记录。时刻统一为整数微秒，字段顺序见 FIELDS。"""
    return [c["id"], c["turn"], _us(c["ready_ms"]), _us(c["start_ms"]),
            _us(c["end_ms"]), c["cached_tokens"]]


def _replay(config, tasks, mode):
    result = simulate(config, tasks, "value_edf", learner=EMA(ALPHA), trim_tail=mode == "trim")
    return [compact_call(c) for c in result["calls"]]


def audit_calls(config, tasks, calls):
    """按原始任务独立推导每一步的合法派发，无须查询模拟器的事件队列。"""
    by_id = {t.key: t for t in tasks}
    if len(by_id) != config.count or len(tasks) != config.count:
        raise ValueError("任务编号重复或任务数量不符")
    if type(calls) is not list or len(calls) != 2 * config.count:
        raise ValueError("每项任务应有两次调用")
    # 每项未完成任务只有一个候选调用。只有实际执行完首轮，才知道第二轮何时就绪。
    upcoming = {t.key: (t.arrival, 1) for t in tasks}
    deadline = {t.key: t.arrival + t.budget for t in tasks}
    capacity = config.blocks if config.preset != "roomy" else sum(t.prefix // config.page for t in tasks)
    now = 0
    for step, call in enumerate(calls, 1):
        at = f"第 {step} 次调用"
        if type(call) is not list or len(call) != len(FIELDS) or any(type(x) is not int for x in call):
            raise ValueError(f"{at} 须含六个整数")
        key, turn, ready, start, end, hit = call
        if upcoming.get(key) != (ready, turn):
            raise ValueError(f"{at} 的任务、轮次或就绪时刻不符")
        if start < ready or start < now:
            raise ValueError(f"{at} 提前执行")
        if start > max(now, min(r for r, _ in upcoming.values())):
            raise ValueError(f"{at} 之前有任务就绪而服务台空闲")
        # 截止时刻相同，先比较就绪时刻，再比较任务编号。
        choice = min((deadline[k], r, k) for k, (r, _) in upcoming.items() if r <= start)
        if choice[2] != key:
            raise ValueError(f"{at} 违反 EDF 次序，应选任务 {choice[2]}")
        task = by_id[key]
        if turn == 1:
            limit = 0
            prompt, output = task.prefix - task.first_output, task.first_output
            upcoming[key] = (end + task.gap, 2)
        else:
            # 只复用完整前缀页。若没有新输入，仍须计算末位 logits。
            limit = min(task.prefix, task.prefix + task.extra - 1) if task.valid else 0
            prompt, output = task.prefix + task.extra - hit, task.last_output
            del upcoming[key]
        if not 0 <= hit <= min(limit, capacity * config.page) or hit % config.page:
            raise ValueError(f"{at} 的命中长度不合法")
        duration = config.start_us + config.us_per_prompt * prompt + config.us_per_output * output
        if end - start != duration:
            raise ValueError(f"{at} 的执行时间不符")
        now = end
    return True


def _batch(seed):
    config = replace(DEFAULT, seed=seed)
    tasks = workload(config)
    deadlines = [t.arrival + t.budget for t in sorted(tasks, key=lambda t: t.key)]
    return config, tasks, deadlines


def build():
    """两种策略共享同一批任务，各自从初始 EMA 和空页池开始执行。"""
    records = []
    for seed in TEST:
        config, tasks, deadlines = _batch(seed)
        row = dict(seed=seed, deadlines=deadlines)
        for mode in MODES:
            row[mode] = _replay(config, tasks, mode)
            audit_calls(config, tasks, row[mode])
        records.append(row)
    return dict(schema=SCHEMA, fields=list(FIELDS), records=records)


def verify(archived):
    """核对任务和时钟，再重放两种页池策略，逐次核对命中数和完整轨迹。"""
    if (type(archived) is not dict or set(archived) != {"schema", "fields", "records"}
            or archived["schema"] != SCHEMA or archived["fields"] != list(FIELDS)
            or type(archived["records"]) is not list or len(archived["records"]) != len(TEST)):
        raise ValueError("调度归档的格式或批次数不符")
    for seed, row in zip(TEST, archived["records"], strict=True):
        config, tasks, deadlines = _batch(seed)
        if (type(row) is not dict or set(row) != {"seed", "deadlines", *MODES}
                or type(row["seed"]) is not int or row["seed"] != seed
                or row["deadlines"] != deadlines or any(type(x) is not int for x in row["deadlines"])):
            raise ValueError(f"种子 {seed} 的字段、批次次序或截止时刻不符")
        for mode in MODES:
            try:
                audit_calls(config, tasks, row[mode])
            except ValueError as exc:
                raise ValueError(f"{seed} {mode} {exc}") from exc
            if row[mode] != _replay(config, tasks, mode):
                raise ValueError(f"{seed} {mode} 与模拟器重放结果不符")
    return True


def _summarize(row):
    """从两条轨迹的原始事件还原 retention 的统计量和逐任务翻转记录。"""
    arrivals = {key: ready for key, turn, ready, *_ in row["whole"] if turn == 1}
    deadlines = row["deadlines"]
    n = len(deadlines)
    summary = dict(seed=row["seed"], capacity=DEFAULT.blocks)
    second = {}
    for mode in MODES:
        calls = {c[0]: c for c in row[mode] if c[1] == 2}
        second[mode] = calls
        ontime = sum(c[4] <= deadlines[key] for key, c in calls.items())
        delays = [c[4] - arrivals[key] for key, c in calls.items()]
        hits = [c[5] for c in calls.values()]
        summary[mode] = dict(ontime=ontime, ontime_rate=ontime / n, saved_tokens=sum(hits),
                             p95_ms=quantile(delays, .95) / 1000, hit_rate=sum(h > 0 for h in hits) / n)
    changes = []
    for key, deadline in enumerate(deadlines):
        if (second["whole"][key][4] <= deadline) == (second["trim"][key][4] <= deadline):
            continue
        change = dict(id=key, arrival_ms=arrivals[key] / 1000, deadline_ms=deadline / 1000)
        for mode in MODES:
            _, _, ready, start, end, hit = second[mode][key]
            change[mode] = dict(ready_ms=ready / 1000, start_ms=start / 1000,
                                end_ms=end / 1000, cached_tokens=hit)
        changes.append(change)
    summary["changes"] = changes
    return summary


def verify_retention(archived, retention):
    """逐批核对两份已读出的 JSON，保留每一次翻转，避免正负变化相抵。"""
    verify(archived)
    expected = dict(schema="turnlab/retention/1", config=asdict(DEFAULT),
                    policy="value_edf", alpha=ALPHA, seeds=len(TEST))
    if (type(retention) is not dict or any(retention.get(k) != v for k, v in expected.items())
            or type(retention.get("records")) is not list or len(retention["records"]) != len(TEST)):
        raise ValueError("缓存实验配置或批次数与调度归档不符")
    summaries = [_summarize(row) for row in archived["records"]]
    for computed, recorded in zip(summaries, retention["records"], strict=True):
        # JSON 的布尔值与整数是不同类型。Python 直接比较字典会把 False 和 0 视为相等。
        if json.dumps(computed, sort_keys=True) != json.dumps(recorded, sort_keys=True):
            raise ValueError(f"种子 {computed['seed']} 的按时统计或翻转记录不符")
    # 计数与均值只依赖配对轨迹，置信区间还依赖独立的重抽样参数。
    effects = retention.get("effects")
    if not isinstance(effects, dict):
        raise ValueError("缺少配对统计")
    for metric in METRICS:
        diffs = [s["trim"][metric] - s["whole"][metric] for s in summaries]
        counts = dict(delta=mean(diffs), positive=sum(x > 0 for x in diffs),
                      negative=sum(x < 0 for x in diffs), ties=diffs.count(0))
        item = effects.get(metric)
        if not isinstance(item, dict) or any(item.get(k) != v for k, v in counts.items()):
            raise ValueError(f"{metric} 的配对均值或正负变化批次数不符")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, default=Path("runs/dispatch.json"))
    mode.add_argument("--verify", type=Path, help="重放已有归档并核对 examples/retention.json")
    args = parser.parse_args()
    try:
        if args.verify:
            verify_retention(read(args.verify), read(RETENTION))
            print(f"逐次派发、两种缓存策略与逐任务翻转记录均已核对　{args.verify}")
        else:
            data = build()
            write_text(args.out, json.dumps(data, separators=(",", ":")) + "\n")
            print(f"{len(TEST)} 批、每批两条离散事件仿真轨迹，时间单位为微秒　{args.out}")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
