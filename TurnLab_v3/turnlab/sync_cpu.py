"""三个常驻线程模拟工作负载，计时采用主机时钟，单位为纳秒。

X、Y、Z 的设定用时是请求休眠的时间。实际读数还包括唤醒、线程调度、
页表操作和计时开销。这里没有提交设备内核，也不测量设备上的并行程度。
"""
from concurrent.futures import Future, ThreadPoolExecutor, wait
import platform
from threading import Barrier, Lock
import time

from .completion import CompletionQueue
from .page_pool import PagePool


_TIMEOUT = 15


class _Event:
    """工作线程成功返回才表示对应的读取完成。失败时由主机处理异常。"""

    def __init__(self, job: Future):
        self.job = job

    def query(self) -> bool:
        if not self.job.done():
            return False
        self.job.result()  # 已结束，不阻塞。失败或取消时不能交还保护。
        return True


def _read(pages, table, length):
    return [pages[table[i // 2]][i % 2] for i in range(length)]


def _work(gate, steps, read=None, dependency=None):
    gate.wait()
    if steps:
        time.sleep(steps / 10_000)
    values = read() if read else None
    if dependency is not None:
        # Y 取完数以后才等 E，因而 Y 的读取本身不必等 X。
        dependency.result(timeout=_TIMEOUT)
    return values


class ThreadBench:
    """同一实例的每次实验依次进行。使用完毕后调用 close。"""

    def __init__(self):
        self.hardware = platform.machine() or "CPU"
        self._lock = Lock()
        self._workers = ThreadPoolExecutor(max_workers=3, thread_name_prefix="turnlab-sync")
        # 让三个工作线程都在计时前建好，避免首次提交触发线程创建。
        gate = Barrier(4, timeout=_TIMEOUT)
        try:
            warmup = [self._workers.submit(gate.wait) for _ in range(3)]
            gate.wait()
            for job in warmup:
                job.result()
        except BaseException:
            gate.abort()
            self.close()
            raise

    def close(self):
        with self._lock:
            self._workers.shutdown(wait=True)

    def trial(self, method: str, z_steps: int, poll_us: int) -> dict:
        if (method not in ("all", "direct", "join", "poll")
                or type(z_steps) is not int or z_steps not in (0, 32)
                or type(poll_us) is not int or not 1 <= poll_us <= 10_000):
            raise ValueError("请核对等待方式、Z 的步数和轮询间隔")
        with self._lock:
            return self._trial(method, z_steps, poll_us)

    def _trial(self, method, z_steps, poll_us):
        pages = [[None, None] for _ in range(3)]

        def copy_page(src, dst, valid):
            pages[dst][:valid] = pages[src][:valid]

        pool = PagePool(3, 2, copy_page)
        queue = CompletionQueue(pool)

        def write(name, start, values):
            pool.ensure(name, start + len(values))
            table = pool.table(name)
            for i, value in enumerate(values, start):
                pages[table[i // 2]][i % 2] = value

        write("A", 0, (1, 2, 3))
        pool.fork("A", "B")
        write("B", 3, (4,))
        pool.audit()
        gate = Barrier(4, timeout=_TIMEOUT)
        jobs = []

        def submit(*args):
            job = self._workers.submit(_work, gate, *args)
            jobs.append(job)
            return job

        def read():
            return _read(pages, token.table, token.length)

        try:
            start = time.perf_counter_ns()
            token = queue.register("A")
            x = submit(8, read)
            y = submit(3, read, x if method == "join" else None)
            z = submit(z_steps)
            required = (y,) if method == "join" else (x, y)
            queue.seal(token, [_Event(job) for job in required])
            pool.drop("A")
            submit_ns = time.perf_counter_ns() - start
            gate.wait()  # 三个线程各自开始。主机随后只等本组指定的工作。
            if pool.free or pool.refs != (2, 1, 1) or pool.holds != (1, 1, 0):
                raise RuntimeError("注销 A 后的读取保护有误")

            if method != "poll":
                for job in (jobs if method == "all" else required):
                    job.result(timeout=_TIMEOUT)
            deadline = time.monotonic() + _TIMEOUT
            checks = 0
            while True:
                checks += 1
                released = queue.poll()
                if released:
                    break
                if method != "poll":
                    raise RuntimeError("等待结束后未能归还读取保护")
                time.sleep(poll_us / 1_000_000)
                if time.monotonic() >= deadline:
                    raise TimeoutError("轮询超时，停止本次实验，不能改写旧页")
            release_ns = time.perf_counter_ns() - start
            z_done = z.done()
            if released != (token,) or queue.pending or pool.free != 1 or pool.refs != (1, 0, 1):
                raise RuntimeError("完成读取后应只归还页 1")
            write("C", 0, (7, 8))
            reuse_ns = time.perf_counter_ns() - start
            old_x, old_y, _ = [job.result(timeout=_TIMEOUT) for job in jobs]
            drain_ns = time.perf_counter_ns() - start
        except BaseException:
            # 提交中断也要唤醒已到达的线程。持有整个页池直至所有工作结束。
            gate.abort()
            wait(jobs)
            raise

        if (pool.table("C") != (1,) or pool.free or old_x != [1, 2, 3] or old_y != [1, 2, 3]
                or _read(pages, pool.table("B"), 4) != [1, 2, 3, 4]
                or _read(pages, pool.table("C"), 2) != [7, 8]):
            raise RuntimeError("新旧页表或读取结果有误")
        pool.drop("B")
        pool.drop("C")
        pool.audit()
        if pool.free != 3:
            raise RuntimeError("收尾后应归还全部物理页")
        return dict(submit_ns=submit_ns, release_ns=release_ns, reuse_ns=reuse_ns,
                    drain_ns=drain_ns, checks=checks, z_done=z_done)
