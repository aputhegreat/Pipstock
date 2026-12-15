"""Offline tests for the signal bot: synthetic candles, no network, no Telegram."""
import datetime as dt
import os
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pipstock_signals as b  # noqa: E402


def synth(seed, n=3000):
    rng = np.random.default_rng(seed)
    c = 2000 * np.exp(np.cumsum(rng.normal(0.0002, 0.004, n)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + abs(rng.normal(0, .0015, n)))
    l = np.minimum(o, c) * (1 - abs(rng.normal(0, .0015, n)))
    idx = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("h"), periods=n, freq="h")
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c}, index=idx)


def find_candidate(name="XAUUSD"):
    """First synthetic series whose last bar is a Fibonacci-zone candidate."""
    for seed in range(80):
        df = synth(seed)
        b.get_df = lambda n, tf, df=df: df
        s = b.analyze(name)
        if s and s.get("cand"):
            return s
    return None


class Base(unittest.TestCase):
    def setUp(self):
        self._get_df, self._news = b.get_df, dict(b._news)
        now = dt.datetime.now(dt.timezone.utc)
        b._news.update(t=1e18, data=[{"country": "USD", "impact": "High", "title": "Core PCE",
                                      "date": (now + dt.timedelta(hours=5)).isoformat()}])

    def tearDown(self):
        b.get_df = self._get_df
        b._news.clear(); b._news.update(self._news)


class Indicators(Base):
    def test_ranges(self):
        d = b.ind(synth(1))
        self.assertTrue(d["rsi"].dropna().between(0, 100).all())
        self.assertTrue((d["atr"].dropna() > 0).all())

    def test_bias_values(self):
        self.assertIn(b.tf_bias(b.ind(synth(2))), (-1, 0, 1))


class Backtest(Base):
    def test_percentages_are_ordered(self):
        d = b.ind(synth(3))
        r = d.iloc[-1]
        lo, hi = d["Low"].tail(150).min(), d["High"].tail(150).max()
        res = b.backtest(d, "BUY", 1, (r["Close"] - lo) / (hi - lo), r["rsi"])
        if res:
            self.assertGreaterEqual(res["tp1"], res["tp2"])
            self.assertGreaterEqual(res["tp2"], res["tp3"])
            self.assertLessEqual(res["tp1"] + res["sl"], 100.0001)


class Signal(Base):
    def test_levels_are_ordered(self):
        s = find_candidate()
        self.assertIsNotNone(s, "no synthetic candidate found")
        e, sl, tps = s["entry"], s["sl"], s["tps"]
        if s["cand"] == "BUY":
            self.assertLess(sl, e); self.assertLess(e, tps[0] + 1e-9)
            self.assertTrue(tps[0] < tps[1] < tps[2])
        else:
            self.assertGreater(sl, e)
            self.assertTrue(tps[0] > tps[1] > tps[2])

    def test_card_and_chart(self):
        s = find_candidate()
        s["side"] = s["cand"]
        text = b.card(s)
        self.assertIn("General education only", text)
        self.assertIn("TP3", text)
        png = b.make_chart(s).read()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")

    def test_stale_forex_is_skipped_but_crypto_is_not(self):
        old = synth(5).shift(freq="-72h")
        self.assertTrue(b.is_stale(old, "XAUUSD"))
        self.assertFalse(b.is_stale(old, "BTCUSD"))
        b.get_df = lambda n, tf: old
        self.assertIsNone(b.analyze("XAUUSD"))

    def test_no_data_returns_none(self):
        b.get_df = lambda n, tf: None
        self.assertIsNone(b.analyze("XAUUSD"))


class News(Base):
    def test_usd_strength_hits_gold_down_and_usdjpy_up(self):
        ev = {"country": "USD"}
        self.assertIn("নিচে", b.news_effect("XAUUSD", ev).split("খারাপ")[0])
        self.assertIn("উপরে", b.news_effect("USDJPY", ev).split("খারাপ")[0])

    def test_upcoming_filters_currency(self):
        self.assertEqual(len(b.upcoming_news("XAUUSD", 24)), 1)
        self.assertEqual(len(b.upcoming_news("USDJPY", 24)), 1)
        b._news["data"][0]["country"] = "EUR"
        self.assertEqual(len(b.upcoming_news("XAUUSD", 24)), 0)


class Owner(Base):
    def setUp(self):
        super().setUp()
        self._sf, self._env = b.STATE_FILE, os.environ.pop("TELEGRAM_CHAT_ID", None)
        self.tmp = tempfile.mkdtemp()
        b.STATE_FILE = os.path.join(self.tmp, "state.json")

    def tearDown(self):
        super().tearDown()
        b.STATE_FILE = self._sf
        os.environ.pop("TELEGRAM_CHAT_ID", None)
        if self._env is not None:
            os.environ["TELEGRAM_CHAT_ID"] = self._env

    def test_no_owner_until_linked(self):
        self.assertIsNone(b.owner_chat())
        b.save_state({"owner": 42})
        self.assertEqual(b.owner_chat(), 42)

    def test_env_chat_id_wins(self):
        b.save_state({"owner": 42})
        os.environ["TELEGRAM_CHAT_ID"] = "-100123"
        self.assertEqual(b.owner_chat(), -100123)

    def test_cooldown(self):
        self.assertFalse(b.recently_sent("XAUUSD:BUY"))
        b.mark_sent("XAUUSD:BUY")
        self.assertTrue(b.recently_sent("XAUUSD:BUY"))
        self.assertFalse(b.recently_sent("XAUUSD:SELL"))


class Flow(Owner):
    """scan_and_send end to end with a fake bot: chart + card are sent once, then the cooldown holds."""

    def test_sends_once_then_cools_down(self):
        import asyncio
        s0 = find_candidate()
        self.assertIsNotNone(s0)
        orig = b.analyze
        b.analyze = lambda name: dict(s0, name="XAUUSD", side=s0["cand"]) if name == "XAUUSD" else None
        sent = []

        class FakeBot:
            async def send_photo(self, chat, img, caption=None):
                sent.append(("photo", chat))

            async def send_message(self, chat, text, parse_mode=None):
                sent.append(("msg", chat))

        try:
            b.save_state({"owner": 7})
            self.assertEqual(asyncio.run(b.scan_and_send(FakeBot())), 1)
            self.assertEqual(sent, [("photo", 7), ("msg", 7)])
            self.assertEqual(asyncio.run(b.scan_and_send(FakeBot())), 0)   # cooldown
            b.save_state(dict(b.load_state(), paused=True, last={}))
            self.assertEqual(asyncio.run(b.scan_and_send(FakeBot())), 0)   # paused
        finally:
            b.analyze = orig


if __name__ == "__main__":
    unittest.main()
