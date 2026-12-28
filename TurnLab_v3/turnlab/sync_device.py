"""在 X、Y 两条流上读页，考察等待范围是否包含无关的 Z 流。

四个时刻均为主机自登记前起算的纳秒数。一次试验结束才开始下一次。
所有数值校验在计时结束后执行。CUDA 和 MPS 须实际可用。
"""
from threading import Lock
import time

from .completion import CompletionQueue
from .page_pool import PagePool


def _release(method, backend, queue, token, e, f, poll_us):
    """Return the number of queue polls, including the one that released the lease."""
    if method == 'all':
        backend.synchronize()
    elif method == 'direct':
        e.synchronize()
        f.synchronize()
    elif method == 'join':
        f.synchronize()

    checks = 1
    if method == 'poll':
        deadline = time.perf_counter_ns() + 15_000_000_000
        while not (ready := queue.poll()):
            time.sleep(poll_us / 1_000_000)
            if time.perf_counter_ns() >= deadline:
                raise TimeoutError('读取事件未及时完成，保留读取保护并中止实验')
            checks += 1
    else:
        ready = queue.poll()
    if ready != (token,):
        raise RuntimeError('尚未确认本次读取完成，不可改写物理页')
    return checks


class DeviceBench:
    """同一实例逐次执行。计时区内的张量输出均有预先分配的存储。"""

    def __init__(self, device: str):
        if device not in ('mps', 'cuda'):
            raise ValueError('设备应为 mps 或 cuda')
        import torch
        from .sdpa import device_name

        self.hardware = device_name(torch, device)
        self.torch_version = str(torch.__version__)
        self.cuda_version = torch.version.cuda if device == 'cuda' else None
        if device == 'cuda' and not self.cuda_version:
            raise ValueError('本实验要求使用 CUDA 版 PyTorch')
        self._torch = torch
        self._lock = Lock()
        self._backend = backend = getattr(torch, device)
        if not all(hasattr(backend, name) for name in ('Stream', 'Event', 'stream', 'current_stream')):
            raise RuntimeError('当前 PyTorch 后端缺少多流或事件接口')
        self._streams = x, y, z = backend.Stream(), backend.Stream(), backend.Stream()
        if x == y or x == z or y == z:
            raise RuntimeError('需要三条不同的执行流')
        for stream in self._streams:
            with backend.stream(stream):
                if backend.current_stream() != stream:
                    raise RuntimeError('执行流切换失败')

        opts = dict(device=device, dtype=torch.float32)
        self._pages = torch.empty((3, 2), **opts)
        self._new = torch.tensor([7, 8], **opts)
        self._reads = torch.empty(3, **opts), torch.empty(3, **opts)
        # One left multiplication moves each row down by one, wrapping at the end.
        self._shift = torch.eye(512, **opts).roll(1, dims=0)
        # Small integers are exactly representable even with reduced matmul precision.
        self._seed = torch.arange(512 * 512, **opts).remainder_(17).reshape(512, 512)
        self._final = self._seed.roll(32, dims=0)
        self._previous = self._seed.roll(31, dims=0)
        if torch.equal(self._final, self._previous):
            raise RuntimeError('Z 的两个相邻步骤需要不同的参考结果')
        self._work = torch.empty_like(self._seed), torch.empty_like(self._seed)

    def close(self):
        with self._lock:
            if self.cuda_version:
                self._backend.synchronize(self._pages.device)
            else:
                self._backend.synchronize()

    def trial(self, method: str, z_steps: int, poll_us: int) -> dict:
        if method not in ('all', 'direct', 'join', 'poll'):
            raise ValueError('等待方式有误')
        if type(z_steps) is not int or z_steps not in (0, 32):
            raise ValueError('Z 的乘法次数应为 0 或 32')
        if type(poll_us) is not int or not 1 <= poll_us <= 10_000:
            raise ValueError('轮询间隔应为 1 到 10000 之间的整数微秒数')
        with self._lock, self._torch.inference_mode():
            if self.cuda_version and self._backend.current_device() != self._pages.device.index:
                raise RuntimeError('当前 CUDA 设备已改变，请在原设备上完成实验')
            try:
                return self._trial(method, z_steps, poll_us)
            except BaseException:
                # Drain any partial submission without claiming a successful release.
                self._backend.synchronize()
                raise

    def _trial(self, method, z_steps, poll_us):
        torch, backend = self._torch, self._backend
        x, y, z = self._streams
        pages, (rx, ry), (a, b) = self._pages, self._reads, self._work
        e, f, z_end, written = (backend.Event() for _ in range(4))

        def copy_page(src, dst, valid):
            pages[dst, :valid].copy_(pages[src, :valid])

        pool = PagePool(3, 2, copy_page)
        queue = CompletionQueue(pool)
        pool.ensure('A', 3)
        flat = pages.flatten()
        flat.fill_(float('nan'))
        flat[:3].copy_(torch.arange(1, 4, device=pages.device, dtype=pages.dtype))
        pool.fork('A', 'B')
        pool.ensure('B', 4)
        pages[pool.table('B')[1], 1] = 4
        table = pool.table('A')
        slots = [2 * table[i // 2] + i % 2 for i in range(pool.length('A'))]
        index = torch.tensor(slots, device=pages.device, dtype=torch.long)
        rx.fill_(float('nan'))
        ry.fill_(float('nan'))
        a.copy_(self._seed)
        b.fill_(-1)
        targets = pages.unbind()
        backend.synchronize()  # All producer writes precede the timed reads.

        start = time.perf_counter_ns()
        token = queue.register('A')
        with backend.stream(x):
            torch.index_select(flat, 0, index, out=rx)
            e.record()
        with backend.stream(y):
            torch.index_select(flat, 0, index, out=ry)
            if method == 'join':
                e.wait(y)
            f.record()
        with backend.stream(z):
            for _ in range(z_steps):
                torch.mm(self._shift, a, out=b)
                a, b = b, a
            z_end.record()  # Also record a marker in the zero-work control.
        queue.seal(token, (f,) if method == 'join' else (e, f))
        pool.drop('A')
        submitted = time.perf_counter_ns()

        checks = _release(method, backend, queue, token, e, f, poll_us)
        released = time.perf_counter_ns()
        z_done = z_end.query()
        if type(z_done) is not bool or (method == 'all' and not z_done):
            raise RuntimeError('Z 的事件状态与等待条件不符')

        pool.ensure('C', 2)
        with backend.stream(x):
            targets[pool.table('C')[0]].copy_(self._new)
            written.record()
        written.synchronize()
        reused = time.perf_counter_ns()
        z_end.synchronize()
        drained = time.perf_counter_ns()

        if not all(event.query() is True for event in (e, f, written, z_end)):
            raise RuntimeError('收尾后仍有未完成的工作')
        if (token.table, pool.table('B'), pool.table('C')) != ((0, 1), (0, 2), (1,)):
            raise RuntimeError('页表与预期不符')
        if rx.tolist() != [1, 2, 3] or ry.tolist() != [1, 2, 3]:
            raise RuntimeError('X 或 Y 的读取结果有误')
        if pages.tolist() != [[1, 2], [7, 8], [3, 4]]:
            raise RuntimeError('B 或 C 的内容有误')
        if z_steps:
            valid_z = torch.equal(a, self._final) and torch.equal(b, self._previous)
        else:
            valid_z = torch.equal(a, self._seed) and (b == -1).all().item()
        if not valid_z:
            raise RuntimeError('Z 的矩阵结果有误')
        pool.drop('B')
        pool.drop('C')
        pool.audit()
        if queue.pending or pool.free != 3:
            raise RuntimeError('仍有未归还的读取保护或物理页')
        return dict(submit_ns=submitted - start, release_ns=released - start,
                    reuse_ns=reused - start, drain_ns=drained - start,
                    checks=checks, z_done=z_done)
