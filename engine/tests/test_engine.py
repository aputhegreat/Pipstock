"""Unit tests for the parts where a silent mistake would mislead readers:
indicator maths, price checks, signal rules, outcome tracking, news rules
and the report writer. Run: python -m unittest discover -s tests"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PIPSTOCK_OFFLINE"] = "1"

from pipstock.analytics import indicators as ind, crosscheck, tracker, signals, exposure, dse_company, portfolio, structure
from pipstock.news import classify, dedupe
from pipstock.nlg import reports, realizer


class Indicators(unittest.TestCase):
    def test_sma_ema(self):
        self.assertEqual(ind.sma([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])
        e = ind.ema([10] * 30, 10)
        self.assertAlmostEqual(e[-1], 10)

    def test_rsi_bounds(self):
        up = list(range(1, 60))
        self.assertGreater(ind.rsi(up)[-1], 95)
        self.assertLess(ind.rsi(up[::-1])[-1], 5)

    def test_atr_constant_range(self):
        h, l, c = [11] * 40, [9] * 40, [10] * 40
        self.assertAlmostEqual(ind.atr(h, l, c)[-1], 2.0)

    def test_pivots(self):
        p = ind.pivots_classic(110, 90, 100)
        self.assertAlmostEqual(p["P"], 100)
        self.assertAlmostEqual(p["R1"], 110)


class CrossCheck(unittest.TestCase):
    def test_statuses(self):
        now = time.time()
        a = {"price": 4000.0, "ts": now, "source": "A"}
        self.assertEqual(crosscheck.verify("xauusd", a, {"price": 4001.0, "ts": now, "source": "B"}, now)["status"], "Verified")
        self.assertEqual(crosscheck.verify("xauusd", a, {"price": 4010.0, "ts": now, "source": "B"}, now)["status"], "Mismatch")
        self.assertEqual(crosscheck.verify("xauusd", a, None, now)["status"], "Single-source")
        self.assertEqual(crosscheck.verify("xauusd", {**a, "ts": now - 3600}, None, now)["status"], "Stale")
        self.assertEqual(crosscheck.verify("eurusd", {"price": 1.1180, "ts": now, "source": "A"}, {"price": 1.1182, "ts": now, "source": "B"}, now)["status"], "Verified")


class SignalRules(unittest.TestCase):
    def plan(self, **kw):
        p = {"direction": "SELL", "entry": [4030, 4044], "sl": 4058, "tps": [4000, 3978, 3955], "setup": "pullback",
             "zone": {"strength": 0.8}, "htf_dir": -1, "ltf_dir": -1}
        p.update(kw)
        return p

    def test_no_trade_zone_blocks_entry(self):
        p = self.plan(direction="BUY", entry=[3981, 3983], sl=3968, tps=[4005, 4028, 4040])
        ch = {c["id"]: c for c in signals.checks(p, [3980, 4000], [], "Verified", 10, [])}
        self.assertFalse(ch["no_trade_zone"]["ok"])

    def test_conflicting_target(self):
        other = {"direction": "SELL", "entry": [4020, 4030]}
        p = self.plan(direction="BUY", entry=[3980, 3984], sl=3968, tps=[4025, 4040, 4050])
        ch = {c["id"]: c for c in signals.checks(p, None, [other], "Verified", 10, [])}
        self.assertFalse(ch["conflict"]["ok"])

    def test_rr_from_mid(self):
        self.assertAlmostEqual(signals._rr(4037, 4058, 4000), 37 / 21)

    def test_mismatch_blocks(self):
        ch = {c["id"]: c for c in signals.checks(self.plan(), None, [], "Mismatch", 15, [])}
        self.assertFalse(ch["price_check"]["ok"])


class Tracker(unittest.TestCase):
    def sig(self):
        return {"id": "T", "key": "xauusd", "direction": "SELL", "entry": [4030, 4044], "sl": 4058, "tps": [4000, 3978, 3955],
                "created": 0, "valid_until": 10 ** 9}

    def k(self, t, o, h, l, c):
        return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": 0}

    def test_full_win(self):
        cs = [self.k(1, 4020, 4031, 4015, 4025), self.k(2, 4025, 4026, 3999, 4001), self.k(3, 4001, 4002, 3950, 3952)]
        s = tracker.evaluate(self.sig(), cs)
        self.assertEqual(s["state"], "TP3")
        risk = 4058 - 4030
        exp = 0.5 * 30 / risk + 0.3 * 52 / risk + 0.2 * 75 / risk
        self.assertAlmostEqual(s["realised"], round(exp, 2))

    def test_same_candle_stop_counts(self):
        cs = [self.k(1, 4020, 4060, 4010, 4040)]
        self.assertEqual(tracker.evaluate(self.sig(), cs)["state"], "STOPPED")

    def test_breakeven_after_tp1(self):
        cs = [self.k(1, 4020, 4031, 4015, 4025), self.k(2, 4025, 4026, 3999, 4001), self.k(3, 4001, 4031, 4000, 4030)]
        s = tracker.evaluate(self.sig(), cs)
        self.assertEqual(s["state"], "BREAKEVEN")
        self.assertGreater(s["realised"], 0)

    def test_stats(self):
        st = tracker.stats([{"closed": True, "r": 2.0, "created": 1}, {"closed": True, "r": -1.0, "created": 2}, {"closed": True, "r": -1.0, "created": 3}])
        self.assertAlmostEqual(st["win_rate"], 1 / 3, places=3)
        self.assertEqual(st["longest_losing_streak"], 2)
        self.assertAlmostEqual(st["max_drawdown_r"], 2.0)


class Exposure(unittest.TestCase):
    def test_gold_short_is_long_usd(self):
        e = exposure.net_legs([{"key": "xauusd", "direction": "SELL"}, {"key": "eurusd", "direction": "BUY"}, {"key": "usdjpy", "direction": "SELL"}])
        self.assertEqual(e["usd"], -1)  # +1 from gold short, -1 each from the other two


class News(unittest.TestCase):
    def test_fed_rule(self):
        s = classify.classify({"title": "Fed signals rate hike as inflation stays high", "summary": "", "weight": 0.9, "ts": time.time()})
        self.assertEqual(s["impact"].get("xauusd"), -1)
        self.assertEqual(s["impact"].get("usd"), 1)

    def test_ecb_story_is_not_fed(self):
        s = classify.classify({"title": "EUR/USD rises as ECB signals hike in December", "summary": "", "weight": 0.9, "ts": time.time()})
        self.assertEqual(s["impact"].get("eurusd"), 1)
        self.assertNotIn("xauusd", s["impact"])

    def test_negation(self):
        self.assertLess(classify.tone("Profits did not rise")[0], 0)

    def test_company_detected(self):
        s = classify.classify({"title": "Grameenphone profit rose in Q3", "summary": "", "weight": 0.9, "ts": time.time()})
        self.assertIn("GP", s["companies"])
        self.assertEqual(s["impact"].get("GP"), 1)

    def test_dedupe(self):
        it = [{"title": "Gold slides below $4,000 as yields jump", "source": "A", "link": "a", "weight": 0.9, "ts": 1},
              {"title": "Gold slides below $4,000 as Treasury yields jump", "source": "B", "link": "b", "weight": 0.8, "ts": 2}]
        self.assertEqual(len(dedupe.cluster(it)), 1)


class Writing(unittest.TestCase):
    def test_deterministic(self):
        v1, v2 = realizer.Voice("2026-10-30", "xauusd"), realizer.Voice("2026-10-30", "xauusd")
        self.assertEqual([v1.pick(list("abcdef")) for _ in range(5)], [v2.pick(list("abcdef")) for _ in range(5)])

    def test_grammar_helpers(self):
        self.assertEqual(realizer.art("uptrend"), "an uptrend")
        self.assertEqual(realizer.times(1), "once")
        self.assertEqual(realizer.ordinal(3), "3rd")
        self.assertEqual(realizer.ordinal(11), "11th")

    def test_news_card_lowercase_instruments(self):
        metas = {"xauusd": {"name": "Gold", "name_bn": "সোনা", "dec": 2}, "eurusd": {"name": "Euro / US Dollar", "name_bn": "ইউরো", "dec": 4}}
        s = {"title": "Fed signals hike", "source": "X", "outlets": 1, "impact": {"usd": 1, "eurusd": -1, "xauusd": -1},
             "assets": ["usd", "eurusd", "xauusd"], "companies": [], "rules": [], "tone": 0, "topics": [], "importance": 0.8}
        text = reports.news_card(s, {}, metas)["en"]["impact"]
        self.assertIn("negative for gold", text)
        self.assertIn("negative for EUR/USD", text)
        self.assertNotIn("for Gold", text)

    def test_dividend_taka(self):
        self.assertEqual(dse_company.dividend_taka(15), 1.5)


class Portfolio(unittest.TestCase):
    def test_limits(self):
        comp = {"GP": {"close": 238, "sector": "Telecom", "category": "A"}, "KEYACOSMET": {"close": 6.1, "sector": "Misc", "category": "Z"}}
        r = portfolio.review([{"code": "GP", "qty": 1000, "cost": 250}, {"code": "KEYACOSMET", "qty": 100, "cost": 7}], comp)
        texts = " ".join(p["text"] for p in r["points"])
        self.assertIn("above your 20% limit", texts)
        self.assertIn("Z category", texts)
        self.assertLess(r["score"], 70)


class Http(unittest.TestCase):
    def test_dead_host_is_skipped(self):
        from pipstock import http
        os.environ["PIPSTOCK_OFFLINE"] = "0"
        try:
            http._fails["unreachable.example"] = http.DEAD_AFTER
            t0 = time.time()
            with self.assertRaises(http.FetchError):
                http.fetch("https://unreachable.example/data.json")
            self.assertLess(time.time() - t0, 1)  # no network wait at all
        finally:
            os.environ["PIPSTOCK_OFFLINE"] = "1"
            http._fails.clear()


class Redaction(unittest.TestCase):
    def test_keys_hidden(self):
        from pipstock import http
        e = http.FetchError("https://api.twelvedata.com/quote?symbol=AAPL&apikey=abc123SECRET&x=1")
        self.assertNotIn("abc123SECRET", str(e))
        self.assertIn("apikey=***", str(e))

    def test_api_hosts_skip_robots(self):
        from pipstock import http
        self.assertTrue(http._allowed("https://api.twelvedata.com/time_series?symbol=EUR/USD"))


class Security(unittest.TestCase):
    def test_feed_text_is_plain(self):
        from pipstock.sources.news import clean
        for bad in ["<script>alert(1)</script>Gold up", "&lt;script&gt;alert(1)&lt;/script&gt;Gold up",
                    "&amp;lt;img src=x onerror=alert(1)&amp;gt;Gold up"]:
            out = clean(bad)
            self.assertNotIn("<", out)
            self.assertIn("Gold up", out)

    def test_javascript_links_dropped(self):
        from pipstock.sources.news import parse_feed
        xml = '<rss><channel><item><title>A</title><link>javascript:alert(1)</link></item>' \
              '<item><title>B</title><link>https://example.com/b</link></item></channel></rss>'
        got = parse_feed(xml, {"name": "T", "id": "t", "weight": 1, "lang": "en", "markets": []})
        self.assertEqual([x["title"] for x in got], ["B"])

    def test_entity_expansion_refused(self):
        from pipstock.sources.news import parse_feed
        xml = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><rss><channel><item><title>&b;</title><link>https://x.y/1</link></item></channel></rss>'
        self.assertEqual(parse_feed(xml, {"name": "T", "id": "t", "weight": 1, "lang": "en", "markets": []}), [])

    def test_https_only(self):
        from pipstock import http
        os.environ["PIPSTOCK_OFFLINE"] = "0"
        try:
            with self.assertRaises(http.FetchError):
                http.fetch("http://example.com/feed")
        finally:
            os.environ["PIPSTOCK_OFFLINE"] = "1"

    def test_portfolio_reviews_stay_private(self):
        from pipstock import pipeline, path
        pipeline.job_portfolio_reviews({"GP": {"close": 238, "sector": "Telecom", "category": "A"}})
        self.assertFalse(os.path.exists(path("output", "portfolio_reviews.json")))
        self.assertTrue(os.path.exists(path("private", "portfolio_reviews.json")))


class SecurityAudit2(unittest.TestCase):
    """Findings from the independent review on 31 Oct 2026."""

    def _redirect(self, frm, to, hdrs):
        import urllib.request
        from pipstock import http
        req = urllib.request.Request(frm, headers=hdrs)
        return http._SafeRedirect().redirect_request(req, None, 302, "Found", {}, to)

    def test_redirect_to_http_refused(self):
        from pipstock import http
        with self.assertRaises(http.FetchError):
            self._redirect("https://api.coingecko.com/a", "http://api.coingecko.com/b", {"x-cg-demo-api-key": "K"})

    def test_key_header_dropped_on_other_host(self):
        new = self._redirect("https://api.coingecko.com/a", "https://evil.example/b", {"x-cg-demo-api-key": "K"})
        self.assertNotIn("x-cg-demo-api-key", {k.lower() for k in new.headers})
        same = self._redirect("https://api.coingecko.com/a", "https://api.coingecko.com/b", {"x-cg-demo-api-key": "K"})
        self.assertIn("x-cg-demo-api-key", {k.lower() for k in same.headers})

    def test_utf16_and_late_doctype_refused(self):
        from pipstock.sources.news import parse_feed
        feed = {"name": "T", "id": "t", "weight": 1, "lang": "en", "markets": []}
        body = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "x">]><rss><channel><item><title>&a;</title><link>https://x.y/1</link></item></channel></rss>'
        self.assertEqual(parse_feed(body.encode("utf-16").decode("latin-1"), feed), [])
        late = '<?xml version="1.0"?><!--' + "x" * 5000 + '--><!DOCTYPE r [<!ENTITY a "x">]><rss><channel><item><title>&a;</title><link>https://x.y/1</link></item></channel></rss>'
        self.assertEqual(parse_feed(late, feed), [])

    def test_bad_prices_rejected(self):
        from pipstock.sources.prices import px
        for bad in ("NaN", "inf", "-1", "0"):
            with self.assertRaises(ValueError):
                px(bad)

    def test_output_never_contains_nan(self):
        from pipstock import store, path
        import json
        store.write("_nan_test", {"a": float("nan"), "b": [float("inf"), 1.0]})
        p = path("output", "_nan_test.json")
        try:
            with open(p) as f:
                doc = json.load(f)
            self.assertIsNone(doc["data"]["a"])
            self.assertEqual(doc["data"]["b"], [None, 1.0])
        finally:
            os.remove(p)

    def test_future_timestamp_is_stale(self):
        now = time.time()
        r = crosscheck.verify("xauusd", {"price": 4000.0, "ts": now + 3600, "source": "A"}, None, now)
        self.assertEqual(r["status"], "Stale")

    def test_dse_number_parser_is_fast(self):
        from pipstock.sources.dse import num
        t0 = time.time()
        self.assertIsNone(num("," * 200000))
        self.assertEqual(num("1,234.50"), 1234.5)
        self.assertLess(time.time() - t0, 0.5)


class DSESource(unittest.TestCase):
    def test_api_feed_public_board_only(self):
        from pipstock.sources import dse
        d = dse.api_prices()
        self.assertEqual(d["GP"]["close"], 238.0)  # the BLOCK row at 230 is ignored
        self.assertEqual(d["GP"]["source"], "DSE (dse.com.bd)")
        self.assertAlmostEqual(d["GP"]["change"], -1.0)

    def test_falls_back_to_legacy_page(self):
        from pipstock.sources import dse
        from pipstock.http import FetchError
        orig = dse.api_prices
        def boom():
            raise FetchError("down")
        dse.api_prices = boom
        try:
            data, status = dse.dayend()
        finally:
            dse.api_prices = orig
        self.assertFalse(status["dse_api"]["ok"])
        self.assertTrue(status["dse_page"]["ok"])
        self.assertIn("GP", data)

    def test_old_manual_entry_does_not_override_feed(self):
        from pipstock.sources import dse
        data, status = dse.dayend()
        self.assertEqual(data["GP"]["source"], "DSE (dse.com.bd)")  # the manual row is dated 2026-10-29
        self.assertEqual(status["manual"]["used"], 0)

    def test_bad_shape_is_a_fetch_error(self):
        from pipstock.sources import dse
        from pipstock.http import FetchError
        orig = dse.fetch_json
        dse.fetch_json = lambda *a, **k: {"rows": "x"}
        try:
            with self.assertRaises(FetchError):
                dse.api_prices()
        finally:
            dse.fetch_json = orig


class DSECompanyPage(unittest.TestCase):
    def test_new_site_payload(self):
        from pipstock.sources import dse
        c = dse.company_new("GP")
        self.assertEqual(c["sector"], "Telecom")
        self.assertEqual(c["category"], "A")
        self.assertEqual(c["eps"], 21.9)  # followed the "$8" reference
        self.assertEqual(c["institute"], 6.85)  # latest shareholding row, "institution" on the new site
        self.assertEqual(c["dividends"][0], {"year": 2025, "cash_pct": 215, "stock_pct": 0.0})  # newest first
        pr = c["profile"]
        self.assertEqual(pr["capital"]["paid_up_mn"], 13503.0)
        self.assertEqual(pr["contact"]["website"], "https://www.grameenphone.com")
        self.assertIsNone(pr["contact"]["reports_url"])  # javascript: link dropped
        self.assertIsNone(pr["contact"]["factory"])  # "N/A"
        self.assertEqual(pr["ratios"]["pe_audited"], 10.87)
        self.assertEqual([f["year"] for f in pr["financials"]], [2024, 2025])
        self.assertEqual(pr["interim"]["rows"][0]["nine"], 16.08)
        self.assertEqual(pr["shareholding"][-1]["institution"], 6.85)
        self.assertEqual(len(pr["announcements"]), 4)
        self.assertEqual(c["w52_high"], 286.0)
        self.assertNotIn("credit_rating", c)

    def test_falls_back_to_old_page(self):
        from pipstock.sources import dse
        c = dse.company("SQURPHARMA")  # no new-site fixture
        self.assertEqual(c["source"], "DSE company page")

    def test_reference_cycle_is_bounded(self):
        from pipstock.sources import dse
        self.assertIsNone(dse._resolve("$1", {"1": "$2", "2": "$1"}))


class DSENewsFeed(unittest.TestCase):
    def test_json_feed(self):
        from pipstock.sources import news
        feed = {"id": "dse-news", "name": "DSE disclosures", "url": "https://dse.com.bd/api/live/news", "weight": 1.0}
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "dse_news.json")) as f:
            items = news.parse_dse_news_json(f.read(), feed)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["code"], "GP")
        self.assertEqual(items[0]["link"], "https://dse.com.bd/company/GP")
        self.assertEqual(items[0]["ts"], 1793090700)  # 2:45 PM Dhaka = 08:45 UTC
        self.assertNotIn("<", items[2]["title"])
        self.assertIsNone(items[2]["ts"])


class DSECompanyExtras(unittest.TestCase):
    def test_history_and_technicals(self):
        from pipstock.sources import dse
        from pipstock.analytics import technicals
        h = dse.history("GP")
        self.assertEqual(len(h), 300)
        self.assertLess(h[0]["t"], h[-1]["t"])
        t = technicals.summary(h)
        self.assertIsNotNone(t["sma200"])
        self.assertTrue(0 <= t["rsi14"] <= 100)
        self.assertTrue(0 <= t["range_pos"] <= 100)
        self.assertEqual(sum(t["tally"].values()), len(t["signals"]))

    def test_events_grouped(self):
        from pipstock.sources import dse
        from pipstock.analytics import dse_company
        pr = dse.company_new("GP")["profile"]
        ev = dse_company.group_events(pr["announcements"], pr["dividends"])
        self.assertEqual(ev["insider"][0]["title"], "Buy Declaration of a Director")
        self.assertEqual(ev["auditor"][0]["title"], "Appointment of Auditor")
        self.assertEqual(ev["board"][0]["title"], "Election of Chairman")
        self.assertEqual(ev["financials"][0]["title"], "Q3 Financials")
        self.assertEqual(ev["rights_history"], [{"year": 2024, "rights": "1R:2"}])
        more = dse_company.group_events([{"title": "Appointment of Managing Director"}, {"title": "Sale Confirmation of a Corporate Sponsor"},
                                         {"title": "Board approval for the formation of a new subsidiary company"}], [])
        self.assertEqual([a["title"][:11] for a in more["insider"]], ["Sale Confirm"[:11]])
        self.assertEqual(len(more["board"]), 1)
        self.assertEqual(len(more["subsidiary"]), 1)

    def test_peers_same_sector(self):
        from pipstock.analytics import dse_company
        cos = {"GP": {"sector": "Telecom", "price": 237.3, "name": "GP", "profile": {"ratios": {"pe": 10.8, "nav": 41.49}, "stats": {"market_cap": 3.2e11}}},
               "ROBI": {"sector": "Telecom", "price": 29.7, "name": "Robi", "profile": {"ratios": {"pe": 21.5, "nav": 12.7}, "stats": {"market_cap": 1.5e11}}},
               "ACI": {"sector": "PharmaChem", "price": 177.6, "name": "ACI", "profile": {}}}
        p = dse_company.peers("GP", cos)
        self.assertEqual([r["code"] for r in p], ["GP", "ROBI"])
        self.assertEqual(p[0]["pb"], 5.72)
        self.assertTrue(p[0]["self"])


class DSEAdjusted(unittest.TestCase):
    def test_bonus_issue_back_adjusted(self):
        from pipstock.analytics import dse_company
        # 20% bonus: closes at 120, next day DSE sets YCP to 100 (120 / 1.2); the stock opens near 100
        raw = [[1, 118, 121, 117, 120, 1000, 118], [2, 120, 122, 119, 120, 1000, 120], [3, 101, 103, 99, 102, 1200, 100],
               [4, 102, 104, 101, 103, 900, 102]]
        bars, ev = dse_company.adjust_candles(raw)
        self.assertEqual(len(ev), 1)
        self.assertAlmostEqual(ev[0]["factor"], 100 / 120, places=5)
        self.assertAlmostEqual(bars[1]["c"], 100.0)  # the day before now matches YCP: no false 15% drop
        self.assertEqual(bars[2]["c"], 102)  # bars from the record date on are unchanged
        self.assertEqual(bars[1]["v"], 1200)  # volume scaled up by the same ratio

    def test_no_ycp_no_change(self):
        from pipstock.analytics import dse_company
        raw = [[1, 10, 11, 9, 10, 5], [2, 10, 11, 9, 8, 5]]
        bars, ev = dse_company.adjust_candles(raw)
        self.assertEqual(ev, [])
        self.assertEqual([b["c"] for b in bars], [10, 8])

    def test_small_rounding_gap_ignored(self):
        from pipstock.analytics import dse_company
        bars, ev = dse_company.adjust_candles([[1, 100, 101, 99, 100.0, 5, 99], [2, 100, 101, 99, 100.5, 5, 100.04]])
        self.assertEqual(ev, [])


class Backtest(unittest.TestCase):
    def _series(self, n, tf, p=4000.0):
        import math, random
        random.seed(3)
        out = []
        for i in range(n):
            p *= 1 + 0.002 * math.sin(i / 40) + random.gauss(0, 0.0025)
            o = p * (1 + random.gauss(0, 0.0008))
            out.append({"t": 1_700_000_000 + i * tf, "o": o, "h": max(o, p) * 1.0015, "l": min(o, p) * 0.9985, "c": p, "v": 0})
        return out

    def test_runs_and_charges_spread(self):
        from pipstock.analytics import backtest as bt
        c1 = self._series(700, 3600)
        c4 = [{"t": g[0]["t"], "o": g[0]["o"], "h": max(x["h"] for x in g), "l": min(x["l"] for x in g), "c": g[-1]["c"], "v": 0}
              for g in (c1[k:k + 4] for k in range(0, len(c1) - 3, 4))]
        free, costly = bt.run("xauusd", c1, c4, 0.0), bt.run("xauusd", c1, c4, 2.0)
        self.assertGreater(len(free), 0)
        self.assertEqual(len(free), len(costly))
        a = [t["r"] for t in free if t["r"] is not None]
        b = [t["r"] for t in costly if t["r"] is not None]
        self.assertTrue(all(y < x for x, y in zip(a, b)))  # spread always lowers the result
        rep = bt.report({"xauusd": free}, {"xauusd": {"bars": 700}}, {"xauusd": 0})
        self.assertEqual(rep["overall"]["published"], len(free))
        self.assertEqual(rep["overall"]["triggered"] + rep["overall"]["expired_or_invalidated"], len(free))
        # no look-ahead: a plan is created at a bar close, before the bars that resolve it
        self.assertTrue(all(t["t"] >= c1[bt.WARMUP]["t"] for t in free))

    def test_weekly_job_skips_when_fresh(self):
        from pipstock import pipeline, store
        orig = store.read
        store.read = lambda name, default=None: {"ran_at": time.time() - 3600, "overall": {}} if name == "backtest" else orig(name, default)
        try:
            self.assertEqual(pipeline.job_backtest()["overall"], {})
        finally:
            store.read = orig


class DSECashFlow(unittest.TestCase):
    def test_nocfps_from_announcement(self):
        from pipstock.analytics import dse_company
        body = ("(Q3 Un-audited): EPS was Tk. (0.35) for January-March 2026 as against Tk. 0.14 for January-March 2025; "
                "EPS was Tk. (0.44) for July 2025-March 2026 as against Tk. 0.77 for July 2024-March 2025. "
                "NOCFPS was Tk. (0.55) for July 2025-March 2026 as against Tk. 1.05 for July 2024-March 2025. NAV per share was Tk. 35.70")
        cf = dse_company.cash_flow_per_share([{"title": "Q3 Financials", "date": "30 Apr 2026", "body": body}])
        self.assertEqual(cf["nocfps"], -0.55)
        self.assertEqual(cf["nocfps_prev"], 1.05)
        self.assertEqual(cf["period"], "July 2025-March 2026")
        self.assertEqual(cf["eps_same_period"], -0.44)  # the cumulative EPS, not the quarter's

    def test_cash_flag_uses_same_period_eps(self):
        from pipstock.analytics import dse_company
        a = dse_company.analyse("X", {"close": 100, "eps": 20, "nocfps": 15.0, "nocfps_eps": 16.08}, {})
        self.assertFalse(any(f["id"] == "cash_below_eps" for f in a["flags"]))  # 93% of same-period EPS: fine
        # against the annual EPS of 20 the same cash would look like 75% and be flagged wrongly
        b = dse_company.analyse("X", {"close": 100, "eps": 20, "nocfps": 2.0, "nocfps_eps": 16.08}, {})
        self.assertTrue(any(f["id"] == "cash_below_eps" for f in b["flags"]))

    def test_none_when_absent(self):
        from pipstock.analytics import dse_company
        self.assertIsNone(dse_company.cash_flow_per_share([{"body": "Dividend declared"}]))


class MarketHours(unittest.TestCase):
    def test_fx_open(self):
        from pipstock.timeutil import fx_open
        from datetime import datetime, timezone
        u = lambda *a: datetime(*a, tzinfo=timezone.utc)
        self.assertTrue(fx_open(u(2026, 10, 30, 20, 0)))   # Fri 16:00 New York (EDT)
        self.assertFalse(fx_open(u(2026, 10, 30, 21, 30)))  # Fri 17:30 New York
        self.assertFalse(fx_open(u(2026, 10, 31, 12, 0)))   # Saturday
        self.assertFalse(fx_open(u(2026, 11, 1, 21, 0)))    # Sun 16:00 New York (EST)
        self.assertTrue(fx_open(u(2026, 11, 1, 22, 30)))    # Sun 17:30 New York
        self.assertTrue(fx_open(u(2026, 11, 3, 3, 0)))      # Tuesday

    def test_weekend_reuses_forex_quotes(self):
        from pipstock import pipeline, store
        from pipstock.sources import prices
        old = {"xauusd": {"price": 3875.4, "status": "Verified", "sources": ["A"]}}
        calls = []
        o_read, o_write, o_quotes, o_open, o_app = store.read, store.write, prices.quotes, pipeline.fx_open, store.append_history
        store.read = lambda name, default=None: old if name == "quotes" else o_read(name, default)
        store.write = lambda *a, **k: None
        store.append_history = lambda *a, **k: None
        pipeline.fx_open = lambda: False
        def q(key):
            calls.append(key)
            return o_quotes(key)
        prices.quotes = q
        try:
            out = pipeline.job_prices()
        finally:
            store.read, store.write, prices.quotes, pipeline.fx_open, store.append_history = o_read, o_write, o_quotes, o_open, o_app
        self.assertTrue(out["xauusd"]["market_closed"])
        self.assertNotIn("xauusd", calls)          # no API call for gold on the weekend
        self.assertIn("btcusd", calls)             # crypto trades every day


class DSEMarket(unittest.TestCase):
    def test_market_summary_and_brief(self):
        from pipstock.sources import dse
        from pipstock.analytics import dse_company
        hist = dse.market_history()
        self.assertGreater(len(hist), 40)
        self.assertLess(hist[0]["date"], hist[-1]["date"])
        summ = {"GP": {"change_pct": -0.29, "value_mn": 16.0, "sector": "Telecom", "market_cap": 3.2e11},
                "ROBI": {"change_pct": 1.0, "value_mn": 9.0, "sector": "Telecom", "market_cap": 1.6e11},
                "SQURPHARMA": {"change_pct": 0.5, "value_mn": 40.0, "sector": "PharmaChem", "market_cap": 1.9e11},
                "ACI": {"change_pct": -1.0, "value_mn": 5.0, "sector": "PharmaChem", "market_cap": 1.3e10},
                "X": {"change_pct": 0.0, "value_mn": 0.2, "sector": "Bank", "market_cap": 1e9}}
        m = dse_company.market_summary(hist, summ)
        self.assertEqual((m["advancers"], m["decliners"], m["unchanged"]), (2, 2, 1))
        self.assertEqual(m["turnover_cr"], 412.0)
        self.assertEqual(m["most_traded"][0]["code"], "SQURPHARMA")
        self.assertAlmostEqual(m["chg_pct"], round(100 * (hist[-1]["dsex"] - hist[-2]["dsex"]) / hist[-2]["dsex"], 2))
        self.assertEqual({x["sector"] for x in m["sectors"]}, {"Telecom", "PharmaChem"})  # Bank has only one company
        self.assertEqual(dse.market_phase(), "closed")
        b = reports.daily_brief(time.time(), {}, [], {}, m, [])
        self.assertIn("DSEX", b["dse"]["en"])
        self.assertIn("Most traded: SQURPHARMA", b["dse"]["en"])
        self.assertIn("টির কমেছে", b["dse"]["bn"])

    def test_brief_without_index(self):
        b = reports.daily_brief(time.time(), {}, [], {}, {"advancers": 3}, [])
        self.assertIsNone(b["dse"]["en"])


class DSEAllCompanies(unittest.TestCase):
    def test_session_bar(self):
        from pipstock import pipeline
        from datetime import datetime, timedelta, timezone
        dh = timezone(timedelta(hours=6))
        sun = datetime(2026, 11, 1, 15, 0, tzinfo=dh)
        t = int(datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp())
        old = [[t - 3 * 86400, 238, 238.5, 237, 237.3, 67443]]
        feed = {"close": 240.0, "ycp": 237.3, "high": 241, "low": 237.5, "volume": 90000}
        # the day's range is the feed's own (low 237.5); the stand-in open stays inside it
        self.assertEqual(pipeline._dse_session_bar(old, feed, sun), [t, 237.5, 241, 237.5, 240.0, 90000, 237.3])
        gap = {**feed, "high": 199.0, "low": 189.0, "close": 190.3, "ycp": 201.1}   # opened below the previous close
        self.assertEqual(pipeline._dse_session_bar(old, gap, sun)[1:5], [199.0, 199.0, 189.0, 190.3])
        same = {"close": 237.3, "volume": 67443}
        self.assertIsNone(pipeline._dse_session_bar(old, same, sun))  # holiday: nothing new
        self.assertIsNone(pipeline._dse_session_bar(old, feed, datetime(2026, 10, 31, 15, 0, tzinfo=dh)))  # Saturday
        self.assertIsNone(pipeline._dse_session_bar(old, feed, datetime(2026, 11, 1, 9, 0, tzinfo=dh)))  # before the open

    def test_price_crosscheck(self):
        from pipstock import pipeline
        now = 1_800_000_000
        d = {"profile_at": now, "profile": {"stats": {"price": 237.3}}, "history_at": now, "candles": [[1, 1, 1, 1, 237.3, 1, 1]]}
        x = pipeline._dse_xcheck(d, {"close": 237.3}, now)
        self.assertEqual(x["status"], "Verified")
        self.assertEqual(len(x["checked"]), 2)
        bad = pipeline._dse_xcheck(dict(d, candles=[[1, 1, 1, 1, 245.5, 1, 1]]), {"close": 237.3}, now)
        self.assertEqual(bad["status"], "Mismatch")  # the archive disagrees by 3.5%
        later = pipeline._dse_xcheck({"profile_at": now - 10, "xcheck": x}, {"close": 237.3}, now)
        self.assertEqual(later["status"], "Verified")  # unchanged close keeps the last result
        moved = pipeline._dse_xcheck({"profile_at": now - 10, "xcheck": x}, {"close": 240.0}, now)
        self.assertEqual(moved["status"], "Single-source")

    def test_saved_docs_with_empty_timestamps(self):
        # company files written before any fetch carry profile_at/history_at = null; the job must cope
        import tempfile, json
        from pipstock import pipeline, store
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "output", "dse"))
        with open(os.path.join(d, "output", "dse", "GP.json"), "w") as f:
            json.dump({"data": {"profile_at": None, "history_at": None, "candles": [], "company": {}}}, f)
        orig = store.path
        store.path = lambda *a: os.path.join(d, *a)
        try:
            summary, _ = pipeline.job_dse(news=[])
        finally:
            store.path = orig
        self.assertIn("GP", summary)

    def test_write_if_changed(self):
        import tempfile, json
        from pipstock import store
        import pipstock
        d = tempfile.mkdtemp()
        orig = store.path
        store.path = lambda *a: os.path.join(d, *a)
        try:
            self.assertIsNotNone(store.write_if_changed("dse/XYZ", {"a": 1}))
            self.assertIsNone(store.write_if_changed("dse/XYZ", {"a": 1}))
            self.assertIsNotNone(store.write_if_changed("dse/XYZ", {"a": 2}))
            with open(os.path.join(d, "output", "dse", "XYZ.json")) as f:
                self.assertEqual(json.load(f)["data"], {"a": 2})
        finally:
            store.path = orig


class USStocks(unittest.TestCase):
    def test_sec_annual_ignores_quarters(self):
        from pipstock.sources import us
        facts = {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": [
            {"start": "2024-10-01", "end": "2025-09-30", "val": 6.0, "form": "10-K", "filed": "2025-11-01"},
            {"start": "2025-07-01", "end": "2025-09-30", "val": 1.5, "form": "10-K", "filed": "2025-11-01"},
            {"start": "2023-10-01", "end": "2024-09-30", "val": 5.0, "form": "10-K", "filed": "2024-11-01"},
            {"start": "2023-10-01", "end": "2024-09-30", "val": 5.1, "form": "10-K", "filed": "2025-11-01"}]}}}}}
        a = us._annual(facts, ["EarningsPerShareDiluted"], "USD/shares")
        self.assertEqual([x["value"] for x in a], [5.1, 6.0])  # restated value wins, quarter ignored

    def test_valuation(self):
        from pipstock.analytics import us_company
        a = us_company.analyse("KO", 70.0, {"eps": [{"end": "2025-12-31", "value": 2.5}], "dps": [{"end": "2025-12-31", "value": 2.1}],
                                            "revenue": [], "net_income": []}, [])
        self.assertEqual(a["pe"], 28.0)
        self.assertEqual(a["dividend_yield"], 3.0)
        self.assertEqual(a["payout_ratio"], 84.0)

    def test_ticker_case(self):
        self.assertIn("KO", classify.companies_in("KO raises its dividend"))
        self.assertNotIn("KO", classify.companies_in("The fighter won by ko in round two"))
        self.assertIn("AAPL", classify.companies_in("Apple's iPhone sales beat estimates"))

    def test_bsec_is_not_sec(self):
        s = classify.classify({"title": "BSEC fines four brokerages for bending margin rules", "summary": "", "weight": 0.9, "ts": time.time()})
        self.assertNotIn("us_stocks", s["assets"])
        self.assertIn("dse", s["assets"])

    def test_eth_hack_rule(self):
        s = classify.classify({"title": "Ethereum bridge hack drains $50 million", "summary": "", "weight": 0.9, "ts": time.time()})
        self.assertEqual(s["impact"].get("ethusd"), -1)



class ShariahScreen(unittest.TestCase):
    def test_rules(self):
        from pipstock.analytics import shariah as sh
        self.assertEqual(sh.screen("BRACBANK", "BRAC Bank PLC.", "Bank", {}, 1e10)["r"], ["conv_bank"])
        self.assertEqual(sh.screen("ISLAMIBANK", "Islami Bank Bangladesh PLC.", "Bank", {"loan_long_mn": 9e9}, 1e10)["s"], "pass")
        self.assertEqual(sh.screen("EXIMBANK", "Export Import (Exim) Bank", "Bank", {}, 1)["r"], ["suspended_merger"])  # merged, shares at zero
        self.assertEqual(sh.screen("UNIQUEHRL", "Unique Hotel & Resorts", "TravelLeisur", {"loan_short_mn": 0}, 1e9)["r"], ["hotel"])
        avg = sh.screen("X", "X Ltd", "Textile", {"loan_short_mn": 300}, 1e9, avg_market_cap=2e9)   # average value is used when given
        self.assertEqual((avg["s"], avg["d"], avg["b"]), ("pass", 15.0, "avg"))
        self.assertEqual(sh.screen("TAKAFULINS", "Takaful Islami Insurance PLC", "Insurance", {}, 1)["s"], "pass")
        self.assertEqual(sh.screen("BATBC", "British American Tobacco", "FoodAllied", {"loan_short_mn": 0}, 1e11)["r"], ["tobacco"])
        ok = sh.screen("X", "X Ltd", "Textile", {"loan_short_mn": 100, "loan_long_mn": 200}, 1e9)   # 300 mn of 1,000 mn = 30%
        self.assertEqual((ok["s"], ok["d"]), ("pass", 30.0))
        high = sh.screen("X", "X Ltd", "Textile", {"loan_short_mn": 300, "loan_long_mn": "50"}, 1e9)
        self.assertEqual((high["s"], high["d"], high["r"][-1]), ("fail", 35.0, "debt_high"))
        for cap, mcap in (({}, 1e9), ({"loan_short_mn": None}, 1e9), ({"loan_short_mn": 5}, None), (None, 0), ("junk", "x")):
            self.assertEqual(sh.screen("X", "X", "Textile", cap, mcap)["s"], "unknown")
        self.assertEqual(sh.screen(None, None, None, None, None)["s"], "unknown")


class FundNav(unittest.TestCase):
    def test_parse(self):
        from pipstock.analytics import dse_company as dc
        ann = [
            {"title": "Daily NAV", "date": "29 Oct 2026", "body": "On the close of operation on 28-Oct-2026, the Fund has reported Net Asset Value (NAV) of Tk. 6.12 per unit on the basis of current market price and Tk. 11.52 per unit on the basis of cost price against face value of Tk. 10.00"},
            {"title": "Daily NAV", "date": "19 Oct 2026", "body": "On the close of operation on October 18, 2026, the Fund has reported Net Asset Value (NAV) of Tk. 6.14 per unit on the basis of current market price and Tk. 11.52 per unit on the basis of cost price"},
            {"title": "Daily NAV", "date": "27 Oct 2026", "body": "On the close of operation on 26-Oct-2026, the Fund has reported Net Asset Value (NAV) of Tk. 6.00 per unit on the basis of current market price and Tk. 11.50 per unit on the basis of cost price"},
            {"title": "Daily NAV (Revised)", "date": "27 Oct 2026", "body": "On the close of operation on 26-Oct-2026, the Fund has reported Net Asset Value (NAV) of Tk. 6.14 per unit on the basis of current market price and Tk. 11.52 per unit on the basis of cost price"},
            {"title": "Daily NAV", "date": "26 Oct 2026", "body": "On the close of operation on 25-Nov-2026, the Fund has reported Net Asset Value (NAV) of Tk. 9.36 per unit on the basis of current market price and Tk. 10.38 per unit on the basis of cost price"},
            {"title": "Daily NAV", "body": "garbage"}, {"title": None}, "junk", {"title": "Dividend", "body": "NAV of Tk. 9 per unit on the basis of market price"}]
        r = dc.fund_navs(ann)
        self.assertEqual([x["date"] for x in r], ["2026-10-28", "2026-10-26", "2026-10-18"])   # the typo date 25-Nov is dropped (26-Oct already has a value)
        self.assertEqual((r[0]["market"], r[0]["cost"]), (6.12, 11.52))
        self.assertEqual(r[1]["market"], 6.14)   # the revised notice wins
        self.assertEqual(dc.fund_navs(None), [])

if __name__ == "__main__":
    unittest.main()
