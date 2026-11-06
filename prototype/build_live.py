"""Build a prototype page that shows the engine's latest real output.

    python3 prototype/build_live.py [engine/output] [out.html]

Reads the engine's public JSON files (quotes, analysis, candles, news, calendar,
brief, US companies, DSE companies, status), keeps only what the screens use,
and writes a copy of prototype/index.html with that snapshot inside it.
Without a snapshot the page shows its built-in sample data, as before.
No network access; personal data (engine/private) is never read.
"""

import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "engine"))
from pipstock.analytics.dse_company import adjust_candles, fund_navs  # same adjustment as the engine (bonus and rights issues)
from pipstock.nlg.announce import summarise  # plain-language notice summaries
from pipstock.analytics import dse_events  # dividend, record date and AGM dates from DSE news
from pipstock.analytics import shariah  # Shariah screen (rules in engine/config/shariah.json)
SRC = os.path.join(HERE, "index.html")
DHAKA = timezone(timedelta(hours=6))
MARKER = re.compile(r"/\*LIVE-START\*/.*?/\*LIVE-END\*/", re.S)
FX = {"xauusd", "eurusd", "gbpusd", "usdjpy", "usd"}
CRYPTO = {"btcusd", "ethusd"}
OFFICIAL = {"fed", "ecb", "dse-news", "sec-press"}
CAL_CCY = {"USD", "EUR", "GBP", "JPY", "CNY"}
CB_WORDS = re.compile(r"\b(rate|statement|press conference|minutes|speaks|monetary|policy)\b", re.I)


def load(folder, name):
    try:
        with open(os.path.join(folder, name + ".json"), encoding="utf-8") as f:
            d = json.load(f)
        return d.get("data"), d.get("generated_at")
    except (OSError, ValueError):
        return None, None


def num(x, nd=None):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        return None
    return round(x, nd) if nd is not None else x


def txt(x, n=600):
    # Angle brackets never appear in engine text; dropping them keeps every string inert in HTML.
    return x[:n].replace("<", "").replace(">", "") if isinstance(x, str) else ""


def dhaka(ts):
    return datetime.fromtimestamp(ts, DHAKA)


def hm(dt):
    return dt.strftime("%I:%M %p").lstrip("0")


def bars(rows, keep):
    out = []
    for r in (rows or [])[-keep:]:
        v = [num(r.get(k)) for k in ("t", "o", "h", "l", "c")]
        if None not in v and v[1] > 0:
            out.append([int(v[0])] + [num(x, 6) for x in v[1:]] + [num(r.get("v"), 0) or 0])
    return out


def zones(z, price, kind):
    xs = [(num(a.get("lo")), num(a.get("hi"))) for a in (z or {}).get(kind, [])]
    xs = [(lo, hi) for lo, hi in xs if lo is not None and hi is not None]
    xs.sort(key=lambda p: abs((p[0] + p[1]) / 2 - price))
    return [[lo, hi] for lo, hi in xs[:3]]


def ntz_txt(z, price):
    if isinstance(z, dict):
        z = [z.get("lo"), z.get("hi")]
    if not isinstance(z, (list, tuple)) or len(z) != 2 or None in [num(x) for x in z]:
        return ""
    nd = 0 if price >= 1000 else 2 if price >= 10 else 4
    return "–".join(f"{x:,.{nd}f}" for x in z)


def warn(what, e):
    print(f"warning: skipped one {what}: {type(e).__name__}: {str(e)[:100]}", file=sys.stderr)


def holding_change(rows):
    """Foreign, institutional and sponsor holdings (% of shares) in DSE's latest two monthly snapshots."""
    from datetime import datetime
    snaps = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        t = str(r.get("date") or "")
        ye = "year ended" in t.lower()
        try:
            d = datetime.strptime(t.split("(")[0].strip().rstrip(","), "%b %d, %Y").date()
        except ValueError:
            continue
        vals = {k: num(r.get(k)) for k in ("foreign", "institution", "sponsor", "public", "government")}
        if all(v is None for v in vals.values()):
            continue
        snaps.append((d, ye, vals))
    months = sorted([x for x in snaps if not x[1]], key=lambda x: x[0])
    if len(months) < 2:
        return None
    (d0, _, a), (d1, _, b) = months[-2], months[-1]
    out = {"d": d1.isoformat(), "p": d0.isoformat()}
    for k, short in (("foreign", "f"), ("institution", "i"), ("sponsor", "s")):
        if a.get(k) is not None and b.get(k) is not None:
            out[short] = [a[k], b[k]]   # [previous month, latest month], % of shares
    return out if len(out) > 2 else None


def _int(x):
    """A year such as "2024" or 2024 as an int, or None."""
    try:
        v = int(str(x).strip()[:4])
    except (TypeError, ValueError):
        return None
    return v if 1950 <= v <= 2100 else None


def screen_fields(det):
    """Small set of numbers the screener filters on, taken from a company's detail file."""
    D = lambda x: x if isinstance(x, dict) else {}  # noqa: E731
    t = D(det.get("technicals"))
    m = D(det.get("metrics"))
    r = D(t.get("returns"))
    out = {"rsi": num(t.get("rsi14"), 1), "s50": num(t.get("vs_sma50"), 2), "s200": num(t.get("vs_sma200"), 2),
           "rp": num(t.get("range_pos"), 0), "h52": num(t.get("high_52w"), 2), "l52": num(t.get("low_52w"), 2),
           "r1m": num(r.get("1m"), 2), "r3m": num(r.get("3m"), 2), "r1y": num(r.get("1y"), 2),
           "streak": num(m.get("cash_dividend_streak"), 0), "ya": num(m.get("yield_after_tax"), 2), "nocf": num(m.get("nocfps"), 2),
           "vva": num(t.get("volume_vs_avg"), 2)}
    return {k: v for k, v in out.items() if v is not None}


def build(folder):
    def clean_tree(v, depth=0):
        """Copy engine data keeping only plain values; strings lose angle brackets."""
        if depth > 6:
            return None
        if isinstance(v, dict):
            return {txt(str(k), 60): clean_tree(x, depth + 1) for k, x in list(v.items())[:80]}
        if isinstance(v, list):
            return [clean_tree(x, depth + 1) for x in v[:300]]
        if isinstance(v, str):
            return txt(v, 700)
        if isinstance(v, bool) or v is None:
            return v
        return num(v)

    status, gen = load(folder, "status")
    quotes, _ = load(folder, "quotes")
    analysis, _ = load(folder, "analysis")
    candles, _ = load(folder, "candles")
    news, _ = load(folder, "news")
    cal, _ = load(folder, "calendar")
    brief, _ = load(folder, "brief")
    us, _ = load(folder, "us")
    track, _ = load(folder, "track_record")
    dse, _ = load(folder, "dse")
    # a file can hold the wrong type after a broken run: make every top-level value what the code below expects
    D = lambda x: x if isinstance(x, dict) else {}
    Ls = lambda x: [i for i in x if isinstance(i, dict)] if isinstance(x, list) else []
    status, quotes, analysis, candles, news, brief, us, track, dse = (D(x) for x in (status, quotes, analysis, candles, news, brief, us, track, dse))
    cal = Ls(cal)
    for part in ("instruments",):
        analysis[part] = D(analysis.get(part))
    news["stories"] = Ls(news.get("stories"))
    us["companies"] = {k: v for k, v in D(us.get("companies")).items() if isinstance(v, dict)}
    track["signals"] = Ls(track.get("signals"))
    dse["companies"] = {k: v for k, v in D(dse.get("companies")).items() if isinstance(v, dict)}
    if not gen or not analysis:
        raise SystemExit("engine output not found or incomplete: " + folder)
    now = datetime.fromisoformat(gen).astimezone(DHAKA)
    live = {"generated": gen, "asof": now.strftime("%a %d %b %Y · ") + hm(now) + " Dhaka time",
            "today": now.strftime("%Y-%m-%d"), "now_min": now.hour * 60 + now.minute, "inst": {}, "candles": {},
            "news": [], "cal": [], "us": {}, "brief": None, "status": {}, "signals": [], "dse": {}, "dse_sector_pe": {}}

    for k, a in (analysis.get("instruments") or {}).items():
        try:
            price = num(a.get("price"))
            if not price:
                continue
            chk = a.get("check") or {}
            reg = a.get("regime") or {}
            srcs = [txt(s, 40) for s in chk.get("sources") or []]
            body = [txt(s, 300) for s in (a.get("body") or {}).get("en", [])][:3]
            live["inst"][k] = {"price": price, "chg": num(a.get("change_pct"), 2) or 0, "src": srcs[0] if srcs else "—",
                               "src2": srcs[1] if len(srcs) > 1 else "—", "xc": txt(chk.get("status"), 30) or "Single-source",
                               "time": hm(dhaka(chk["ts"])) if num(chk.get("ts")) else "", "ts": int(num(chk.get("ts")) or 0),
                               "regime": txt(reg.get("label"), 60).capitalize(), "atr": num(a.get("atr")),
                               "R": zones(a.get("zones"), price, "resistance"), "S": zones(a.get("zones"), price, "support"),
                               "drivers": body, "headline": {l: txt((a.get("headline") or {}).get(l), 300) for l in ("en", "bn")},
                               "summary": {l: txt((a.get("summary") or {}).get(l), 300) for l in ("en", "bn")},
                               "bias": txt(a.get("bias"), 20), "ntz": ntz_txt(a.get("no_trade_zone"), price)}
            cs = (candles or {}).get(k) or {}
            live["candles"][k] = {tf: bars(cs.get(tf), 320) for tf in ("1H", "4H", "1D") if cs.get(tf)}
        except Exception as e:  # noqa: BLE001 - skip one broken item, keep the page
            warn("instrument", e)
            continue

    us_codes = set((us or {}).get("companies", {}).keys())
    for s in (news or {}).get("stories", [])[:40]:
        try:
            a = set(s.get("assets") or []) | set(s.get("impact") or {})
            co = [c for c in s.get("companies") or [] if isinstance(c, str)][:6]
            mk = s.get("markets") or []
            tabs = []
            if "dse" in a or "bd_macro" in a or (set(co) - us_codes) or "dse" in mk:
                tabs.append("dse")
            if a & FX:
                tabs.append("fx")
            if a & CRYPTO:
                tabs.append("crypto")
            if "us_stocks" in a or (set(co) & us_codes) or "us" in mk:
                tabs.append("us")
            card = s.get("card") or {}
            link = s.get("link") if isinstance(s.get("link"), str) and s["link"].startswith("https://") else ""
            live["news"].append({"t": txt(s.get("title"), 300), "src": txt(s.get("source"), 60), "time": txt(s.get("time_dhaka"), 40),
                                 "imp": {txt(k, 20): (1 if v > 0 else -1) for k, v in (s.get("impact") or {}).items() if num(v)},
                                 "co": co, "score": num(s.get("importance"), 3) or 0, "outlets": int(num(s.get("outlets")) or 1),
                                 "card": {l: {f: txt((card.get(l) or {}).get(f)) for f in ("news", "impact", "watch")} for l in ("en", "bn")},
                                 "tabs": tabs, "direct": [m for m in mk if m in ("dse", "fx", "crypto", "us")], "off": s.get("source_id") in OFFICIAL,
                                 "link": link})
        except Exception as e:  # noqa: BLE001 - skip one broken item, keep the page
            warn("story", e)
            continue

    for e in cal or []:
        try:
            ts, imp, ccy = num(e.get("ts")), int(num(e.get("impact")) or 1), txt(e.get("country"), 5)
            if not ts or not (ccy in CAL_CCY and imp >= 2 or imp >= 3):
                continue
            dt = dhaka(ts)
            title = txt(e.get("title"), 120)
            extra = " · ".join(f"{n} {txt(str(e[f]), 20)}" for f, n in (("actual", "actual"), ("forecast", "forecast"), ("previous", "previous")) if e.get(f) not in (None, ""))
            live["cal"].append({"d": dt.strftime("%Y-%m-%d"), "t": hm(dt), "ts": int(ts), "m": "eco", "k": "cb" if CB_WORDS.search(title) else "data",
                                "ev": f"{ccy} {title}" + (f" ({extra})" if extra else ""), "imp": min(imp, 3), "real": 1})
        except Exception as e:  # noqa: BLE001 - skip one broken item, keep the page
            warn("calendar event", e)
            continue

    for code, c in ((us or {}).get("companies") or {}).items():
        try:
            price = num(c.get("price"))
            if not price:
                continue
            chk = c.get("check") if isinstance(c.get("check"), dict) else {}
            live["us"][code] = {"price": price, "chg": num(c.get("chg_1d"), 2) or 0, "pe": num(c.get("pe"), 1),
                                "yld": num(c.get("dividend_yield"), 2), "note": [txt(x, 300) for x in (c.get("note") or {}).get("en", [])][:3],
                                "note_bn": [txt(x, 300) for x in (c.get("note") or {}).get("bn", [])][:6], "note_en": [txt(x, 300) for x in (c.get("note") or {}).get("en", [])][:6],
                                "name": txt(c.get("name"), 60), "payout": num(c.get("payout_ratio"), 1), "eps_g": num(c.get("eps_growth"), 1),
                                "rev_g": num(c.get("revenue_growth"), 1), "margin": num(c.get("margin"), 1), "score": num(c.get("score"), 0),
                                "vs200": num(c.get("vs_200d"), 1), "range": num(c.get("range_pos"), 0), "fy": txt(c.get("fiscal_year_end"), 10),
                                "regime": txt((c.get("regime") or {}).get("label") if isinstance(c.get("regime"), dict) else None, 40),
                                "xc": txt(chk.get("status"), 20), "srcs": [txt(x, 30) for x in (chk.get("sources") or [])][:3], "ts": num(chk.get("ts"), 0)}
            live["candles"][code.lower()] = {"1D": bars(c.get("candles"), 260)}
        except Exception as e:  # noqa: BLE001 - skip one broken item, keep the page
            warn("US company", e)
            continue

    try:
        if brief:
            live["brief"] = {"title": {l: txt((brief.get("title") or {}).get(l), 200) for l in ("en", "bn")},
                             "macro": {l: [txt(x, 300) for x in (brief.get("macro") or {}).get(l, [])][:6] for l in ("en", "bn")},
                             "markets": [{"key": txt(m.get("key"), 20), "label": txt(m.get("label"), 20), "price": num(m.get("price")),
                                          "bias": txt(m.get("bias"), 20), "plan": {l: txt((m.get("plan") or {}).get(l), 200) for l in ("en", "bn")}}
                                         for m in brief.get("markets") or []][:8],
                             "results": [txt(x, 120) for x in brief.get("results") or []][:6],
                             "sessions": {k: [txt(x, 12) for x in v][:2] for k, v in (brief.get("sessions") or {}).items() if isinstance(v, list)},
                             "weekly_close": txt(brief.get("weekly_close"), 40),
                             "dse": {l: txt(((brief.get("dse") or {}).get(l)) or "", 900) for l in ("en", "bn")}}
    except Exception as e:  # noqa: BLE001 - leave this part out, keep the page
        warn("brief section", e)
    setups = {"pullback": "Pullback to value", "range_fade": "Range fade", "breakout": "Breakout retest"}
    states = {"PENDING": "Pending", "TRIGGERED": "Triggered", "TP1": "TP1 hit", "TP2": "TP2 hit"}
    for g in (track or {}).get("signals", []):
        try:
            if g.get("closed") or g.get("state") not in states or g.get("key") not in live["inst"]:
                continue
            entry = [num(x) for x in g.get("entry") or []]
            tps = [num(x) for x in g.get("tps") or []]
            if len(entry) != 2 or None in entry or None in tps or not num(g.get("sl")):
                continue
            ev = next((c.get("text") for c in g.get("checks") or [] if c.get("id") == "events"), "")
            ev_bn = next((c.get("bn") for c in g.get("checks") or [] if c.get("id") == "events"), "")
            live["signals"].append({"id": txt(g.get("id"), 30), "inst": g["key"], "dir": "BUY" if g.get("direction") == "BUY" else "SELL",
                                    "setup": setups.get(g.get("setup"), txt(g.get("setup"), 40).replace("_", " ").capitalize()),
                                    "tf": txt(g.get("tf"), 10), "entry": entry, "sl": num(g["sl"]), "tps": tps, "status": states[g["state"]],
                                    "conv": txt(g.get("conviction"), 2) or "B",
                                    "valid": dhaka(g["valid_until"]).strftime("%a %d %b, ") + hm(dhaka(g["valid_until"])) if num(g.get("valid_until")) else "—",
                                    "trigger": "Price trades into the entry zone, then a 1H candle closes back in the plan's direction",
                                    "trigger_bn": "দাম এন্ট্রি জোনে আসে, তারপর একটি ১ঘণ্টার ক্যান্ডেল প্ল্যানের দিকে ফিরে ক্লোজ হয়",
                                    "inval": txt(g.get("invalidation"), 120), "mgmt": txt(g.get("management"), 160), "events": txt(ev, 120),
                                    "inval_bn": txt(g.get("invalidation_bn"), 120), "mgmt_bn": txt(g.get("management_bn"), 160), "events_bn": txt(ev_bn, 120),
                                    "why_bn": [txt(w, 160) for w in (g.get("why_bn") or [])][:4], "why": [txt(w, 160) for w in (g.get("why") or [])][:4],
                                    "published": dhaka(g["published_at"]).strftime("%d %b, ") + hm(dhaka(g["published_at"])) if num(g.get("published_at")) else "—",
                                    "valid_ts": int(num(g.get("valid_until")) or 0), "published_ts": int(num(g.get("published_at")) or 0)})
        except Exception as e:  # noqa: BLE001 - skip one broken item, keep the page
            warn("signal", e)
            continue
    st_names = {"PENDING": "Pending", "TRIGGERED": "Triggered", "TP1": "TP1", "TP2": "TP2", "TP3": "TP3", "STOPPED": "Stopped",
                "BREAKEVEN": "Breakeven", "EXPIRED": "Expired", "INVALIDATED": "Invalidated", "CANCELLED": "Cancelled"}
    archive = []
    for g in sorted((track or {}).get("signals", []), key=lambda x: -(num(x.get("published_at") or x.get("created")) or 0)):
        try:
            key = g.get("key")
            if key not in live["inst"] or g.get("state") not in st_names:
                continue
            ts = num(g.get("published_at") or g.get("created"))
            r = num(g.get("r")) if g.get("closed") else None
            if g.get("closed") and r is None and g.get("state") in ("TP1", "TP2", "TP3", "BREAKEVEN"):
                r = num(g.get("realised"))
            archive.append([txt(g.get("id"), 30), dhaka(ts).strftime("%d %b") if ts else "—", key.upper(), "BUY" if g.get("direction") == "BUY" else "SELL",
                            setups.get(g.get("setup"), txt(g.get("setup"), 40).replace("_", " ").capitalize()), st_names[g["state"]],
                            None if r is None else round(r, 2)])
        except Exception as e:  # noqa: BLE001 - skip one broken item, keep the page
            warn("archive row", e)
            continue
    live["archive"] = archive
    # results by the month a signal was published (Dhaka time): closed signals only, so open ones never count as wins or losses
    months = {}
    for g in (track or {}).get("signals", []):
        try:
            ts = num(g.get("published_at") or g.get("created"))
            if not ts or g.get("key") not in live["inst"]:
                continue
            m = months.setdefault(dhaka(ts).strftime("%Y-%m"), {"n": 0, "closed": 0, "wins": 0, "r": 0.0})
            m["n"] += 1
            r = num(g.get("r")) if g.get("closed") else None
            if g.get("closed") and r is None and g.get("state") in ("TP1", "TP2", "TP3", "BREAKEVEN"):
                r = num(g.get("realised"))
            if r is not None:
                m["closed"] += 1
                m["wins"] += 1 if r > 0 else 0
                m["r"] += r
        except Exception as e:  # noqa: BLE001 - skip one broken item, keep the page
            warn("archive month", e)
    live["archive_months"] = [[k, v["n"], v["closed"], v["wins"], round(v["r"], 2)] for k, v in sorted(months.items())][-24:]
    bt, _ = load(folder, "backtest")
    try:
        if bt and (bt.get("overall") or {}).get("published"):
            eq = bt.get("equity") or []
            step = max(1, len(eq) // 200)
            live["backtest"] = clean_tree({"overall": bt.get("overall"), "by_setup": bt.get("by_setup"), "by_conviction": bt.get("by_conviction"),
                                           "by_instrument": bt.get("by_instrument"), "assumptions": bt.get("assumptions"),
                                           "equity": [r[1] for r in eq[::step]], "ran_at": bt.get("ran_at")})
    except Exception as e:  # noqa: BLE001 - leave this part out, keep the page
        warn("backtest section", e)
    try:
        if len(live["signals"]) > 1:
            live["exposure"] = txt((analysis.get("exposure") or {}).get("summary"), 300)
    except Exception as e:  # noqa: BLE001 - leave this part out, keep the page
        warn("exposure note", e)

    live["_dse_detail"] = {}
    summary_keys = ("name", "sector", "category", "type", "price", "change_pct", "volume", "value_mn", "pe", "eps", "nav",
                    "dividend_yield", "market_cap", "free_float_pct", "score", "has_detail", "price_check")
    for code, c in ((dse or {}).get("companies") or {}).items():
        try:
            if not re.fullmatch(r"[A-Z0-9&.\-]{1,20}", code) or not num(c.get("price")):
                continue
            live["dse"][code] = clean_tree({k: c.get(k) for k in summary_keys})
            det, _ = load(os.path.join(folder, "dse"), code) if c.get("has_detail") else (None, None)
            if det:
                d = clean_tree({k: det.get(k) for k in ("name", "sector", "category", "type", "price", "score", "flags", "metrics", "note",
                                                        "profile", "technicals", "adjustments", "events", "peers", "xcheck", "cash_flow")})
                for group in list(D(d.get("events")).values()) + [D(d.get("profile")).get("announcements")]:
                    for a in group if isinstance(group, list) else []:
                        if isinstance(a, dict) and "NAV" not in str(a.get("title") or ""):
                            sm = summarise(a.get("title"), a.get("body"))
                            if sm:
                                a["sum"] = {k: v for k, v in sm.items() if v is not None}
                adj, _ = adjust_candles([r for r in det.get("candles") or [] if isinstance(r, list) and len(r) >= 6])
                d["candles"] = bars(adj, 260)
                live["_dse_detail"][code] = d
                live["dse"][code]["sx"] = screen_fields(det)
                if c.get("sector") == "MutFund":
                    navs = fund_navs(D(det.get("profile")).get("announcements"))
                    if navs:
                        live["dse"][code]["mf"] = {"n": navs[0]["market"], "c": navs[0]["cost"], "d": navs[0]["date"],
                                                   "h": [[x["date"], x["market"]] for x in navs[:40]][::-1]}
                try:   # record dates, AGMs and declarations for the stock calendar, from the company's DSE news
                    live["cal"] += dse_events.calendar(code, D(det.get("events")), now.date())
                except Exception as e:  # noqa: BLE001 - leave this company's dates out, keep the page
                    warn("DSE dates", e)
                divs = sorted([x for x in D(det.get("profile")).get("dividends") or [] if isinstance(x, dict) and num(x.get("year"))],
                              key=lambda x: -num(x.get("year")))
                if divs:   # the last full year's dividend from the DSE company page, for the dividend calculator
                    live["dse"][code]["dv"] = {"y": int(num(divs[0]["year"])), "c": num(divs[0].get("cash_pct"), 2) or 0, "s": num(divs[0].get("stock_pct"), 2) or 0}
                hold = holding_change(D(det.get("profile")).get("shareholding"))
                if hold:
                    live["dse"][code]["hold"] = hold
                ly = num(_int(D(D(det.get("profile")).get("basic")).get("listing_year")))
                if ly:
                    live["dse"][code]["ly"] = int(ly)
                    fv = num(D(D(det.get("profile")).get("stats")).get("face_value"))
                    if fv:
                        live["dse"][code]["fv"] = fv
            avg_mcap = None
            if det and num(c.get("price")) and num(c.get("market_cap")):
                closes = [r.get("c") for r in adj[-shariah.RULES.get("average_days", 250):] if isinstance(r, dict) and num(r.get("c"))]
                if len(closes) >= 120:  # about six months or more of closes
                    avg_mcap = sum(closes) / len(closes) * c["market_cap"] / c["price"]
            live["dse"][code]["sh"] = shariah.screen(code, c.get("name"), c.get("sector"), D(D((det or {}).get("profile")).get("capital")),
                                                     c.get("market_cap"), avg_market_cap=avg_mcap)
        except Exception as e:  # noqa: BLE001 - skip one broken item, keep the page
            warn("DSE company", e)
            continue
    live["shariah"] = {"max": shariah.RULES["debt_max_pct"], "reasons": shariah.RULES["reasons"]}
    try:
        tr, _ = load(folder, "treasury")
        if isinstance(tr, dict) and tr.get("auctions"):
            live["treasury"] = clean_tree({"auctions": tr.get("auctions"), "curve": tr.get("curve"), "curve_date": tr.get("curve_date"),
                                           "history": [h for h in (tr.get("history") or []) if isinstance(h, dict) and h.get("kind") == "bill"][-80:]})
        bdt, _ = load(folder, "bdt")
        if isinstance(bdt, dict) and bdt:
            live["bdt"] = clean_tree({k: bdt.get(k) for k in ("bdt", "updated", "alphavantage", "usd_check", "gold")})
    except Exception as e:  # noqa: BLE001 - leave this part out, keep the page
        warn("taka rates", e)
    live["dse_market"] = clean_tree(D(dse.get("market")))
    live["dse_sector_pe"] = {txt(k, 40): num(v) for k, v in D(dse.get("sector_pe_median")).items()}
    for k, v in (status or {}).items():
        if isinstance(v, dict):
            live["status"][k] = bool(v.get("ok"))
    return live


def write_pwa(folder, page):
    """Manifest, service worker and icons next to index.html, so the site can be installed as an app.
    The service worker's cache name changes with the page, so a new build replaces the old copy."""
    import hashlib
    import shutil
    src = os.path.join(HERE, "pwa")
    os.makedirs(os.path.join(folder, "icons"), exist_ok=True)
    shutil.copyfile(os.path.join(src, "manifest.webmanifest"), os.path.join(folder, "manifest.webmanifest"))
    for name in os.listdir(src):
        if name.endswith(".png"):
            shutil.copyfile(os.path.join(src, name), os.path.join(folder, "icons", name))
    with open(os.path.join(src, "sw.js"), encoding="utf-8") as f:
        sw = f.read().replace("__VERSION__", hashlib.sha256(page.encode("utf-8")).hexdigest()[:12])
    with open(os.path.join(folder, "sw.js"), "w", encoding="utf-8") as f:
        f.write(sw)


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "engine", "output")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "live", "index.html")
    live = build(folder)
    details = live.pop("_dse_detail")
    # chart candles go in their own file, loaded only when a chart opens (about half the data);
    # the page keeps the last 20 bars of each, enough for the ATR and daily-range figures
    candles = live.pop("candles")
    live["cand_tail"] = {k: {tf: rows[-20:] for tf, rows in v.items()} for k, v in candles.items()}
    live["candles_file"] = "candles.json"
    # Safe inside <script>: no "</script>", "<!--" or line separators can appear.
    blob = json.dumps(live, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    blob = blob.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    with open(SRC, encoding="utf-8") as f:
        page = f.read()
    if not MARKER.search(page):
        raise SystemExit("LIVE marker missing in index.html")
    # the data goes in data.json, so the page (the code) only changes when the code changes and a phone can
    # keep it (a 304 answer instead of a new download); the page fetches data.json when it opens
    page = MARKER.sub(lambda _: '/*LIVE-START*/let LIVE=null;const LIVE_URL="data.json";/*LIVE-END*/', page, count=1)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(os.path.dirname(os.path.abspath(out)), "data.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(live, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    write_pwa(os.path.dirname(os.path.abspath(out)), page)
    with open(os.path.join(os.path.dirname(os.path.abspath(out)), "candles.json"), "w", encoding="utf-8") as f:
        json.dump(candles, f, separators=(",", ":"), allow_nan=False)
    # when the data was made, for the outside health check (functions/api/health)
    with open(os.path.join(os.path.dirname(os.path.abspath(out)), "health.json"), "w", encoding="utf-8") as f:
        json.dump({"generated": live.get("generated"), "dse_companies": len(live.get("dse") or {}),
                   "build": __import__("hashlib").sha256(page.encode("utf-8")).hexdigest()[:12]}, f)   # tells which build is live
    # one file per DSE company, loaded when its page opens
    ddir = os.path.join(os.path.dirname(os.path.abspath(out)), "dse")
    os.makedirs(ddir, exist_ok=True)
    for old in os.listdir(ddir):
        if old.endswith(".json") and old[:-5] not in details:
            os.remove(os.path.join(ddir, old))
    for code, d in details.items():
        with open(os.path.join(ddir, code + ".json"), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    print(f"{out}: data as of {live['asof']}; {len(live['inst'])} instruments, {len(live['news'])} stories, "
          f"{len(live['cal'])} calendar events, {len(live['us'])} US stocks, {len(live['signals'])} open signals, {len(live['dse'])} DSE companies ({len(details)} with detail files), page {len(blob) // 1024} KB")


if __name__ == "__main__":
    main()
