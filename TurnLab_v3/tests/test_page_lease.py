"""取消不等于读完。用独立的逻辑序列核对延迟读取时的物理页内容。"""
from collections import Counter
from copy import copy
import random
import unittest

from turnlab.page_pool import PagePool


class ReadLeaseTests(unittest.TestCase):
    def test_cancelled_branch_keeps_only_the_pages_still_in_use(self):
        pool = PagePool(3, 2)
        pool.ensure("甲", 3)
        pool.fork("甲", "乙")
        pool.ensure("乙", 4)
        read = pool.hold("甲")
        self.assertEqual((read.length, read.table), (3, (0, 1)))
        self.assertEqual(pool.table("乙"), (0, 2))
        self.assertEqual((pool.refs, pool.holds), ((3, 2, 1), (1, 1, 0)))
        pool.drop("甲")
        self.assertEqual((pool.refs, pool.free), ((2, 1, 1), 0))
        with self.assertRaises(MemoryError):
            pool.ensure("丙", 1)
        pool.audit()
        pool.finish(read)
        self.assertEqual((pool.refs, pool.free), ((1, 0, 1), 1))
        pool.ensure("丙", 1)
        self.assertEqual(pool.table("丙"), (1,))
        pool.audit()

    def test_identical_snapshots_complete_out_of_order_after_name_reuse(self):
        pool = PagePool(2, 3)
        pool.ensure("A", 2)
        first, second = pool.hold("A"), pool.hold("A")
        self.assertNotEqual(first, second)
        pool.drop("A")
        pool.ensure("A", 1)
        new = pool.hold("A")
        self.assertEqual((pool.refs, pool.holds), ((2, 2), (2, 1)))
        pool.finish(second)
        with self.assertRaises(ValueError):
            pool.finish(second)
        self.assertEqual(pool.free, 0)
        pool.finish(first)
        self.assertEqual((pool.table("A"), pool.holds), ((1,), (0, 1)))
        pool.drop("A")
        pool.audit()
        pool.finish(new)
        self.assertEqual(pool.free, 2)
        pool.audit()

    def test_readers_force_tail_copy_but_full_pages_can_stay_shared(self):
        calls = []
        pool = PagePool(4, 2, lambda *args: calls.append(args))
        pool.ensure("A", 3)
        first = pool.hold("A")
        self.assertEqual(pool.extra("A", 3), 0)
        self.assertEqual(pool.extra("A", 4), 1)
        pool.ensure("A", 4)
        second = pool.hold("A")
        pool.ensure("A", 5)
        self.assertEqual(calls, [(1, 2, 1)])
        self.assertEqual((first.table, second.table, pool.table("A")),
                         ((0, 1), (0, 2), (0, 2, 3)))
        self.assertEqual(pool.refs, (3, 1, 2, 1))
        pool.drop("A")
        self.assertEqual((pool.refs, pool.free), ((2, 1, 1, 0), 1))
        pool.audit()
        pool.finish(second)
        self.assertEqual((pool.refs, pool.free), ((1, 1, 0, 0), 2))
        pool.finish(first)
        pool.audit()

    def test_hold_requires_a_registered_name_even_for_empty_tables(self):
        pool = PagePool(1, 4)
        for name in (None, True, 1, [], "", "  "):
            with self.assertRaises(ValueError):
                pool.hold(name)
        with self.assertRaises(KeyError):
            pool.hold("A")
        pool.ensure("A", 0)
        read = pool.hold("A")
        self.assertEqual((read.length, read.table, pool.free), (0, (), 1))
        pool.ensure("A", 1)
        self.assertEqual((read.table, pool.holds), ((), (0,)))
        pool.finish(read)
        with self.assertRaises(ValueError):
            pool.finish(read)
        pool.audit()

    def test_only_original_immutable_handle_returned_by_this_pool_can_finish(self):
        from turnlab.page_pool import ReadLease

        a, b = PagePool(1, 4), PagePool(1, 4)
        for pool in (a, b):
            pool.ensure("A", 1)
        read, other = a.hold("A"), b.hold("A")
        self.assertIsInstance(read, ReadLease)
        with self.assertRaises(AttributeError):
            read.length = 3
        with self.assertRaises(TypeError):
            read.table[0] = 1
        a.drop("A")
        for bad in (other, copy(read), ReadLease(1, (0,)), None, [], "A"):
            with self.assertRaises(ValueError):
                a.finish(bad)
            self.assertEqual((a.refs, a.holds, a.free), ((1,), (1,), 0))
            a.audit()
        a.finish(read)
        self.assertEqual(b.refs, (2,))
        b.finish(other)
        b.audit()

    def test_reinitializing_a_handle_cannot_redirect_the_release(self):
        pool = PagePool(2, 2)
        pool.ensure("A", 1)
        pool.ensure("B", 1)
        read = pool.hold("A")
        pool.drop("A")
        read.__init__(1, (1,))  # 即使显式重调初始化方法，也不能改指第 1 页
        self.assertEqual(read.table, (0,))
        pool.finish(read)
        self.assertEqual((pool.refs, pool.holds), ((0, 1), (0, 0)))
        pool.audit()

    def test_callback_failure_and_shortage_leave_lease_unchanged(self):
        def interrupted(*args):
            pool.audit()
            with self.assertRaises(RuntimeError):
                pool.hold("A")
            with self.assertRaises(RuntimeError):
                pool.finish(read)
            raise OSError("复制失败")

        pool = PagePool(2, 2, interrupted)
        pool.ensure("A", 1)
        read = pool.hold("A")
        with self.assertRaises(MemoryError):
            pool.ensure("A", 3)
        with self.assertRaises(OSError):
            pool.ensure("A", 2)
        self.assertEqual((pool.refs, pool.holds, pool.free), ((2, 0), (1, 0), 1))
        pool.audit()
        pool.finish(read)
        pool.ensure("A", 2)
        self.assertEqual(pool.table("A"), (0,))
        pool.audit()

    def test_audit_checks_both_counts_and_shared_prefix(self):
        for attr, broken in (("_refs", [1]), ("_holds", [0]), ("_holds", [True]),
                             ("_entries", {"A": (2, [0])})):
            with self.subTest(attr=attr, broken=broken):
                pool = PagePool(1, 2)
                pool.ensure("A", 1)
                pool.hold("A")
                setattr(pool, attr, broken)
                with self.assertRaises(AssertionError):
                    pool.audit()

    def test_random_delayed_reads_keep_the_original_values(self):
        for pages, page in ((1, 1), (3, 2), (9, 4)):
            with self.subTest(pages=pages, page=page):
                self.check_reads(pages, page)

    def check_reads(self, pages, page):
        rng = random.Random(317 + pages)
        memory = [[None] * page for _ in range(pages)]

        def copy_page(source, target, n):
            memory[target][:n] = memory[source][:n]

        def read(table, n):
            return tuple(memory[table[i//page]][i % page] for i in range(n))

        pool = PagePool(pages, page, copy_page)
        data, readers = {}, {}
        for tick in range(500):
            name, action = rng.choice("ABCD"), rng.randrange(5)
            if action == 0 and readers:
                handle = rng.choice(list(readers))
                pool.finish(handle)
                del readers[handle]
            elif action == 1 and name in data:
                readers[pool.hold(name)] = data[name]
            elif action == 2 and name in data:
                pool.drop(name)
                del data[name]
            elif action == 3 and name not in data and data:
                source = rng.choice(list(data))
                pool.fork(source, name)
                data[name] = data[source]
            else:
                seq = data.get(name, ())
                pos = len(seq)
                try:
                    pool.ensure(name, pos + 1)
                except MemoryError:
                    self.assertEqual(pool.free, 0)
                else:
                    memory[pool.table(name)[pos//page]][pos % page] = tick
                    data[name] = seq + (tick,)
            pool.audit()
            for request, tokens in data.items():
                self.assertEqual(read(pool.table(request), pool.length(request)), tokens)
            for handle, tokens in readers.items():
                self.assertEqual(read(handle.table, handle.length), tokens)
            held = Counter(p for handle in readers for p in handle.table)
            total = held + Counter(p for n in data for p in pool.table(n))
            self.assertEqual(pool.refs, tuple(total[p] for p in range(pages)))
            self.assertEqual(pool.holds, tuple(held[p] for p in range(pages)))
            self.assertEqual(pool.free, pages-len(total))
        for name in data:
            pool.drop(name)
        for handle in readers:
            pool.finish(handle)
        self.assertEqual(pool.free, pages)
        pool.audit()
