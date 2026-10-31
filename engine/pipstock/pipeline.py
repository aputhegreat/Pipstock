"""Jobs. Each job reads sources, runs analysis and writes output/<name>.json.
A failing source never stops a job: it is logged in output/status.json and
the site shows the last good value with its age."""

import time
from datetime import datetime, timezone

from . import load_config, store
from .http import FetchError
from .sources import prices, macro as macro_src, news as news_src, dse as dse_src, us as us_src
from .analytics import crosscheck, signals as sigmod, tracker, exposure, dse_company, portfolio, us_company, indicators as ind, technicals
from .news import dedupe, classify
from .nlg import reports
from .timeutil import sessions, fx_weekly_close, next_dse_open, dst_notes, fmt_dhaka

UNI = load_config("universe")
INST = UNI["instruments"]
RULES = load_config("rules")
_status = {}


def _ok(job, **kw):
    _status[job] = {"ok": True, "at": store.now_iso(), **kw}


def _fail(job, err):
    from .http import redact
    _status[job] = {"ok": False, "at": store.now_iso(), "error": redact(err)[:200]}


def save_status(merge=True):
    """A full run replaces the file; a single job only updates its own entries."""
    prev = (store.read("status", {}) or {}) if merge else {}
    prev.update(_status)
    store.write("status", prev)


# ------------------------------------------------------------------ prices
def job_prices():
    out, srcs = {}, set()
    for key in INST:
        a, b = prices.quotes(key)
        xc = crosscheck.verify(key, a, b)
        out[key] = xc
        srcs.update(xc.get("sources", []))
        store.append_history("quotes", {"t": int(time.time()), "key": key, **{k: xc.get(k) for k in ("price", "status", "sources")}})
    store.write("quotes", out, srcs)
    _ok("prices", instruments=len(out), mismatches=[k for k, v in out.items() if v["status"] == "Mismatch"])
    return out


def job_candles(tfs=("1H", "4H", "1D")):
    out, srcs = {}, set()
    for key in INST:
        out[key] = {}
        for tf in tfs:
            try:
                rows, src = prices.candles(key, tf)
                out[key][tf] = rows[-400:]
                srcs.add(src)
            except FetchError as e:
                _fail(f"candles:{key}:{tf}", e)
    store.write("candles", out, srcs)
    _ok("candles", sets=sum(len(v) for v in out.values()))
    return out


# ------------------------------------------------------------------ macro etc.
def job_macro():
    snap, errors = macro_src.macro_snapshot()
    cot = {}
    for key, name in load_config("sources")["positioning"]["cftc"]["markets"].items():
        try:
            cot[key] = macro_src.cftc_positioning(name)
        except (FetchError, KeyError, ValueError) as e:
            errors.append(f"cftc {key}: {e}")
    try:
        fng = macro_src.fear_greed()
    except (FetchError, KeyError) as e:
        fng = None
        errors.append(f"fear_greed: {e}")
    store.write("macro", {"fred": snap, "cot": cot, "fear_greed": fng}, ["FRED", "CFTC", "alternative.me"])
    if errors:
        _fail("macro", "; ".join(errors))
    else:
        _ok("macro", series=len(snap))
    return snap, cot, fng


def job_calendar():
    try:
        ev = macro_src.economic_calendar()
        store.write("calendar", ev, ["Forex Factory (unofficial feed)"])
        _ok("calendar", events=len(ev))
        return ev
    except FetchError as e:
        _fail("calendar", e)
        return store.read("calendar", []) or []


# ------------------------------------------------------------------ news
def job_news(contexts=None):
    raw, feed_status = news_src.collect()
    now = time.time()
    ncfg = load_config("sources")["news"]
    ages = {f["id"]: f.get("max_age_hours", ncfg["max_age_hours"]) for f in ncfg["feeds"]}
    fresh = [x for x in raw if not x.get("ts") or now - x["ts"] <= ages.get(x.get("source_id"), ncfg["max_age_hours"]) * 3600]
    stories = classify.rank(dedupe.cluster(fresh, RULES["news"]["dedupe_jaccard"]), now)
    metas = {k: {**v} for k, v in INST.items()}
    for s in stories:
        s["card"] = reports.news_card(s, contexts or {}, metas)
        s["time_dhaka"] = fmt_dhaka(datetime.fromtimestamp(s["ts"], timezone.utc)) if s.get("ts") else None
    by_asset = {}
    for s in stories:
        for a in s["assets"] + s["companies"]:
            by_asset.setdefault(a, [])
            if len(by_asset[a]) < RULES["news"]["max_items_per_asset"]:
                by_asset[a].append(s["link"])
    store.write("news", {"stories": stories[:120], "by_asset": by_asset, "feeds": feed_status}, [s["source"] for s in stories])
    _ok("news", stories=len(stories), feeds_ok=sum(1 for f in feed_status.values() if f["ok"]), feeds=len(feed_status))
    return stories


# ------------------------------------------------------------------ analysis + signals
def _extreme(daily):
    c = [x["c"] for x in daily]
    last = c[-1]
    n_low = next((i for i in range(1, len(c)) if c[-1 - i] <= last), len(c) - 1)
    n_high = next((i for i in range(1, len(c)) if c[-1 - i] >= last), len(c) - 1)
    if n_low >= n_high and n_low >= 5:
        return {"kind": "low", "bars": n_low}
    if n_high >= 5:
        return {"kind": "high", "bars": n_high}
    return None


def job_analysis(candles=None, quotes=None, events=None, news=None, macro=None):
    candles = candles or store.read("candles", {})
    quotes = quotes or store.read("quotes", {})
    events = events if events is not None else store.read("calendar", []) or []
    news = news if news is not None else (store.read("news", {}) or {}).get("stories", [])
    m = macro or store.read("macro", {}) or {}
    now = int(time.time())
    hist = store.read_history("signals")
    active = {}
    for s in hist:  # latest state per id
        active[s["id"]] = s
    open_plans = [s for s in active.values() if not s.get("closed")]
    inst_out, contexts, new_signals = {}, {}, []
    for key, meta in INST.items():
        cs = candles.get(key, {})
        if "1H" not in cs or "4H" not in cs or len(cs["1H"]) < 80:
            continue
        q = quotes.get(key, {"status": "Unavailable"})
        others = [p for p in open_plans if p["key"] == key]
        plan, ctx = (None, None)
        relevant = [e for e in events if e["country"] in ("USD", "EUR", "GBP", "JPY", "All") and (INST[key]["market"] != "crypto" or e["country"] == "USD")]
        if not others:
            plan, ctx = sigmod.build_plan(key, "1H", cs["1H"], cs["4H"], relevant, q, [], now)
        else:
            _, ctx = sigmod.build_plan(key, "1H", cs["1H"], cs["4H"], relevant, q, others, now)
        contexts[key] = ctx
        daily = cs.get("1D") or cs["4H"]
        price = q.get("price") or cs["1H"][-1]["c"]
        chg = 100 * (price - daily[-2]["c"]) / daily[-2]["c"] if len(daily) > 1 and daily[-2]["c"] else None
        drv = reports.drivers_for(key, m.get("fred", {}), (m.get("cot") or {}).get(key), m.get("fear_greed"))
        inews = [s for s in news if key in s.get("impact", {})][:3]
        win = [e for e in relevant if now <= e["ts"] <= now + 24 * 3600 and e["impact"] >= 3]
        rep = reports.instrument_report(key, meta, price, chg, ctx, plan, drv, inews, win, now, _extreme(daily) if cs.get("1D") else None)
        if plan:
            plan["published_at"] = now
            plan["state"] = "PENDING"
            store.append_history("signals", _serial(plan))
            new_signals.append(plan)
        inst_out[key] = {"label": meta["label"], "price": price, "change_pct": None if chg is None else round(chg, 2), "check": q,
                         "bias": rep["bias"], "summary": rep["summary"], "headline": rep["headline"], "body": rep["body"],
                         "regime": ctx["regime"], "htf_regime": ctx["htf_regime"], "momentum": ctx["momentum"],
                         "zones": ctx["zones"], "no_trade_zone": ctx["no_trade_zone"], "atr": ctx["atr"], "patterns": ctx["patterns"],
                         "plan": _serial(plan) if plan else (_serial(others[-1]) if others else None)}
    plans_now = [p for p in [v["plan"] for v in inst_out.values()] if p]
    expo = exposure.net_legs(plans_now)
    store.write("analysis", {"instruments": inst_out, "exposure": expo}, ["Pipstock rules engine"])
    _ok("analysis", instruments=len(inst_out), new_signals=[s["id"] for s in new_signals])
    return inst_out, contexts


def _serial(p):
    if not p:
        return None
    keep = ("id", "key", "tf", "setup", "direction", "entry", "sl", "tps", "conviction", "score", "rr1", "valid_until", "created",
            "published_at", "state", "management", "invalidation", "why", "checks", "fill", "hit", "realised", "events", "closed", "r", "last_t")
    return {k: p[k] for k in keep if k in p}


def job_track(candles=None):
    candles = candles or store.read("candles", {})
    latest = {}
    for s in store.read_history("signals"):
        latest[s["id"]] = s
    updated = []
    for sid, s in latest.items():
        if s.get("closed"):
            updated.append(s)
            continue
        cs = (candles.get(s["key"]) or {}).get("1H") or []
        e = tracker.evaluate(s, cs)
        if e.get("state") != s.get("state"):
            store.append_history("signals", _serial(e))
        updated.append(e)
    st = tracker.stats(updated)
    store.write("track_record", {"signals": [_serial(x) for x in sorted(updated, key=lambda z: -z["created"])], "stats": st,
                                 "text": reports.performance_text(st)}, ["Pipstock signal log"])
    _ok("track", signals=len(updated), closed=st["closed"])
    return updated, st


# ------------------------------------------------------------------ DSE
def job_dse(news=None):
    prices_, status = dse_src.dayend()
    missing = [c for c in UNI["dse_coverage"] if c not in prices_]
    if missing and len(prices_) > 50:  # the feed worked but these codes are not in it: renamed or delisted?
        status["not_in_feed"] = {c: sorted(k for k in prices_ if k[:3] == c[:3])[:5] for c in missing}
    companies = {}
    for code in UNI["dse_coverage"]:
        rec = dict(prices_.get(code, {}))
        try:
            rec.update(dse_src.company(code))
        except (FetchError, FileNotFoundError):
            pass
        hist = [h for h in store.read_history("dse_dayend") if h.get("code") == code][-20:]
        vols = [h["volume"] for h in hist if h.get("volume")]
        vals = [h["value_mn"] for h in hist if h.get("value_mn")]
        if rec.get("volume"):
            vols.append(rec["volume"])
        if rec.get("value_mn"):
            vals.append(rec["value_mn"])
        rec["avg_volume_20"] = sum(vols) / len(vols) if vols else None
        rec["avg_value_mn_20"] = sum(vals) / len(vals) if vals else None
        try:
            rec["_candles"] = dse_src.history(code)
        except (FetchError, FileNotFoundError, ValueError):
            rec["_candles"] = []
        companies[code] = rec
        if rec.get("close"):
            store.append_history("dse_dayend", {"date": rec.get("date") or store.now_iso()[:10], "code": code, "close": rec["close"],
                                                "volume": rec.get("volume"), "value_mn": rec.get("value_mn")})
    med = dse_company.sector_medians(companies)
    news = news if news is not None else (store.read("news", {}) or {}).get("stories", [])
    out = {}
    for code, rec in companies.items():
        a = dse_company.analyse(code, rec, med)
        cn = [s for s in news if code in s.get("companies", [])]
        nm = rec.get("name") or (UNI["dse_aliases"].get(code) or [code])[0].title()
        pr = rec.get("profile") or {}
        cd = rec.get("_candles") or []
        out[code] = {**a, "name": nm, "sector": rec.get("sector"), "category": rec.get("category"), "source": rec.get("source"),
                     "mismatch": rec.get("mismatch"), "note": reports.company_note(code, nm, a, cn),
                     "news": [s["link"] for s in cn[:5]], "profile": pr, "technicals": technicals.summary(cd),
                     "candles": [[x["t"], x["o"], x["h"], x["l"], x["c"], x["v"]] for x in cd[-260:]],
                     "events": dse_company.group_events(pr.get("announcements") or [], pr.get("dividends") or [])}
    for code, v in out.items():
        v["peers"] = dse_company.peers(code, out)
    store.write("dse", {"companies": out, "sector_pe_median": med, "sources_status": status}, ["DSE", "Manual entry"])
    _ok("dse", companies=len(out), with_price=sum(1 for v in out.values() if v["price"]))
    return out, companies


def job_portfolio_reviews(companies):
    """Review every saved portfolio in data/portfolios/*.json (one file per user)."""
    import glob, json, os
    from . import path
    res = {}
    for f in glob.glob(path("data", "portfolios", "*.json")):
        with open(f, encoding="utf-8") as fh:
            u = json.load(fh)
        r = portfolio.review(u["holdings"], companies, u.get("profile", "balanced"), u.get("limits"), u.get("fee_pct", 0.4))
        r["text"] = reports.portfolio_text(r)
        res[os.path.basename(f)[:-5]] = r
    store.write_private("portfolio_reviews", res)  # personal data: never in output/
    _ok("portfolio", users=len(res))
    return res


# ------------------------------------------------------------------ US stocks
def job_us(news=None):
    news = news if news is not None else (store.read("news", {}) or {}).get("stories", [])
    out, srcs, errors = {}, set(), []
    try:
        ciks = us_src.cik_map()
    except FetchError as e:
        ciks = {}
        errors.append(f"SEC tickers: {e}")
    for sym, meta in UNI.get("us_stocks", {}).items():
        try:
            a, b = None, None
            try:
                a = us_src.quote(sym)
            except (FetchError, KeyError, ValueError) as e:
                errors.append(f"{sym} quote: {e}")
            try:
                b = us_src.quote_check(sym)
            except (FetchError, KeyError, ValueError):
                pass
            # US quotes are judged against the last close, not the wall clock: outside New York hours they are old by design
            xc = crosscheck.verify("us", a, b, now=max(q["ts"] for q in (a, b) if q) if (a or b) else None)
            candles, csrc = us_src.daily(sym)
            srcs.update(xc.get("sources", [])); srcs.add(csrc)
            price = xc.get("price") or candles[-1]["c"]
            try:
                fund = us_src.fundamentals(sym, ciks); srcs.add("SEC EDGAR")
            except (FetchError, KeyError) as e:
                fund = {"eps": [], "dps": [], "revenue": [], "net_income": []}
                errors.append(f"{sym} SEC: {e}")
            an = us_company.analyse(sym, price, fund, candles)
            cn = [s for s in news if sym in s.get("companies", [])]
            out[sym] = {**an, "name": meta["name"], "check": xc, "note": reports.us_note(sym, meta["name"], an, cn),
                        "news": [s["link"] for s in cn[:5]], "candles": candles[-260:]}
        except FetchError as e:
            errors.append(f"{sym}: {e}")
    store.write("us", {"companies": out}, srcs)
    if errors:
        _fail("us", "; ".join(errors)[:200])
    else:
        _ok("us", companies=len(out))
    return out


# ------------------------------------------------------------------ brief
def job_brief(inst=None, events=None, macro=None):
    inst = inst or (store.read("analysis", {}) or {}).get("instruments", {})
    events = events if events is not None else store.read("calendar", []) or []
    m = macro or store.read("macro", {}) or {}
    tr = store.read("track_record", {}) or {}
    now = int(time.time())
    yday = [s for s in tr.get("signals", []) if s.get("closed") and now - (s.get("last_t") or 0) < 30 * 3600]
    for s in yday:
        s["label"] = INST[s["key"]]["label"]
    b = reports.daily_brief(now, m.get("fred", {}), events, inst, store.read("dse_market"), yday)
    ses = sessions()
    b["sessions"] = {k: [fmt_dhaka(v[0], False), fmt_dhaka(v[1], False)] for k, v in ses.items()}
    b["weekly_close"] = fmt_dhaka(fx_weekly_close())
    nd = next_dse_open()
    b["next_dse_open"] = fmt_dhaka(nd) if nd else None
    b["clock_changes"] = dst_notes()
    store.write("brief", b, ["Pipstock rules engine"])
    _ok("brief")
    return b


# ------------------------------------------------------------------ all
def safe(name, fn, *args, default=None):
    """Run one job; an unexpected error is recorded in status.json and the run carries on."""
    try:
        return fn(*args)
    except Exception as e:  # noqa: BLE001 - one broken source must not stop the other jobs
        import traceback
        _fail(name, f"{type(e).__name__}: {e} @ {traceback.extract_tb(e.__traceback__)[-1].name}")
        return default


def run_all():
    q = safe("prices", job_prices, default={})
    c = safe("candles", job_candles, default={})
    mac, cot, fng = safe("macro", job_macro, default=({}, {}, None))
    m = {"fred": mac, "cot": cot, "fear_greed": fng}
    ev = safe("calendar", job_calendar, default=[])
    inst, ctx = safe("analysis", job_analysis, c, q, ev, [], m, default=({}, {}))
    st = safe("news", job_news, ctx, default=[])
    inst, ctx = safe("analysis", job_analysis, c, q, ev, st, m, default=(inst, ctx))  # second pass adds news to reports
    safe("track", job_track, c)
    dse_out, companies = safe("dse", job_dse, st, default=({}, {}))
    safe("us", job_us, st)
    safe("portfolio", job_portfolio_reviews, companies)
    safe("brief", job_brief, inst, ev, m)
    store.write("manifest", {"files": ["quotes", "candles", "macro", "calendar", "news", "analysis", "track_record", "dse", "us", "brief", "status"],
                             "engine": "rules + templates (no AI model)"})
    save_status(merge=False)
