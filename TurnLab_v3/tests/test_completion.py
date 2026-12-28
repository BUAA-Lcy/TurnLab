"""用可控事件检验完成次序。无需设备或计时等待。"""
from itertools import permutations
import unittest

from turnlab.completion import CompletionQueue
from turnlab.page_pool import PagePool, ReadLease


class Event:
    def __init__(self, result=False):
        self.result = result
        self.calls = 0

    def query(self):
        self.calls += 1
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.pool = PagePool(2, 2)
        self.pool.ensure("A", 3)
        self.queue = CompletionQueue(self.pool)

    def tearDown(self):
        self.pool.audit()

    def test_register_before_submit_and_cancel_before_seal(self):
        q, pool = self.queue, self.pool
        with self.assertRaises(KeyError):
            q.register("B")
        self.assertEqual(q.pending, 0)
        a = q.register("A")
        self.assertIsInstance(a, ReadLease)
        self.assertEqual((a.length, a.table), (3, (0, 1)))
        pool.drop("A")
        self.assertEqual(q.poll(), ())
        self.assertEqual((q.pending, pool.holds, pool.free), (1, (1, 1), 0))
        with self.assertRaises(MemoryError):
            pool.ensure("B", 1)
        event = Event(True)
        q.seal(a, [event])
        self.assertEqual((event.calls, pool.free), (0, 0))
        self.assertEqual(q.poll(), (a,))
        self.assertEqual(q.poll(), ())
        self.assertEqual((event.calls, q.pending, pool.free), (1, 0, 2))
        pool.ensure("B", 1)
        self.assertEqual(pool.table("B"), (0,))

    def test_all_orders_of_two_reads_and_three_streams(self):
        # 两个独立句柄指向相同的两页。X 用两条流，Y 只用一条。
        for order in permutations(range(3)):
            with self.subTest(order=order):
                pool = PagePool(2, 2)
                pool.ensure("A", 3)
                q = CompletionQueue(pool)
                x, y = q.register("A"), q.register("A")
                events = [Event(), Event(), Event()]
                q.seal(y, events[2:])
                q.seal(x, events[:2])
                pool.drop("A")
                active = {x: {0, 1}, y: {2}}
                for i in order:
                    events[i].result = True
                    for remaining in active.values():
                        remaining.discard(i)
                    ready = tuple(t for t, remaining in active.items() if not remaining)
                    self.assertEqual(q.poll(), ready)
                    for t in ready:
                        del active[t]
                    self.assertEqual((q.pending, pool.holds), (len(active), (len(active),)*2))
                    self.assertEqual(pool.free, 0 if active else 2)
                    pool.audit()

    def test_an_unsealed_read_does_not_block_a_later_batch(self):
        q = self.queue
        a, b, c = (q.register("A") for _ in range(3))
        done = Event(True)
        q.seal(c, [done])
        q.seal(b, [done])
        self.assertEqual(q.poll(), (b, c))
        self.assertEqual(q.pending, 1)
        self.assertEqual(self.pool.holds, (1, 1))
        q.seal(a, [done])
        self.assertEqual(q.poll(), (a,))
        self.assertEqual(self.pool.refs, (1, 1))

    def test_name_reuse_and_late_completion_after_copy(self):
        pool = PagePool(3, 2)
        pool.ensure("A", 1)
        q = CompletionQueue(pool)
        old = q.register("A")
        late = Event()
        q.seal(old, [late])
        pool.ensure("A", 2)  # 原尾页仍在读取，追加时须复制
        self.assertEqual(pool.table("A"), (1,))
        pool.drop("A")
        pool.ensure("A", 3)
        new = q.register("A")
        self.assertEqual(new.table, (1, 2))
        q.seal(new, [Event(True)])
        self.assertEqual(q.poll(), (new,))
        self.assertEqual(pool.free, 0)
        late.result = True
        self.assertEqual(q.poll(), (old,))
        self.assertEqual((pool.table("A"), pool.refs, pool.free), ((1, 2), (0, 1, 1), 1))
        pool.audit()

    def test_bad_seal_keeps_the_original_protection_and_can_be_retried(self):
        q = self.queue
        token = q.register("A")
        event = Event(True)

        def partial():
            yield event
            raise OSError("登记第二条执行流时出错")

        for invalid, error in ((None, TypeError), ([], ValueError), ([event, object()], TypeError),
                               ([event, event], ValueError), (partial(), OSError)):
            with self.subTest(invalid=invalid):
                with self.assertRaises(error):
                    q.seal(token, invalid)
                self.assertEqual(q.poll(), ())
                self.assertEqual((q.pending, self.pool.holds, event.calls), (1, (1, 1), 0))
        late = Event()
        source = [event, late]
        q.seal(token, iter(source))
        source.clear()
        self.assertEqual(q.poll(), ())
        late.result = True
        self.assertEqual(q.poll(), (token,))

    def test_wrong_owner_forged_repeated_and_completed_tokens(self):
        q = self.queue
        other = CompletionQueue(self.pool)
        token = q.register("A")
        done, late = Event(True), Event()
        with self.assertRaises(ValueError):
            other.seal(token, [done])
        for wrong in (None, [], tuple(token), ReadLease(token.length, token.table)):
            with self.assertRaises(ValueError):
                q.seal(wrong, [done])
        q.seal(token, [late])
        with self.assertRaises(ValueError):
            q.seal(token, [done])
        self.assertEqual(q.poll(), ())
        self.assertEqual((q.pending, self.pool.holds), (1, (1, 1)))
        late.result = True
        self.assertEqual(q.poll(), (token,))
        with self.assertRaises(ValueError):
            q.seal(token, [done])
        self.assertEqual(q.poll(), ())
        self.assertEqual(done.calls, 0)

    def test_query_error_retains_every_protection_until_retry(self):
        q = self.queue
        x, y = q.register("A"), q.register("A")
        bad = Event()
        q.seal(x, [Event(True)])
        q.seal(y, [Event(True), bad])
        self.pool.drop("A")
        for value, error in ((1, TypeError), (0, TypeError), (None, TypeError), ("yes", TypeError),
                             (OSError("设备异常"), OSError), (KeyboardInterrupt(), KeyboardInterrupt)):
            with self.subTest(value=value):
                bad.result = value
                with self.assertRaises(error):
                    q.poll()
                self.assertEqual((q.pending, self.pool.holds, self.pool.free), (2, (2, 2), 0))
        bad.result = True
        self.assertEqual(q.poll(), (x, y))
        self.assertEqual((q.pending, self.pool.free), (0, 2))

    def test_callbacks_cannot_change_the_queue_during_seal_or_poll(self):
        q = self.queue
        x, y = q.register("A"), q.register("A")
        done = Event(True)

        def events():
            yield done
            q.seal(x, [done])

        with self.assertRaises(RuntimeError):
            q.seal(x, events())
        self.assertEqual(q.poll(), ())

        class Reader:
            def query(inner):
                for fn, args in ((q.poll, ()), (q.register, ("A",)), (q.seal, (y, [done]))):
                    with self.assertRaises(RuntimeError):
                        fn(*args)
                self.assertEqual(q.pending, 2)
                return True

        q.seal(x, [Reader()])
        self.assertEqual(q.poll(), (x,))
        q.seal(y, [done])
        self.assertEqual(q.poll(), (y,))

    def test_pool_refuses_release_in_copy_callback_then_poll_again(self):
        def copy_page(*args):
            with self.assertRaises(RuntimeError):
                q.poll()
            self.assertEqual((q.pending, pool.holds), (1, (1, 0)))

        pool = PagePool(2, 2, copy_page)
        pool.ensure("A", 1)
        q = CompletionQueue(pool)
        token = q.register("A")
        q.seal(token, [Event(True)])
        pool.ensure("A", 2)
        self.assertEqual(q.poll(), (token,))
        self.assertEqual((q.pending, pool.free), (0, 1))
        pool.audit()
