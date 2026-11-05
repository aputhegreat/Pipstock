"""Telegram alerts: rule parsing, linking a chat from Telegram, firing once, and never
leaking the token, the chat or the levels into output/."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PIPSTOCK_OFFLINE"] = "1"

from pipstock import alerts, weekly  # noqa: E402
from test_robustness import Sandbox  # noqa: E402

DSE = {"companies": {"GP": {"price": 251.0, "change_pct": 6.2}, "BATBC": {"price": 300, "change_pct": -1}}}
AN = {"instruments": {"xauusd": {"label": "XAUUSD", "price": 3790.5, "change_pct": -0.4}}}
US = {"companies": {"AAPL": {"price": 344.6, "chg_1d": -1.2}}}


class FakeBot:
    """Stands in for the Telegram Bot API: queued incoming messages, recorded replies."""

    def __init__(self):
        self.inbox, self.sent, self.next_id, self.fail = [], [], 1, False

    def say(self, chat, text, kind="private"):
        self.inbox.append({"update_id": self.next_id, "message": {"chat": {"id": chat, "type": kind}, "text": text}})
        self.next_id += 1

    def updates(self, offset):
        return [u for u in self.inbox if u["update_id"] >= offset]

    def send(self, chat, text):
        if self.fail:
            raise RuntimeError("Telegram sendMessage failed: ***")
        self.sent.append((chat, text))
        return True


class Rules(unittest.TestCase):
    def test_json_rules(self):
        r = alerts.load_rules(json.dumps([{"sym": "gp", "above": "250", "news": True}, {"sym": "X"}, "junk", {"above": 3},
                                          {"sym": "BATBC", "below": -5, "move": "abc"}, {"sym": "AAPL", "move": 2}]))
        self.assertEqual([x["sym"] for x in r], ["GP", "AAPL"])
        self.assertEqual(r[0]["above"], 250.0)
        with self.assertRaises(ValueError):
            alerts.load_rules("{not json")

    def test_command_line(self):
        rules, bad = alerts.parse_alerts("/alerts gp>250 GP<230, GP~5% gp:news XAUUSD≤3800 nonsense BATBC>abc")
        by = {r["sym"]: r for r in rules}
        self.assertEqual((by["GP"]["above"], by["GP"]["below"], by["GP"]["move"], by["GP"]["news"]), (250, 230, 5, True))
        self.assertEqual(by["XAUUSD"]["below"], 3800)
        self.assertEqual(bad, ["nonsense", "BATBC>abc"])
        self.assertEqual(alerts.parse_alerts('/alerts [{"sym":"GP","above":1}]')[0][0]["above"], 1.0)
        self.assertIn("GP: at or above 250", alerts.describe(rules))


class Evaluate(unittest.TestCase):
    def test_conditions(self):
        q = alerts.quotes(DSE, AN, US)
        now = time.time()
        stories = [{"title": "GP declares dividend", "link": "https://dse.com.bd/x", "companies": ["GP"], "ts": now - 3600},
                   {"title": "old GP story", "companies": ["GP"], "ts": now - 5 * 86400}]
        rules = alerts.clean_rules([{"sym": "GP", "above": 250, "below": 200, "move": 5, "news": True},
                                    {"sym": "XAUUSD", "below": 3800}, {"sym": "AAPL", "above": 400}, {"sym": "NOPE", "above": 1}])
        msgs, keys = alerts.evaluate(rules, q, stories, "2026-11-01", {}, now)
        txt = "\n".join(msgs)
        self.assertEqual(len(msgs), 4, txt)
        self.assertIn("GP is at Tk 251.00", txt)
        self.assertIn("GP declares dividend https://dse.com.bd/x", txt)
        self.assertNotIn("old GP story", txt)
        self.assertEqual(alerts.evaluate(rules, q, stories, "2026-11-01", {k: "x" for k in keys}, now)[0], [])
        self.assertEqual(len(alerts.evaluate(rules, q, stories, "2026-11-02", {k: "x" for k in keys}, now)[0]), 3)


class IpoNotices(unittest.TestCase):
    def test_ipo_news(self):
        now = time.time()
        rules, _ = alerts.parse_alerts("/alerts IPO:news")
        stories = [{"title": "Subscription for the IPO of ABC Ltd. will start on 10 Nov", "ts": now - 60, "link": "https://dse.com.bd/n1"},
                   {"title": "GP declares dividend", "companies": ["GP"], "ts": now - 60}]
        msgs, _ = alerts.evaluate(rules, {}, stories, "2026-11-01", {}, now)
        self.assertEqual(len(msgs), 1)
        self.assertIn("IPO of ABC", msgs[0])


class Signals(unittest.TestCase):
    def test_signal_alerts(self):
        now = time.time()
        rules, bad = alerts.parse_alerts("/alerts XAUUSD:signals btcusd:signal")
        self.assertEqual(([r["sym"] for r in rules], bad), (["XAUUSD", "BTCUSD"], []))
        track = [{"id": "PS-1101-XAU", "key": "xauusd", "state": "PENDING", "direction": "SELL", "sl": 3901.2, "published_at": now - 600},
                 {"id": "PS-1020-XAU", "key": "xauusd", "state": "TP2", "published_at": now - 9 * 86400, "last_t": now - 8 * 86400},
                 {"id": "PS-1101-ETH", "key": "ethusd", "state": "PENDING", "published_at": now}]
        msgs, keys = alerts.evaluate(rules, {}, [], "2026-11-01", {}, now, signals=track)
        self.assertEqual(msgs, ["XAUUSD: SELL signal PS-1101-XAU is pending (stop 3,901.2)."])
        track[0]["state"], track[0]["last_t"] = "TRIGGERED", now
        again, _ = alerts.evaluate(rules, {}, [], "2026-11-01", {k: "x" for k in keys}, now, signals=track)
        self.assertEqual(len(again), 1)
        self.assertIn("is triggered", again[0])
        self.assertIn("new signal", alerts.describe(rules))


class Bot(unittest.TestCase):
    def setUp(self):
        self.env = {k: os.environ.get(k) for k in ("PIPSTOCK_ALERTS", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "PIPSTOCK_TG_STATE")}
        for k in self.env:
            os.environ.pop(k, None)
        self.dir = tempfile.mkdtemp()
        os.environ["PIPSTOCK_TG_STATE"] = os.path.join(self.dir, "state.json")
        self.week_key = weekly.week_key
        weekly.week_key = lambda now: None   # these tests count messages; the Friday summary is tested below

    def tearDown(self):
        weekly.week_key = self.week_key
        shutil.rmtree(self.dir, ignore_errors=True)
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def run_once(self, bot):
        with Sandbox() as sb:
            st = alerts.run(stories=[], dse=DSE, analysis=AN, us={}, bot=bot)
            out = os.listdir(os.path.join(sb.dir, "output"))
        return st, out

    def test_link_set_and_fire_once(self):
        bot = FakeBot()
        bot.say(42, "/start abc123")
        bot.say(42, "/alerts GP>250 XAUUSD<3700")
        st, out = self.run_once(bot)
        self.assertTrue(st["linked"])
        self.assertEqual((st["rules"], st["fired"], st["sent"]), (2, 1, 1))
        self.assertIn("Linked to Pipstock", bot.sent[0][1])
        self.assertIn("Alerts saved", bot.sent[1][1])
        self.assertIn("GP is at Tk 251.00", bot.sent[2][1])
        self.assertEqual(out, ["dse"])  # nothing about the chat or the rules is published
        st2, _ = self.run_once(bot)  # same messages are not handled twice, the alert does not repeat
        self.assertEqual((st2["fired"], len(bot.sent)), (0, 3))
        with open(os.environ["PIPSTOCK_TG_STATE"]) as f:
            saved = json.load(f)
        self.assertEqual((saved["chat"], saved["offset"]), (42, 3))

    def test_unlink_does_not_free_the_bot_for_strangers(self):
        bot = FakeBot()
        bot.say(42, "/start")
        bot.say(42, "/unlink")
        bot.say(99, "/start")          # a stranger right after the owner unlinked
        st, _ = self.run_once(bot)
        self.assertFalse(st["linked"])
        self.assertEqual(st["refused"], 1)
        bot.say(42, "/start")          # the owner can link again
        st, _ = self.run_once(bot)
        self.assertTrue(st["linked"])

    def test_a_failed_reply_does_not_stop_alerts(self):
        bot = FakeBot()
        bot.say(42, "/start")
        bot.say(42, "/alerts GP>250")
        self.run_once(bot)
        sends = bot.send
        bot.send = lambda chat, text: (_ for _ in ()).throw(RuntimeError("blocked")) if chat == 77 else sends(chat, text)
        bot.say(77, "/help")           # a stranger who blocked the bot after writing to it
        st, _ = self.run_once(bot)
        self.assertEqual(st["reply_errors"], 1)

    def test_stranger_cannot_take_over(self):
        bot = FakeBot()
        bot.say(42, "/start")
        bot.say(99, "/start")
        bot.say(99, "/alerts GP>1")
        bot.say(7, "/start", kind="group")
        st, _ = self.run_once(bot)
        self.assertEqual(st["refused"], 1)
        self.assertEqual(st["rules"], 0)
        self.assertEqual([c for c, _ in bot.sent], [42, 99, 99])

    def test_commands(self):
        bot = FakeBot()
        for t in ("/start", "/alerts GP~3 BATBC:news", "/list", "/stop", "/list", "/hello", "/unlink"):
            bot.say(5, t)
        st, _ = self.run_once(bot)
        replies = [t for _, t in bot.sent]
        self.assertIn("GP: moves 3% in a day", replies[2])
        self.assertEqual(replies[3], "All alerts removed.")
        self.assertEqual(replies[4], "No alerts set.")
        self.assertIn("/alerts GP>250", replies[5])
        self.assertFalse(st["linked"])

    def test_failed_send_keeps_offset_and_retries(self):
        bot = FakeBot()
        bot.say(42, "/start")
        self.run_once(bot)
        bot.say(42, "/alerts GP>250")
        bot.fail = True
        with self.assertRaises(RuntimeError):
            self.run_once(bot)
        bot.fail = False
        st, _ = self.run_once(bot)
        self.assertEqual(st["sent"], 1)  # the alert was not marked as sent while Telegram failed

    def test_secrets_instead_of_linking(self):
        os.environ["PIPSTOCK_ALERTS"] = json.dumps([{"sym": "GP", "above": 250}])
        os.environ["TELEGRAM_CHAT_ID"] = "42"
        bot = FakeBot()
        st, _ = self.run_once(bot)
        self.assertEqual((st["linked"], st["sent"]), (True, 1))
        self.assertEqual(bot.sent[0][0], 42)

    def test_greeting_once_when_chat_is_a_secret(self):
        os.environ["TELEGRAM_CHAT_ID"] = "42"
        bot = FakeBot()
        self.run_once(bot)
        self.run_once(bot)
        self.assertEqual(len(bot.sent), 1)
        self.assertIn("Pipstock is connected", bot.sent[0][1])

    def test_no_token_no_bot(self):
        os.environ["PIPSTOCK_ALERTS"] = json.dumps([{"sym": "GP", "above": 250}])
        with Sandbox():
            st = alerts.run(stories=[], dse=DSE, analysis={}, us={})
        self.assertEqual((st["linked"], st["fired"], st["sent"]), (False, 1, 0))

    def test_token_never_in_errors(self):
        class Boom(alerts.Telegram):
            pass
        b = Boom("123:secret")
        import urllib.request
        orig = urllib.request.urlopen
        urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("https://api.telegram.org/bot123:secret/getUpdates down"))
        try:
            with self.assertRaises(RuntimeError) as cm:
                b.updates(0)
        finally:
            urllib.request.urlopen = orig
        self.assertNotIn("123:secret", str(cm.exception))


class ClosedMarket(unittest.TestCase):
    def test_move_alert_not_repeated_on_days_off(self):
        rules = alerts.clean_rules([{"sym": "GP", "move": 1}])
        dse = {"market": {"date": "2026-11-05"}, "companies": {"GP": {"price": 229.0, "change_pct": -1.43}}}
        q, seen = alerts.quotes(dse, {}, {}), {}
        sent = []
        for today in ("2026-11-05", "2026-11-06", "2026-11-07"):     # Thursday, then DSE's Friday and Saturday
            msgs, keys = alerts.evaluate(rules, q, [], today, seen, 0)
            sent += msgs
            seen.update({k: today for k in keys})
        self.assertEqual(len(sent), 1)
        self.assertIn("today", sent[0])
        dse["market"]["date"], dse["companies"]["GP"]["change_pct"] = "2026-11-08", -2.0   # Sunday: a new session
        msgs, _ = alerts.evaluate(rules, alerts.quotes(dse, {}, {}), [], "2026-11-08", seen, 0)
        self.assertEqual(len(msgs), 1)


class Weekly(unittest.TestCase):
    """The Friday summary: due once a week, built only from output files, and can be turned off."""

    def test_due_from_friday_noon_dhaka(self):
        from datetime import datetime, timezone
        at = lambda *a: datetime(*a, tzinfo=timezone.utc)
        self.assertIsNone(weekly.week_key(at(2026, 11, 5, 12)))          # Thursday 6 PM Dhaka
        self.assertIsNone(weekly.week_key(at(2026, 11, 6, 5)))           # Friday 11 AM Dhaka
        self.assertEqual(weekly.week_key(at(2026, 11, 6, 7, 45)), "2026-11-06")   # Friday 1:45 PM Dhaka
        self.assertEqual(weekly.week_key(at(2026, 11, 7, 10)), "2026-11-06")      # Saturday, same week
        self.assertIsNone(weekly.week_key(at(2026, 11, 8, 10)))          # Sunday: DSE is trading again

    def test_build_from_output(self):
        from datetime import date
        day = 86400
        t0 = 1793750400  # Thu 5 Nov 2026 00:00 UTC
        hist = [["2026-10-29", 5400.0], ["2026-11-01", 5350.0], ["2026-11-05", 5292.0]]
        with Sandbox() as sb:
            sb.write("dse/GP", {"candles": [[t0 - 7 * day, 1, 1, 1, 250.0, 1, 1], [t0, 1, 1, 1, 255.0, 1, 1]],
                                "events": {"dividend": [{"date": "05 Nov 2026", "title": "Dividend Declaration",
                                                         "body": "The Board has recommended 10% cash dividend. Record Date: 12.11.2026."}]}})
            text = weekly.build([{"sym": "GP"}, {"sym": "XAUUSD"}, {"sym": "IPO"}, {"sym": "ZZZ"}], date(2026, 11, 6), t0 + day,
                                dse={"companies": {"GP": {"price": 255.0}}, "market": {"history": hist, "advancers": 50, "decliners": 300}},
                                analysis={"instruments": {"xauusd": {"label": "XAUUSD", "price": 3800.0}}},
                                us={}, candles={"xauusd": {"1D": [{"t": t0 - 7 * day, "c": 4000.0}, {"t": t0, "c": 3800.0}]}},
                                track={"signals": [{"published_at": t0, "closed": True, "r": 1.5}, {"published_at": t0 - 30 * day, "closed": True, "r": -1}]})
        self.assertIn("DSEX 5,292.0 (-2.0% this week) · last day 50 up, 300 down", text)
        self.assertIn("• GP Tk 255.00 (+2.0%)", text)
        self.assertIn("• XAUUSD 3,800.0 (-5.0%)", text)
        self.assertIn("• ZZZ: no price", text)
        self.assertNotIn("IPO", text)
        self.assertIn("Thu 12 Nov: GP record date", text)
        self.assertIn("Signals published this week: 1; 1 closed, total +1.5R", text)
        self.assertIn("/weekly off", text)

    def test_sent_once_and_can_be_stopped(self):
        from datetime import datetime, timezone
        friday = datetime(2026, 11, 6, 8, tzinfo=timezone.utc)
        env = {k: os.environ.get(k) for k in ("PIPSTOCK_TG_STATE", "TELEGRAM_CHAT_ID", "PIPSTOCK_ALERTS")}
        d = tempfile.mkdtemp()
        os.environ["PIPSTOCK_TG_STATE"] = os.path.join(d, "state.json")
        os.environ.pop("TELEGRAM_CHAT_ID", None)
        os.environ.pop("PIPSTOCK_ALERTS", None)
        orig = alerts.utcnow
        alerts.utcnow = lambda: friday
        try:
            with Sandbox():
                bot = FakeBot()
                bot.say(7, "/start")
                st = alerts.run(stories=[], dse=DSE, analysis=AN, us={}, bot=bot)
                self.assertEqual(st["weekly"], "sent")
                self.assertTrue(bot.sent[-1][1].startswith("Pipstock weekly summary"))
                n = len(bot.sent)
                alerts.run(stories=[], dse=DSE, analysis=AN, us={}, bot=bot)
                self.assertEqual(len(bot.sent), n)                       # not twice in one week
                alerts.utcnow = lambda: friday.replace(day=13)            # next Friday, but turned off first
                bot.say(7, "/weekly off")
                st = alerts.run(stories=[], dse=DSE, analysis=AN, us={}, bot=bot)
                self.assertEqual(st["weekly"], "off")
                self.assertIn("Weekly summary is off", bot.sent[-1][1])
                bot.say(7, "/weekly on")
                st = alerts.run(stories=[], dse=DSE, analysis=AN, us={}, bot=bot)
                self.assertTrue(bot.sent[-1][1].startswith("Pipstock weekly summary"))
        finally:
            alerts.utcnow = orig
            shutil.rmtree(d, ignore_errors=True)
            for k, v in env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
