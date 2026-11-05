"""US daily change: measured against the previous close of the price that is published, not
between two older daily bars (the audit found Thursday's price next to Wednesday's change)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pipstock.analytics import us_company  # noqa: E402

F = {"eps": [], "dps": [], "revenue": [], "net_income": []}


def bars(closes, t0=1_790_000_000):
    return [{"t": t0 + i * 86400, "o": c, "h": c, "l": c, "c": c, "v": 1} for i, c in enumerate(closes)]


class Change(unittest.TestCase):
    def test_quote_previous_close_wins(self):
        c = bars([100.0] * 70 + [200.0, 190.0])          # last bar: Wednesday 190 (Tuesday 200)
        out = us_company.analyse("X", 173.73, F, c, prev_close=190.0, quote_ts=c[-1]["t"] + 86400)
        self.assertEqual(out["chg_1d"], -8.56)            # Thursday's price against Wednesday's close

    def test_newer_quote_without_prev_close_uses_last_bar(self):
        c = bars([100.0] * 70 + [200.0, 190.0])
        self.assertEqual(us_company.analyse("X", 171.0, F, c, quote_ts=c[-1]["t"] + 86400)["chg_1d"], -10.0)

    def test_same_session_uses_bar_before(self):
        c = bars([100.0] * 70 + [200.0, 190.0])
        self.assertEqual(us_company.analyse("X", 190.0, F, c, quote_ts=c[-1]["t"] + 3600)["chg_1d"], -5.0)


if __name__ == "__main__":
    unittest.main()


class Exposure(unittest.TestCase):
    def test_sentence_true_for_each_plan(self):
        from pipstock.analytics import exposure
        mixed = exposure.net_legs([{"key": "xauusd", "direction": "BUY"}, {"key": "eurusd", "direction": "BUY"},
                                   {"key": "usdjpy", "direction": "BUY"}])
        self.assertNotIn("all gain", mixed["summary"])
        self.assertIn("1 gains if the dollar strengthens, 2 if it weakens", mixed["summary"])
        same = exposure.net_legs([{"key": "xauusd", "direction": "BUY"}, {"key": "eurusd", "direction": "BUY"}])
        self.assertIn("they all gain if the dollar weakens", same["summary"])
