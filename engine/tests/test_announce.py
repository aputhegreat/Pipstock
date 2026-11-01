"""Plain-language summaries of DSE notices: numbers are copied exactly, unknown notices get none."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipstock.nlg.announce import summarise  # noqa: E402


class Summaries(unittest.TestCase):
    def test_results(self):
        r = summarise("Q3 Financials", "(Q3 Un-audited): EPS was Tk. (0.36) for January-March 2026 as against Tk. (2.40) for January-March 2025; "
                      "EPS was Tk. (4.31) for July 2025-March 2026 as against Tk. (7.63) for July 2024-March 2025. NOCFPS was Tk. 3.13 for July 2025-March 2026")
        self.assertIn("(EPS) −Tk 4.31 (a loss) for July 2025-March 2026, against −Tk 7.63", r["en"])
        self.assertIn("smaller loss", r["en"])
        self.assertIn("৳৩.১৩", r["bn"])
        r = summarise("Q1 Financials", "(Q1 Un-audited): EPS was Tk. 1.50 for July-September 2026 as against Tk. 1.00 (restated) for July-September 2025.")
        self.assertIn("up 50%", r["en"])
        r = summarise("Q2 Financials", "(Q2 Un-audited): EPS was Tk. 0.20 for October-December 2025 as against Tk. (0.10) for October-December 2024.")
        self.assertIn("back to profit", r["en"])

    def test_dividend(self):
        r = summarise("GP: Dividend Declaration", "The Board of Directors has recommended 125% final cash dividend for the year ended December 31, 2025. "
                      "Date of AGM: 20.04.2026, Time: 10:30 AM. Record Date: 12.03.2026. The Company has also reported EPS of Tk. 21.90")
        self.assertIn("125% cash (of face value)", r["en"])
        self.assertIn("Record date 12 Mar 2026: hold the shares", r["en"])
        self.assertIn("AGM 20 Apr 2026", r["en"])
        r = summarise("Dividend Declaration", "The Board of Directors has recommended No Dividend for the year ended June 30, 2025. Record Date: 17.11.2025.")
        self.assertTrue(r["en"].startswith("No dividend"))
        self.assertNotIn("hold the shares", r["en"])
        r = summarise("Dividend Declaration", "The Board has recommended 10% cash and 5% stock dividend for the year ended June 30, 2026.")
        self.assertIn("10% cash", r["en"])
        self.assertIn("5% stock", r["en"])

    def test_other_kinds(self):
        r = summarise("Board Meeting schedule under LR 16(1)", "a meeting of the Board of Directors will be held on April 28, 2026 at 5:00 pm to consider, among others, Un-Audited Financial Statements for the Third Quarter")
        self.assertEqual(r["en"], "Board meeting on 28 Apr 2026 at 5:00 PM to approve the third-quarter (Q3) results.")
        self.assertIn("২৮ এপ্রিল ২০২৬", r["bn"])
        r = summarise("Suspension for Record Date", "Trading of the shares of the company will remain suspended on the record date, i.e., 27.05.2025.")
        self.assertIn("27 May 2025", r["en"])
        r = summarise("Category Change", "The Company has been placed in 'Z' category from existing 'A' category with effect from today i.e., May 03, 2026 as the company has failed to declare any dividend")
        self.assertIn("Moved from A to Z category from 3 May 2026 because it paid no dividend", r["en"])
        self.assertTrue(r["warn"])
        r = summarise("Emphasis of Matter", 'The auditor has given the "Material Uncertainty Related to Going Concern" and "Emphasis of Matter" paragraph')
        self.assertIn("going concern", r["en"])
        r = summarise("Credit Rating Result", 'Credit Rating Information and Services Limited (CRISL) has assigned rating of the Company as "A-" in the long term and "ST-4" in the short term along with a Stable outlook')
        self.assertEqual(r["en"], "Credit rating by CRISL: A- long term, ST-4 short term, stable outlook.")

    def test_unknown_and_junk(self):
        self.assertIsNone(summarise("Appointment of Company Secretary", "The Board appointed Mr. X."))
        self.assertIsNone(summarise("Q3 Financials", "As per life revenue account of the company for July to September, 2026, deficit was BDT 34.58 million"))
        self.assertIsNone(summarise(None, None))
        self.assertIsNone(summarise("Dividend Declaration", None))
        self.assertIsNone(summarise("Board Meeting schedule", "will be held on someday"))


if __name__ == "__main__":
    unittest.main()
