"""改写位置后，比较合法的两位置复用与故意沿用四个旧位置的首步分数。

归档保存每题的最大差分量及统计量。--verify 用 NumPy 独立复算 32 道题
改写前后的首步分数。只有实际采集时才能逐项检查两条设备路径的全部输出。
"""
import argparse
from base64 import b64decode
from hashlib import sha256
import json
import math
from pathlib import Path
import struct

from . import page_task, prefix_plan
from .prefix_bench import ROOT, ATOL, RTOL, book_reference, unpack
from .lease_device import _unique


def run(device):
    import torch
    import numpy as np
    from . import checkpoint, page_eval, page_train, prefix_device
    from .sdpa import device_name

    hardware = device_name(torch, device)
    if device == 'cuda' and not torch.version.cuda:
        raise ValueError('请使用 CUDA 版 PyTorch')
    model = checkpoint.load()
    questions = page_task.cases('test')
    previous = [(p, (x - 1) % 32) for p, x in questions]
    new = [page_task.prompt(*q) for q in questions]
    old = [page_task.prompt(*q)[:-1] for q in previous]
    if any(prefix_plan.plan(a, b, 2, 2)['reused'] != 2 for a, b in zip(old, new, strict=True)):
        raise ValueError('旧输入的最后一个数必须恰好发生一次改变')
    # 只比较第一次选择，避免不同选择改变后续步骤的输入。
    expected = page_eval.reference(model, questions)[:, 4, :64]
    original = page_eval.reference(model, previous)[:, 4, :64]
    with torch.inference_mode():
        weights = {k: torch.tensor(v, device=device) for k, v in checkpoint.arrays(model).items()}
        suffix, kv = prefix_device.prepare(weights, device, old, new, keep=2)
        correct = page_train.forward_suffix(weights, suffix, kv)[0][:, -1].cpu().numpy()
        # 错例。沿用四个位置。把新题最后的“求”直接接在旧键和值的后面。
        prev = torch.tensor(old, device=device, dtype=torch.long)
        _, k, v = page_train.forward(weights, prev)
        ask = torch.tensor([[q[-1]] for q in new], device=device, dtype=torch.long)
        stale = page_train.forward_suffix(weights, ask, (k, v))[0][:, -1].cpu().numpy()
    # 两条路径的分数应分别与完整的新题、完整的旧题一致。
    for actual, target in ((correct, expected), (stale, original)):
        np.testing.assert_allclose(actual, target, atol=ATOL, rtol=RTOL, equal_nan=False)
        np.testing.assert_array_equal(actual.argmax(axis=1), target.argmax(axis=1))
    rows = []
    for i, (p, x) in enumerate(questions):
        new_id, old_id = int(correct[i].argmax()), int(stale[i].argmax())
        score_gap = np.abs(stale[i].astype(np.float64) - expected[i])
        outside = score_gap > ATOL + RTOL * np.abs(expected[i].astype(np.float64))
        j = int(score_gap.argmax())
        rows.append(dict(question=i+1, page=p, old=previous[i][1], new=x, target=x//p,
                         correct_path=new_id, stale_path=old_id, outside=int(outside.sum()),
                         index=j, max_error=float(score_gap[j]), reference=float(expected[i, j]),
                         observed=float(stale[i, j])))
    return dict(device=device, hardware=hardware, torch=str(torch.__version__),
                model=model.checkpoint_sha256, rows=rows)


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=_unique)


def _audit(data, model, new, old, factor=1):
    if (type(data) is not dict or data.keys() != {'device','hardware','torch','model','rows'}
            or data['device'] not in ('cpu','mps','cuda') or data['model'] != model
            or any(type(s) is not str or not s.strip() or not s.isprintable() or len(s) > 200
                   for s in (data['hardware'], data['torch']))
            or type(data['rows']) is not list or len(data['rows']) != 32):
        raise ValueError('设备、模型或记录格式错误')
    for i, ((p,x), a, b, row) in enumerate(zip(page_task.cases('test'), new, old, data['rows'], strict=True)):
        diff = [abs(float(u)-float(v)) for u,v in zip(a,b,strict=True)]
        if len(diff) != 64 or not all(map(math.isfinite, diff)):
            raise ValueError('新旧题的参照分数须各有 64 个有限值')
        j = max(range(64), key=diff.__getitem__)
        fields = dict(question=i+1, page=p, old=(x-1)%32, new=x, target=x//p,
                      correct_path=max(range(64), key=a.__getitem__),
                      stale_path=max(range(64), key=b.__getitem__), index=j,
                      outside=sum(d > ATOL+RTOL*abs(float(u)) for d,u in zip(diff,a)))
        numbers = {'max_error','reference','observed'}
        if (type(row) is not dict or row.keys() != fields.keys() | numbers
                or any(type(row[k]) is not int or row[k] != v for k,v in fields.items())
                or any(type(row[k]) is not float or not math.isfinite(row[k]) for k in numbers)
                or row['max_error'] != abs(row['observed'] - row['reference'])
                or abs(row['reference']-float(a[j])) > ATOL+RTOL*abs(float(a[j]))
                or abs(row['observed']-float(b[j])) > factor*(ATOL+RTOL*abs(float(b[j])))):
            raise ValueError(f'第 {i+1} 题的题序、选择或分数差有误')
    return data


def load(path):
    """仅用标准库核对随书分数。旧题的 CPU 读数也有舍入误差。"""
    ref = book_reference()
    scores = unpack(ref['data'], 0)
    new = [scores[i:i+64] for i in range(4*64,len(scores),14*64)]
    cpu = _read(ROOT/'page_model/cpu.json')
    raw = b64decode(cpu['data'], validate=True)
    cases = page_task.cases()
    if (cpu['model'] != ref['model'] or cpu['questions'] != [list(q) for q in cases]
            or cpu['shape'] != [len(cases),7,128] or len(raw) != len(cases)*7*128*4
            or sha256(raw).hexdigest() != cpu['sha256']):
        raise ValueError('旧题分数记录有误')
    old = [struct.unpack_from('<64f', raw, (cases.index((p,(x-1)%32))*7+4)*128*4)
           for p,x in page_task.cases('test')]
    return _audit(_read(path), ref['model'], new, old, factor=2)


def verify():
    from . import checkpoint, page_eval

    model = checkpoint.load()
    questions = page_task.cases('test')
    previous = [(p,(x-1)%32) for p,x in questions]
    new = page_eval.reference(model, questions)[:,4,:64]
    old = page_eval.reference(model, previous)[:,4,:64]
    for device in ('cpu','mps'):
        data = load(ROOT/f'prefix-edit-{device}.json')
        if data['device'] != device:
            raise ValueError('设备与文件名不符')
        _audit(data, model.checkpoint_sha256, new, old)
        _report(data)


def _report(data):
    wrong = [row for row in data['rows'] if row['outside']]
    hidden = sum(row['correct_path'] == row['stale_path'] for row in wrong)
    print(data['device'], data['hardware'], '分数有超差的题数', len(wrong), '其中首个选择相同的题数', hidden)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--device', choices=('cpu','mps','cuda'))
    mode.add_argument('--read', type=Path)
    mode.add_argument('--verify', action='store_true')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.out and (not args.device or args.out.exists()):
        parser.error('采集时请使用新文件名')
    try:
        if args.verify:
            return verify()
        data = load(args.read) if args.read else run(args.device)
        if args.out:
            args.out.parent.mkdir(exist_ok=True, parents=True)
            with args.out.open('x', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
                f.write('\n')
        _report(data)
    except (ImportError, RuntimeError, ValueError, TypeError, OSError, AssertionError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
