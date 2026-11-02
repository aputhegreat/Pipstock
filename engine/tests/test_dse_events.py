"""DSE dividend news -> calendar dates: split news, date formats, interim "rate of", no dividend,
repeated news, and the window of dates kept. Same cases as the Dividend income page test."""

import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipstock.analytics import dse_events as de  # noqa: E402

T = date(2026, 11, 2)


def d(n):
    return (T + timedelta(days=n)).strftime("%d.%m.%Y")


def nm(n):
    return (T + timedelta(days=n)).strftime("%d %b %Y")


EV = {"dividend": [
    {"date": nm(-5), "title": "Dividend Declaration", "body": f"Venue: Digital Platform. Record Date: {d(12)}. (cont.)"},
    {"date": nm(-5), "title": "Dividend Declaration", "body": f"The Board of Directors has recommended 35% Cash and 10% Stock Dividend for the year ended June 30, 2026. Date of AGM: {d(40)}, Time: 11:00 AM,"},
    {"date": nm(-5), "title": "Dividend Declaration (Additional Information)", "body": "The Board of Directors has recommended 35% Cash and 10% Stock Dividend from its retained earnings."},
    {"date": nm(-60), "title": "Interim Dividend Disbursement", "body": "The Company has disbursed the Interim Cash Dividend."},
    {"date": nm(-100), "title": "Declaration of Interim Dividend", "body": "The Board of Directors of the company has declared Interim Cash Dividend for the year 2026 at the rate of 50% of the paid-up capital."},
    "junk", {"date": "bad", "title": "Dividend Declaration", "body": "recommended 5% Cash"}]}


class Events(unittest.TestCase):
    def test_dates(self):
        want = date(2026, 11, 15)
        for s in ("15.11.2026", "15-Nov-2026", "November 15, 2026", "15 November 2026", "15th Nov, 2026", "Nov. 15 2026"):
            self.assertEqual(de.parse_date(s), want, s)
        self.assertIsNone(de.parse_date("31.02.2026"))
        self.assertIsNone(de.parse_date("Will be notified later"))

    def test_declarations(self):
        ds = de.declarations(EV)
        self.assertEqual(len(ds), 2)
        self.assertEqual((ds[0]["cash"], ds[0]["stock"], ds[0]["record"], ds[0]["agm"]), (35, 10, T + timedelta(12), T + timedelta(40)))
        self.assertEqual((ds[1]["cash"], ds[1]["interim"]), (50, True))
        none = de.declarations({"dividend": [{"date": nm(-3), "title": "Dividend Declaration", "body": f"The Board of Directors has recommended No Dividend for the year ended June 30, 2026. Date of AGM: {d(30)}. Record Date: {d(10)}."}]})
        self.assertTrue(none[0]["none"])

    def test_calendar(self):
        c = de.calendar("TEST", EV, T)
        kinds = sorted((x["k"], x["d"]) for x in c)
        self.assertEqual(kinds, [("agm", (T + timedelta(40)).isoformat()), ("div", (T - timedelta(5)).isoformat()), ("record", (T + timedelta(12)).isoformat())])
        self.assertTrue(all(x["real"] == 1 and x["m"] == "dse" and x["sym"] == "TEST" for x in c))
        self.assertIn("35% cash + 10% stock", next(x for x in c if x["k"] == "record")["ev"])
        self.assertEqual(de.calendar("X", {"dividend": "nope"}, T), [])
        self.assertEqual(de.calendar("X", None, T), [])


if __name__ == "__main__":
    unittest.main()
