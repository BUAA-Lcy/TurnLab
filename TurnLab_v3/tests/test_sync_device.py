"""用可控的事件检查主机的等待条件。设备读数由实际运行的 DeviceBench 校验。"""
from contextlib import nullcontext
from threading import Lock
import unittest
from unittest.mock import Mock, call, patch

from turnlab import sync_device as lab


class SyncDeviceTests(unittest.TestCase):
    def setUp(self):
        self.pool = lab.PagePool(1, 1)
        self.pool.ensure('A', 1)
        self.queue = lab.CompletionQueue(self.pool)
        self.token = self.queue.register('A')
        self.pool.drop('A')
        self.log = Mock()
        self.log.e.query.return_value = self.log.f.query.return_value = True

    def release(self, method):
        events = (self.log.f,) if method == 'join' else (self.log.e, self.log.f)
        self.queue.seal(self.token, events)
        return lab._release(method, self.log.device, self.queue, self.token,
                            self.log.e, self.log.f, 200)

    def test_global_barrier_then_one_poll(self):
        self.assertEqual(self.release('all'), 1)
        self.assertEqual(self.log.mock_calls,
                         [call.device.synchronize(), call.e.query(), call.f.query()])
        self.assertEqual(self.pool.free, 1)

    def test_direct_waits_for_both(self):
        self.assertEqual(self.release('direct'), 1)
        self.assertEqual(self.log.mock_calls, [call.e.synchronize(), call.f.synchronize(),
                                              call.e.query(), call.f.query()])

    def test_join_waits_for_f_only(self):
        self.assertEqual(self.release('join'), 1)
        self.assertEqual(self.log.mock_calls, [call.f.synchronize(), call.f.query()])

    @patch.object(lab.time, 'sleep')
    def test_poll_queries_every_event_and_sleeps_only_after_failure(self, sleep):
        self.log.e.query.side_effect = [False, True, True]
        self.log.f.query.side_effect = [False, False, True]
        self.assertEqual(self.release('poll'), 3)
        self.assertEqual(self.log.mock_calls, [call.e.query(), call.f.query()] * 3)
        self.assertEqual(sleep.call_args_list, [call(0.0002)] * 2)
        self.assertEqual(self.queue.pending, 0)
        self.assertEqual(self.pool.free, 1)

    @patch.object(lab.time, 'perf_counter_ns', side_effect=[0, 15_000_000_000])
    @patch.object(lab.time, 'sleep')
    def test_timeout_preserves_the_lease(self, sleep, clock):
        self.log.e.query.side_effect = [False, True]
        with self.assertRaises(TimeoutError):
            self.release('poll')
        self.assertEqual(self.log.e.query.call_count, 1)
        self.assertEqual((self.pool.free, self.queue.pending), (0, 1))
        with self.assertRaises(MemoryError):
            self.pool.ensure('C', 1)

    def test_missing_completion_after_barrier_is_an_error(self):
        self.log.f.query.return_value = False
        with self.assertRaises(RuntimeError):
            self.release('all')
        self.assertEqual((self.pool.free, self.queue.pending), (0, 1))

    def test_invalid_conditions_never_submit_and_failure_drains(self):
        with self.assertRaises(ValueError):
            lab.DeviceBench('cpu')
        bench = lab.DeviceBench.__new__(lab.DeviceBench)
        bench._backend, bench._torch, bench._lock = Mock(), Mock(), Lock()
        bench.cuda_version = None
        bench._torch.inference_mode.return_value = nullcontext()
        bench._trial = Mock(side_effect=RuntimeError('submission failed'))
        for args in [('bad', 0, 1), ('all', 31, 1), ('join', False, 1), ('poll', 32, 0),
                     ('direct', 0, 10001), ('poll', 0, True), ('poll', 0, 200.0)]:
            with self.assertRaises(ValueError):
                bench.trial(*args)
        bench._trial.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, 'submission failed'):
            bench.trial('join', 32, 200)
        bench._backend.synchronize.assert_called_once_with()
        self.assertFalse(bench._lock.locked())


if __name__ == '__main__':
    unittest.main()
