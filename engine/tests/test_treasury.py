"""Treasury auctions from Bangladesh Bank: the saved real page is read exactly; a changed or junk
page fails instead of guessing; history keeps earlier auctions between runs."""

import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PIPSTOCK_OFFLINE"] = "1"

from pipstock import pipeline, store  # noqa: E402
from pipstock.http import FetchError  # noqa: E402
from pipstock.sources import bb_treasury  # noqa: E402
from test_robustness import Sandbox  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "bb_treasury.html")


class Parse(unittest.TestCase):
    def setUp(self):
        with open(FIX, encoding="utf-8") as f:
            self.page = f.read()

    def test_real_page(self):
        r = bb_treasury.parse(self.page, today=date(2026, 11, 5))
        a = {(x["kind"], x["days"]): x for x in r["auctions"]}
        self.assertEqual(len(r["auctions"]), 10)
        self.assertEqual((a[("bill", 91)]["d"], a[("bill", 91)]["cutoff"], a[("bill", 91)]["accepted_cr"]), ("2026-11-02", 8.3695, 3000.0))
        self.assertEqual(a[("bill", 364)]["cutoff"], 8.6)
        self.assertEqual((a[("bill", 14)]["d"], a[("bill", 14)]["isin"]), ("2026-10-29", "BD0901418261"))
        self.assertEqual((a[("frt", 1095)]["cutoff"], a[("frt", 1095)]["standard"]), (9.1894, 9.33))
        self.assertEqual(a[("bond", 730)]["name"], "10yr T.Bond")      # a 10-year bond re-issued with 2 years left
        self.assertEqual([x["kind"] for x in r["auctions"][:4]], ["bill"] * 4)
        self.assertEqual(r["curve_date"], "2026-11-04")
        self.assertEqual([(c["tenor"], c["yield"]) for c in r["curve"]], [(2, 8.55), (5, 8.46), (10, 9.26), (15, 9.38), (20, 9.38)])

    def test_bad_rows_dropped_and_changed_page_fails(self):
        bad = self.page.replace("8.3695</td>", "83.695</td>", 1).replace("02/11/2026", "31/02/2026", 1)
        r = bb_treasury.parse(bad, today=date(2026, 11, 5))
        self.assertNotIn(91, [x["days"] for x in r["auctions"] if x["kind"] == "bill"])
        with self.assertRaises(FetchError):
            bb_treasury.parse("<html><table><tr><td>nothing</td></tr></table></html>", today=date(2026, 11, 5))
        with self.assertRaises(FetchError):   # dates far from today are not believed
            bb_treasury.parse(self.page, today=date(2030, 1, 1))


class Job(unittest.TestCase):
    def test_history_kept_between_runs(self):
        with Sandbox() as sb:
            sb.write("treasury", {"history": [{"d": "2026-08-03", "isin": "BD0909100000", "name": "91 days T.Bill", "kind": "bill", "days": 91, "cutoff": 9.9},
                                              {"d": "bad"}, "junk"]})
            orig = pipeline._ok
            pipeline._ok = lambda *a, **k: None
            try:
                out = pipeline.job_treasury(today=date(2026, 11, 5))
            finally:
                pipeline._ok = orig
            saved = store.read("treasury")
        self.assertEqual(saved["history"][0]["d"], "2026-08-03")
        self.assertEqual(len(saved["history"]), 11)
        self.assertTrue(all(isinstance(h["cutoff"], float) for h in saved["history"]))
        self.assertEqual(out["source_url"], bb_treasury.URL)


if __name__ == "__main__":
    unittest.main()
