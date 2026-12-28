"""两进程张量并行。每个进程持有同一批词元、两个查询头和一个 KV 头。

矩阵约定为行向量右乘。若输入沿末轴分为 A、B 两段，输出矩阵按行
分为 U、V，则 [A, B] @ [U; V] = A @ U + B @ V。gather 计算左式，
reduce 计算右式。两式的结果都已覆盖全部通道，此时才能加一次残差。
"""
import numpy as np

from . import checkpoint, page_train
from .resume import HKV, HQ, VOCAB

WORLD = 2


def _layout(mode):
    """按输出列切分 Q、K、V 和上投影。只有 reduce 还切分两个输出矩阵的输入行。"""
    if mode not in ("reduce", "gather"):
        raise ValueError("通信方式应为 reduce 或 gather。")
    axes = dict(wq=1, wk=1, wv=1, up=1)
    if mode == "reduce":
        axes.update(wo=0, down=0)
    for name, (rows, cols) in checkpoint.SHAPES.items():
        axis = axes.get(name.rsplit(".", 1)[-1])
        shape = (rows // WORLD if axis == 0 else rows, cols // WORLD if axis == 1 else cols)
        yield name, axis, shape


def shard(arrays, rank, mode, device):
    """先在主机按进程编号取连续分片，再复制成独立的本地 FP32 权重。"""
    import torch

    if type(rank) is not int or not 0 <= rank < WORLD:
        raise ValueError("进程编号应为整数 0 或 1。")
    if torch.device(device).type not in ("cpu", "cuda"):
        raise ValueError("仅支持 CPU 或 CUDA 设备。")
    checkpoint.validate(arrays)
    local = {}
    for name, axis, shape in _layout(mode):
        matrix = arrays[name]
        if axis is not None:
            start = rank * shape[axis]
            part = slice(start, start + shape[axis])
            matrix = matrix[part, :] if axis == 0 else matrix[:, part]
        local[name] = torch.tensor(np.ascontiguousarray(matrix), device=device)
    return local


def forward(weights, ids, mode, prefix=None, trace=None):
    """只对新增词元通信，返回其完整 logits 和本进程全部历史的 K、V。

    两个进程须按相同次序提交相同词元及各自的前缀。CUDA 输入的编号范围
    应在上卡前检查。trace 接收通信前的张量，若要长期保存须在回调中复制，
    因为 all_reduce 会原地写入求和结果。
    """
    import torch
    import torch.distributed as dist

    if not page_train._valid_shape(ids) or ids.device.type not in ("cpu", "cuda"):
        raise ValueError("输入应为 CPU 或 CUDA 上非空的二维 long 张量。")
    if ids.device.type == "cpu" and ((ids < 0) | (ids >= VOCAB)).any():
        raise ValueError(f"词元编号范围为 0 到 {VOCAB-1}。")
    if not isinstance(weights, dict) or weights.keys() != checkpoint.SHAPES.keys():
        raise ValueError("本地权重名称与模型不符。")
    for name, _, shape in _layout(mode):
        w = weights[name]
        if (not isinstance(w, torch.Tensor) or w.shape != shape
                or w.dtype != torch.float32 or w.device != ids.device):
            raise ValueError(f"{name} 应为与输入同设备的 {shape} FP32 分片。")
    if not dist.is_available() or not dist.is_initialized() or dist.get_world_size() != WORLD:
        raise RuntimeError("请先初始化含两个进程的默认进程组。")

    def project(layer, site, local, matrix):
        if mode == "reduce":
            partial = local @ matrix
            if trace is not None:
                trace(layer, site, partial)
            dist.all_reduce(partial, op=dist.ReduceOp.SUM)
            return partial

        local = local.contiguous()
        parts = [torch.empty_like(local) for _ in range(WORLD)]
        if trace is not None:
            trace(layer, site, local)
        dist.all_gather(parts, local)
        return torch.cat(parts, dim=-1) @ matrix

    # 通信后端可能在其他线程写入接收缓冲区，须允许其在推理模式外原地写入。
    with torch.inference_mode(False), torch.no_grad():
        return page_train._forward_suffix(weights, ids, prefix, query_heads=HQ // WORLD,
                                          kv_heads=HKV // WORLD, project=project)
