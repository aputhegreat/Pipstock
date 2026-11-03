"""Gold and forex: the second source (Alpha Vantage) is refreshed a few times a day, so it is
checked against the main source's own 1-hour bar for the same moment instead of being skipped."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipstock.analytics import crosscheck as cc  # noqa: E402

NOW = 1_800_000_000
BARS = [{"t": NOW - 8 * 3600 + i * 3600, "o": 3900 + i, "h": 3905 + i, "l": 3895 + i, "c": 3901 + i} for i in range(8)]


def run(other_price, other_age_h=6.5):
    a = {"price": 3964.8, "ts": NOW - 60, "source": "Twelve Data"}
    b = {"price": other_price, "ts": NOW - int(other_age_h * 3600), "source": "Alpha Vantage"}
    res = cc.verify("xauusd", a, b, now=NOW)
    return cc.verify_at_time(res, "xauusd", b, BARS)


class AtTime(unittest.TestCase):
    def test_agrees_inside_that_hours_range(self):
        r = run(3897.5)   # the bar 6.5 h ago spans 3896.0-3906.0
        self.assertEqual(r["status"], "Verified")
        self.assertIn("Alpha Vantage agreed at", r["note"])
        self.assertEqual(r["price"], 3964.8)          # the price shown is still the fresh one

    def test_disagreement_is_a_mismatch(self):
        r = run(3950.0)
        self.assertEqual(r["status"], "Mismatch")
        self.assertIn("outside that hour's range", r["note"])

    def test_no_bar_for_that_time_stays_single_source(self):
        r = run(3900.0, other_age_h=30)
        self.assertEqual(r["status"], "Single-source")

    def test_fresh_pairs_unchanged(self):
        a = {"price": 3964.8, "ts": NOW - 60, "source": "Twelve Data"}
        b = {"price": 3964.9, "ts": NOW - 30, "source": "Alpha Vantage"}
        r = cc.verify_at_time(cc.verify("xauusd", a, b, now=NOW), "xauusd", b, BARS)
        self.assertEqual(r["status"], "Verified")
        self.assertNotIn("checked_at", r)


if __name__ == "__main__":
    unittest.main()
