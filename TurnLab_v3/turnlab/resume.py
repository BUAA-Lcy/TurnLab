"""A small two-layer RoPE GQA decoder for testing KV reuse after a tool pause.

The decoder consumes integer token IDs. The default model uses fixed random arrays.
The separate checkpoint loader can install trained weights with the same layout.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from itertools import chain, islice
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from .attention import PagedKV, _stream, dense
from .prefix_plan import reusable_prefix

HQ, HKV, D, LAYERS, VOCAB = 4, 2, 8, 2, 64
WIDTH = HQ * D
ATOL = RTOL = 3e-5


def common_length(old, new):
    return next((i for i, (a, b) in enumerate(zip(old, new)) if a != b),
                min(len(old), len(new)))


def rms(x):
    return x / np.sqrt(np.mean(x * x) + np.float32(1e-6))


def rotate(x, cos, sin):
    out = np.empty_like(x)
    a, b = x[:, ::2], x[:, 1::2]
    out[:, ::2], out[:, 1::2] = a * cos - b * sin, a * sin + b * cos
    return out


@dataclass(frozen=True)
class Snapshot:
    owner: object
    ids: tuple[int, ...]
    layers: tuple[PagedKV, ...]

    @property
    def page(self):
        return self.layers[0].page


@dataclass
class Trace:
    logits: np.ndarray
    start: int
    # Only K,V newly written by this call, indexed [layer,kv_head,suffix_pos,d].
    k: np.ndarray
    v: np.ndarray


class Decoder:
    def __init__(self, seed=7):
        rng = np.random.default_rng(seed)

        def weight(rows, cols):
            a = rng.standard_normal((rows, cols), dtype=np.float32) / np.float32(rows ** .5)
            a.flags.writeable = False
            return a

        self._init_context(None)
        self.embedding = weight(VOCAB, WIDTH)
        self.weights = tuple(
            (weight(WIDTH, WIDTH), weight(WIDTH, HKV * D), weight(WIDTH, HKV * D),
             weight(WIDTH, WIDTH), weight(WIDTH, 2 * WIDTH), weight(2 * WIDTH, WIDTH))
            for _ in range(LAYERS)
        )
        self.output = weight(WIDTH, VOCAB)

    @classmethod
    def _loaded(cls, embedding, weights, output, digest):
        """Construct from validated tensors. A checkpoint never restores old request state."""
        decoder = cls.__new__(cls)
        decoder._init_context(digest)
        decoder.embedding, decoder.weights, decoder.output = embedding, weights, output
        return decoder

    def _init_context(self, digest):
        self._owner = object()  # A fresh cache namespace even for identical weights.
        self.checkpoint_sha256 = digest
        self.freq = 10000.0 ** (-np.arange(0, D, 2, dtype=np.float32) / D)

    @staticmethod
    def _tokens(ids):
        ids = tuple(ids)
        if not ids or any(not isinstance(x, (int, np.integer)) or x < 0 or x >= VOCAB
                          for x in ids):
            raise ValueError(f"need at least one token with IDs in [0,{VOCAB})")
        return ids

    def full(self, ids):
        """All positions, with contiguous causal attention as the reference path."""
        return self._forward(self._tokens(ids), None, 0)

    def pause(self, ids, page=8):
        """Compute a fresh prefix, then separately time physical packing."""
        ids = self._tokens(ids)
        start = perf_counter_ns()
        trace = self.full(ids)
        middle = perf_counter_ns()
        pages = tuple(PagedKV.pack(k, v, page, seed=13 + i)
                      for i, (k, v) in enumerate(zip(trace.k, trace.v)))
        for layer in pages:
            layer.k.flags.writeable = False
            layer.v.flags.writeable = False
        snapshot = Snapshot(self._owner, ids, pages)
        end = perf_counter_ns()
        return snapshot, (middle - start) * 1e-6, (end - middle) * 1e-6

    def resume(self, ids, snapshot, *, require_tokens=None):
        """Reuse full common pages. Reserve one token to compute the final logits."""
        ids = self._tokens(ids)
        if snapshot.owner is not self._owner:
            raise ValueError("snapshot belongs to another model instance")
        common = common_length(snapshot.ids, ids)
        page = snapshot.page
        safe = reusable_prefix(common, len(ids), page)
        if require_tokens is not None:
            if (not isinstance(require_tokens, (int, np.integer))
                    or not 0 <= require_tokens <= safe or require_tokens % page):
                raise ValueError(f"requested prefix is unsafe; maximum {safe} tokens")
            safe = require_tokens
        return self._forward(ids, snapshot, safe)

    @staticmethod
    def _position(start, j):
        """j indexes the private suffix. RoPE needs the absolute position."""
        return start + j

    def _forward(self, ids, snapshot, start):
        n = len(ids) - start
        # New suffix is contiguous. Read the old prefix as zero-copy page views.
        keys = np.empty((LAYERS, HKV, n, D), dtype=np.float32)
        values = np.empty_like(keys)
        pages = [()] * LAYERS
        if start:
            count = start // snapshot.page
            pages = [tuple(islice(layer.chunks(), count)) for layer in snapshot.layers]
        for j, token in enumerate(ids[start:]):
            angle = self._position(start, j) * self.freq
            cos, sin = np.cos(angle), np.sin(angle)
            x = self.embedding[token]
            for i, (wq, wk, wv, wo, up, down) in enumerate(self.weights):
                norm = rms(x)
                q = rotate((norm @ wq).reshape(HQ, D), cos, sin)
                keys[i, :, j] = rotate((norm @ wk).reshape(HKV, D), cos, sin)
                values[i, :, j] = (norm @ wv).reshape(HKV, D)
                suffix = keys[i, :, :j + 1], values[i, :, :j + 1]
                if start:
                    attn = _stream(q, HKV, chain(pages[i], (suffix,)))
                else:
                    attn = dense(q, *suffix)
                x = x + attn.reshape(WIDTH) @ wo
                x = x + np.maximum(rms(x) @ up, 0) @ down
        return Trace(rms(x) @ self.output, start, keys, values)


def run(a):
    if not 1 <= a.prefix <= 2048 or not 0 <= a.append <= 2048:
        raise ValueError("choose prefix 1..2048 and append 0..2048 for this small CPU model")
    if not 1 <= a.page <= 2048 or a.repeat < 1 or a.seed < 0:
        raise ValueError("choose page 1..2048, positive repeat, nonnegative seed")
    if not 0 <= a.change_at < a.prefix:
        raise ValueError("change-at must be a zero-based index within prefix")

    model = Decoder(a.seed)
    rng = np.random.default_rng(a.seed + 1)
    ids = tuple(rng.integers(0, VOCAB, size=a.prefix + a.append).tolist())
    old = ids[:a.prefix]
    edited = list(ids)
    edited[a.change_at] = (edited[a.change_at] + 1) % VOCAB
    edited = tuple(edited)
    snapshot, prefix_ms, pack_ms = model.pause(old, a.page)
    cache = {
        "prefix_forward_ms": prefix_ms,
        "pack_ms": pack_ms,
        "physical_pages_per_layer": len(snapshot.layers[0].table),
        "bytes": sum(x.k.nbytes + x.v.nbytes for x in snapshot.layers),
        "table_bytes": sum(x.table.nbytes for x in snapshot.layers),
    }
    rows = []
    for name, seq in [("append", ids), ("edit", edited)]:
        # One warm-up per path, also used for all numerical comparisons.
        full = model.full(seq)
        resumed = model.resume(seq, snapshot)
        samples = {"full": [], "resume": []}
        for iteration in range(a.repeat):
            paths = ("resume", "full") if iteration % 2 else ("full", "resume")
            for path in paths:
                start = perf_counter_ns()
                result = model.full(seq) if path == "full" else model.resume(seq, snapshot)
                samples[path].append((perf_counter_ns() - start) * 1e-6)
                del result
        reused = resumed.start
        pairs = [(full.logits, resumed.logits),
                 (full.k[:, :, reused:], resumed.k), (full.v[:, :, reused:], resumed.v)]
        errors = [float(np.max(np.abs(x - y))) for x, y in pairs]
        rows.append({
            "name": name, "common_tokens": common_length(old, seq),
            "reused_tokens": reused, "recomputed_tokens": len(seq) - reused,
            "full_median_ms": float(np.median(samples["full"])),
            "resume_median_ms": float(np.median(samples["resume"])),
            "full_samples_ms": samples["full"], "resume_samples_ms": samples["resume"],
            "max_abs_error": errors[0], "suffix_k_error": errors[1], "suffix_v_error": errors[2],
            "passed": all(bool(np.allclose(x, y, atol=ATOL, rtol=RTOL)) for x, y in pairs),
        })

    # Negative control: retain old pages, but lie about the tokens labeling them.
    # This only runs when a real edit occurred within what used to be a cache hit.
    # Public resume() always checks the actual old IDs in the unmodified snapshot.
    previous = rows[0]["reused_tokens"]
    rejected, wrong_error = None, None
    if previous > rows[1]["reused_tokens"]:
        try:
            model.resume(edited, snapshot, require_tokens=previous)
        except ValueError:
            rejected = True
        else:
            rejected = False
        wrong = replace(snapshot, ids=edited[:a.prefix])
        bad = model.resume(edited, wrong, require_tokens=previous)
        wrong_error = float(np.max(np.abs(model.full(edited).logits - bad.logits)))
    return {
        "device": "cpu",
        "config": {k: v for k, v in vars(a).items() if k != "out"},
        "model": {"layers": LAYERS, "query_heads": HQ, "kv_heads": HKV,
                  "head_dim": D, "vocabulary": VOCAB, "dtype": "float32"},
        "cache": cache, "cases": rows, "stale_rejected": rejected,
        "stale_logits_error": wrong_error, "atol": ATOL, "rtol": RTOL,
    }


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    for name, default in (("prefix", 37), ("append", 9), ("page", 8),
                          ("change-at", 10), ("seed", 7), ("repeat", 5)):
        p.add_argument("--" + name, type=int, default=default, help=f"default {default}")
    p.add_argument("--out", type=Path, help="optional JSON file")
    return p


if __name__ == "__main__":
    cli = parser()
    args = cli.parse_args()
    try:
        result = run(args)
    except ValueError as exc:
        cli.error(str(exc))
    report = json.dumps(result, indent=2, allow_nan=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report + "\n", encoding="utf-8")
    print(report)
    if result["stale_rejected"] is False or not all(x["passed"] for x in result["cases"]):
        raise SystemExit("validation failed")

