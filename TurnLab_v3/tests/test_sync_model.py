from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest

from turnlab import sync_model


class TestSyncModel(unittest.TestCase):
    def test_default_hand_calculation(self):
        rows = sync_model.schedule()
        self.assertEqual(tuple(rows), ("all", "direct", "join", "poll"))
        self.assertEqual(rows, {
            "all": dict(release=12, reuse=14, drain=14, checks=[]),
            "direct": dict(release=8, reuse=10, drain=12, checks=[]),
            "join": dict(release=8, reuse=10, drain=12, checks=[]),
            "poll": dict(release=9, reuse=11, drain=12, checks=[0, 3, 6, 9]),
        })

    def test_first_check_can_be_at_zero_or_after_both_reads(self):
        rows = sync_model.schedule(1, 1, 1, 1, 1, 0)
        self.assertEqual(rows["poll"], dict(release=1, reuse=2, drain=2, checks=[0, 1]))
        rows = sync_model.schedule(1, 3, 1, 2, 16, 15)
        self.assertEqual(rows["poll"], dict(release=15, reuse=17, drain=17, checks=[15]))

    def test_finish_before_query_on_the_same_tick(self):
        rows = sync_model.schedule(3, 8, 8, 1, 3, 2)
        self.assertEqual(rows["poll"], dict(release=8, reuse=9, drain=9, checks=[2, 5, 8]))
        for method in ("all", "direct", "join"):
            self.assertEqual(rows[method], dict(release=8, reuse=9, drain=9, checks=[]))

    def test_largest_delay_and_latest_possible_finish(self):
        rows = sync_model.schedule(16, 16, 16, 16, 16, 15)
        self.assertEqual(rows["poll"], dict(release=31, reuse=47, drain=47, checks=[15, 31]))
        self.assertEqual(rows["direct"]["drain"], 32)
        rows = sync_model.schedule(16, 16, 16, 16, 1, 0)
        self.assertEqual(rows["poll"]["checks"], list(range(17)))

    def test_every_delay_from_zero_to_period_minus_one_is_attainable(self):
        for period in range(1, 17):
            delays = {sync_model.schedule(period=period, phase=p)["poll"]["release"] - 8
                      for p in range(period)}
            self.assertEqual(delays, set(range(period)))

    def test_unrelated_work_hides_none_part_or_all_of_a_late_release(self):
        # 两次读取在 8 都已完成。下次查询在 12，C 的结束时刻由 10 移到 14。
        for z, extra in ((1, 4), (10, 4), (12, 2), (14, 0), (16, 0)):
            rows = sync_model.schedule(z=z, period=6)
            direct, poll = rows["direct"], rows["poll"]
            self.assertEqual(poll["release"] - direct["release"], 4)
            self.assertEqual(poll["drain"] - direct["drain"], extra)
            self.assertEqual(rows["join"], direct)

    def test_all_can_release_before_or_after_poll(self):
        # 只改 Z 的用时，在 9 处出现两种方法的分界。
        for z, gap in ((1, -1), (9, 0), (12, 3)):
            rows = sync_model.schedule(z=z)
            self.assertEqual(rows["all"]["release"] - rows["poll"]["release"], gap)
            self.assertEqual(rows["direct"]["release"], 8)

    def test_reject_invalid_durations_and_phase(self):
        for name in ("x", "y", "z", "c", "period", "phase"):
            for value in (True, False, None, 1.0, "1", -1, 17, []):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    sync_model.schedule(**{name: value})
            if name != "phase":
                with self.assertRaises(ValueError):
                    sync_model.schedule(**{name: 0})
        for period in (1, 3, 16):
            with self.assertRaises(ValueError):
                sync_model.schedule(period=period, phase=period)

    def test_cli_table_json_and_independent_check(self):
        with redirect_stdout(io.StringIO()) as output:
            sync_model.main([])
        self.assertIn("0、3、6、9", output.getvalue())
        with redirect_stdout(io.StringIO()) as output:
            sync_model.main("--json --x 1 --y 9 --z 10 --c 3 --period 4 --phase 2".split())
        self.assertEqual(json.loads(output.getvalue()), sync_model.schedule(1, 9, 10, 3, 4, 2))
        with redirect_stdout(io.StringIO()) as output:
            sync_model.main(["--verify"])
        self.assertIn("6528", output.getvalue())

    def test_invalid_options_fail_before_printing_a_schedule(self):
        for args in ("--phase 3", "--x 0", "--period 2.5", "--verify --json", "--verify --x 8"):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()) as out:
                with self.assertRaises(SystemExit) as err:
                    sync_model.main(args.split())
                self.assertEqual(err.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
