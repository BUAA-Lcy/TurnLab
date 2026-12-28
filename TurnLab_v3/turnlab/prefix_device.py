"""按保留量截取连续 FP32 键值张量，计时同一批留出题的三次选择。

只计恢复后的工作。三条路径的输入和缓存预先准备，互不共享存储。保留量
按整页计算。张量拼接与输出选择在计时内，页分配、预处理和核对在计时外。
"""
import platform
import time

import numpy as np

from . import checkpoint, page_task, page_train, prefix_bench as bench
from .prefix_plan import plan
from .sdpa import device_name


def prepare(weights, device, old, new, keep):
    """Each row's old inputs may differ from its target. The batch needs a common R."""
    import torch

    if (not old or len(old) != len(new) or len({len(seq) for seq in old}) != 1
            or any(len(seq) != 5 for seq in new)):
        raise ValueError('要求等长的旧输入，每个新输入应为五个词元')
    plans = [plan(a,b,2,keep) for a,b in zip(old,new,strict=True)]
    if len({p['reused'] for p in plans}) != 1:
        raise ValueError('批内可复用长度不同，应按复用长度分组')
    if any(n >= 64 for group in (old,new) for row in group for n in row):
        raise ValueError('词元超出词表')
    reuse = plans[0]['reused']
    new_ids = torch.tensor([row[reuse:] for row in new], device=device, dtype=torch.long)
    if not reuse:
        return new_ids, None
    old_ids = torch.tensor(old, device=device, dtype=torch.long)
    _,k,v = page_train.forward(weights,old_ids)
    # A view would keep the entire underlying allocation alive.
    return new_ids, tuple(t[:,:,:,:reuse].clone(memory_format=torch.contiguous_format) for t in (k,v))


def _run(weights, inputs, mode, sync):
    """No host inspection of tokens or tensors during generation."""
    if mode not in bench.MODES:
        raise ValueError('未知的同步方式')
    ids, prefix = inputs
    scores, selected = [], []
    first = None
    sync()
    start = time.perf_counter_ns()
    for step in range(3):
        logits, k, v = page_train.forward_suffix(weights,ids,prefix)
        ids = logits[:, -1].argmax(dim=-1, keepdim=True)
        if step == 0 and mode == 'split':
            sync()
            first = time.perf_counter_ns() - start
        prefix = (k,v)
        selected.append(ids)
        scores.append(logits)
    sync()
    end = time.perf_counter_ns() - start
    return dict(reuse=5-scores[0].shape[1], first_ns=first, end_ns=end), scores, prefix, selected


def _check(run, truth, reuse, device):
    """Validate every trial after the final clock read. Include the actual prior K and V."""
    import torch

    row, scores, kv, selected = run
    batch = len(truth)
    # Flattening alone cannot distinguish layers from heads with the same product.
    kv_shape = (batch, page_train.LAYERS, page_train.HKV, 7, page_train.D)
    if (type(reuse) is not int or reuse not in bench.REUSE or row['reuse'] != reuse
            or any(not isinstance(t, torch.Tensor) or t.device.type != device
                   for t in (*scores, *kv, *selected))
            or len(selected) != 3 or any(t.dtype != torch.long or t.shape != (batch, 1) for t in selected)
            or [s.shape for s in scores] != [(batch, n, bench.ROW) for n in (5-reuse, 1, 1)]
            or len(kv) != 2 or any(t.shape != kv_shape for t in kv)
            or any(t.dtype != torch.float32 for t in (*scores,*kv))):
        raise ValueError('新位置数、设备或计算精度不符')
    parts = [t.permute(0,3,1,2,4).flatten(2) for t in kv]
    packed = torch.cat([*scores, torch.cat(parts,dim=2)],dim=1).cpu().numpy()
    expected = truth[:,reuse:]
    if (packed.shape != expected.shape or not np.isfinite(packed).all()
            or not np.allclose(packed,expected,atol=bench.ATOL,rtol=bench.RTOL)):
        raise ValueError(f'复用 {reuse} 时的分数或键值与全量参照有差异')
    got = torch.cat(selected,dim=1).cpu().numpy()
    if (not np.array_equal(got, truth[:,4:7].argmax(axis=2))
            or not np.array_equal(got, packed[:,4-reuse:7-reuse].argmax(axis=2))):
        raise ValueError('三步贪心选择不一致')
    return packed


def capture(device):
    import torch

    hardware = device_name(torch,device)
    if device == 'cuda' and not torch.version.cuda:
        raise ValueError('请在支持 CUDA 的 PyTorch 环境运行')
    ref = bench.book_reference()
    model = checkpoint.load()
    truth = np.array(bench.unpack(ref['data'],0)).reshape(len(bench.QUESTIONS),14,64)
    new = [page_task.prompt(*pair) for pair in bench.QUESTIONS]
    old = [seq[:-1] for seq in new]
    sync = (lambda: None) if device == 'cpu' else getattr(torch,device).synchronize
    record = dict(schema=bench.SCHEMA, model=model.checkpoint_sha256, questions=bench.QUESTIONS,
                  python=platform.python_version(),torch=str(torch.__version__),device=device,
                  hardware=hardware,threads=torch.get_num_threads(),
                  cuda=torch.version.cuda if device == 'cuda' else None,
                  warmups=bench.WARMUPS, traces=[], blocks=[])
    with torch.inference_mode():
        weights = {k:torch.tensor(v,device=device) for k,v in checkpoint.arrays(model).items()}
        paths = {r:prepare(weights,device,old,new,r//2) for r in bench.REUSE}

        def trial(mode,r):
            run = _run(weights,paths[r],mode,sync)
            packed = _check(run,truth,r,device)
            return run[0],packed

        for _ in range(bench.WARMUPS):
            for mode in bench.MODES:
                for r in bench.REUSE:
                    trial(mode,r)
        first_observation = {}
        for mode,order in bench.PLAN:
            runs = []
            for r in order:
                row,packed = trial(mode,r)
                runs.append(row)
                if r not in first_observation:
                    first_observation[r] = bench.pack(packed)
            record['blocks'].append(dict(mode=mode,runs=runs))
        record['traces'] = [first_observation[r] for r in bench.REUSE]
    bench.audit(record,ref)
    return record
