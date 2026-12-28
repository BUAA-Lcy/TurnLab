"""分组查询注意力参考解。每个键值头分别与同组的 G 个查询作矩阵乘法。"""
import math

import numpy as np


def grouped(q: np.ndarray, k: np.ndarray, v: np.ndarray,
            valid: np.ndarray, pos: int) -> np.ndarray:
    if (not all(isinstance(x, np.ndarray) for x in (q, k, v, valid))
            or q.ndim != 2 or k.ndim != 3 or v.shape != k.shape
            or min(q.shape) < 1 or min(k.shape) < 1 or q.shape[1] != k.shape[2]):
        raise ValueError("Q 须为 [Hq,D]，K、V 须同为 [Hkv,T,D]，各轴非空")
    heads, length, dim = k.shape
    if q.shape[0] % heads or valid.shape != (length,) or valid.dtype != np.bool_:
        raise ValueError("查询头须能等分，valid 须为长度 T 的布尔向量")
    if (isinstance(pos, (bool, np.bool_)) or not isinstance(pos, (int, np.integer))
            or not 0 <= pos < length):
        raise ValueError("查询位置须为序列范围内的整数")
    if any(x.dtype not in (np.float16, np.float32) or not np.isfinite(x).all()
           for x in (q, k, v)):
        raise ValueError("Q、K、V 须为有限的 FP16 或 FP32 数组")
    if not valid[pos]:
        return np.zeros(q.shape, dtype=np.float32)

    # 按连续编号分组。批次轴是键值头，点积沿 D 轴求和。
    queries = q.astype(np.float32, copy=False).reshape(heads, -1, dim)
    keys = k.astype(np.float32, copy=False)
    scores = queries @ keys.swapaxes(-1, -2)  # [Hkv,G,D] × [Hkv,D,T]
    scores /= np.float32(math.sqrt(dim))
    visible = valid & (np.arange(length) <= pos)
    scores[..., ~visible] = -np.inf

    # 位置 pos 一定可见。每行至少含一个有限分数，减去行最大值后再取指数。
    scores -= scores.max(axis=-1, keepdims=True)
    weights = np.exp(scores)
    weights /= weights.sum(axis=-1, keepdims=True)
    output = weights @ v.astype(np.float32, copy=False)  # [Hkv,G,T] × [Hkv,T,D]
    return output.reshape(q.shape)
