"""Pedagogical dense implementations. Use float64 intermediates for a clear reference."""

import numpy as np


def masked_mha(q, k, v, valid):
    if (q.ndim != 4 or min(q.shape) <= 0 or q.shape != k.shape or q.shape != v.shape
            or valid.shape != (q.shape[0], q.shape[2]) or valid.dtype != np.bool_):
        raise ValueError("expected positive [B,H,T,D] and boolean [B,T]")
    _, _, t, d = q.shape
    causal = np.arange(t)[:, None] >= np.arange(t)[None, :]
    allowed = valid[:, None, :, None] & valid[:, None, None, :] & causal
    scores = (q.astype(np.float64) @ k.astype(np.float64).swapaxes(-1, -2)) / np.sqrt(d)
    scores = np.where(allowed, scores, -np.inf)
    has_key = allowed.any(axis=-1, keepdims=True)
    # Full masks use 0 as the subtraction pivot to avoid (-inf)-(-inf).
    pivot = np.where(has_key, scores.max(axis=-1, keepdims=True), 0.0)
    weights = np.exp(scores - pivot)
    # All-masked rows have a zero numerator and a synthetic unit denominator.
    weights /= np.where(has_key, weights.sum(axis=-1, keepdims=True), 1.0)
    return (weights @ v.astype(np.float64)).astype(np.float32)


def rope(x, offset=0, base=10000.0):
    if not isinstance(x, np.ndarray) or x.ndim != 4 or min(x.shape) <= 0 or x.shape[-1] % 2:
        raise ValueError("x 的形状应为 [B,H,T,D]，各维为正，D 为偶数")
    if (isinstance(offset, (bool, np.bool_, np.timedelta64))
            or not isinstance(offset, (int, np.integer)) or offset < 0):
        raise ValueError("offset 应为非负整数")
    if (isinstance(base, (bool, np.bool_, np.timedelta64))
            or not isinstance(base, (int, float, np.integer, np.floating))
            or not np.isfinite(base) or base <= 0):
        raise ValueError("base 应为有限的正实数")
    t, d = x.shape[-2:]
    position = np.arange(t, dtype=np.float64) + int(offset)
    inv_freq = base ** (-np.arange(0, d, 2, dtype=np.float64) / d)
    angle = position[:, None] * inv_freq
    c, s = np.cos(angle), np.sin(angle)
    even, odd = x[..., 0::2], x[..., 1::2]
    out = np.empty(x.shape, dtype=np.float32)
    out[..., 0::2] = even * c - odd * s
    out[..., 1::2] = even * s + odd * c
    return out
