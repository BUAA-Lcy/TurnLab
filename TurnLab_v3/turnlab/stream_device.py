"""用一个读取句柄保护两次读取。只核对依赖关系与数值，不测量执行速度。

python -m turnlab.stream_device --device cpu --out runs/streams-cpu.json
python -m turnlab.stream_device --device cuda --out runs/streams-cuda.json
python -m turnlab.stream_device --device mps --out runs/streams-mps.json
python -m turnlab.stream_device --read examples/streams-cpu.json

CPU 使用两个工作线程和门闩，特意使 Y 先读完。CUDA 和 MPS 使用两条
设备流，不规定读取先后，也不假设它们在硬件上同时执行。
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import platform
from threading import Event

from .completion import CompletionQueue
from .lease_device import _same, _unique
from .page_pool import PagePool


SCHEMA = 'turnlab/streams/1'
METHODS = ('direct', 'join')
DEVICES = ('cpu', 'cuda', 'mps')


class _Signal(Event):
    """An initially unset, one-shot signal with the same query contract as a device event."""
    def query(self):
        return self.is_set()

    def synchronize(self):
        if not self.wait(timeout=15):
            # A failed run never reaches the page reuse step.
            raise TimeoutError('工作线程没有发出完成信号，停止实验并保留读取保护')


@contextmanager
def _threads(read, join, results):
    # These extra gates expose a reproducible intermediate state on the CPU.
    # They are not evidence of a particular order or duration on an accelerator.
    go_x, go_y, inspected_y = _Signal(), _Signal(), _Signal()
    e, f = _Signal(), _Signal()

    def x():
        go_x.synchronize()
        results['X'] = read()
        e.set()

    def y():
        go_y.synchronize()
        results['Y'] = read()
        if join:
            inspected_y.set()
            e.synchronize()
        f.set()
        if not join:
            inspected_y.set()

    def first(queue):
        go_y.set()
        inspected_y.synchronize()
        snapshot = dict(E=e.query(), F=f.query(), released=bool(queue.poll()))
        if snapshot['released']:
            raise RuntimeError('X 尚未开始读取就交还了保护')
        go_x.set()
        return snapshot

    with ThreadPoolExecutor(max_workers=2) as executor:
        try:
            workers = [executor.submit(x), executor.submit(y)]
            yield {'E': e, 'F': f}, first
            for worker in workers:
                worker.result()
        finally:
            go_y.set()
            go_x.set()


@contextmanager
def _streams(backend, read, join, results):
    """The host seals recorded events only, never unrecorded event objects."""
    x, y = backend.Stream(), backend.Stream()
    if x == y:
        raise RuntimeError('需要两条不同的执行流')
    e, f = backend.Event(), backend.Event()
    try:
        with backend.stream(x):
            if backend.current_stream() != x:
                raise RuntimeError('未切换到 X 执行流')
            results['X'] = read()
            e.record()
        with backend.stream(y):
            if backend.current_stream() != y:
                raise RuntimeError('未切换到 Y 执行流')
            results['Y'] = read()
            if join:
                # Only work after the wait depends on E. Y's read may run independently.
                # Use Event.wait(stream), documented by both MPS and CUDA.
                e.wait(y)
            f.record()
        yield {'E': e, 'F': f}, None
    except BaseException:
        # Keep the shared allocation alive even if submission fails midway.
        # No lease is released on the strength of a timeout or an exception.
        backend.synchronize()
        raise


def _state(pool, queue):
    pool.audit()
    return dict(refs=list(pool.refs), holds=list(pool.holds), free=pool.free, pending=queue.pending)


def _trial(join, device, torch=None):
    cpu = device == 'cpu'
    backend = None if cpu else getattr(torch, device)
    pages = ([[None, None] for _ in range(3)] if cpu else
             torch.full((3, 2), float('nan'), dtype=torch.float32, device=device))

    def copy_page(src, dst, valid):
        pages[dst][:valid] = pages[src][:valid]

    def write(name, start, values):
        pool.ensure(name, start + len(values))
        table = pool.table(name)
        for i, value in enumerate(values, start):
            pages[table[i // 2]][i % 2] = value

    def indices(table, length):
        slots = [2 * table[i // 2] + i % 2 for i in range(length)]
        if cpu:
            return slots
        return torch.tensor(slots, device=device, dtype=torch.long)

    def gather(slots):
        if cpu:
            return [pages[i // 2][i % 2] for i in slots]
        result = pages.flatten().index_select(0, slots)
        if result.device.type != device or result.dtype != torch.float32:
            raise RuntimeError('实际读取的设备或精度不符')
        return result

    pool = PagePool(3, 2, copy_page)
    queue = CompletionQueue(pool)
    write('A', 0, (1, 2, 3))
    pool.fork('A', 'B')
    write('B', 3, (4,))
    # Prepare the indices on the producer stream too. Only the indices are
    # prepared in advance. Both readers gather their own values from pages.
    token = queue.register('A')
    old = indices(token.table, token.length)
    if not cpu:
        backend.synchronize()  # Finish setup before handing the pool to either stream.
    tables = dict(A=list(token.table), B=list(pool.table('B')))
    results = {}
    required = ['F'] if join else ['E', 'F']

    def read():
        return gather(old)

    readers = _threads(read, join, results) if cpu else _streams(backend, read, join, results)
    with readers as (events, inspect):
        queue.seal(token, [events[key] for key in required])
        pool.drop('A')
        after_drop = _state(pool, queue)
        try:
            pool.ensure('C', 2)
        except MemoryError:
            pass
        else:
            raise RuntimeError('读取保护尚在，C 却已取得页')
        first = inspect(queue) if cpu else None

        # In the joined case the host waits on F alone. The queue polls only
        # the sealed set. The extra query of E below is a postcondition check.
        for key in required:
            events[key].synchronize()
        released = queue.poll()
        complete = dict(E=events['E'].query(), F=events['F'].query(), released=released == (token,))
        if not all(flag is True for flag in complete.values()):
            raise RuntimeError('未能确认两个读取均已结束，停止写入')
        after_poll = _state(pool, queue)

        # Keep storage, indices and outputs alive through completion. Read back
        # X and Y only after C has overwritten the original tail page.
        write('C', 0, (7, 8))
        tables['C'] = list(pool.table('C'))
        for name in ('B', 'C'):
            results[name] = gather(indices(pool.table(name), pool.length(name)))
        values = {k: results[k] if cpu else results[k].cpu().tolist() for k in 'XYBC'}
    pool.drop('B')
    pool.drop('C')
    pool.audit()
    return dict(wait_e=join, required=required, tables=tables, after_drop=after_drop,
                first=first, complete=complete, after_poll=after_poll, values=values,
                final_free=pool.free)


def capture(device):
    if device not in DEVICES:
        raise ValueError('设备应为 cpu、cuda 或 mps')
    data = dict(schema=SCHEMA, device=device, hardware=platform.machine() or 'CPU',
                python=platform.python_version(), torch=None, cuda=None, dtype='int')
    if device == 'cpu':
        for method in METHODS:
            data[method] = _trial(method == 'join', device)
    else:
        import torch
        from .sdpa import device_name

        data.update(hardware=device_name(torch, device), dtype='float32',
                    torch=str(torch.__version__), cuda=torch.version.cuda if device == 'cuda' else None)
        backend = getattr(torch, device)
        if not all(hasattr(backend, name) for name in ('Stream', 'Event', 'stream', 'current_stream')):
            raise RuntimeError('当前 PyTorch 后端未提供本实验需要的执行流和事件接口')
        with torch.inference_mode():
            for method in METHODS:
                data[method] = _trial(method == 'join', device, torch)
    verify(data)
    return data


def verify(data):
    """Check protocol and observations. An archive alone cannot authenticate a device."""
    if type(data) is not dict or data.keys() != {
            'schema', 'device', 'hardware', 'python', 'torch', 'cuda', 'dtype', *METHODS}:
        raise ValueError('记录字段不完整或存在多余字段')
    device = data['device']
    cpu = device == 'cpu'

    def text(v):
        return type(v) is str and bool(v.strip())

    if (data['schema'] != SCHEMA or device not in DEVICES
            or not text(data['hardware']) or not text(data['python'])
            or (data['torch'] is not None if cpu else not text(data['torch']))
            or (not text(data['cuda']) if device == 'cuda' else data['cuda'] is not None)
            or data['dtype'] != ('int' if cpu else 'float32')):
        raise ValueError('设备、版本或数值类型有误')
    values = dict(X=[1, 2, 3], Y=[1, 2, 3], B=[1, 2, 3, 4], C=[7, 8])
    if not cpu:
        values = {name: list(map(float, row)) for name, row in values.items()}
    for method in METHODS:
        join = method == 'join'
        expected = dict(
            wait_e=join, required=['F'] if join else ['E', 'F'],
            tables=dict(A=[0, 1], B=[0, 2], C=[1]),
            after_drop=dict(refs=[2, 1, 1], holds=[1, 1, 0], free=0, pending=1),
            first=dict(E=False, F=not join, released=False) if cpu else None,
            complete=dict(E=True, F=True, released=True),
            after_poll=dict(refs=[1, 0, 1], holds=[0, 0, 0], free=1, pending=0),
            values=values, final_free=3)
        row = data[method]
        if type(row) is not dict or row.keys() != expected.keys():
            raise ValueError(f'{method} 字段有误')
        for field, reference in expected.items():
            if not _same(row[field], reference):
                raise ValueError(f'{method} 的 {field} 与手算结果不符')


def load(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=_unique)
    verify(data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--device', choices=DEVICES)
    mode.add_argument('--read', type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.read and args.out:
        parser.error('复核时不能同时指定输出文件')
    try:
        if args.out and args.out.exists():
            raise FileExistsError('请换用新的文件名，原记录已保留')
        data = load(args.read) if args.read else capture(args.device)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open('x', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
                f.write('\n')
    except (OSError, RuntimeError, ValueError, TypeError, AttributeError, ImportError) as exc:
        parser.error(str(exc))
    print('复核已有记录' if args.read else '本机计算', data['device'], data['hardware'],
          'Python', data['python'], 'PyTorch', data['torch'] or '未使用')
    for method in METHODS:
        row = data[method]
        first = row['first'] if row['first'] is not None else '未规定中间时刻'
        print(method, '主机等待', '+'.join(row['required']), '首次观察', first)
        print('  归还前后空闲页数', row['after_drop']['free'], '→', row['after_poll']['free'])
        print('  逐项读数', row['values'])
    print('两种方法均通过。只有 CPU 规定 Y 先读完。未测量执行速度或并行程度。')


if __name__ == '__main__':
    main()
