"""Telegram alerts: rule parsing, firing once, and never leaking the token or levels."""

import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PIPSTOCK_OFFLINE"] = "1"

from pipstock import alerts, store  # noqa: E402
from test_robustness import Sandbox  # noqa: E402

DSE = {"companies": {"GP": {"price": 251.0, "change_pct": 6.2}, "BATBC": {"price": 300, "change_pct": -1}}}
AN = {"instruments": {"xauusd": {"label": "XAUUSD", "price": 3790.5, "change_pct": -0.4}}}
US = {"companies": {"AAPL": {"price": 344.6, "chg_1d": -1.2}}}


class Rules(unittest.TestCase):
    def test_parse_and_drop_bad(self):
        r = alerts.load_rules(json.dumps([{"sym": "gp", "above": "250", "news": True}, {"sym": "X"}, "junk", {"above": 3},
                                          {"sym": "BATBC", "below": -5, "move": "abc"}, {"sym": "AAPL", "move": 2}]))
        self.assertEqual([x["sym"] for x in r], ["GP", "AAPL"])
        self.assertEqual(r[0]["above"], 250.0)
        self.assertEqual(alerts.load_rules(json.dumps({"alerts": [{"sym": "GP", "below": 1}]}))[0]["below"], 1.0)

    def test_not_json(self):
        with self.assertRaises(ValueError):
            alerts.load_rules("{not json")


class Evaluate(unittest.TestCase):
    def test_conditions(self):
        q = alerts.quotes(DSE, AN, US)
        now = time.time()
        stories = [{"title": "GP declares dividend", "link": "https://dse.com.bd/x", "companies": ["GP"], "ts": now - 3600},
                   {"title": "old GP story", "companies": ["GP"], "ts": now - 5 * 86400}]
        rules = alerts.load_rules(json.dumps([{"sym": "GP", "above": 250, "below": 200, "move": 5, "news": True},
                                              {"sym": "XAUUSD", "below": 3800}, {"sym": "AAPL", "above": 400}, {"sym": "NOPE", "above": 1}]))
        msgs, keys = alerts.evaluate(rules, q, stories, "2026-11-01", {}, now)
        txt = "\n".join(msgs)
        self.assertEqual(len(msgs), 4, txt)
        self.assertIn("GP is at Tk 251.00", txt)
        self.assertIn("+6.20%", txt)
        self.assertIn("GP declares dividend https://dse.com.bd/x", txt)
        self.assertIn("XAUUSD is at 3,790.5", txt)
        self.assertNotIn("old GP story", txt)
        again, _ = alerts.evaluate(rules, q, stories, "2026-11-01", {k: "2026-11-01" for k in keys}, now)
        self.assertEqual(again, [])
        nextday, _ = alerts.evaluate(rules, q, stories, "2026-11-02", {k: "2026-11-01" for k in keys}, now)
        self.assertEqual(len(nextday), 3)  # price and move again; the same story does not repeat


class Run(unittest.TestCase):
    def setUp(self):
        self.env = {k: os.environ.get(k) for k in ("PIPSTOCK_ALERTS", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "PIPSTOCK_OFFLINE")}

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_send_once_and_state_has_no_levels(self):
        os.environ["PIPSTOCK_ALERTS"] = json.dumps([{"sym": "GP", "above": 250}])
        os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"] = "123:secret", "42"
        os.environ.pop("PIPSTOCK_OFFLINE")
        sent = []
        with Sandbox():
            st = alerts.run(stories=[], dse=DSE, analysis={}, us={}, sender=lambda t, c, m: sent.append(m) or True)
            self.assertEqual((st["fired"], st["sent"]), (1, 1))
            st2 = alerts.run(stories=[], dse=DSE, analysis={}, us={}, sender=lambda t, c, m: sent.append(m) or True)
            self.assertEqual(st2["fired"], 0)
            raw = json.dumps(store.read("alerts_state"))
        self.assertEqual(len(sent), 1)
        self.assertNotIn("250", raw)
        self.assertNotIn("GP", raw)

    def test_failed_send_hides_token_and_retries(self):
        os.environ["PIPSTOCK_ALERTS"] = json.dumps([{"sym": "GP", "above": 250}])
        os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"] = "123:secret", "42"
        os.environ.pop("PIPSTOCK_OFFLINE")

        def boom(t, c, m):
            raise OSError(f"bad url https://api.telegram.org/bot{t}/sendMessage")
        with Sandbox():
            with self.assertRaises(RuntimeError) as cm:
                alerts.run(stories=[], dse=DSE, analysis={}, us={}, sender=boom)
            self.assertNotIn("123:secret", str(cm.exception))
            st = alerts.run(stories=[], dse=DSE, analysis={}, us={}, sender=lambda *a: True)
            self.assertEqual(st["sent"], 1)

    def test_no_rules_no_telegram(self):
        os.environ.pop("PIPSTOCK_ALERTS", None)
        with Sandbox():
            self.assertEqual(alerts.run()["rules"], 0) if not os.path.exists(os.path.join("config", "alerts.json")) else None
        os.environ["PIPSTOCK_ALERTS"] = json.dumps([{"sym": "GP", "above": 250}])
        os.environ.pop("TELEGRAM_BOT_TOKEN", None)
        with Sandbox():
            st = alerts.run(stories=[], dse=DSE, analysis={}, us={})
        self.assertEqual((st["fired"], st["sent"], st["delivery"]), (1, 0, "none"))


if __name__ == "__main__":
    unittest.main()
