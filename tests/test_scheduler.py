from __future__ import annotations

import unittest
from datetime import datetime, time, timezone

from aiagent_hotspot.cli import build_parser
from aiagent_hotspot.scheduler import next_run_time
from aiagent_hotspot.timeutil import BEIJING_TZ


class NextRunTests(unittest.TestCase):
    def test_before_run_time_same_day(self) -> None:
        now = datetime(2026, 12, 25, 10, 59, 59, tzinfo=BEIJING_TZ)
        result = next_run_time(now, time(11, 0))
        self.assertEqual(result, datetime(2026, 12, 25, 11, 0, tzinfo=BEIJING_TZ))

    def test_exactly_at_run_time_moves_to_next_day(self) -> None:
        now = datetime(2026, 12, 25, 11, 0, 0, tzinfo=BEIJING_TZ)
        result = next_run_time(now, time(11, 0))
        self.assertEqual(result, datetime(2026, 12, 26, 11, 0, tzinfo=BEIJING_TZ))

    def test_after_run_time_moves_to_next_day(self) -> None:
        now = datetime(2026, 12, 25, 11, 0, 1, tzinfo=BEIJING_TZ)
        result = next_run_time(now, time(11, 0))
        self.assertEqual(result, datetime(2026, 12, 26, 11, 0, tzinfo=BEIJING_TZ))

    def test_utc_input_is_converted_to_beijing(self) -> None:
        # 2026-12-25 02:30 UTC == 10:30 北京时间，仍应命中当天 11:00。
        now = datetime(2026, 12, 25, 2, 30, 0, tzinfo=timezone.utc)
        result = next_run_time(now, time(11, 0))
        self.assertEqual(result, datetime(2026, 12, 25, 11, 0, tzinfo=BEIJING_TZ))
        self.assertEqual(result.utcoffset().total_seconds(), 8 * 3600)

    def test_naive_datetime_treated_as_beijing(self) -> None:
        now = datetime(2026, 12, 25, 10, 0, 0)
        result = next_run_time(now, time(11, 0))
        self.assertEqual(result, datetime(2026, 12, 25, 11, 0, tzinfo=BEIJING_TZ))

    def test_month_and_year_rollover(self) -> None:
        now = datetime(2026, 12, 31, 12, 0, tzinfo=BEIJING_TZ)
        result = next_run_time(now, time(11, 0))
        self.assertEqual(result, datetime(2027, 1, 1, 11, 0, tzinfo=BEIJING_TZ))


class CliParserTests(unittest.TestCase):
    def test_run_dry_run(self) -> None:
        args = build_parser().parse_args(["run", "--dry-run"])
        self.assertEqual(args.command, "run")
        self.assertTrue(args.dry_run)

    def test_schedule_defaults_to_live_push(self) -> None:
        args = build_parser().parse_args(["schedule"])
        self.assertEqual(args.command, "schedule")
        self.assertFalse(args.dry_run)


if __name__ == "__main__":
    unittest.main()
