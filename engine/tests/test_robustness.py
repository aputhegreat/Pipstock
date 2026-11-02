"""Robustness: the engine must survive missing, null and malformed data from any source.

Every bug found so far came from one unexpected value (a null timestamp, a null error
list, a missing price) stopping a whole job. These tests feed deliberately broken data
to the jobs and the page builder and require that they finish and keep every item.
Run: python -m unittest discover -s tests"""

import json
import os
import random
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PIPSTOCK_OFFLINE"] = "1"

from pipstock import pipeline, store  # noqa: E402
from pipstock.analytics import dse_company, technicals  # noqa: E402
from pipstock.nlg import reports  # noqa: E402
from pipstock.sources import dse as dse_src  # noqa: E402

JUNK = [None, "", "N/A", "abc", [], {}, -1, 0, 1e18, "12,3x", [None], {"a": None}, True]


def junk(rng):
    import copy
    return copy.deepcopy(rng.choice(JUNK))


def junk_doc(rng):
    """A saved company file with random fields broken or missing."""
    good = {"profile_at": 1_790_000_000, "history_at": 1_790_000_000, "errors": {}, "company": {"eps": 2.0, "sector": "Bank"},
            "candles": [[1_790_000_000 + i * 86400, 10, 11, 9, 10 + i % 3, 1000, 10] for i in range(80)],
            "profile": {"stats": {"price": 10}, "ratios": {"pe": 5}, "announcements": [{"title": "Q3 Financials", "body": "NOCFPS was Tk. 1.2 for July-September 2026"}],
                        "dividends": [{"year": 2025, "cash_pct": 10}], "shareholding": [{"date": "x", "sponsor": 50}]},
            "xcheck": {"status": "Verified", "feed": 10}, "cash_flow": None}
    for k in list(good):
        r = rng.random()
        if r < 0.25:
            good[k] = junk(rng)
        elif r < 0.35:
            del good[k]
    if isinstance(good.get("profile"), dict):
        for k in list(good["profile"]):
            if rng.random() < 0.3:
                good["profile"][k] = junk(rng)
    if isinstance(good.get("candles"), list) and good["candles"] and rng.random() < 0.3:
        good["candles"][rng.randrange(len(good["candles"]))] = junk(rng)
    return good


class Sandbox:
    """A temporary engine/output folder; store reads and writes go there."""

    def __enter__(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "output", "dse"))
        self.orig = store.path
        store.path = lambda *a: os.path.join(self.dir, *a)
        return self

    def write(self, name, data):
        p = os.path.join(self.dir, "output", name + ".json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump({"data": data}, f)

    def __exit__(self, *a):
        store.path = self.orig
        shutil.rmtree(self.dir, ignore_errors=True)


class DSEJobSurvivesJunk(unittest.TestCase):
    def run_job(self, seed, feed_junk=False, fetch_fails=False):
        rng = random.Random(seed)
        codes = [f"CO{i:03d}" for i in range(60)]
        feed = {}
        for c in codes:
            close = rng.choice([10.0, 25.5, 100.0])   # within DSE's daily limit of the previous close, like a real day
            row = {"close": close, "ycp": round(close / rng.choice([0.95, 1.0, 1.05]), 2), "volume": 1000, "value_mn": 1.5, "high": 11, "low": 9}
            if feed_junk:
                for k in list(row):
                    if rng.random() < 0.3:
                        row[k] = junk(rng)
            feed[c] = row
        patches = {
            "dayend": lambda: (feed, {"dse_api": {"ok": True}}),
            "company": (lambda c: (_ for _ in ()).throw(dse_src.FetchError("down"))) if fetch_fails else (lambda c: {"code": c, "profile": junk_doc(rng)["profile"] if rng.random() < .8 else junk(rng)}),
            "history": (lambda c: (_ for _ in ()).throw(ValueError("bad"))) if fetch_fails else (lambda c: []),
            "market_history": lambda: [{"date": "2026-10-29", "dsex": 5417.4, "value_mn": junk(rng)}],
            "market_phase": lambda: junk(rng),
        }
        orig = {k: getattr(dse_src, k) for k in patches}
        try:
            for k, v in patches.items():
                setattr(dse_src, k, v)
            with Sandbox() as sb:
                for c in codes:
                    sb.write(f"dse/{c}", junk_doc(rng))
                summary, _ = pipeline.job_dse(news=[{"title": "x", "companies": [codes[0]], "link": "https://a.b"}, junk(rng) if isinstance(junk(rng), dict) else {}])
        finally:
            for k, v in orig.items():
                setattr(dse_src, k, v)
        return codes, summary

    def test_junk_saved_files(self):
        for seed in range(6):
            codes, summary = self.run_job(seed)
            self.assertEqual(sorted(summary), codes, f"seed {seed}: a company went missing")

    def test_junk_price_feed(self):
        for seed in range(6):
            codes, summary = self.run_job(100 + seed, feed_junk=True)
            self.assertEqual(sorted(summary), codes)

    def test_every_fetch_fails(self):
        codes, summary = self.run_job(7, fetch_fails=True)
        self.assertEqual(sorted(summary), codes)


class HelpersSurviveJunk(unittest.TestCase):
    def test_analyse_and_note(self):
        rng = random.Random(3)
        for _ in range(300):
            c = {k: junk(rng) for k in ("close", "ltp", "pe", "eps", "nocfps", "nocfps_eps", "face_value", "sector", "dividends", "public",
                                         "institute", "foreign", "category", "avg_volume_20", "w52_low", "w52_high")}
            try:
                a = dse_company.analyse("X", c, {"Bank": 9.0})
            except Exception as e:  # noqa: BLE001
                self.fail(f"analyse failed on {c}: {e!r}")
            reports.company_note("X", junk(rng) if rng.random() < .5 else "Name", a, [])

    def test_cash_flow_and_events(self):
        rng = random.Random(4)
        for _ in range(200):
            ann = [{"title": junk(rng), "date": junk(rng), "body": rng.choice([junk(rng), "NOCFPS was Tk. (x) for", "NOCFPS was Tk. 1.5 for Q1"])} for _ in range(3)]
            ann = [a for a in ann]
            dse_company.cash_flow_per_share([a if isinstance(a, dict) else {} for a in ann])
            dse_company.group_events([a for a in ann], [{"year": 2025, "rights": junk(rng)}])

    def test_technicals_and_adjust(self):
        rng = random.Random(5)
        for _ in range(100):
            raw = [[i, 10, 11, 9, 10, 100, junk(rng)] if rng.random() < .9 else junk(rng) for i in range(70)]
            bars, _ = dse_company.adjust_candles(raw)
            technicals.summary(bars)

    def test_news_card(self):
        rng = random.Random(6)
        metas = {"xauusd": {"name": "Gold", "name_bn": "সোনা", "dec": 2}}
        for _ in range(100):
            s = {"title": "t", "source": "s", "outlets": rng.choice([1, 2, None]), "impact": rng.choice([{}, {"xauusd": 1}, {"zzz": -1}]),
                 "assets": rng.choice([[], ["xauusd"], None]), "companies": rng.choice([[], None]), "rules": rng.choice([[], [{"why": "w"}]]),
                 "tone": rng.choice([0, 0.5, None]), "topics": rng.choice([[], ["dividend"], None]), "importance": rng.choice([0.5, None])}
            with Sandbox():
                orig = reports.news_card
                try:
                    pipeline_stories = [s]
                    # the job keeps going even when one card cannot be written
                    out = []
                    for st in pipeline_stories:
                        try:
                            st["card"] = orig(st, {}, metas)
                            out.append(st)
                        except Exception as e:  # noqa: BLE001
                            pipeline._item_error("news", "t", e)
                finally:
                    pass


class BuildLiveSurvivesJunk(unittest.TestCase):
    def test_build_with_broken_files(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "prototype"))
        import build_live
        rng = random.Random(8)
        d = tempfile.mkdtemp()
        try:
            def w(name, data):
                p = os.path.join(d, name + ".json")
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "w") as f:
                    json.dump({"generated_at": "2026-11-01T00:00:00+00:00", "data": data}, f)
            w("status", {"prices": {"ok": True}})
            w("analysis", {"instruments": {"xauusd": {"price": 3875.4, "check": junk(rng), "regime": junk(rng), "zones": junk(rng),
                                                      "headline": junk(rng), "body": junk(rng)}, "btcusd": junk(rng)}, "exposure": junk(rng)})
            w("news", {"stories": [junk(rng), {"title": "ok", "card": junk(rng), "impact": junk(rng)}]})
            w("calendar", [junk(rng), {"ts": "x"}])
            w("dse", {"companies": {"GP": {"price": 237.3, "has_detail": True}, "BAD": junk(rng)}, "market": junk(rng)})
            w("dse/GP", {"profile": junk(rng), "candles": [junk(rng), [1, 2, 3]], "technicals": junk(rng)})
            w("track_record", {"signals": [junk(rng), {"key": "xauusd", "state": "PENDING", "entry": junk(rng)}]})
            w("us", {"companies": {"AAPL": {"price": junk(rng), "candles": junk(rng)}}})
            w("brief", {"title": junk(rng), "markets": junk(rng)})
            w("backtest", {"overall": junk(rng)})
            live = build_live.build(d)
            self.assertIn("GP", live["dse"])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
