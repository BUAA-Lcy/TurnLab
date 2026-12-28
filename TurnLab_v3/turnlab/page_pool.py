"""带引用计数的物理页池。逻辑位置 t 对应 table[t // page] 页内的第 t % page 项。"""
from collections.abc import Callable
from heapq import heappop, heappush
from typing import NamedTuple


def _name(value):
    if type(value) is not str or not value.strip():
        raise ValueError("请求名须为非空字符串")


class ReadLease(NamedTuple):
    """一次读取的只读快照。即使内容相同，两次读取也要分别完成。"""
    length: int
    table: tuple[int, ...]

    # 使用元组固定快照，但不能按元组的值合并同时进行的两次读取。
    def __eq__(self, other):
        return self is other

    def __ne__(self, other):
        return self is not other

    __hash__ = object.__hash__


class PagePool:
    """单线程使用。页号从 0 开始，每页容纳 page 个位置。

    ensure(name, 0) 登记一张可分叉、可释放的空表。查询未知名称也得到长度 0
    和空表，但不会登记名称。长度只可增长，解除请求的引用用 drop。

    只读操作若可能跨过取消或追加写入，应在数据写完后、提交读取前用 hold
    保留当前页表。调用方确认设备不再读取后再用 finish 解除这一份引用。
    页池不负责等待设备，取消请求也不会自动结束读取。

    页池只管理位置。调用方负责写入新数据，若有实际存储，还须提供
    copy_page(source, target, valid)，将源页的前 valid 项复制到空闲页。
    回调期间可查询页池，不可修改。复制失败时页表不变，目标页仍为空闲页，
    其中可能留有未完成的写入。空闲页的内容一律无效。
    """

    def __init__(self, pages: int, page: int,
                 copy_page: Callable[[int, int, int], None] | None = None):
        if any(type(x) is not int or x <= 0 for x in (pages, page)):
            raise ValueError("页数和每页容量须为正整数")
        if copy_page is not None and not callable(copy_page):
            raise ValueError("copy_page 须为可调用对象或 None")
        self._page = page
        self._refs = [0] * pages
        self._holds = [0] * pages
        self._leases: set[ReadLease] = set()
        self._free = list(range(pages))  # 最小堆，堆顶总是最小空闲页号
        self._entries: dict[str, tuple[int, list[int]]] = {}
        self._copy_page = copy_page
        self._copying = False

    @property
    def free(self) -> int:
        return len(self._free)

    @property
    def refs(self) -> tuple[int, ...]:
        """每页的总引用数，等于请求页表引用数加上读取保护数。"""
        return tuple(self._refs)

    @property
    def holds(self) -> tuple[int, ...]:
        """每页尚未解除的读取保护数。读取结束后可推迟到整批结束再解除。"""
        return tuple(self._holds)

    def length(self, name: str) -> int:
        _name(name)
        return self._entries[name][0] if name in self._entries else 0

    def table(self, name: str) -> tuple[int, ...]:
        _name(name)
        return tuple(self._entries[name][1]) if name in self._entries else ()

    def _writable(self):
        if self._copying:
            raise RuntimeError("复制回调期间不能修改页池")

    def _growth(self, name, length):
        _name(name)
        old, table = self._entries.get(name, (0, []))
        if type(length) is not int or length < old:
            raise ValueError("新长度须为整数，且不得小于原长度")
        # 长度相等时没有写入。若原表恰好占满末页，新数据直接从下一页开始。
        valid = old % self._page
        copy = length > old and valid > 0 and self._refs[table[-1]] > 1
        added = (length + self._page - 1) // self._page - len(table)
        return table, valid if copy else 0, added

    def extra(self, name: str, length: int) -> int:
        """为达到目标总长度还须分配几页。即使容量不足，也返回所需页数。"""
        _, copied, added = self._growth(name, length)
        return added + int(copied > 0)

    def ensure(self, name: str, length: int) -> None:
        """先核容量，再复制共享尾页，最后提交页表。每次均取最小空闲页号。"""
        self._writable()
        table, copied, added = self._growth(name, length)
        if added + int(copied > 0) > self.free:
            raise MemoryError("空闲页不足以容纳尾页副本和新增位置")

        if copied:
            source = table[-1]
            if self._copy_page is not None:
                # 只查看堆顶。回调抛出异常时，尚未改变任何一张表或引用数。
                self._copying = True
                try:
                    self._copy_page(source, self._free[0], copied)
                finally:
                    self._copying = False
            table[-1] = heappop(self._free)
            self._refs[table[-1]] = 1
            self._refs[source] -= 1  # 仍有其他请求或在途读取持有源页

        for _ in range(added):
            physical = heappop(self._free)
            self._refs[physical] = 1
            table.append(physical)
        self._entries[name] = (length, table)

    def _change_refs(self, table, delta, *, reading=False):
        for physical in table:
            if reading:
                self._holds[physical] += delta
            self._refs[physical] += delta
            if self._refs[physical] == 0:
                heappush(self._free, physical)

    def hold(self, name: str) -> ReadLease:
        """保留已登记请求的整张页表，未登记的名称抛出 KeyError。"""
        self._writable()
        _name(name)
        length, table = self._entries[name]
        lease = ReadLease(length, tuple(table))
        self._leases.add(lease)
        self._change_refs(lease.table, 1, reading=True)
        return lease

    def finish(self, lease: ReadLease) -> None:
        """只能交还本池尚未完成的原始句柄一次，与请求名是否已复用无关。"""
        self._writable()
        if type(lease) is not ReadLease or lease not in self._leases:
            raise ValueError("读取句柄不属于本池或已交还")
        self._leases.remove(lease)
        self._change_refs(lease.table, -1, reading=True)

    def fork(self, source: str, target: str) -> None:
        """复制页号表，所有物理页（含未满的尾页）暂时共享。"""
        self._writable()
        _name(source)
        _name(target)
        length, table = self._entries[source]  # 未登记的来源抛出 KeyError
        if target in self._entries:
            raise ValueError("目标请求已存在")
        self._entries[target] = (length, table.copy())
        self._change_refs(table, 1)

    def drop(self, name: str) -> None:
        """仅在最后一个引用解除时归还物理页。未登记的名称抛出 KeyError。"""
        self._writable()
        _name(name)
        _, table = self._entries.pop(name)
        self._change_refs(table, -1)

    def audit(self) -> None:
        """从请求页表和读取快照独立重数引用，核对共享前缀、空闲页和最小堆。"""
        count = [0] * len(self._refs)
        held = [0] * len(self._refs)
        shared = {}

        def visit(name, length, table, *, reading=False):
            if type(name) is not str or not name.strip() or type(length) is not int or length < 0:
                raise AssertionError("请求名或长度无效")
            if len(table) != (length + self._page - 1) // self._page:
                raise AssertionError(f"{name} 的长度与页数不符")
            for i, physical in enumerate(table):
                if type(physical) is not int or not 0 <= physical < len(count):
                    raise AssertionError(f"{name} 的物理页号无效")
                # 分叉只会共享相同的前缀。每个共享页的逻辑页号、前驱页及
                # 有效长度均应一致。核对逻辑页号也能发现同表内重复的物理页。
                key = (i, table[i-1] if i else None, min(self._page, length-i*self._page))
                if shared.setdefault(physical, key) != key:
                    raise AssertionError(f"第 {physical} 页的共享前缀不一致")
                count[physical] += 1
                if reading:
                    held[physical] += 1

        for name, (length, table) in self._entries.items():
            visit(name, length, table)
        for lease in self._leases:
            if type(lease) is not ReadLease or type(lease.table) is not tuple:
                raise AssertionError("读取句柄或快照无效")
            visit("读取快照", lease.length, lease.table, reading=True)
        if any(type(x) is not int for x in self._holds) or held != self._holds:
            raise AssertionError("在途读取数与快照不符")
        if any(type(x) is not int for x in self._refs) or count != self._refs:
            raise AssertionError("引用计数与页表不符")
        for i, physical in enumerate(self._free):
            if type(physical) is not int or not 0 <= physical < len(count) or count[physical]:
                raise AssertionError("空闲页号无效、重复或已被占用")
            if i and self._free[(i-1)//2] > physical:
                raise AssertionError("空闲页未按最小堆组织")
            count[physical] = -1
        if 0 in count:
            raise AssertionError("存在既无引用也未归还的物理页")
