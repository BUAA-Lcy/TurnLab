"""Optional single-query paged GQA kernel. Target: Linux, NVIDIA CUDA, PyTorch + Triton.

Example: python -m turnlab.gpu_attention --page 32 --length 513 --repeat 100
The CPU suite does not require torch or triton and does not validate device code.
"""
import platform

import numpy as np

from .attention import (ATOL, RTOL, PagedKV, check_config, emit,
                        inputs, parser, reference, summarize)

try:
    import torch
    import triton
    import triton.language as tl
except ImportError as exc:
    _missing = str(exc)
else:
    _missing = None


if _missing is None:
    @triton.jit
    def _paged_gqa(Q, K, V, TABLE, Y, T, SCALE,
                   HKV: tl.constexpr, GROUP: tl.constexpr,
                   PAGE: tl.constexpr, D: tl.constexpr):
        # One program owns one output head. K and V are [P,Hkv,B,D].
        h = tl.program_id(0)
        kv = h // GROUP
        d = tl.arange(0, D)
        b = tl.arange(0, PAGE)
        q = tl.load(Q + h * D + d).to(tl.float32)
        m = tl.full((1,), -float("inf"), tl.float32)
        z = tl.full((1,), 0.0, tl.float32)
        a = tl.full((D,), 0.0, tl.float32)
        for i in tl.range(0, tl.cdiv(T, PAGE)):
            phys = tl.load(TABLE + i)
            row = (phys * HKV + kv) * PAGE + b
            offs = row[:, None] * D + d[None, :]
            valid = i * PAGE + b < T
            k = tl.load(K + offs, mask=valid[:, None], other=0.).to(tl.float32)
            v = tl.load(V + offs, mask=valid[:, None], other=0.).to(tl.float32)
            s = tl.sum(k * q[None, :], axis=1) * SCALE
            s = tl.where(valid, s, -float("inf"))
            new_m = tl.maximum(m, tl.max(s, axis=0))
            alpha = tl.exp(m - new_m)
            p = tl.exp(s - new_m)
            z = z * alpha + tl.sum(p, axis=0)
            a = a * alpha + tl.sum(v * p[:, None], axis=0)
            m = new_m
        tl.store(Y + h * D + d, a / z)


def benchmark(args):
    """Run one shape and return the raw report, without printing or saving it."""
    if _missing:
        raise ValueError(f"Optional packages needed: {_missing}. See course/02.md.")
    if not torch.cuda.is_available() or not torch.version.cuda:
        raise ValueError("A CUDA-enabled PyTorch build and a visible NVIDIA GPU are required")
    if args.page not in (16, 32, 64) or args.dim not in (32, 64, 128):
        raise ValueError("supported pages: 16,32,64; dimensions: 32,64,128")
    check_config(args)

    # Quantize BEFORE constructing the reference to isolate accumulation error.
    q, k, v = [a.astype(np.float16).astype(np.float32) for a in inputs(
        args.length, args.heads, args.kv_heads, args.dim, args.seed)]
    ref = reference(q, k, v)
    cache = PagedKV.pack(k, v, args.page, seed=args.seed,
                         shuffle=args.layout == "shuffle")
    Q, K, V = [torch.as_tensor(x, device="cuda", dtype=torch.float16)
               for x in (q, cache.k, cache.v)]
    table = torch.as_tensor(cache.table.copy(), device="cuda", dtype=torch.int32)
    y = torch.empty(q.shape, dtype=torch.float32, device="cuda")

    def launch():
        _paged_gqa[(args.heads,)](Q, K, V, table, y, args.length, args.dim ** -0.5,
                                  HKV=args.kv_heads, GROUP=args.heads // args.kv_heads,
                                  PAGE=args.page, D=args.dim, num_warps=4)

    for _ in range(10):
        launch()
    torch.cuda.synchronize()
    # Batch timing events, without a synchronization between every pair.
    events = [(torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True))
              for _ in range(args.repeat)]
    for start, stop in events:
        start.record()
        launch()
        stop.record()
    torch.cuda.synchronize()
    samples = [start.elapsed_time(stop) for start, stop in events]
    stats = summarize("triton_paged", y.cpu().numpy(), ref, samples)
    storage = cache.storage()
    storage["allocated_bytes"] = (K.numel() + V.numel()) * K.element_size()
    storage["valid_bytes"] = (k.size + v.size) * K.element_size()
    return {
        "device": torch.cuda.get_device_name(), "dtype": "fp16 storage, fp32 accumulation",
        "config": {k: v for k, v in vars(args).items() if k not in ("out", "block")},
        "runtime": {"python": platform.python_version(), "numpy": np.__version__,
                    "torch": torch.__version__, "cuda": torch.version.cuda,
                    "triton": triton.__version__},
        "cache": storage, "atol": ATOL, "rtol": RTOL, "methods": [stats],
    }


def main():
    p = parser(gpu=True)
    p.description = __doc__
    args = p.parse_args()
    try:
        emit(benchmark(args), args.out)
    except ValueError as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()

