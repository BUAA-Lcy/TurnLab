"""按位置模拟真实写入，检查共享页上的数据及分配器状态。"""
from collections import Counter
import random
import unittest

from turnlab.page_pool import PagePool


def snapshot(pool, names):
    return (pool.free, pool.refs, [(pool.length(n), pool.table(n)) for n in names])


class PagePoolTests(unittest.TestCase):
    def test_unknown_and_zero_length(self):
        pool = PagePool(1, 4)
        self.assertEqual(snapshot(pool, ["甲"]), (1, (0,), [(0, ())]))
        self.assertEqual(pool.extra("甲", 0), 0)
        with self.assertRaises(KeyError):
            pool.fork("甲", "乙")
        with self.assertRaises(KeyError):
            pool.drop("甲")
        pool.ensure("甲", 0)
        pool.fork("甲", "乙")
        with self.assertRaises(ValueError):
            pool.fork("甲", "乙")
        pool.ensure("乙", 1)
        self.assertEqual(snapshot(pool, ["甲", "乙"]), (0, (1,), [(0, ()), (1, (0,))]))
        pool.drop("乙")
        pool.drop("甲")
        pool.audit()

    def test_partial_page_only_on_write(self):
        copies = []
        pool = PagePool(5, 4, lambda *args: copies.append(args))
        pool.ensure("甲", 7)
        pool.fork("甲", "乙")
        pool.fork("乙", "丙")
        original = pool.table("甲")
        refs = pool.refs
        self.assertEqual((original, refs), ((0, 1), (3, 3, 0, 0, 0)))
        self.assertEqual(pool.extra("乙", 7), 0)
        pool.ensure("乙", 7)
        self.assertEqual(pool.extra("乙", 9), 2)
        self.assertEqual(copies, [])
        pool.ensure("乙", 9)
        self.assertEqual(copies, [(1, 2, 3)])
        self.assertEqual(pool.table("乙"), (0, 2, 3))
        self.assertEqual(pool.table("丙"), original)
        self.assertEqual(pool.refs, (3, 2, 1, 1, 0))
        pool.drop("丙")
        pool.ensure("甲", 8)  # 甲独占第 1 页
        pool.fork("甲", "丁")
        pool.ensure("甲", 9)  # 原第 1 页已写满，虽与丁共享也不必复制
        self.assertEqual(pool.table("甲"), (0, 1, 4))
        self.assertEqual(pool.refs, (3, 2, 1, 1, 1))
        self.assertEqual(copies, [(1, 2, 3)])
        self.assertEqual((original, refs), ((0, 1), (3, 3, 0, 0, 0)))
        pool.audit()

    def test_shortage_includes_copy_and_keeps_smallest_free_page(self):
        copies = []
        pool = PagePool(4, 4, lambda *args: copies.append(args))
        for name in "甲乙丙":
            pool.ensure(name, 2)
        pool.fork("丙", "丁")
        before = snapshot(pool, "甲乙丙丁")
        self.assertEqual(pool.extra("丁", 5), 2)
        self.assertEqual(pool.extra("戊", 10**100), 10**100 // 4)
        for request, length in (("丁", 5), ("戊", 10**100)):
            with self.assertRaises(MemoryError):
                pool.ensure(request, length)
            self.assertEqual(snapshot(pool, "甲乙丙丁"), before)
            pool.audit()
        with self.assertRaises(KeyError):
            pool.drop("戊")
        self.assertEqual(copies, [])
        pool.drop("甲")
        pool.ensure("丁", 5)
        self.assertEqual(copies, [(2, 0, 2)])
        self.assertEqual(pool.table("丁"), (0, 3))
        pool.audit()

    def test_copy_failure_and_retry(self):
        calls = []

        def copy(source, target, valid):
            calls.append((source, target, valid))
            pool.audit()
            self.assertEqual(snapshot(pool, "甲乙"), before)
            for fn, args in ((pool.drop, ("甲",)), (pool.ensure, ("甲", 5)), (pool.fork, ("乙", "丙"))):
                with self.assertRaises(RuntimeError):
                    fn(*args)
            if len(calls) == 1:
                raise OSError("模拟复制中断")

        pool = PagePool(3, 4, copy)
        pool.ensure("甲", 2)
        pool.fork("甲", "乙")
        before = snapshot(pool, "甲乙")
        with self.assertRaisesRegex(OSError, "模拟复制中断"):
            pool.ensure("甲", 5)
        self.assertEqual(snapshot(pool, "甲乙"), before)
        pool.audit()
        pool.ensure("甲", 5)
        self.assertEqual(calls, [(0, 1, 2)] * 2)
        self.assertEqual(pool.table("甲"), (1, 2))
        self.assertEqual(pool.table("乙"), (0,))
        pool.audit()

    def test_invalid_inputs(self):
        for bad in (0, -1, True, False, 1.0, "1", None):
            with self.assertRaises(ValueError):
                PagePool(bad, 1)
            with self.assertRaises(ValueError):
                PagePool(1, bad)
        with self.assertRaises(ValueError):
            PagePool(1, 2, 1)
        pool = PagePool(1, 5)
        pool.ensure("甲", 1)
        for bad in (None, False, 1, [], "", "  "):
            for fn, args in ((pool.length, (bad,)), (pool.table, (bad,)), (pool.drop, (bad,)),
                             (pool.extra, (bad, 0)), (pool.ensure, (bad, 1)),
                             (pool.fork, ("甲", bad)), (pool.fork, (bad, "乙"))):
                with self.assertRaises(ValueError):
                    fn(*args)
        for bad in (-1, 0, True, False, 1.0, "1", None):
            for fn in (pool.ensure, pool.extra):
                with self.assertRaises(ValueError):
                    fn("甲", bad)
        with self.assertRaises(ValueError):
            pool.fork("甲", "甲")
        self.assertEqual(snapshot(pool, "甲"), (0, (1,), [(1, (0,))]))
        pool.audit()

    def test_audit_detects_damaged_invariants(self):
        for attr, value in (
            ("_refs", [1, 1, 0, 0]), ("_refs", [True, 0, 0, 0]),
            ("_free", [1, 1, 3]), ("_free", [2, 1, 3]), ("_free", [1, 2]),
            ("_free", [0, 1, 2, 3]), ("_entries", {"甲": (3, [0])}),
            ("_entries", {"甲": (4, [0, 0])}), ("_entries", {"甲": (1, [-1])}),
        ):
            with self.subTest(attr=attr, value=value):
                pool = PagePool(4, 2)
                pool.ensure("甲", 1)
                setattr(pool, attr, value)
                with self.assertRaises(AssertionError):
                    pool.audit()
        pool = PagePool(4, 2)
        pool.ensure("甲", 1)
        pool.fork("甲", "乙")
        pool._entries["乙"] = (2, [0])  # 引用数未变，但共享尾页的有效长度已矛盾
        with self.assertRaises(AssertionError):
            pool.audit()

    def test_random_slot_writes(self):
        for pages in (1, 4, 9):
            for page in (1, 2, 4, 7):
                with self.subTest(pages=pages, page=page):
                    self.check_sequence(pages, page)

    def check_sequence(self, pages, page):
        rng = random.Random(100*pages + page)
        memory = [[None] * page for _ in range(pages)]
        calls = []

        def copy(source, target, valid):
            calls.append((source, target, valid))
            memory[target][:valid] = memory[source][:valid]

        pool = PagePool(pages, page, copy)
        names = "甲乙丙丁戊"
        data, tables = {}, {}
        for step in range(180):
            name = rng.choice(names)
            calls.clear()
            if name in data and rng.randrange(4) == 0:
                pool.drop(name)
                del data[name], tables[name]
            elif name not in data and data and rng.randrange(2):
                source = rng.choice(list(data))
                pool.fork(source, name)
                data[name] = data[source].copy()
                tables[name] = tables[source].copy()
            else:
                old = len(data.get(name, []))
                new = old + rng.randrange(2*page+1)
                # 对照算法逐位置追加。允许使用虚拟页号求需求量，不修改真实内存。
                counts = Counter(p for t in tables.values() for p in t)
                vacant = [p for p in range(pages) if not counts[p]]
                spare = iter(vacant + list(range(pages, pages+4)))
                plan = tables.get(name, []).copy()
                needed, copies = 0, []
                for t in range(old, new):
                    if t % page == 0:
                        plan.append(next(spare))
                        needed += 1
                    elif counts[plan[-1]] > 1:
                        target = next(spare)
                        copies.append((plan[-1], target, t % page))
                        plan[-1] = target
                        needed += 1
                self.assertEqual(pool.extra(name, new), needed)
                if needed > len(vacant):
                    with self.assertRaises(MemoryError):
                        pool.ensure(name, new)
                    self.assertEqual(calls, [])
                else:
                    pool.ensure(name, new)
                    self.assertEqual(calls, copies)
                    self.assertEqual(pool.table(name), tuple(plan))
                    tables[name] = plan
                    data.setdefault(name, [])
                    for t in range(old, new):
                        token = (name, step, t)
                        memory[plan[t//page]][t % page] = token
                        data[name].append(token)
            pool.audit()
            counts = Counter(p for table in tables.values() for p in table)
            self.assertEqual(pool.refs, tuple(counts[p] for p in range(pages)))
            self.assertEqual(pool.free, pages-len(counts))
            for request in names:
                table = pool.table(request)
                self.assertEqual(table, tuple(tables.get(request, [])))
                length = pool.length(request)
                self.assertEqual(length, len(data.get(request, [])))
                actual = [memory[table[t//page]][t % page] for t in range(length)]
                self.assertEqual(actual, data.get(request, []))


if __name__ == "__main__":
    unittest.main()
