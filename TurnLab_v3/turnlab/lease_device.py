"""取消登记后，按旧页表进行一次延迟读取。只核对读数，不测量时间。

python -m turnlab.lease_device --device cpu --out runs/lease-cpu.json
python -m turnlab.lease_device --device cuda --out runs/lease-cuda.json
python -m turnlab.lease_device --read runs/lease-cpu.json

两组都使用固定的 3 × 2 张量。旧工作先登记，稍后才向设备提交。
unsafe 组按规定的次序先覆盖再读取，所有操作都在界内，使用同一执行流。
这项实验重现了错误的页重用，不制造未同步的设备读写竞争。
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from .page_pool import PagePool


SCHEMA = 'turnlab/lease-device/1'
SYNC = {'cpu': 'cpu', 'mps': 'mps_synchronize', 'cuda': 'cuda_event'}
METHODS = ('unsafe', 'held')


def _wait(torch, device):
    """Fence work submitted to this stream only. MPS uses a device-wide fence."""
    if device == 'cuda':
        ready = torch.cuda.Event()
        ready.record(torch.cuda.current_stream())
        ready.synchronize()
    elif device == 'mps':
        torch.mps.synchronize()
    # CPU operations in this experiment have already completed on return.


def _run(torch, device, held):
    pages = torch.full((3, 2), float('nan'), device=device, dtype=torch.float32)

    def copy_page(source, target, valid):
        pages[target, :valid].copy_(pages[source, :valid])

    pool = PagePool(3, 2, copy_page)

    def write(name, offset, values):
        table = pool.table(name)
        for t, value in enumerate(values, offset):
            pages[table[t // 2], t % 2] = value

    def read(table, length):
        # Gather only valid V slots. Equal attention scores give weight 1 / length.
        slots = [table[t // 2] * 2 + t % 2 for t in range(length)]
        indices = torch.tensor(slots, device=device, dtype=torch.long)
        values = pages.flatten().index_select(0, indices)
        weights = torch.softmax(torch.zeros_like(values), dim=0)
        output = (weights * values).sum()
        if any(t.device.type != device or t.dtype != torch.float32
               for t in (pages, values, weights, output)):
            raise RuntimeError('张量的设备或精度不符')
        return values, output

    pool.ensure('A', 3)
    write('A', 0, [1, 2, 3])
    pool.fork('A', 'B')
    pool.ensure('B', 4)  # Copies the valid slot in page 1 into page 2.
    write('B', 3, [4])
    _wait(torch, device)  # Finish initializing both sequences before registering the job.

    # Register a delayed job. No copy of V has been made for this job.
    if held:
        lease = pool.hold('A')
        table, length = lease.table, lease.length
    else:
        table, length = pool.table('A'), pool.length('A')
    pool.drop('A')
    pool.audit()
    after_drop = dict(refs=list(pool.refs), holds=list(pool.holds), free=pool.free)

    try:
        pool.ensure('C', 2)
    except MemoryError:
        if not held:
            raise
        admitted = False
    else:
        admitted = True
        write('C', 0, [7, 8])

    # Read exactly the recorded page numbers. We do not publish A's result.
    results = {'A': read(table, length)}
    _wait(torch, device)
    if held:
        pool.finish(lease)
    if not admitted:
        pool.ensure('C', 2)
        write('C', 0, [7, 8])

    tables = {'A': list(table)}
    for name in ('B', 'C'):
        tables[name] = list(pool.table(name))
        results[name] = read(pool.table(name), pool.length(name))
    # Host copies also wait for the final B and C reads before releasing pages.
    values = {name: v.cpu().tolist() for name, (v, _) in results.items()}
    outputs = {name: y.cpu().item() for name, (_, y) in results.items()}
    pool.drop('B')
    pool.drop('C')
    pool.audit()
    if pool.free != 3:
        raise RuntimeError('实验结束后仍有未归还的页')
    return dict(tables=tables, after_drop=after_drop, admitted=admitted,
                values=values, outputs=outputs)


def capture(device):
    """Run on the selected device with no automatic device substitution."""
    if device not in tuple(SYNC):
        raise ValueError('请选择 cpu、mps 或 cuda')
    import torch
    from .sdpa import device_name

    hardware = device_name(torch, device)
    data = dict(schema=SCHEMA, device=device, hardware=hardware, torch=str(torch.__version__),
                dtype='float32', sync=SYNC[device])
    with torch.inference_mode():
        for method in METHODS:
            data[method] = _run(torch, device, method == 'held')
    verify(data)
    return data


def _same(value, expected):
    """Reject type substitutions such as True for page number 1."""
    if type(value) is not type(expected):
        return False
    if type(expected) is list:
        return len(value) == len(expected) and all(_same(x, y) for x, y in zip(value, expected))
    if type(expected) is dict:
        return value.keys() == expected.keys() and all(_same(value[k], v) for k, v in expected.items())
    return value == expected


def verify(data):
    """Reconstruct the two states on paper. No device or PyTorch is required."""
    fields = {'schema', 'device', 'hardware', 'torch', 'dtype', 'sync', *METHODS}
    if (type(data) is not dict or data.keys() != fields or data['schema'] != SCHEMA
            or data['device'] not in tuple(SYNC) or data['sync'] != SYNC[data['device']]
            or data['dtype'] != 'float32'
            or any(type(data[k]) is not str or not data[k].strip() for k in ('hardware', 'torch'))):
        raise ValueError('记录格式、设备或同步方式有误')

    for method in METHODS:
        held = method == 'held'
        row = data[method]
        if type(row) is not dict or type(row.get('outputs')) is not dict or row['outputs'].keys() != set('ABC'):
            raise ValueError(f'{method} 缺少完整的三组输出')
        # Only B remains registered. The held read adds one reference to pages 0 and 1.
        holds = [1, 1, 0] if held else [0, 0, 0]
        refs = [1 + holds[0], holds[1], 1]
        expected = dict(tables=dict(A=[0, 1], B=[0, 2], C=[1]),
                        after_drop=dict(refs=refs, holds=holds, free=refs.count(0)),
                        admitted=not held,
                        values=dict(A=[1., 2., 3. if held else 7.], B=[1., 2., 3., 4.], C=[7., 8.]))
        if not _same({k: v for k, v in row.items() if k != 'outputs'}, expected):
            raise ValueError(f'{method} 的页表、计数、申请结果或按序读数有误')
        for name, values in expected['values'].items():
            y = row['outputs'][name]
            if type(y) is not float or not math.isclose(y, sum(values) / len(values),
                                                       rel_tol=0, abs_tol=1e-6):
                raise ValueError(f'{method} 的 {name} 等权注意力输出有误')


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('记录中有重复字段')
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--device', choices=SYNC)
    mode.add_argument('--read', type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.read and args.out:
        parser.error('复核已有记录时不能指定输出文件')
    try:
        if args.read:
            data = json.loads(args.read.read_text(encoding='utf-8'), object_pairs_hook=_unique)
            verify(data)
        else:
            if args.out and args.out.exists():
                raise FileExistsError('输出文件已存在，请另选路径')
            data = capture(args.device)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                with args.out.open('x', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
                    f.write('\n')
    except (ValueError, OSError, RuntimeError, ImportError) as exc:
        parser.error(str(exc))
    print('复核记录' if args.read else '本机计算', data['device'], data['hardware'],
          'PyTorch', data['torch'], data['sync'])
    for method in METHODS:
        row = data[method]
        print(method, '注销 A 后空闲页数', row['after_drop']['free'],
              'C 首次申请', '通过' if row['admitted'] else '等待')
        for name in 'ABC':
            print(' ', name, row['values'][name], '→', row['outputs'][name])
    print('等待旧读完成后才允许复用该页，可使 A 读到原值。实验规定执行次序，未测量速度。')


if __name__ == '__main__':
    main()
