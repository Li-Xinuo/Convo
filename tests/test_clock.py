"""clock.py 的测试：时区推导 + 本地时间格式化。"""

import re
import unittest
from datetime import datetime, timezone

import clock


class TestClock(unittest.TestCase):
    def test_local_tz_recorded(self):
        self.assertIsInstance(clock.LOCAL_TZ, timezone)

    def test_now_local_str_format(self):
        s = clock.now_local_str()
        self.assertRegex(s, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

    def test_fmt_local_format(self):
        utc_dt = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        self.assertRegex(clock.fmt_local(utc_dt), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

    def test_fmt_local_naive_treated_as_utc(self):
        naive = datetime(2026, 1, 1, 0, 0, 0)
        self.assertRegex(clock.fmt_local(naive), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()
