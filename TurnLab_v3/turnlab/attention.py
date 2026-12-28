"""Single-query GQA on dense and genuinely paged K/V. Python 3.11 + NumPy.

Q: [Hq,D], K/V: [Hkv,T,D], cache: [physical_page,Hkv,page_size,D].
All T tokens are visible to this query. No implicit rotary embedding or mask.
Run from the repository root with python -m turnlab.attention --help.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from math import sqrt
from pathlib import Path
import platform
import random
from time import perf_counter_ns
from typing import Callable, Iterable

import numpy as np

ATOL = 2e-5
RTOL = 2e-5


def _shape(q, k, v):
    if q.ndim != 2 or k.ndim != 3 or k.shape != v.shape:
        raise ValueError("expected Q[Hq,D] and matching K,V[Hkv,T,D]")
    heads, dim = q.shape
    kv_heads, length, dk = k.shape
    if min(heads, dim, kv_heads, length) < 1 or dk != dim or heads % kv_heads:
        raise ValueError("nonempty tensors, common D and Hq divisible by Hkv required")
    return kv_heads, heads // kv_heads, dim


def reference(q, k, v):
    """Independent per-head FP64 oracle. No shared softmax implementation."""
    _, group, dim = _shape(q, k, v)
    x, y, z = (np.asarray(a, dtype=np.float64) for a in (q, k, v))
    out = np.empty_like(x)
    for head, query in enumerate(x):
        index = head // group
        scores = (y[index] * query).sum(axis=1) / sqrt(dim)
        weights = np.exp(scores - max(scores))
        weights = weights / weights.sum()
        out[head] = np.sum(weights[:, None] * z[index], axis=0)
    return out


def dense(q, k, v):
    """Grouped dense baseline. No materialized repeat of K or V."""
    kv_heads, group, dim = _shape(q, k, v)
    query = np.asarray(q, dtype=np.float32).reshape(kv_heads, group, dim)
    keys, values = (np.asarray(a, dtype=np.float32) for a in (k, v))
    scores = np.einsum("hgd,htd->hgt", query, keys) * np.float32(1 / sqrt(dim))
    scores -= np.max(scores, axis=-1, keepdims=True)
    np.exp(scores, out=scores)
    scores /= np.sum(scores, axis=-1, keepdims=True)
    return np.einsum("hgt,htd->hgd", scores, values).reshape(q.shape)


def _stream(q: np.ndarray, kv_heads: int,
            chunks: Iterable[tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    """Merge nonempty chunks via unnormalized numerators and denominators."""
    heads, dim = q.shape
    query = np.asarray(q, dtype=np.float32).reshape(kv_heads, heads // kv_heads, dim)
    m = np.full(query.shape[:-1], -np.inf, dtype=np.float32)
    z = np.zeros_like(m)
    acc = np.zeros_like(query)
    scale = np.float32(1 / sqrt(dim))
    for keys, values in chunks:
        scores = np.einsum("hgd,htd->hgt", query, keys.astype(np.float32, copy=False))
        scores *= scale
        new_m = np.maximum(m, np.max(scores, axis=-1))
        alpha = np.exp(m - new_m)
        scores -= new_m[..., None]
        np.exp(scores, out=scores)
        z = alpha * z + scores.sum(axis=-1)
        acc *= alpha[..., None]
        acc += np.einsum("hgt,htd->hgd", scores, values.astype(np.float32, copy=False))
        m = new_m
    return (acc / z[..., None]).reshape(q.shape)


def online(q, k, v, block=64):
    """Stream contiguous blocks, carrying only ragged score tiles and summaries."""
    h, _, _ = _shape(q, k, v)
    if block < 1:
        raise ValueError("block must be positive")
    return _stream(q, h, ((k[:, i:i + block], v[:, i:i + block])
                          for i in range(0, k.shape[1], block)))


@dataclass
class PagedKV:
    """A single sequence in fixed-size pages. The page table maps logical to physical.

    Unlike production allocators there is no cross-request sharing or eviction.
    Unused slots contain NaN so a missing boundary check is immediately visible.
    """
    k: np.ndarray
    v: np.ndarray
    table: np.ndarray
    length: int

    def __post_init__(self):
        if self.k.ndim != 4 or self.k.shape != self.v.shape or min(self.k.shape) < 1:
            raise ValueError("matching K,V[P,Hkv,B,D] required")
        if self.length < 1 or self.table.ndim != 1 or self.table.dtype.kind not in "iu":
            raise ValueError("invalid length or noninteger page table")
        if len(self.table) != (self.length + self.page - 1) // self.page:
            raise ValueError("page count does not match sequence length")
        if not np.array_equal(np.sort(self.table), np.arange(self.k.shape[0])):
            raise ValueError("page table must be a permutation of the owned pages")
        self.table.flags.writeable = False

    @classmethod
    def pack(cls, keys, values, page=32, *, seed=7, shuffle=True):
        if keys.ndim != 3 or keys.shape != values.shape or min(keys.shape) < 1:
            raise ValueError("nonempty equal K,V[Hkv,T,D] required")
        if page < 1:
            raise ValueError("page must be positive")
        heads, length, dim = keys.shape
        count = (length + page - 1) // page
        table = np.arange(count, dtype=np.int32)
        if shuffle and count > 1:
            np.random.default_rng(seed).shuffle(table)
            if np.all(table == np.arange(count)):
                table = np.roll(table, 1)
        shape = (count, heads, page, dim)
        pk = np.full(shape, np.nan, dtype=np.float32)
        pv = np.full_like(pk, np.nan)
        for logical, physical in enumerate(table):
            start = logical * page
            size = min(page, length - start)
            pk[physical, :, :size] = keys[:, start:start + size]
            pv[physical, :, :size] = values[:, start:start + size]
        return cls(pk, pv, table, length)

    @property
    def page(self):
        return self.k.shape[2]

    def token(self, pos):
        """Address a single token. Useful when attention is permutation invariant."""
        if pos < 0 or pos >= self.length:
            raise IndexError(pos)
        logical, offset = divmod(pos, self.page)
        physical = self.table[logical]
        return self.k[physical, :, offset], self.v[physical, :, offset]

    def chunks(self):
        """Yield views, not a gather into a new [Hkv,T,D] allocation."""
        for logical, physical in enumerate(self.table):
            n = min(self.page, self.length - logical * self.page)
            yield self.k[physical, :, :n], self.v[physical, :, :n]

    def decode(self, q):
        heads, _, _ = _shape(q, self.k[0], self.v[0])
        return _stream(q, heads, self.chunks())

    def storage(self):
        slots = len(self.table) * self.page
        allocated = self.k.nbytes + self.v.nbytes
        return {
            "valid_bytes": self.length * (allocated // slots),
            "allocated_bytes": allocated,
            "table_bytes": self.table.nbytes,
            "tail_tokens": slots - self.length,
            "pages": len(self.table),
            "table": self.table.tolist(),
        }


def inputs(length=513, heads=8, kv_heads=2, dim=64, seed=7):
    """Stable input generator shared with the optional GPU exercise."""
    rng = np.random.default_rng(seed)
    shape = (kv_heads, length, dim)
    return tuple(rng.standard_normal(s, dtype=np.float32)
                 for s in ((heads, dim), shape, shape))


def parser(*, gpu=False):
    p = argparse.ArgumentParser(description=__doc__)
    for name, default in (("length", 513), ("heads", 8), ("kv-heads", 2),
                          ("dim", 64), ("page", 32), ("block", 64),
                          ("repeat", 100 if gpu else 7), ("seed", 7)):
        if gpu and name == "block":
            p.set_defaults(block=default)
            continue
        p.add_argument("--" + name, type=int, default=default, help=f"default {default}")
    p.add_argument("--layout", choices=("shuffle", "identity"), default="shuffle")
    p.add_argument("--out", type=Path, help="optional JSON path")
    return p


def check_config(a):
    if min(a.length, a.heads, a.kv_heads, a.dim, a.page, a.block, a.repeat) < 1:
        raise ValueError("length, head counts, dimension, block, page and repeat must be positive")
    if a.seed < 0 or a.heads % a.kv_heads:
        raise ValueError("seed >= 0 and heads divisible by kv-heads required")
    slots = ((a.length + a.page - 1) // a.page) * a.page
    # Bound this teaching CLI's working set. Never use this estimate for deployment.
    estimate = (64 * a.kv_heads * slots * a.dim
                + 16 * a.heads * (a.length + 4 * a.dim))
    if estimate > 512 * 1024**2:
        raise ValueError("CPU teaching run would exceed the 512 MiB estimated scratch budget")


def summarize(name, output, expected, samples):
    finite = bool(np.isfinite(output).all())
    return {
        "name": name,
        "median_ms": float(np.median(samples)),
        "p95_ms": float(np.percentile(samples, 95)),
        "max_abs_error": float(np.max(np.abs(output - expected))) if finite else None,
        "passed": finite and bool(np.allclose(output, expected, atol=ATOL, rtol=RTOL)),
        "samples_ms": samples,
    }


def benchmark(a):
    check_config(a)
    q, k, v = inputs(a.length, a.heads, a.kv_heads, a.dim, a.seed)
    ref = reference(q, k, v)
    start = perf_counter_ns()
    cache = PagedKV.pack(k, v, a.page, seed=a.seed, shuffle=a.layout == "shuffle")
    pack_ms = (perf_counter_ns() - start) * 1e-6
    methods: dict[str, Callable[[], np.ndarray]] = {
        "dense": lambda: dense(q, k, v),
        "online": lambda: online(q, k, v, a.block),
        "paged": lambda: cache.decode(q),
    }
    samples = {name: [] for name in methods}
    order = list(methods)
    rng = random.Random(a.seed)
    for _ in range(2):
        for f in methods.values():
            f()
    for _ in range(a.repeat):
        rng.shuffle(order)
        for name in order:
            f = methods[name]
            start = perf_counter_ns()
            y = f()
            elapsed = perf_counter_ns() - start
            samples[name].append(elapsed * 1e-6)
            del y
    return {
        "device": "cpu",
        "config": {k: v for k, v in vars(a).items() if k != "out"},
        "runtime": {"python": platform.python_version(), "numpy": np.__version__,
                    "machine": platform.machine(), "system": platform.system()},
        "cache": cache.storage(), "pack_ms": pack_ms,
        "score_tile_elements": {"dense": a.heads * a.length,
                                "online": a.heads * min(a.length, a.block),
                                "paged": a.heads * min(a.length, a.page)},
        "atol": ATOL, "rtol": RTOL,
        "methods": [summarize(name, f(), ref, samples[name]) for name, f in methods.items()],
    }


def emit(report, path):
    text = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
    print(text)
    if not all(m["passed"] for m in report["methods"]):
        raise SystemExit("numerical comparison failed")


if __name__ == "__main__":
    p = parser()
    args = p.parse_args()
    try:
        emit(benchmark(args), args.out)
    except ValueError as exc:
        p.error(str(exc))

