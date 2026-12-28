"""用 PyTorch 验证第 6 章因果注意力的行号。只核对结果，不计时或指定内核。

python -m turnlab.sdpa --device cpu
python -m turnlab.sdpa --device cuda --out runs/sdpa.json
python -m turnlab.sdpa --read examples/sdpa-mps.json   # 仅需 NumPy
"""
import argparse
import json
import os
from pathlib import Path
import platform

import numpy as np
from . import prefill

SCHEMA = "turnlab/sdpa/1"
METHODS = ('square', 'offset', 'upper_left')
DEVICES = ('cpu', 'mps', 'cuda')


def cases():
    """Each case contains a complete sequence and a suffix starting at prefix."""
    for prefix in range(4):
        yield "例题", prefix, prefill.example()
    # Distinct queries avoid relying on the repeated row of the hand example.
    rng = np.random.default_rng(612)
    for heads, n, dim, prefix in [(1, 7, 8, 1), (2, 9, 8, 4), (2, 13, 16, 12), (2, 17, 32, 6)]:
        yield "迁移", prefix, tuple(rng.standard_normal((heads, n, dim), dtype=np.float32)
                                  for _ in range(3))


def device_name(torch, target):
    if target == 'cuda':
        if not torch.cuda.is_available():
            raise ValueError("当前 PyTorch 无可用的 CUDA 设备。")
        return torch.cuda.get_device_name(torch.cuda.current_device())
    if target == 'mps':
        if os.environ.get('PYTORCH_ENABLE_MPS_FALLBACK') == '1':
            raise ValueError("请关闭 MPS 的 CPU 回退选项再启动实验。")
        if not torch.backends.mps.is_available():
            raise ValueError("当前 PyTorch 无可用的 MPS 设备。")
        name = getattr(torch.backends.mps, 'get_name', None)
        return name() if name else f"Apple MPS ({platform.machine()})"
    if target != 'cpu':
        raise ValueError("设备类型不受支持。")
    return platform.machine() or "CPU"


def run(target):
    import torch
    from torch.nn.functional import scaled_dot_product_attention as sdpa
    name = device_name(torch, target)
    data = dict(schema=SCHEMA, torch=str(torch.__version__), numpy=np.__version__,
                device=target, hardware=name, dtype='float32', results=[])
    with torch.inference_mode():
        for label, prefix, inputs in cases():
            # Batch size 1. H, N and D need not be equal.
            q, k, v = (torch.tensor(x[None], device=target) for x in inputs)
            n = q.shape[-2]
            suffix = q[:, :, prefix:]
            key = torch.arange(n, device=target)
            allowed = key[None, :] <= key[prefix:, None]
            square = sdpa(q, k, v, is_causal=True, dropout_p=0.)[:, :, prefix:]
            offset = sdpa(suffix, k, v, attn_mask=allowed, dropout_p=0.)
            upper = sdpa(suffix, k, v, is_causal=True, dropout_p=0.)
            item = dict(label=label, prefix=prefix, shape=list(inputs[0].shape))
            for method, tensor in zip(METHODS, (square, offset, upper), strict=True):
                if tensor.device.type != target or tensor.dtype != torch.float32:
                    raise ValueError("返回的张量设备或精度与实验设置不符。")
                item[method] = tensor[0].cpu().tolist()
            data['results'].append(item)
    return data


def audit(record):
    """Recompute all output components independently, without importing torch."""
    if (not isinstance(record, dict) or record.get('schema') != SCHEMA
            or record.get('device') not in DEVICES or record.get('dtype') != 'float32'
            or not all(type(record.get(k)) is str and record[k].strip()
                       for k in ('hardware', 'torch', 'numpy'))
            or not isinstance(record.get('results'), list)):
        raise ValueError("记录格式或设备信息有误。")
    rows = []
    for item, (label, p, (q, k, v)) in zip(record['results'], cases(), strict=True):
        if (not isinstance(item, dict) or item.get('label') != label or type(item.get('prefix')) is not int
                or item['prefix'] != p or item.get('shape') != list(q.shape)
                or any(type(n) is not int for n in item['shape'])):
            raise ValueError("题号、前缀或张量形状不符。")
        length = q.shape[1]-p
        truth = prefill.reference(q[:, p:], k, v, prefix=p)
        # Unshifted case: the suffix query stays the same, only its key limit changes.
        upper = prefill.reference(q[:, p:], k[:, :length], v[:, :length], prefix=0)
        errors, first = {}, {}
        for key in METHODS:
            expected = upper if key == 'upper_left' else truth
            raw = np.asarray(item.get(key), dtype=object)
            if raw.shape != expected.shape or any(type(x) not in (float, int) for x in raw.flat):
                raise ValueError(f"{key} 有遗漏、非数值或形状错误。")
            actual = raw.astype(np.float64)
            if not np.isfinite(actual).all():
                raise ValueError(f"{key} 含非有限值。")
            if not np.allclose(actual, expected, rtol=3e-5, atol=3e-5):
                raise ValueError(f"{key} 的结果与对应掩码的逐行参照不符。")
            errors[key] = float(np.max(np.abs(actual-expected)))
            first[key] = actual[0, :, 0].tolist()
        rows.append(dict(prefix=p, label=label, components=int(truth.size), first=first,
                         max_abs=errors, mask_gap=float(np.max(np.abs(upper-truth)))))
    return dict(rows=rows, components_per_method=sum(r['components'] for r in rows),
                max_abs=max(max(r['max_abs'].values()) for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--device', choices=DEVICES)
    group.add_argument('--read', type=Path)
    parser.add_argument('--out', type=Path, help='保存原始张量到一个新文件')
    args = parser.parse_args()
    if args.read and args.out:
        parser.error("只读复核时不能同时保存新记录。")
    try:
        record = json.loads(args.read.read_text(encoding='utf8')) if args.read else run(args.device or 'cpu')
        report = audit(record)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open('x', encoding='utf8') as f:
                json.dump(record, f, allow_nan=False, ensure_ascii=False)
                f.write('\n')
    except ImportError as exc:
        parser.error(f"{exc}。运行设备实验需要 PyTorch，也可用 --read 复核现有记录。")
    except (RuntimeError, ValueError, OSError, TypeError, OverflowError) as exc:
        parser.error(str(exc))
    print('复核已有记录' if args.read else '本机计算', 'PyTorch', record['torch'],
          record['device'], record['hardware'], record['dtype'])
    for row in report['rows']:
        if row['label'] != '例题':
            continue
        print('前缀', row['prefix'], '全量截取、按位置掩码、左上对齐的第一分量')
        for method, result in row['first'].items():
            print(f"  {method:<12}", *(f'{x:.7g}' for x in result))
    print(f"共 {len(report['rows'])} 组，每种方法 {report['components_per_method']} 个分量。"
          f"对各自掩码参照的最大绝对差为 {report['max_abs']:.4g}。")
    print("后缀使用左上对齐作对照。数值核对未测量速度，也没有指定计算内核。")


if __name__ == '__main__':
    main()
