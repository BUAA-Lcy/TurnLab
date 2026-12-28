"""Check ordering with gates, never by assuming a particular sleep duration."""
from concurrent.futures import Future
import platform
from threading import Barrier, Event, current_thread
import time
import unittest
from unittest.mock import Mock, call, patch

from turnlab import sync_cpu as lab


class ThreadBenchTests(unittest.TestCase):
    def setUp(self):
        self.bench = lab.ThreadBench()
        self.addCleanup(self.bench.close)

    def test_three_workers_reused_across_methods_and_clean_shutdown(self):
        self.assertEqual(self.bench.hardware, platform.machine() or "CPU")
        work = lab._work
        workers = set()

        def observe(*args):
            workers.add(current_thread())
            return work(*args)

        with patch.object(lab, "_work", observe):
            for method in ("all", "direct", "join", "poll"):
                for z in (0, 32):
                    row = self.bench.trial(method, z, 200)
                    keys = ("submit_ns", "release_ns", "reuse_ns", "drain_ns")
                    self.assertEqual(set(row), {*keys, "checks", "z_done"})
                    times = [row[k] for k in keys]
                    self.assertTrue(all(type(t) is int and t >= 0 for t in times))
                    self.assertEqual(times, sorted(times))
                    self.assertIs(type(row["z_done"]), bool)
                    if method == "all":
                        self.assertTrue(row["z_done"])
                    self.assertIs(type(row["checks"]), int)
                    self.assertGreaterEqual(row["checks"], 1)
                    if method != "poll":
                        self.assertEqual(row["checks"], 1)
                    self.assertEqual(len(workers), 3)
        self.bench.close()
        self.assertFalse(any(t.is_alive() for t in workers))
        with self.assertRaises(RuntimeError):
            self.bench.trial("direct", 0, 200)

    def test_local_methods_can_reuse_before_z_returns(self):
        # Keep Z busy until C requests its page. No inference from elapsed time.
        ensure = lab.PagePool.ensure
        seal = lab.CompletionQueue.seal
        clock = Mock(wraps=time)

        def hold_z(seconds):
            if seconds == 0.0032:
                self.assertTrue(c_started.wait(timeout=3), "C waited for unrelated work")
            else:
                time.sleep(seconds)

        def observe_write(pool, name, length):
            if name == "C":
                self.assertEqual(pool.refs, (1, 0, 1))
                self.assertEqual(pool.holds, (0, 0, 0))
                c_started.set()
            ensure(pool, name, length)

        def observe_seal(queue, token, events):
            self.assertEqual(token.table, (0, 1))
            self.assertEqual(len(events), 1 if method == "join" else 2)
            seal(queue, token, events)

        clock.sleep.side_effect = hold_z
        with patch.object(lab, "time", clock), patch.object(lab.PagePool, "ensure", observe_write), \
                patch.object(lab.CompletionQueue, "seal", observe_seal):
            for method in ("direct", "join", "poll"):
                c_started = Event()
                clock.reset_mock()
                row = self.bench.trial(method, 32, 200)
                self.assertFalse(row["z_done"])
                self.assertTrue(c_started.is_set())
                pauses = [c.args[0] for c in clock.sleep.call_args_list]
                self.assertCountEqual(pauses, [0.0008, 0.0003, 0.0032] + [0.0002] * (row["checks"] - 1))

    def test_join_waits_only_after_the_read(self):
        log = Mock()
        with patch.object(lab, "time", log):
            lab._work(Barrier(1), 3, log.read, log.x)
        self.assertEqual(log.mock_calls, [call.sleep(0.0003), call.read(),
                                          call.x.result(timeout=lab._TIMEOUT)])

    def test_no_release_on_incomplete_or_failed_event(self):
        job = Future()
        event = lab._Event(job)
        self.assertFalse(event.query())
        job.set_exception(RuntimeError("reader failed"))
        with self.assertRaisesRegex(RuntimeError, "reader failed"):
            event.query()
        with patch.object(lab, "_read", side_effect=RuntimeError("no data")), \
                patch.object(lab.PagePool, "finish") as finish:
            for method in ("all", "direct", "join", "poll"):
                with self.assertRaisesRegex(RuntimeError, "no data"):
                    self.bench.trial(method, 0, 100)
            finish.assert_not_called()

    def test_poll_timeout_never_releases_or_overwrites(self):
        clock = Mock(wraps=time)
        clock.monotonic.side_effect = (100, 100 + lab._TIMEOUT)
        with patch.object(lab, "time", clock), patch.object(lab._Event, "query", return_value=False), \
                patch.object(lab.PagePool, "finish") as finish:
            with self.assertRaises(TimeoutError):
                self.bench.trial("poll", 0, 1)
            finish.assert_not_called()
            clock.sleep.assert_any_call(0.000001)
        self.bench.trial("direct", 0, 1)

    def test_interrupted_submission_unblocks_the_partial_group(self):
        submit = self.bench._workers.submit
        pending = []

        def fail_second(*args):
            if pending:
                raise RuntimeError("submission interrupted")
            pending.append(submit(*args))
            return pending[0]

        with patch.object(self.bench._workers, "submit", fail_second), \
                patch.object(lab.PagePool, "finish") as finish:
            with self.assertRaisesRegex(RuntimeError, "submission interrupted"):
                self.bench.trial("join", 32, 200)
            self.assertTrue(pending[0].done())
            finish.assert_not_called()
        self.bench.trial("join", 32, 200)

    def test_bad_values_and_invalid_configuration(self):
        for args in (("other", 0, 1), ("direct", True, 200), ("poll", 31, 200),
                     ("poll", 0, True), ("poll", 32, 0), ("poll", 0, 10001)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.bench.trial(*args)
        with patch.object(lab, "_read", return_value=[1, 2, 7]):
            with self.assertRaisesRegex(RuntimeError, "读取结果"):
                self.bench.trial("all", 0, 10000)


if __name__ == "__main__":
    unittest.main()
