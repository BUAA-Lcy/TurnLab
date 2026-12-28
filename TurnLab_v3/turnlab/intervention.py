"""在同一批任务中每次只允许一次裁尾，其余准入均按整体淘汰处理。"""
import argparse
from dataclasses import replace
import json
from pathlib import Path

from .common import read, write_text
from .dispatch import audit_calls, compact_call
from .online import ALPHA, EMA
from .retention import DEFAULT
from .sim import simulate, workload


SCHEMA = "turnlab/intervention/1"
SEEDS = (101, 108)


def _first(whole, single):
    # 某一回执提前就绪，不一定改变本次派发或执行区间。
    for step, (a, b) in enumerate(zip(whole, single, strict=True), 1):
        if a[:2] != b[:2] or a[3:5] != b[3:5]:
            return dict(step=step, whole=a, single=b)
    return None


def _outcomes(calls):
    return {key: (end, hit) for key, turn, _, _, end, hit in calls if turn == 2}


def _batch(seed):
    config = replace(DEFAULT, seed=seed)
    tasks = workload(config)
    deadlines = [task.arrival + task.budget for task in tasks]
    baseline = simulate(config, tasks, "value_edf", learner=EMA(ALPHA))
    calls = baseline["calls"]
    whole = [compact_call(c) for c in calls]
    audit_calls(config, tasks, whole)
    old = _outcomes(whole)
    count = sum(old[i][0] <= deadline for i, deadline in enumerate(deadlines))
    trials = []
    for step, candidate in enumerate(calls, 1):
        if candidate["turn"] != 1:
            continue
        # k 是首轮准入尝试的序号，拒绝也计入。step 还包括第二轮调用。
        k = len(trials) + 1
        run = simulate(config, tasks, "value_edf", learner=EMA(ALPHA), trim_at=k)
        track = run["calls"]
        at = track[step - 1]
        cut = at.get("trim")
        where = f"种子 {seed}，第 {k} 次准入"
        if track[:step - 1] != calls[:step - 1] or compact_call(at) != whole[step - 1]:
            raise ValueError(f"{where} 之前的轨迹已改变")
        patches = []
        if cut is None:
            if track != calls:
                raise ValueError(f"{where} 未发生裁尾，轨迹却发生改变")
            first, updates, flips, ontime = None, [], [], count
        else:
            if (any("trim" in c for c in track[step:])
                    or at["victims"] + [cut["id"]] != candidate["victims"]
                    or cut["remaining"] + candidate["pool_after"] != at["pool_after"]
                    or at["pool_after"] != config.blocks):
                raise ValueError(f"{where} 的裁尾对象、次数或页数不符")
            single = [compact_call(c) for c in track]
            audit_calls(config, tasks, single)
            first = _first(whole, single)
            # Record the changed calls, including downstream queueing and idle periods.
            # The browser restores a complete chronology using the whole-eviction trace.
            patches = [[n, *new_call] for n, (old_call, new_call) in
                       enumerate(zip(whole, single, strict=True), 1) if old_call != new_call]
            new = _outcomes(single)
            # 任务按编号配对。相同调用序号在干预后可能对应不同任务。
            updates = [[i, *new[i]] for i in range(config.count) if new[i] != old[i]]
            flips = [i for i, deadline in enumerate(deadlines)
                     if (old[i][0] <= deadline) != (new[i][0] <= deadline)]
            ontime = sum(new[i][0] <= deadline for i, deadline in enumerate(deadlines))
        trials.append(dict(k=k, step=step, candidate=candidate["id"], cut=cut,
                           ontime=ontime, first=first, updates=updates, flips=flips, patches=patches))
    return dict(seed=seed, baseline=count, trials=trials)


def _seeds(seeds):
    if (type(seeds) not in (tuple, list) or not seeds
            or any(type(n) is not int or n < 0 for n in seeds)
            or len(set(seeds)) != len(seeds)):
        raise ValueError("种子应为一个或多个互不相同的非负整数")
    return tuple(seeds)


def build(seeds=SEEDS):
    """每个种子生成一批 shift 任务，逐一检验全部首轮准入位置。"""
    return dict(schema=SCHEMA, records=[_batch(seed) for seed in _seeds(seeds)])


def verify(archived, *, seeds=None):
    """按归档列出的种子独立重放。指定 seeds 时还核对种子集合及顺序。"""
    if (type(archived) is not dict or set(archived) != {"schema", "records"}
            or archived["schema"] != SCHEMA or type(archived["records"]) is not list
            or any(type(row) is not dict for row in archived["records"])):
        raise ValueError("单次裁尾归档的格式不符")
    records = archived["records"]
    actual = _seeds([row.get("seed") for row in records])
    if seeds is not None and actual != _seeds(seeds):
        raise ValueError("归档中的种子或顺序不符")
    for seed, row in zip(actual, records, strict=True):
        if (set(row) != {"seed", "baseline", "trials"} or type(row["baseline"]) is not int
                or type(row["trials"]) is not list or len(row["trials"]) != DEFAULT.count):
            raise ValueError(f"种子 {seed} 的基线字段或试验次数不符")
        expected = _batch(seed)
        if row["baseline"] != expected["baseline"]:
            raise ValueError(f"种子 {seed} 的基线按时数不符")
        for k, (trial, replay) in enumerate(zip(row["trials"], expected["trials"], strict=True), 1):
            # JSON 数值和布尔值分开校验，避免 True 被当作整数 1。
            if json.dumps(trial, sort_keys=True) != json.dumps(replay, sort_keys=True):
                raise ValueError(f"种子 {seed}，第 {k} 次准入的记录与重放结果不符")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, default=Path("runs/intervention.json"))
    mode.add_argument("--verify", type=Path, help="逐次重放归档，不写入文件")
    parser.add_argument("--seed", "--seeds", type=int, action="extend", nargs="+",
                        help="选取一个或多个种子。生成时默认使用 101 和 108，复核时默认采用归档所列种子")
    args = parser.parse_args()
    try:
        if args.verify:
            data = read(args.verify)
            verify(data, seeds=args.seed)
            print(f"单次裁尾归档复算通过　{args.verify}")
        else:
            data = build(args.seed or SEEDS)
            write_text(args.out, json.dumps(data, separators=(",", ":")) + "\n")
            print(f"离散事件仿真，时刻以微秒表示　{args.out}")
        for row in data["records"]:
            cuts = sum(t["cut"] is not None for t in row["trials"])
            flips = [t["k"] for t in row["trials"] if t["flips"]]
            print(f"种子 {row['seed']}　基线按时 {row['baseline']}/{len(row['trials'])}　"
                  f"实际裁尾 {cuts} 次　改变至少一项按时状态的准入序号 {flips}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
