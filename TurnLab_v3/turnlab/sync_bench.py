"""比较主机观察到的提交、解除保护、改写完成和整批结束四个时刻。

python -m turnlab.sync_bench --device cpu --out runs/sync-cpu.json
python -m turnlab.sync_bench --read examples/sync-mps.json
"""
from __future__ import annotations

import argparse
from itertools import permutations
import json
from pathlib import Path
import platform
import random
from statistics import median

from .lease_device import _unique


SCHEMA = "turnlab/sync-bench/1"
METHODS = ("all", "direct", "join", "poll")
TIMES = ("submit_ns", "release_ns", "reuse_ns", "drain_ns")
STEPS = (0, 32)
POLL_US = 200
WARMUPS = 2
# 24 轮中的每一轮都有两个负载组。顺序固定，两个负载使用同一方法顺序。
ORDERS = list(permutations(METHODS))
random.Random(173).shuffle(ORDERS)
PLAN = tuple((z, order) for i, order in enumerate(ORDERS)
             for z in (STEPS if i % 2 == 0 else STEPS[::-1]))


def _validate_interval(value):
    if type(value) is not int or not 1 <= value <= 10_000:
        raise ValueError("轮询请求的休眠时间须为 1 到 10000 之间的整数，单位为微秒")


def _text(value):
    return type(value) is str and 0 < len(value) <= 200 and value.strip() and value.isprintable()


def _row(row, method):
    if (type(row) is not dict or row.keys() != {*TIMES, "checks", "z_done", "method"}
            or row["method"] != method):
        raise ValueError("计时字段或方法顺序不符")
    values = [row[t] for t in TIMES]
    if (not all(type(t) is int and 0 < t <= 10**14 for t in values) or values != sorted(values)):
        raise ValueError("应使用正整数纳秒，且四个累计时刻不得倒置")
    if (type(row["checks"]) is not int or not 1 <= row["checks"] <= 10**9
            or (method != "poll" and row["checks"] != 1)):
        raise ValueError("查询次数不符")
    if type(row["z_done"]) is not bool or (method == "all" and not row["z_done"]):
        raise ValueError("全局等待后无关工作也应已经完成，状态须为布尔值")


def verify(data):
    """只验证记录内部的一致性，不能据此证明测量来自某台机器。"""
    if (type(data) is not dict or data.keys() != {"schema", "device", "hardware", "python", "torch",
                                                "cuda", "system", "poll_us", "warmups", "blocks"}
            or data["schema"] != SCHEMA or data["device"] not in ("cpu", "mps", "cuda")):
        raise ValueError("请使用本节的计时记录")
    if (not all(_text(data[k]) for k in ("hardware", "python", "system"))
            or (data["torch"] is not None if data["device"] == "cpu" else not _text(data["torch"]))
            or (not _text(data["cuda"]) if data["device"] == "cuda" else data["cuda"] is not None)):
        raise ValueError("设备或运行环境记录不符")
    _validate_interval(data["poll_us"])
    if type(data["warmups"]) is not int or data["warmups"] != WARMUPS:
        raise ValueError("预热次数不符")
    blocks = data["blocks"]
    if type(blocks) is not list or len(blocks) != len(PLAN):
        raise ValueError("须有 24 轮，每轮各含两个负载")
    for b, (z, order) in zip(blocks, PLAN, strict=True):
        if (type(b) is not dict or b.keys() != {"z_steps", "runs"} or type(b["z_steps"]) is not int
                or b["z_steps"] != z or type(b["runs"]) is not list or len(b["runs"]) != len(order)):
            raise ValueError("负载、轮次或每组记录数不符")
        for row, method in zip(b["runs"], order, strict=True):
            _row(row, method)


def load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique)
    verify(data)
    return data


def capture(device, poll_us=POLL_US):
    _validate_interval(poll_us)
    if device == "cpu":
        from .sync_cpu import ThreadBench
        worker = ThreadBench()
    elif device in ("cuda", "mps"):
        from .sync_device import DeviceBench
        worker = DeviceBench(device)
    else:
        raise ValueError("设备须为 cpu、mps 或 cuda")
    try:
        data = dict(schema=SCHEMA, device=device, hardware=worker.hardware,
                    python=platform.python_version(), system=platform.system()+" "+platform.release(),
                    torch=None if device == "cpu" else worker.torch_version,
                    cuda=worker.cuda_version if device == "cuda" else None,
                    poll_us=poll_us, warmups=WARMUPS, blocks=[])
        for _ in range(WARMUPS):
            for z in STEPS:
                for method in METHODS:
                    _row(dict(method=method, **worker.trial(method, z, poll_us)), method)
        for z, order in PLAN:
            runs = []
            for method in order:
                row = dict(method=method, **worker.trial(method, z, poll_us))
                _row(row, method)
                runs.append(row)
            data["blocks"].append(dict(z_steps=z, runs=runs))
        verify(data)
        return data
    finally:
        worker.close()


def compare(data, z_steps, field="release_ns", method="direct", base="all"):
    """同一轮内，基准方法的时刻减去比较方法的时刻。正数表示比较方法较早。"""
    verify(data)
    if (type(z_steps) is not int or z_steps not in STEPS or field not in TIMES
            or method not in METHODS or base not in METHODS or method == base):
        raise ValueError("请核对负载、计时终点及对照方法")
    pairs = []
    for b in data["blocks"]:
        if b["z_steps"] != z_steps:
            continue
        runs = {r["method"]: r for r in b["runs"]}
        pairs.append((runs[base][field], runs[method][field]))
    a, b = zip(*pairs)
    delta = [x-y for x, y in pairs]
    return dict(pairs=pairs, delta=delta, paired=median(delta), marginal=median(a)-median(b),
                earlier=sum(d > 0 for d in delta), later=sum(d < 0 for d in delta))


def report(data):
    verify(data)
    print(data["device"], data["hardware"], data["system"], "Python", data["python"],
          "PyTorch", data["torch"] or "未使用", "CUDA", data["cuda"] or "未使用")
    print(f"每种条件 24 轮，轮询请求休眠 {data['poll_us']} μs。四个时刻均为自起点起算的主机时间。")
    for z in STEPS:
        print(f"Z = {z}　中位数（ms）　提交　归还　写完　收尾　查询次数中位数　归还后发现 Z 未结束的轮数")
        for method in METHODS:
            rows = [r for b in data["blocks"] if b["z_steps"] == z for r in b["runs"] if r["method"] == method]
            values = [f"{median(r[t] for r in rows)/1e6:.4f}" for t in TIMES]
            print(f"{method:7}", *values, median(r["checks"] for r in rows), sum(not r["z_done"] for r in rows))
        for method in METHODS[1:]:
            effects = [compare(data, z, field, method) for field in TIMES[1:]]
            print(f"all − {method}　配对差中位数（ms）及较早轮数　",
                  "　".join(f"{r['paired']/1e6:+.4f} ({r['earlier']}/24)" for r in effects))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--read", type=Path)
    source.add_argument("--device", choices=("cpu", "mps", "cuda"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--poll-us", type=int, help="轮询未结束时请求休眠的微秒数，默认 200")
    args = parser.parse_args()
    try:
        if args.read:
            if args.out or args.poll_us is not None:
                parser.error("复核已有记录不接受采集参数")
            data = load(args.read)
            print("复核已有记录")
        else:
            if args.out and args.out.exists():
                parser.error("文件已存在，请使用新的文件名")
            data = capture(args.device, args.poll_us if args.poll_us is not None else POLL_US)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                with args.out.open("x", encoding="utf-8") as f:
                    json.dump(data, f, allow_nan=False, ensure_ascii=False, indent=2)
                    f.write("\n")
            print("本机采集")
        report(data)
    except (ImportError, OSError, ValueError, TypeError, RuntimeError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
