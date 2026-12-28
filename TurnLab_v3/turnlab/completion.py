"""用完成事件决定何时解除只读页表的保护。调度和轮询均由同一线程执行。"""
from collections.abc import Iterable
from contextlib import contextmanager
from typing import Protocol

from .page_pool import PagePool, ReadLease


class CompletionEvent(Protocol):
    def query(self) -> bool:
        """立即返回事件是否已经完成。完成后应始终返回 True。"""
        ...


class CompletionQueue:
    """先登记读取，再绑定事件，最后轮询并归还句柄。

    调用方在第一次提交前用 register 保留页表。每条相关执行流在最后一次
    读取之后记录事件，再用 seal 一次交齐所有事件。事件不能被重新记录，
    封存后也不能增加读取。队列无法检验这些条件，事件的覆盖范围由调用方保证。
    句柄由队列独占管理，调用方可撤销请求，但不能直接调用 pool.finish。

    提交中断时仍须为已提交的工作补齐完成事件。seal 失败可重试，poll 查询
    出错后须恢复查询能力再轮询。没有完成依据时保持保护，不能靠超时、取消
    或销毁队列回收。正常退出前须保留队列并处理到 pending 为零。
    """

    def __init__(self, pool: PagePool):
        self._pool = pool
        # 空元组表示尚未封存。字典按句柄身份区分同时读取同一张表的工作。
        self._pending: dict[ReadLease, tuple[CompletionEvent, ...]] = {}
        self._busy = False

    @property
    def pending(self) -> int:
        """尚未归还的句柄总数，含尚未封存的句柄。"""
        return len(self._pending)

    @contextmanager
    def _operation(self):
        # 事件序列的迭代器和 query 都可能回调本队列。
        if self._busy:
            raise RuntimeError("完成队列不允许重入")
        self._busy = True
        try:
            yield
        finally:
            self._busy = False

    def register(self, name: str) -> ReadLease:
        """提交只读工作前，取得已写好数据的页表快照。"""
        with self._operation():
            token = self._pool.hold(name)
            self._pending[token] = ()
            return token

    def seal(self, token: ReadLease, events: Iterable[CompletionEvent]) -> None:
        """绑定一个非空事件序列。先取完整副本，检验全部通过后再封存。"""
        with self._operation():
            if type(token) is not ReadLease or token not in self._pending:
                raise ValueError("读取句柄不属于本队列或已归还")
            if self._pending[token]:
                raise ValueError("该读取句柄已经封存")
            signals = tuple(events)
            if not signals or len({id(e) for e in signals}) != len(signals):
                raise ValueError("同一次读取的事件序列须非空且不能重复")
            if any(not callable(getattr(e, "query", None)) for e in signals):
                raise TypeError("每个完成事件都须提供 query 方法")
            self._pending[token] = signals

    def poll(self) -> tuple[ReadLease, ...]:
        """非阻塞查询，按登记顺序返回本次归还的句柄。未就绪者不阻塞其他读取。"""
        with self._operation():
            ready = []
            for token, signals in self._pending.items():
                if not signals:
                    continue
                complete = True
                for event in signals:
                    done = event.query()
                    if type(done) is not bool:
                        raise TypeError("query 的返回值须为布尔值")
                    complete = complete and done
                if complete:
                    ready.append(token)

            # 全部查询正常后才动页池。查询抛错时连先前确认的句柄也保留。
            # 每次交还成功才删除对应记录，页池拒绝交还时可稍后重试。
            for token in ready:
                self._pool.finish(token)
                del self._pending[token]
            return tuple(ready)
