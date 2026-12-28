"""两项请求的工具等待、暂停池调度与双层解码恢复。

时间和暂停池来自离散事件仿真。CPU 保留两份完整快照供各组共用。
淘汰或裁剪只限制恢复时允许读取的前缀长度，不释放快照中的物理页。
"""
import argparse
from itertools import product
import math
from pathlib import Path

import numpy as np

from .attention import reference
from .common import read, save
from .resume import ATOL, RTOL, D, HKV, HQ, LAYERS, VOCAB, Decoder, rms, rotate
from .sim import Config, Task, simulate


PAGE = 4
SEED = 7
POLICY = "lru_edf"
BYTES_PER_TOKEN = 2 * LAYERS * HKV * D * np.dtype(np.float32).itemsize
PROMPTS = (tuple(range(1, 13)), tuple(range(21, 28)))
EXTRAS = ((13, 14), (28, 29))
EDITED_FIRST = 0


def _attention(model, ids):
    """第一层末位置、查询头 0、输出分量 0，按逻辑位置排列。"""
    trace = model.full(ids)
    wq = model.weights[0][0]
    angle = (len(ids) - 1) * model.freq
    raw = rms(model.embedding[ids[-1]]) @ wq
    q = rotate(raw.reshape(HQ, D), np.cos(angle), np.sin(angle))
    k, v = trace.k[0], trace.v[0]
    # 查询头 0 对应键值头 0。先用模型的 FP32 表示，再用 FP64 作参考计算。
    scores = (k[0].astype(np.float64) @ q[0]) / math.sqrt(D)
    values = v[0, :, 0].astype(np.float64)
    weights = np.exp(scores - scores.max())
    output = float(weights @ values / weights.sum())
    if not math.isclose(output, reference(q, k, v)[0, 0], abs_tol=1e-12, rel_tol=1e-12):
        raise ValueError("第一层注意力样本与独立参考值不符")
    return dict(scores=scores.tolist(), values=values.tolist(), output=output)


def _prepare(model, key):
    prompt = PROMPTS[key]
    logits = model.full(prompt).logits
    output = int(np.argmax(logits))
    # 例题选用首两名分数差明显的输入，避免微小舍入误差改变后续词元。
    second, first = np.sort(logits)[-2:]
    if not np.isfinite(logits).all() or first - second < 0.01:
        raise ValueError(f"任务 {key} 的首轮词元无法稳定确定")
    # 选出词元时尚未计算它的 K、V。把它纳入序列后再构造完整快照。
    ids = prompt + (output,)
    snapshot, _, _ = model.pause(ids, page=PAGE)
    layers = snapshot.layers
    k_bytes = sum(layer.k.nbytes for layer in layers)
    v_bytes = sum(layer.v.nbytes for layer in layers)
    row = dict(id=key, prompt=list(prompt), output=output, extra=list(EXTRAS[key]),
               tables=[layer.table.tolist() for layer in layers],
               k_bytes=k_bytes, v_bytes=v_bytes, kv_bytes=k_bytes + v_bytes,
               valid_bytes=len(ids) * BYTES_PER_TOKEN,
               table_bytes=sum(layer.table.nbytes for layer in layers))
    if key == 0:
        row["attention"] = _attention(model, ids)
    return row, snapshot


def _check(model, snapshot, task, hit):
    # 首词元改写发生在工具返回时，原先输出的词元仍在历史记录中。
    prefix = snapshot.ids if task.valid else (EDITED_FIRST,) + snapshot.ids[1:]
    ids = prefix + EXTRAS[task.key]
    full = model.full(ids)
    resumed = model.resume(ids, snapshot, require_tokens=hit)
    pairs = ((resumed.logits, full.logits),
             (resumed.k, full.k[:, :, hit:]), (resumed.v, full.v[:, :, hit:]))
    passed = resumed.start == hit and all(
        a.shape == b.shape and np.isfinite(a).all() and np.isfinite(b).all()
        and np.allclose(a, b, atol=ATOL, rtol=RTOL) for a, b in pairs)
    if not passed:
        raise ValueError(f"任务 {task.key} 复用 {hit} 个位置时，恢复结果与全量计算不符")
    return dict(id=task.key, hit=hit, max_abs=max(float(np.max(abs(a - b))) for a, b in pairs),
                passed=True)


def build():
    """按容量、等待、前缀有效性、淘汰方式逐一进行 48 组对照。"""
    model = Decoder(seed=SEED)
    inputs, snapshots = zip(*(_prepare(model, key) for key in range(2)))
    timing = dict(start_us=1000, us_per_prompt=250, us_per_output=1000)
    cases = []
    for blocks, gap_ms, valid, trim in product((2, 3, 4, 5), (2, 8, 9),
                                               (True, False), (False, True)):
        config = Config(count=2, blocks=blocks, page=PAGE, **timing)
        tasks = [
            Task(0, 0, len(snapshots[0].ids), 1, len(EXTRAS[0]), 1, "index",
                 gap_ms * 1000, valid, 17500),
            Task(1, 5000, len(snapshots[1].ids), 1, len(EXTRAS[1]), 1, "scan",
                 5000, True, 14500),
        ]
        result = simulate(config, tasks, POLICY, trim_tail=trim)
        # 第二轮的派发顺序可能与任务编号顺序不同。
        second = {c["id"]: c for c in result["calls"] if c["turn"] == 2}
        checks = []
        for task in tasks:
            call = second[task.key]
            hit = call["cached_tokens"]
            if hit + call["prefill"] != task.prefix + task.extra:
                raise ValueError("第二轮输入位置数不符")
            checks.append(_check(model, snapshots[task.key], task, hit))
        cases.append(dict(blocks=blocks, gap_ms=gap_ms, valid=valid, trim=trim,
                          calls=result["calls"], tasks=result["tasks"], checks=checks))
    return dict(schema="turnlab/journey/1", page=PAGE, bytes_per_token=BYTES_PER_TOKEN,
                model=dict(seed=SEED, layers=LAYERS, query_heads=HQ, kv_heads=HKV,
                           head_dim=D, vocabulary=VOCAB, dtype="float32", atol=ATOL, rtol=RTOL),
                policy=POLICY, timing=timing, edited_first=EDITED_FIRST,
                inputs=list(inputs), cases=cases)


def _compare(actual, expected, path):
    """只有张量计算的读数容许舍入差异。时刻、结构、布尔值和编号须完全一致。"""
    if type(expected) is dict and type(actual) is dict:
        if actual.keys() != expected.keys():
            raise ValueError(f"{path} 字段不符 {sorted(actual.keys() ^ expected.keys())}")
        for k, value in expected.items():
            _compare(actual[k], value, f"{path}.{k}")
        return
    if type(expected) is list and type(actual) is list:
        if len(actual) != len(expected):
            raise ValueError(f"{path} 长度不符")
        for i, (a, b) in enumerate(zip(actual, expected)):
            _compare(a, b, f"{path}[{i}]")
        return
    if type(expected) is float and (".attention." in path or path.endswith(".max_abs")):
        tolerance = ATOL + RTOL * abs(expected)
        if (type(actual) in (int, float)
                and (not path.endswith(".max_abs") or actual >= 0)
                and expected - tolerance <= actual <= expected + tolerance):
            return
    elif type(actual) is type(expected) and actual == expected:
        return
    raise ValueError(f"{path} 不符，记录为 {actual!r}，复算为 {expected!r}")


def verify(archived):
    """重新执行并比对已读取的 JSON。失败时指出首个不一致字段。"""
    _compare(archived, build(), "journey")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, default=Path("runs/journey.json"))
    mode.add_argument("--verify", type=Path, help="复算已有记录，不写入文件")
    args = parser.parse_args()
    try:
        if args.verify:
            verify(read(args.verify))
            print(f"复算通过　{args.verify}")
        else:
            data = build()
            save(args.out, data)
            print(f"{len(data['cases'])} 组调度仿真与双层解码校验通过　{args.out}")
        print("计时和暂停池容量来自仿真。CPU 保留完整快照，按命中长度读取。")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
