"""BAJUS gold price picked from news: only checked, newer, plausible prices are used."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PIPSTOCK_OFFLINE"] = "1"

from pipstock.sources import fx_bdt  # noqa: E402

BASE = {"bajus_per_bhori": {"22K": 217592, "21K": 207794}}


class GoldNews(unittest.TestCase):
    def test_finds_latest_valid(self):
        st = [{"title": "Gold prices drop again, 22-carat gold now Tk217,592", "summary": "Bajus set the price per bhori", "ts": 100, "source": "Bangladesh Post", "link": "https://x/1"},
              {"title": "Gold price rises by Tk 1,866 per bhori", "summary": "BAJUS: 22-carat gold will sell at Tk 219,458 per bhori and 21-carat at Tk 209,476 from Monday.", "ts": 200, "source": "Daily Star", "link": "https://x/2"},
              {"title": "Gold ETF flows", "summary": "Investors bought 22 tonnes", "ts": 300}]
        r = fx_bdt.gold_from_news(st, BASE, world22=165000)
        self.assertEqual(r["per_bhori"]["22K"], 219458)
        self.assertEqual(r["per_bhori"]["21K"], 209476)
        self.assertEqual((r["source"], r["url"]), ("Daily Star", "https://x/2"))

    def test_rejects_implausible(self):
        st = [{"title": "Gold per bhori: 22 carat Tk 21,7592", "ts": 20},                 # garbled number
              {"title": "BAJUS cuts gold: 22-carat now Tk 150,000 per bhori", "ts": 30}]  # 31% jump
        r = fx_bdt.gold_from_news(st, BASE, world22=165000)
        self.assertIsNone(r)
        self.assertIsNone(fx_bdt.gold_from_news([{"title": "22-carat gold Tk 219,000 per bhori", "ts": 5}], BASE, world22=50000))  # far from world price
        self.assertIsNone(fx_bdt.gold_from_news(None, BASE))

    def test_indian_grouping(self):
        r = fx_bdt.gold_from_news([{"title": "BAJUS raises gold price", "summary": "22-carat gold will cost Tk 2,19,458 per bhori", "ts": 9}], BASE, world22=165000)
        self.assertEqual(r["per_bhori"]["22K"], 219458)


if __name__ == "__main__":
    unittest.main()
