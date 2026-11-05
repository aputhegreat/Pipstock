"""Jobs. Each job reads sources, runs analysis and writes output/<name>.json.
A failing source never stops a job: it is logged in output/status.json and
the site shows the last good value with its age."""

import os
import re
import time
from datetime import datetime, timedelta, timezone

from . import load_config, store, schema
from .http import FetchError
from .sources import prices, macro as macro_src, news as news_src, dse as dse_src, us as us_src
from .analytics import crosscheck, signals as sigmod, tracker, exposure, dse_company, portfolio, us_company, technicals, backtest as bt
from .news import dedupe, classify
from .nlg import reports
from .timeutil import sessions, fx_weekly_close, next_dse_open, dst_notes, fmt_dhaka, fx_open, us_stocks_closed_day

UNI = load_config("universe")
INST = UNI["instruments"]
RULES = load_config("rules")
_status = {}


_item_errors = []


def _clean_news(news):
    """Stories as the jobs expect them: dicts with list fields and text title/source/link."""
    return [dict(s, companies=[c for c in schema.as_list(s.get("companies")) if isinstance(c, str)],
                 assets=[c for c in schema.as_list(s.get("assets")) if isinstance(c, str)],
                 impact={k: v for k, v in schema.as_dict(s.get("impact")).items() if schema.num(v) is not None},
                 title=schema.text(s.get("title"), 300), source=schema.text(s.get("source"), 80), link=schema.text(s.get("link"), 500))
            for s in schema.dicts(news)]


def _item_error(job, item, e):
    """One item (a company, an instrument, a story) failed: record it and let the job carry on."""
    import traceback
    where = traceback.extract_tb(e.__traceback__)[-1] if e.__traceback__ else None
    from .http import redact
    _item_errors.append({"job": job, "item": str(item)[:60], "error": redact(f"{type(e).__name__}: {e}")[:140],
                         "at": f"{where.name}:{where.lineno}" if where else ""})


def _ok(job, **kw):
    _status[job] = {"ok": True, "at": store.now_iso(), **kw}


def _fail(job, err):
    from .http import redact
    _status[job] = {"ok": False, "at": store.now_iso(), "error": redact(err)[:200]}


def save_status(merge=True):
    """A full run replaces the file; a single job only updates its own entries."""
    prev = (store.read("status", {}) or {}) if merge else {}
    prev.update(_status)
    # items that failed on their own (the job carried on); visible here and in the run summary
    prev["item_errors"] = {"ok": True, "count": len(_item_errors), "examples": _item_errors[:15]}
    store.write("status", prev)


# ------------------------------------------------------------------ prices
def job_prices():
    out, srcs = {}, set()
    old = store.read("quotes", {}) or {}
    closed = not fx_open()
    for key in INST:
        if closed and INST[key]["market"] != "crypto" and (old.get(key) or {}).get("price"):
            out[key] = {**old[key], "market_closed": True}  # weekend: the last price stands, no API calls
            srcs.update(out[key].get("sources", []))
            continue
        a, b = prices.quotes(key)
        xc = crosscheck.verify(key, a, b)
        if xc.get("note") == "second source too old to compare":   # check the older quote against that hour's bar
            try:
                xc = crosscheck.verify_at_time(xc, key, b, prices.twelvedata_candles(key, "1H"))
            except Exception:  # noqa: BLE001 - no candles: the price stays Single-source
                pass
        out[key] = xc
        srcs.update(xc.get("sources", []))
        store.append_history("quotes", {"t": int(time.time()), "key": key, **{k: xc.get(k) for k in ("price", "status", "sources")}}, keep=6000)   # about 3 months
    store.write("quotes", out, srcs)
    _ok("prices", instruments=len(out), mismatches=[k for k, v in out.items() if v["status"] == "Mismatch"])
    return out


def job_candles(tfs=("1H", "4H", "1D")):
    out, srcs = {}, set()
    old = store.read("candles", {}) or {}
    closed = not fx_open()
    for key in INST:
        if closed and INST[key]["market"] != "crypto" and all((old.get(key) or {}).get(tf) for tf in tfs):
            out[key] = old[key]  # weekend: no new bars
            continue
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
    good = []
    for s in stories:
        try:
            s["card"] = reports.news_card(s, contexts or {}, metas)
            s["time_dhaka"] = fmt_dhaka(datetime.fromtimestamp(s["ts"], timezone.utc)) if s.get("ts") else None
            good.append(s)
        except Exception as e:  # noqa: BLE001 - one odd story must not drop the others
            _item_error("news", (s.get("title") or "")[:60], e)
    stories = good
    by_asset = {}
    for s in stories:
        for a in (s.get("assets") or []) + (s.get("companies") or []):
            by_asset.setdefault(a, [])
            if len(by_asset[a]) < RULES["news"]["max_items_per_asset"]:
                by_asset[a].append(s["link"])
    store.write("news", {"stories": stories[:120], "by_asset": by_asset, "feeds": feed_status}, [s["source"] for s in stories])
    off = [k for k, f in feed_status.items() if not f["ok"] and str(f.get("error", "")).startswith("disabled")]   # switched off on purpose
    _ok("news", stories=len(stories), feeds_ok=sum(1 for f in feed_status.values() if f["ok"]), feeds=len(feed_status) - len(off),
        feeds_off=len(off), failing=sorted(k for k, f in feed_status.items() if not f["ok"] and k not in off))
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
    news = _clean_news(news if news is not None else (store.read("news", {}) or {}).get("stories", []))
    m = macro or store.read("macro", {}) or {}
    now = int(time.time())
    hist = store.read_history("signals")
    active = {}
    for s in hist:  # latest state per id
        active[s["id"]] = s
    open_plans = [s for s in active.values() if not s.get("closed")]
    inst_out, contexts, new_signals = {}, {}, []
    for key, meta in INST.items():
        try:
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
        except Exception as e:  # noqa: BLE001 - one bad item must not stop the rest
            _item_error("analysis", key, e)
            continue
    # only plans still open (waiting or in the trade), the same set the home page lists as active
    plans_now = [p for p in [v["plan"] for v in inst_out.values()] if p and p.get("state", "PENDING") in ("PENDING", "TRIGGERED")]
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
        try:
            cs = (candles.get(s["key"]) or {}).get("1H") or []
            e = tracker.evaluate(s, cs)
            if e.get("state") != s.get("state"):
                store.append_history("signals", _serial(e))
            updated.append(e)
        except Exception as err:  # noqa: BLE001
            _item_error("track", sid, err)
            updated.append(s)
    st = tracker.stats(updated)
    store.write("track_record", {"signals": [_serial(x) for x in sorted(updated, key=lambda z: -z["created"])], "stats": st,
                                 "text": reports.performance_text(st)}, ["Pipstock signal log"])
    _ok("track", signals=len(updated), closed=st["closed"])
    return updated, st


# ------------------------------------------------------------------ DSE
CODE_RE = re.compile(r"[A-Z0-9&.\-]{1,20}")


def _dse_doc(code):
    """A company's saved file, with empty (null) fields replaced by their defaults."""
    return schema.dse_doc(store.read(f"dse/{code}", {}))


def _dse_session_bar(old, feed, now_dhaka):
    """Today's daily bar from the price feed, if DSE traded today (feed has no date of its own)."""
    days = UNI["dse_settings"].get("trading_days", ["Sun", "Mon", "Tue", "Wed", "Thu"])
    if now_dhaka.strftime("%a") not in days or now_dhaka.strftime("%H:%M") < UNI["dse_settings"]["session_dhaka"][0]:
        return None
    c, v = feed.get("close") or feed.get("ltp"), feed.get("volume") or 0
    if not c or not v:
        return None
    t = int(datetime(now_dhaka.year, now_dhaka.month, now_dhaka.day, tzinfo=timezone.utc).timestamp())
    last = old[-1] if old else None
    if last and last[0] < t and abs(last[4] - c) < 1e-9 and last[5] == v:
        return None  # unchanged since the last stored session: a holiday
    hi, lo = max(feed.get("high") or c, c), min(feed.get("low") or c, c)   # the feed's own range, never stretched
    # the feed has no opening price: the previous close stands in, held inside the day's real range,
    # until the day-end archive (which has the real open) replaces this bar
    o = feed.get("open") or min(max(feed.get("ycp") or c, lo), hi)
    return [t, o, hi, lo, c, v, feed.get("ycp")]


def _dse_xcheck(d, feed, now_s, tol_pct=0.5):
    """Compare the price feed's close with two other DSE sources: the company page (when it was read
    this run) and the day-end archive's last bar (when it was read this run). Otherwise keep the last
    result while the feed close is unchanged."""
    fc = feed.get("close") or feed.get("ltp")
    if not fc:
        return {"status": "Unavailable"}
    others = []
    if d.get("profile_at") == now_s:
        pp = ((d.get("profile") or {}).get("stats") or {}).get("price")
        if pp:
            others.append(("company page", pp))
    if d.get("history_at") == now_s and d.get("candles"):
        others.append(("day-end archive", d["candles"][-1][4]))
    if others:
        gaps = [(name, v, abs(v - fc) / fc * 100) for name, v in others]
        worst = max(gaps, key=lambda g: g[2])
        return {"status": "Verified" if worst[2] <= tol_pct else "Mismatch", "feed": fc,
                "checked": [{"source": n, "price": v, "gap_pct": round(g, 2)} for n, v, g in gaps], "at": now_s}
    old = d.get("xcheck") or {}
    if old.get("feed") == fc and old.get("status") in ("Verified", "Mismatch"):
        return old
    return {"status": "Single-source", "feed": fc}


def _dse_minimal(code, rec):
    """What a company page needs when its full analysis failed: today's price and nothing invented."""
    price = rec.get("close") or rec.get("ltp")
    return {"code": code, "price": price, "score": None, "parts": {}, "flags": [], "notes": [], "metrics": {}, "name": rec.get("name") or code,
            "sector": rec.get("sector"), "category": rec.get("category"), "source": rec.get("source"), "type": None, "mismatch": None,
            "note": {"en": [], "bn": []}, "news": [], "profile": {}, "technicals": None, "adjustments": [], "events": {}, "peers": []}


def job_dse(news=None):
    """Every company on DSE's main board. The price feed covers all of them each run; company pages and
    price history are refreshed in batches (stalest first), so each company is at most about a day old."""
    import time as _t
    cfg = load_config("sources")["dse"]
    t0 = _t.time()
    prices_, status = dse_src.dayend()
    prices_ = {c: schema.feed_row(r) for c, r in schema.as_dict(prices_).items() if isinstance(c, str) and CODE_RE.fullmatch(c)}
    from .analytics import dse_quality
    status["quality"] = dse_quality.check(prices_)   # raises when the feed as a whole looks wrong: the last good output stays
    now_dhaka = datetime.now(timezone(timedelta(hours=6)))
    codes = sorted(c for c in prices_ if CODE_RE.fullmatch(c))
    if len(codes) < 50:  # feed down: keep the companies we already know
        codes = sorted(set(codes) | set((store.read("dse", {}) or {}).get("companies", {}).keys()) | set(UNI["dse_coverage"]))
    docs = {c: _dse_doc(c) for c in codes}
    status["known_at_start"] = sum(1 for c in codes if docs[c].get("profile_at"))  # 0 here on a later run = the last output was not restored
    now_s = int(_t.time())
    # refresh order: never fetched, then no history, then oldest company page; history re-read every 2 weeks
    def due(c):
        d = docs[c]
        if not d.get("profile_at"):
            return (0, 0)
        if not d.get("candles") or len(d["candles"][-1]) < 7:  # no history, or history from before YCP was kept
            return (1, (d.get("profile_at") or 0))
        return (2, (d.get("profile_at") or 0))
    queue = sorted(codes, key=due)
    budget, limit_s = cfg.get("refresh_per_run", 70), cfg.get("refresh_seconds", 540)
    try:  # a manual run may ask for a bigger batch (whole number, 1-150); ~8 s per company
        b = int(os.environ.get("PIPSTOCK_DSE_REFRESH") or budget)
        if 1 <= b <= 150:
            budget, limit_s = b, max(limit_s, b * 9)
    except ValueError:
        pass
    refreshed = 0
    companies = {}
    for code in queue:
        try:
            d = dict(docs[code])
            feed = prices_.get(code, {})
            old_hist = bool(d.get("candles")) and len(d["candles"][-1]) < 7
            stale = now_s - (d.get("profile_at") or 0) > 20 * 3600 or old_hist
            if stale and refreshed < budget and _t.time() - t0 < limit_s:
                refreshed += 1
                try:
                    info = schema.as_dict(dse_src.company(code))
                    d["profile"] = schema.profile(info.pop("profile", None) or d.get("profile"))
                    d["company"] = schema.company(info)
                    d["profile_at"] = now_s
                except (FetchError, FileNotFoundError, ValueError) as e:
                    d.setdefault("errors", {})["profile"] = str(e)[:120]
                if not d.get("candles") or old_hist or now_s - (d.get("history_at") or 0) > 14 * 86400:
                    try:
                        h = dse_src.history(code)
                        if h:
                            d["candles"] = schema.candle_rows([[x.get("t"), x.get("o"), x.get("h"), x.get("l"), x.get("c"), x.get("v"), x.get("y")]
                                                           for x in schema.dicts(h)])[-400:]
                            d["history_at"] = now_s
                    except (FetchError, FileNotFoundError, ValueError) as e:
                        d.setdefault("errors", {})["history"] = str(e)[:120]
            d["xcheck"] = _dse_xcheck(d, feed, now_s)
            bar = _dse_session_bar(d.get("candles") or [], feed, now_dhaka)
            if bar:
                cs = [x for x in (d.get("candles") or []) if x[0] != bar[0]]
                d["candles"] = (cs + [bar])[-400:]
            rec = schema.company({**(d.get("company") or {}), **feed})
            cf = dse_company.cash_flow_per_share(((d.get("profile") or {}).get("announcements")) or [])
            if cf and cf.get("nocfps") is not None:
                rec["nocfps"], rec["nocfps_eps"] = cf["nocfps"], cf.get("eps_same_period")
                d["cash_flow"] = cf
            rec["avg_volume_20"] = (sum(x[5] for x in (d.get("candles") or [])[-20:]) / min(20, len(d["candles"]))) if d.get("candles") else None
            companies[code] = rec
            docs[code] = d
        except Exception as e:  # noqa: BLE001 - one bad company must not stop the other 393
            _item_error("dse", code, e)
            companies[code] = {**((docs[code].get("company")) or {}), **prices_.get(code, {})}
    status["refreshed"] = refreshed
    status["companies"] = len(codes)
    status["with_profile"] = sum(1 for c in codes if docs[c].get("profile"))
    status["with_history"] = sum(1 for c in codes if docs[c].get("candles"))
    med = dse_company.sector_medians(companies)
    news = _clean_news(news if news is not None else (store.read("news", {}) or {}).get("stories", []))
    news = _clean_news(news)
    full = {}
    for code in codes:
        try:
            d, rec = docs[code], companies[code]
            pr = d.get("profile") or {}
            a = dse_company.analyse(code, rec, med)
            cn = [s for s in news if code in s["companies"] or s.get("code") == code]
            nm = (pr.get("basic") or {}).get("name") or rec.get("name") or (UNI["dse_aliases"].get(code) or [code])[0].title()
            cd, adj = dse_company.adjust_candles(d.get("candles") or [])
            full[code] = {**a, "name": nm, "sector": rec.get("sector"), "category": rec.get("category"), "source": rec.get("source"),
                          "type": (pr.get("basic") or {}).get("type"), "mismatch": rec.get("mismatch"),
                          "note": reports.company_note(code, nm, a, cn), "news": [s["link"] for s in cn[:5]], "profile": pr,
                          "technicals": technicals.summary(cd), "adjustments": adj, "events": dse_company.group_events(pr.get("announcements") or [], pr.get("dividends") or [])}
        except Exception as e:  # noqa: BLE001 - one bad company must not stop the other 393
            _item_error("dse", code, e)
            full[code] = _dse_minimal(code, companies.get(code) or prices_.get(code, {}))
    for code, v in full.items():
        try:
            v["peers"] = dse_company.peers(code, full)
        except Exception as e:  # noqa: BLE001 - one bad company must not stop the other 393
            _item_error("dse", code, e)
            v["peers"] = []
    summary = {}
    for code, v in full.items():
        try:
            d, pr = docs[code], v["profile"] or {}
            st_, ra = pr.get("stats") or {}, pr.get("ratios") or {}
            feed = prices_.get(code, {})
            chg = round(100 * (feed["close"] - feed["ycp"]) / feed["ycp"], 2) if feed.get("close") and feed.get("ycp") else st_.get("change_pct")
            summary[code] = {"name": v["name"], "sector": v["sector"], "category": v["category"], "type": v["type"], "price": v["price"],
                             "change_pct": chg, "volume": feed.get("volume"), "value_mn": feed.get("value_mn"),
                             "pe": ra.get("pe") or v["metrics"].get("pe"), "eps": ra.get("eps"), "nav": ra.get("nav"),
                             "dividend_yield": ra.get("dividend_yield"), "market_cap": st_.get("market_cap"),
                             "free_float_pct": st_.get("free_float_pct"), "score": v["score"], "flags": v["flags"], "metrics": v["metrics"],
                             "note": v["note"], "updated": d.get("profile_at"), "has_detail": bool(pr),
                             "xcheck": (d.get("xcheck") or {}).get("status"), "price_check": feed.get("price_check")}
            detail = {k: v[k] for k in ("name", "sector", "category", "type", "price", "score", "flags", "metrics", "note", "news",
                                        "profile", "technicals", "adjustments", "events", "peers", "mismatch")}
            detail.update({"candles": d.get("candles") or [], "company": d.get("company") or {}, "profile_at": d.get("profile_at"), "xcheck": d.get("xcheck"), "cash_flow": d.get("cash_flow"),
                           "history_at": d.get("history_at"), "errors": d.get("errors")})
            store.write_if_changed(f"dse/{code}", detail, ["DSE"])
        except Exception as e:  # noqa: BLE001 - one bad company must not stop the other 393
            _item_error("dse", code, e)
            continue
    try:
        hist = dse_src.market_history()
        status["market_history"] = {"ok": True, "days": len(hist)}
    except (FetchError, FileNotFoundError, ValueError) as e:
        hist = []
        status["market_history"] = {"ok": False, "error": str(e)[:160]}
    market = dse_company.market_summary(hist, summary)
    xs = [v.get("xcheck") for v in summary.values()]
    status["xcheck"] = {k: xs.count(k) for k in ("Verified", "Mismatch", "Single-source", "Unavailable")}
    feed_value = sum(v.get("value_mn") or 0 for v in summary.values())
    total = schema.pos(schema.as_dict(hist[-1]).get("value_mn")) if hist else None
    if total and feed_value:
        # the price feed covers the main (PUBLIC) board only; DSE's summary adds block trades, bonds and other boards
        market["main_board"] = {"value_mn": round(feed_value, 1), "total_value_mn": total, "share_pct": round(100 * feed_value / total, 1)}
    try:
        market["phase"] = dse_src.market_phase()
    except (FetchError, FileNotFoundError, ValueError):
        market["phase"] = None
    store.write("dse_market", market, ["DSE"])
    store.write("dse", {"companies": summary, "market": market, "sector_pe_median": med, "sources_status": status}, ["DSE", "Manual entry"])
    _ok("dse", companies=len(summary), with_price=sum(1 for v in summary.values() if v["price"]), refreshed=refreshed,
        with_profile=status["with_profile"], with_history=status["with_history"])
    return summary, companies


def job_backtest(force=False):
    """Replay the signal rules on longer history, about once a week (output/backtest.json)."""
    cfg = RULES["backtest"]
    old = store.read("backtest", {}) or {}
    if not force and old.get("ran_at") and time.time() - old["ran_at"] < cfg["every_days"] * 86400:
        _ok("backtest", skipped="fresh")
        return old
    results, periods, errors = {}, {}, []
    for key in INST:
        try:
            c1, _ = prices.long_history(key, "1H")
            c4, _ = prices.long_history(key, "4H")
        except FetchError as e:
            errors.append(f"{key}: {str(e)[:100]}")
            continue
        if len(c1) < bt.WARMUP + 50:
            errors.append(f"{key}: only {len(c1)} bars")
            continue
        results[key] = bt.run(key, c1, c4, cfg["spread"].get(key, 0))
        periods[key] = {"from": c1[0]["t"], "to": c1[-1]["t"], "bars": len(c1)}
    out = {**bt.report(results, periods, cfg["spread"]), "ran_at": int(time.time()), "errors": errors}
    store.write("backtest", out, ["Twelve Data", "Binance", "Pipstock rules engine"])
    _ok("backtest", trades=out["overall"]["published"], triggered=out["overall"]["triggered"])
    return out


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
def job_us(news=None, force=False):
    old = store.read("us", {}) or {}
    if not force and us_stocks_closed_day() and (old.get("companies") or {}):
        _ok("us", skipped="weekend: no US session", companies=len(old["companies"]))
        return old
    news = _clean_news(news if news is not None else (store.read("news", {}) or {}).get("stories", []))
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
            q_used = a if a and xc.get("price") == a.get("price") else (b if b and xc.get("price") == b.get("price") else None)
            an = us_company.analyse(sym, price, fund, candles, prev_close=(q_used or {}).get("prev_close"), quote_ts=(q_used or {}).get("ts"))
            cn = [s for s in news if sym in s.get("companies", [])]
            out[sym] = {**an, "name": meta["name"], "check": xc, "note": reports.us_note(sym, meta["name"], an, cn),
                        "news": [s["link"] for s in cn[:5]], "candles": candles[-260:]}
        except FetchError as e:
            errors.append(f"{sym}: {e}")
        except Exception as e:  # noqa: BLE001 - one odd company must not drop the others
            _item_error("us", sym, e)
            if (old.get("companies") or {}).get(sym):
                out[sym] = old["companies"][sym]  # keep yesterday's page for it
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
def job_bdt():
    """Taka exchange rates (two sources compared) and the BAJUS gold reference -> output/bdt.json."""
    from .sources import fx_bdt
    out, used, errs = {}, [], {}
    try:
        out.update(fx_bdt.erapi())
        used.append("open.er-api.com")
    except Exception as e:  # noqa: BLE001
        errs["exchangerate-api"] = str(e)[:120]
    try:
        av = fx_bdt.alphavantage_usdbdt()
        if av:
            out["alphavantage"] = av
            used.append("alphavantage")
    except Exception as e:  # noqa: BLE001
        errs["alphavantage"] = str(e)[:120]
    a, b = (out.get("bdt") or {}).get("USD"), (out.get("alphavantage") or {}).get("usd_bdt")
    if a and b:
        out["usd_check"] = {"diff_pct": round(100 * (a - b) / b, 2), "ok": abs(a - b) / b < 0.015}
    out["gold"] = fx_bdt.gold_reference()
    try:   # a newer BAJUS price reported in the news (checked), kept between runs
        from datetime import datetime as _dt
        base = out["gold"]
        eff = base.get("effective") or ""
        try:
            eff_ts = _dt.strptime(eff, "%Y-%m-%d %H:%M").replace(tzinfo=timezone(timedelta(hours=6))).timestamp()
        except ValueError:
            eff_ts = 0
        xau = schema.pos(schema.as_dict(schema.as_dict(store.read("quotes", {})).get("xauusd")).get("price"))
        usd = (out.get("bdt") or {}).get("USD") or (out.get("alphavantage") or {}).get("usd_bdt")
        world22 = xau * usd / 31.1035 * 11.664 * 0.916 if xau and usd else None
        stories = schema.as_dict(store.read("news", {})).get("stories")
        prev = schema.as_dict(schema.as_dict(schema.as_dict(store.read("bdt", {})).get("gold")).get("from_news"))
        found = fx_bdt.gold_from_news(stories, base, world22)
        best = max([x for x in (found, prev) if x and x.get("ts")], key=lambda x: x["ts"], default=None)
        if best and best["ts"] > eff_ts:
            base["from_news"] = best
    except Exception as e:  # noqa: BLE001
        errs["gold-news"] = str(e)[:120]
    out["errors"] = errs
    if not out.get("bdt") and not out.get("alphavantage"):
        raise FetchError("no taka exchange rate source answered")
    store.write("bdt", out, sources=used)
    _ok("bdt", usd_bdt=a or b, check=(out.get("usd_check") or {}).get("diff_pct"))
    return out


def job_treasury(today=None):
    """Treasury bill and bond auction yields from Bangladesh Bank -> output/treasury.json.

    Each run keeps the auctions seen before (by date and ISIN), so the page can show how the
    yields moved; the newest 400 are kept."""
    from .sources import bb_treasury
    from .timeutil import to_dhaka
    today = today or to_dhaka(datetime.now(timezone.utc)).date()
    cur = bb_treasury.latest(today=today)
    prev = schema.as_dict(store.read("treasury", {}))
    hist = {}
    for a in list(prev.get("history") or []) + cur["auctions"]:
        if isinstance(a, dict) and isinstance(a.get("d"), str) and isinstance(a.get("cutoff"), (int, float)):
            hist[(a["d"], a.get("isin") or a.get("name"))] = {k: a.get(k) for k in ("d", "isin", "name", "kind", "days", "cutoff")}
    cur["history"] = sorted(hist.values(), key=lambda a: a["d"])[-400:]
    cur["source_url"] = bb_treasury.URL
    store.write("treasury", cur, sources=["Bangladesh Bank"])
    bill91 = next((a["cutoff"] for a in cur["auctions"] if a["kind"] == "bill" and a["days"] == 91), None)
    _ok("treasury", rows=len(cur["auctions"]), bill91=bill91, curve=len(cur["curve"]))
    return cur


def job_alerts(stories=None):
    """Telegram alerts from the PIPSTOCK_ALERTS rules (see pipstock/alerts.py)."""
    from . import alerts
    old = store.path("output", "alerts_state.json")  # earlier versions published sent-alert hashes; nothing is published now
    if os.path.exists(old):
        os.remove(old)
    st = alerts.run(stories=stories)
    _ok("alerts", **st)
    return st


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
    safe("bdt", job_bdt)
    safe("treasury", job_treasury)
    safe("alerts", job_alerts, st)
    safe("portfolio", job_portfolio_reviews, companies)
    safe("brief", job_brief, inst, ev, m)
    safe("backtest", job_backtest)
    store.write("manifest", {"files": ["quotes", "candles", "macro", "calendar", "news", "analysis", "track_record", "dse", "us", "brief", "backtest", "bdt", "treasury", "status"],
                             "engine": "rules + templates (no AI model)"})
    save_status(merge=False)
