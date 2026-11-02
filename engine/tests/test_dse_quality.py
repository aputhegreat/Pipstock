"""DSE price sanity checks: a move beyond the daily circuit limit is flagged and gets no price
alert; a feed where a quarter of the market does that at once is refused."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipstock import alerts  # noqa: E402
from pipstock.analytics import dse_quality as q  # noqa: E402


def feed(n, bad=0, hand=False):
    rows = {f"C{i}": {"close": 110.0 if i < bad else 104.0, "ycp": 100.0} for i in range(n)}
    rows["C0"]["close"] = 150.0 if bad else rows["C0"]["close"]
    if hand:
        rows["C0"]["date"] = "2026-11-02"
    return rows


class Quality(unittest.TestCase):
    def test_flags_one_outlier(self):
        rows = feed(60, bad=1)
        st = q.check(rows)
        self.assertEqual((st["judged"], st["outside_daily_limit"], st["codes"]), (60, 1, ["C0"]))
        self.assertEqual(rows["C0"]["price_check"], "outside_daily_limit")
        self.assertNotIn("price_check", rows["C1"])

    def test_limit_moves_pass(self):
        rows = {"A": {"close": 110.0, "ycp": 100.0}, "B": {"close": 90.0, "ycp": 100.0}}   # exactly 10%: allowed
        q.check(rows)
        self.assertFalse(any("price_check" in r for r in rows.values()))

    def test_hand_entries_trusted(self):
        rows = feed(60, bad=1, hand=True)
        self.assertEqual(q.check(rows)["outside_daily_limit"], 0)

    def test_broken_feed_refused(self):
        rows = {f"C{i}": {"close": 200.0 if i < 20 else 101.0, "ycp": 100.0} for i in range(60)}
        with self.assertRaises(q.FeedSuspect):
            q.check(rows)
        q.check({f"C{i}": {"close": 200.0, "ycp": 100.0} for i in range(10)})   # too few rows to judge: only flags

    def test_no_alert_on_unverified_price(self):
        dse = {"companies": {"GP": {"price": 400.0, "change_pct": 70.0, "price_check": "outside_daily_limit"}, "BATBC": {"price": 300.0, "change_pct": 1.0}}}
        qs = alerts.quotes(dse, {}, {})
        self.assertNotIn("GP", qs)
        self.assertIn("BATBC", qs)


if __name__ == "__main__":
    unittest.main()
