"""The deck's clock key: 24-hour and 12-hour time.
    python3 -m unittest discover -s tests
"""
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import amx_system  # noqa: E402


def at(hour, minute):
    return time.struct_time((2026, 1, 2, hour, minute, 0, 4, 2, 0))


class ClockText(unittest.TestCase):
    def test_24_hour_is_the_default(self):
        for fmt in (None, "24", "junk"):
            self.assertEqual(amx_system.clock_text(fmt, at(18, 5)), "18:05")
            self.assertEqual(amx_system.clock_text(fmt, at(0, 0)), "00:00")

    def test_12_hour(self):
        for hour, text in ((0, "12:05 AM"), (6, "6:05 AM"), (12, "12:05 PM"), (18, "6:05 PM"), (23, "11:05 PM")):
            self.assertEqual(amx_system.clock_text("12", at(hour, 5)), text)

    def test_now(self):
        self.assertRegex(amx_system.clock_text("12"), r"^(1[0-2]|[1-9]):[0-5][0-9] [AP]M$")


if __name__ == "__main__":
    unittest.main()
