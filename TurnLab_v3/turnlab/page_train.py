"""在页号题上训练两层解码器。仅重新训练或调用 forward 时需要 PyTorch。

python -m turnlab.page_train --device cpu --out runs/page-training
"""
from __future__ import annotations

import argparse
import hashlib
import json
from math import sqrt
from pathlib import Path
import platform

import numpy as np

from .resume import D, HKV, HQ, LAYERS, VOCAB, WIDTH, Decoder
from .sdpa import DEVICES, device_name

SEED = 7
LR = 0.01
STEPS = 240
OBSERVE = (0, 10, 30, 60, 120, STEPS)
SCHEMA = "turnlab/page-training/1"


def _valid_shape(ids):
    import torch

    return (isinstance(ids, torch.Tensor) and ids.dtype == torch.long
            and ids.ndim == 2 and min(ids.shape) > 0)


def forward(weights, ids):
    """[batch, sequence] → logits [B,S,V], K and V each [B,layers,Hkv,S,D].

    Use the same row-vector weight convention as Decoder. Work on all positions
    simultaneously. No dropout, learned normalization gains or additive biases.
    """
    if not _valid_shape(ids) or ((ids < 0) | (ids >= VOCAB)).any().item():
        raise ValueError(f"输入应为非空的二维 long 张量，词元编号范围为 0 到 {VOCAB-1}。")
    return forward_suffix(weights, ids)


def forward_suffix(weights, ids, prefix=None):
    """只计算新增位置的 logits，返回覆盖整个序列的 K、V。

    调用方须事先确认词元合法，并保证前缀来自同一模型和同一段历史。
    本函数只查张量元数据，避免在设备计时期间读回词元。前缀的 K 已旋转。
    """
    return _forward_suffix(weights, ids, prefix)


def _forward_suffix(weights, ids, prefix, *, query_heads=HQ, kv_heads=HKV, project=None):
    """全量模型和张量并行分片共用位置、掩码和缓存。投影须先恢复完整宽度再加残差。"""
    import torch

    if not _valid_shape(ids):
        raise ValueError("新增词元应为非空的二维 long 张量。")
    batch, length = ids.shape
    embedding = weights["embedding"]
    if embedding.dtype != torch.float32 or embedding.device != ids.device:
        raise ValueError("模型和输入须位于同一设备，权重须为 FP32。")
    start = 0
    if prefix is not None:
        if (not isinstance(prefix, tuple) or len(prefix) != 2
                or any(not isinstance(t, torch.Tensor) or t.dtype != embedding.dtype
                       or t.device != ids.device or t.ndim != 5 for t in prefix)
                or prefix[0].shape != prefix[1].shape
                or prefix[0].shape[:3] != (batch, LAYERS, kv_heads)
                or prefix[0].shape[3] == 0 or prefix[0].shape[4] != D):
            raise ValueError("前缀 K、V 应为同设备的 FP32 张量，形状为 [B, layers, Hkv, R, D]，R ≥ 1。")
        start = prefix[0].shape[3]
    x = embedding[ids]

    def rms(y):
        return y / torch.sqrt((y * y).mean(dim=-1, keepdim=True) + 1e-6)

    key_pos = torch.arange(start + length, device=x.device)
    pos = key_pos[start:] if start else key_pos
    future = key_pos[None, :] > pos[:, None]
    freq = 10000.0 ** (-torch.arange(0, D, 2, device=x.device, dtype=x.dtype) / D)
    angle = pos[:, None] * freq
    cos, sin = torch.cos(angle), torch.sin(angle)

    def heads(y, count):
        return y.reshape(batch, length, count, D).transpose(1, 2)

    def rotate(y):
        a, b = y[..., ::2], y[..., 1::2]
        return torch.stack((a*cos - b*sin, a*sin + b*cos), dim=-1).flatten(-2)

    keys, values = [], []
    for i in range(LAYERS):
        def w(name):
            return weights[f"layers.{i}.{name}"]

        h = rms(x)
        q = rotate(heads(h @ w("wq"), query_heads))
        k = rotate(heads(h @ w("wk"), kv_heads))
        v = heads(h @ w("wv"), kv_heads)
        if prefix is not None:
            k = torch.cat((prefix[0][:, i], k), dim=2)
            v = torch.cat((prefix[1][:, i], v), dim=2)
        keys.append(k)
        values.append(v)
        # One KV head serves each consecutive group of query heads. Keep the
        # unexpanded heads above for comparison with the paged implementation.
        scores = (q @ k.repeat_interleave(query_heads // kv_heads, 1).transpose(-1, -2)) / sqrt(D)
        probs = torch.softmax(scores.masked_fill(future, -torch.inf), dim=-1)
        context = probs @ v.repeat_interleave(query_heads // kv_heads, 1)
        context = context.transpose(1, 2).reshape(batch, length, query_heads * D)
        x = x + (context @ w("wo") if project is None else project(i, "attn", context, w("wo")))
        hidden = torch.relu(rms(x) @ w("up"))
        x = x + (hidden @ w("down") if project is None else project(i, "ffn", hidden, w("down")))
    return rms(x) @ weights["output"], torch.stack(keys, 1), torch.stack(values, 1)


def training_data(device):
    """Use exactly the prescribed 192 pairs. No held-out pair receives a gradient."""
    import torch
    from .page_task import answer, cases, prompt

    pairs = cases("train")
    if sorted(pairs) != [(p, i) for p in range(2, 9) for i in range(32) if (i+3*p) % 7]:
        raise ValueError("训练集与约定的页长、位置划分不符。")
    questions = torch.tensor([prompt(*pair) for pair in pairs], device=device, dtype=torch.long)
    labels = torch.tensor([answer(*pair) for pair in pairs], device=device, dtype=torch.long)
    return pairs, questions, labels


def answer_loss(weights, questions, labels):
    """Row 4 predicts the quotient, row 5 the remainder, row 6 the end token."""
    import torch

    # The current answer never appears at the row supervised with that answer.
    inputs = torch.cat((questions, labels[:, :-1]), dim=1)
    logits, _, _ = forward(weights, inputs)
    scores = logits[:, questions.shape[1]-1:]
    return torch.nn.functional.cross_entropy(scores.flatten(0, 1), labels.flatten())


def greedy(weights, questions, count):
    """Generate the next count tokens without ever reading the correct answers."""
    import torch

    with torch.no_grad():
        ids = questions
        for _ in range(count):
            logits, _, _ = forward(weights, ids)
            ids = torch.cat((ids, logits[:, -1].argmax(-1, keepdim=True)), dim=1)
        return ids[:, questions.shape[1]:]


def _fit(device, hardware):
    import torch
    from .checkpoint import arrays

    pairs, questions, labels = training_data(device)
    weights = {name: torch.tensor(array, device=device, requires_grad=True)
               for name, array in arrays(Decoder(SEED)).items()}
    optimizer = torch.optim.Adam(weights.values(), lr=LR, foreach=False)
    curve = []
    for step in range(STEPS + 1):
        optimizer.zero_grad(set_to_none=True)
        loss = answer_loss(weights, questions, labels)
        if not torch.isfinite(loss).item():
            raise ValueError(f"第 {step} 步出现非有限损失。")
        if step in OBSERVE:
            predicted = greedy(weights, questions, labels.shape[1])
            exact = (predicted == labels).all(dim=1).sum().item()
            curve.append(dict(step=step, train_loss=loss.item(), train_exact=exact))
        if step != STEPS:
            loss.backward()
            optimizer.step()
    record = dict(schema=SCHEMA, python=platform.python_version(), torch=str(torch.__version__),
                  numpy=np.__version__, device=device, hardware=hardware, dtype="float32",
                  cpu_threads=torch.get_num_threads(), seed=SEED, steps=STEPS, batch_size=len(pairs),
                  optimizer="Adam", lr=LR, betas=list(optimizer.defaults["betas"]),
                  eps=optimizer.defaults["eps"], weight_decay=optimizer.defaults["weight_decay"],
                  train_pairs=pairs, loss_rows=[4, 5, 6], curve=curve)
    return {name: w.detach().cpu().numpy() for name, w in weights.items()}, record


def train(out, device="cpu"):
    """Train from Decoder(7) and export a checkpoint with the entire training split."""
    import torch
    from .checkpoint import save

    out = Path(out)
    if out.exists():
        raise FileExistsError(f"输出目录已存在，请换用新目录。{out}")
    hardware = device_name(torch, device)
    threads = torch.get_num_threads()
    try:
        torch.set_num_threads(1)
        weights, record = _fit(device, hardware)
    finally:
        torch.set_num_threads(threads)
    out.mkdir(parents=True)
    model = out / "model.npz"
    save(model, weights)
    record["sha256"] = hashlib.sha256(model.read_bytes()).hexdigest()
    with (out / "training.json").open("x", encoding="utf-8") as f:
        json.dump(record, f, allow_nan=False, separators=(",", ":"))
        f.write("\n")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="cpu", choices=DEVICES)
    parser.add_argument("--out", type=Path, required=True, help="输出到一个新目录")
    args = parser.parse_args()
    try:
        record = train(args.out, args.device)
    except ImportError as exc:
        parser.error(f"{exc}。重新训练需要 PyTorch。")
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    for row in record["curve"]:
        print(f"第 {row['step']:3} 步　平均交叉熵 {row['train_loss']:.6f}　"
              f"训练集三项全对 {row['train_exact']}/{record['batch_size']}")
    print(f"模型摘要 SHA-256　{record['sha256']}")


if __name__ == "__main__":
    main()
