"""DSE company analytics: valuation against sector peers, dividend maths in
taka, liquidity, red flags and a 0-100 quality score with its parts."""

import re
import statistics

from .. import load_config

from .. import schema  # noqa: E402
RL = load_config("rules")["dse"]
SET = load_config("universe")["dse_settings"]


def dividend_taka(pct_cash, face_value=None):
    """DSE quotes dividends as % of face value. 15% on ৳10 = ৳1.50 per share."""
    return round((face_value or SET["face_value"]) * pct_cash / 100, 2)


def after_tax_yield(div_taka, price, has_tin=True):
    if not price:
        return None
    tax = SET["dividend_tax_with_tin"] if has_tin else SET["dividend_tax_without_tin"]
    return round(100 * div_taka * (1 - tax) / price, 2)


def sector_medians(companies):
    by = {}
    for c in companies.values():
        if c.get("pe") and c.get("sector"):
            by.setdefault(c["sector"], []).append(c["pe"])
    return {s: statistics.median(v) for s, v in by.items() if v}


def analyse(code, c, medians, holding_qty=None):
    """c: merged dict of price + fundamentals for one company."""
    c = schema.company(c)
    medians = schema.as_dict(medians)
    price = c.get("close") or c.get("ltp")
    flags, parts, notes = [], {}, []
    pe, med = c.get("pe"), medians.get(c.get("sector"))
    if pe and med:
        rel = pe / med
        parts["valuation"] = max(0, min(1, 1.3 - 0.5 * rel))
        if rel >= RL["pe_rich_vs_sector"]:
            notes.append(f"P/E {pe:.1f} is {rel:.1f}× the {c['sector'].lower()} median of {med:.1f}")
        elif rel <= RL["pe_cheap_vs_sector"]:
            notes.append(f"P/E {pe:.1f} is below the {c['sector'].lower()} median of {med:.1f}")
    eps, cf = (c.get("nocfps_eps") if c.get("nocfps_eps") is not None else c.get("eps")), c.get("nocfps")
    if eps and eps > 0 and cf is not None:
        ratio = cf / eps if eps else None
        parts["earnings_quality"] = max(0, min(1, (ratio or 0) / 1.2))
        if ratio is not None and ratio < RL["nocfps_eps_flag"]:
            flags.append({"id": "cash_below_eps", "level": "warn", "text": f"Operating cash flow per share is {ratio:.0%} of EPS",
                          "bn": f"শেয়ারপ্রতি পরিচালন নগদ প্রবাহ EPS-এর {ratio:.0%}"})
    divs = c.get("dividends") or []
    if divs:
        last = divs[0]
        tk = dividend_taka(last.get("cash_pct", 0), c.get("face_value"))
        yld = after_tax_yield(tk, price)
        streak = 0
        for d in divs:
            if d.get("cash_pct", 0) > 0:
                streak += 1
            else:
                break
        parts["income"] = max(0, min(1, (yld or 0) / 8 * 0.7 + min(streak, 10) / 10 * 0.3))
        c["dividend_taka"], c["yield_after_tax"], c["cash_dividend_streak"] = tk, yld, streak
    ff = (c.get("public") or 0) + (c.get("institute") or 0) + (c.get("foreign") or 0) if c.get("public") is not None else None
    if ff is not None:
        c["free_float_pct"] = round(ff, 1)
        if ff <= RL["low_free_float_pct"]:
            flags.append({"id": "low_float", "level": "info", "text": f"Only {ff:.0f}% free float: small trades can move the price",
                          "bn": f"মাত্র {ff:.0f}% ফ্রি ফ্লোট: অল্প লেনদেনেই দাম নড়তে পারে"})
    if c.get("sponsor") is not None and c["sponsor"] < 30:
        flags.append({"id": "sponsor_below_30", "level": "warn", "text": f"Sponsors and directors hold {c['sponsor']:.1f}%, below the 30% minimum",
                      "bn": f"উদ্যোক্তা ও পরিচালকদের হাতে {c['sponsor']:.1f}%, ন্যূনতম ৩০%-এর কম"})
    if (c.get("category") or "").upper().startswith("Z"):
        flags.append({"id": "z_category", "level": "bad", "text": "Z category: no AGM, no dividend or production stopped",
                      "bn": "Z ক্যাটাগরি: AGM হয়নি, ডিভিডেন্ড নেই বা উৎপাদন বন্ধ"})
    vol = c.get("avg_volume_20")
    if vol and holding_qty:
        days = holding_qty / (RL["participation_rate"] * vol)
        c["days_to_exit"] = round(days, 1)
        if days > RL["thin_trading_days"]:
            flags.append({"id": "thin", "level": "warn", "text": f"Selling {holding_qty:,.0f} shares could take about {days:.0f} days",
                          "bn": f"{holding_qty:,.0f}টি শেয়ার বিক্রি করতে প্রায় {days:.0f} দিন লাগতে পারে"})
    if vol is not None:
        parts["liquidity"] = max(0, min(1, (c.get("avg_value_mn_20") or 0) / 50))
    if c.get("w52_low") and c.get("w52_high") and price:
        c["range_pos"] = round(100 * (price - c["w52_low"]) / ((c["w52_high"] - c["w52_low"]) or 1))
    weights = {"valuation": 0.3, "earnings_quality": 0.25, "income": 0.25, "liquidity": 0.2}
    got = {k: v for k, v in parts.items() if k in weights}
    total = sum(weights[k] for k in got)
    score = round(100 * sum(weights[k] * v for k, v in got.items()) / total) if total else None
    penalty = sum({"bad": 25, "warn": 8, "info": 0}[f["level"]] for f in flags)
    if score is not None:
        score = max(0, score - penalty)
    return {"code": code, "price": price, "score": score, "parts": {k: round(v, 2) for k, v in got.items()},
            "flags": flags, "notes": notes, "metrics": {k: c.get(k) for k in ("pe", "nav", "eps", "nocfps", "dividend_taka", "yield_after_tax",
                                                                               "cash_dividend_streak", "free_float_pct", "range_pos", "days_to_exit")}}


# ------------------------------------------------------------ company page helpers
_EVENT_KINDS = [
    ("insider", ("buy declaration", "buy confirmation", "sale declaration", "sale confirmation", "sell declaration",
                 "sell confirmation", "sale intimation", "buy intimation", "share transfer", "share receipt",
                 "transfer declaration", "transfer confirmation", "share transmission", "transmission of", "gift of share", "buy confirmation of",
                 "sale confirmation of")),
    ("rights", ("right share", "rights share", "rights issue", "right issue", "r/s", "rights offer")),
    ("auditor", ("auditor", "audit firm", "emphasis of matter", "qualified opinion")),
    ("subsidiary", ("subsidiary", "subsidiaries", "joint venture", "associate company", "equity investment in")),
    ("board", ("board meeting", "chairman", "managing director", "elected", "appointment", "appointed", "resignation",
               "independent director", "nominated director", "ceo", "company secretary")),
    ("agm", ("agm", "egm", "record date")),
    ("dividend", ("dividend",)),
    ("financials", ("financials", "eps was", "q1", "q2", "q3", "half yearly", "un-audited", "audited")),
]


def group_events(announcements, dividends):
    """Sort DSE announcements into the company-page sections (first matching kind wins)."""
    announcements = schema.announcements(announcements)
    dividends = schema.dicts(dividends)
    out = {k: [] for k, _ in _EVENT_KINDS}
    out["other"] = []
    for a in announcements:
        text = f"{a.get('title') or ''} {a.get('body') or ''}".lower()
        title = (a.get("title") or "").lower()
        kind = next((k for k, words in _EVENT_KINDS if any(w in title for w in words)), None)
        if kind is None:  # body text decides only for rights and auditor news
            kind = next((k for k, words in _EVENT_KINDS[1:3] if any(w in text for w in words)), "other")
        out[kind].append(a)
    rights = [d for d in dividends if d.get("rights")]
    if rights:
        out["rights_history"] = [{"year": d["year"], "rights": d["rights"]} for d in rights]
    return out


PEER_FIELDS = ("price", "pe", "nav", "eps", "dividend_yield", "market_cap", "free_float_pct", "range_pos")


def peers(code, companies, n=6):
    """Same-sector companies in coverage, with the numbers used to compare them."""
    me = companies.get(code) or {}
    sec = me.get("sector")
    if not sec:
        return []
    rows = []
    for c, v in companies.items():
        if v.get("sector") != sec:
            continue
        pr = v.get("profile") or {}
        st_, ra = pr.get("stats") or {}, pr.get("ratios") or {}
        m = v.get("metrics") or {}
        rows.append({"code": c, "name": v.get("name"), "price": v.get("price"), "pe": ra.get("pe") or m.get("pe"),
                     "nav": ra.get("nav") or m.get("nav"), "eps": ra.get("eps") or m.get("eps"),
                     "pb": round(v["price"] / ra["nav"], 2) if v.get("price") and ra.get("nav") else None,
                     "dividend_yield": ra.get("dividend_yield"), "market_cap_mn": round(st_["market_cap"] / 1e6) if st_.get("market_cap") else None,
                     "free_float_pct": st_.get("free_float_pct"), "category": v.get("category"), "self": c == code})
    rows.sort(key=lambda r: -(r["market_cap_mn"] or 0))
    return rows[:n] if any(r["self"] for r in rows[:n]) else rows[:n - 1] + [r for r in rows if r["self"]]


def adjust_candles(raw, min_gap=0.003):
    """Back-adjust daily bars for bonus and rights issues.

    raw: [[t, o, h, l, c, v, ycp], ...] oldest first (ycp may be missing or None).
    On a record date DSE lowers that day's "previous close" (YCP) below the real
    previous close. The ratio YCP / previous close is the adjustment; every earlier
    bar is multiplied by it (volume divided), so the chart and indicators show no
    false drop. Returns (bars as dicts, [{"t", "factor", "from", "to"}])."""
    rows = schema.candle_rows(raw)
    events, factors = [], [1.0] * len(rows)
    for i in range(1, len(rows)):
        prev_c = rows[i - 1][4]
        y = rows[i][6] if len(rows[i]) > 6 else None
        if not prev_c or not y or y <= 0:
            continue
        f = y / prev_c
        if abs(f - 1) > min_gap and abs(y - prev_c) > 0.05 and 0.2 < f < 1.5:
            events.append({"t": rows[i][0], "factor": round(f, 6), "from": prev_c, "to": y})
            for j in range(i):
                factors[j] *= f
    out = []
    for r, f in zip(rows, factors):
        out.append({"t": r[0], "o": round(r[1] * f, 2), "h": round(r[2] * f, 2), "l": round(r[3] * f, 2), "c": round(r[4] * f, 2),
                    "v": round(r[5] / f) if f else r[5]})
    return out, events


def market_summary(hist, summary):
    """Indices and breadth for the DSE page, home strip and daily brief.
    hist: market_history() rows, oldest first. summary: per-company rows with change_pct, value_mn, sector, market_cap."""
    out = {}
    hist = [dict(h, value_mn=schema.num(h.get("value_mn")), dsex=schema.pos(h.get("dsex")), ds30=schema.pos(h.get("ds30")),
                 dses=schema.pos(h.get("dses")), market_cap=schema.pos(h.get("market_cap")))
            for h in schema.dicts(hist) if schema.pos(h.get("dsex")) and schema.text(h.get("date"))]
    summary = {k: v for k, v in schema.as_dict(summary).items() if isinstance(v, dict)}
    if hist:
        last, prev = hist[-1], hist[-2] if len(hist) > 1 else None
        pc = lambda a, b: round(100 * (a - b) / b, 2) if a and b else None
        month = next((h for h in reversed(hist) if h["date"] <= _shift_date(last["date"], -30)), None)
        vals = [h["value_mn"] for h in hist[-21:-1] if h.get("value_mn")]
        out.update({"date": last["date"], "dsex": last["dsex"], "dses": last.get("dses"), "ds30": last.get("ds30"), "dgen": last.get("dgen"),
                    "chg": round(last["dsex"] - prev["dsex"], 2) if prev else None, "chg_pct": pc(last["dsex"], prev and prev["dsex"]),
                    "ds30_chg_pct": pc(last.get("ds30"), prev and prev.get("ds30")), "dses_chg_pct": pc(last.get("dses"), prev and prev.get("dses")),
                    "dsex_1m_pct": pc(last["dsex"], month and month["dsex"]),
                    "turnover_cr": round(last["value_mn"] / 10, 1) if last.get("value_mn") else None,
                    "turnover_avg_cr": round(sum(vals) / len(vals) / 10, 1) if vals else None,
                    "trades": last.get("trades"), "volume": last.get("volume"),
                    "market_cap_cr": round(last["market_cap"] / 1e7) if last.get("market_cap") else None,
                    "history": [[h["date"], h["dsex"], h.get("ds30"), h.get("value_mn")] for h in hist[-90:]]})
    ch = [v.get("change_pct") for v in summary.values() if v.get("change_pct") is not None]
    out["advancers"] = sum(1 for x in ch if x > 0)
    out["decliners"] = sum(1 for x in ch if x < 0)
    out["unchanged"] = sum(1 for x in ch if x == 0)
    sec = {}
    for v in summary.values():
        if v.get("sector") and v.get("change_pct") is not None and v.get("market_cap"):
            a = sec.setdefault(v["sector"], [0.0, 0.0, 0])
            a[0] += v["change_pct"] * v["market_cap"]; a[1] += v["market_cap"]; a[2] += 1
    out["sectors"] = sorted([{"sector": k, "chg_pct": round(a[0] / a[1], 2), "companies": a[2]} for k, a in sec.items() if a[1] and a[2] >= 2],
                            key=lambda x: -x["chg_pct"])
    traded = sorted([(k, v) for k, v in summary.items() if v.get("value_mn")], key=lambda kv: -kv[1]["value_mn"])[:5]
    out["most_traded"] = [{"code": k, "value_mn": v["value_mn"], "change_pct": v.get("change_pct")} for k, v in traded]
    movers = sorted([(k, v) for k, v in summary.items() if v.get("change_pct") is not None and (v.get("value_mn") or 0) >= 1], key=lambda kv: kv[1]["change_pct"])
    out["gainers"] = [{"code": k, "change_pct": v["change_pct"]} for k, v in movers[::-1][:5]]
    out["losers"] = [{"code": k, "change_pct": v["change_pct"]} for k, v in movers[:5]]
    return out


def _shift_date(day, n):
    from datetime import date, timedelta
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


_TK = r"Tk\.?\s*(\(?-?[\d,]*\.?\d+\)?)"
_PERIOD = r"for\s+(?:the\s+)?(.{4,60}?)(?=\s+as against|[.;,]\s|$)"
_NOCF_RE = re.compile(r"NOCFPS\s+(?:was|is)\s+" + _TK + r"\s+" + _PERIOD + r"(?:\s+as against\s+" + _TK + r")?", re.I)
_EPS_RE = re.compile(r"\bEPS\s+(?:was|is)\s+" + _TK + r"\s+" + _PERIOD, re.I)


def _tk(x):
    if not x:
        return None
    neg = x.strip().startswith("(") and x.strip().endswith(")")
    try:
        v = float(x.strip("() ").replace(",", ""))
    except ValueError:
        return None
    return -v if neg else v


def cash_flow_per_share(announcements):
    """Latest NOCFPS from DSE's results announcements, with EPS for the same period.
    Bracketed amounts are negative. Returns None when no announcement states it."""
    from datetime import datetime

    def when(a):
        for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
            try:
                return datetime.strptime((a.get("date") or "").strip(), fmt)
            except ValueError:
                continue
        return datetime.min
    for a in sorted(schema.announcements(announcements), key=when, reverse=True):
        body = a.get("body") or ""
        m = _NOCF_RE.search(body)
        if not m:
            continue
        period = " ".join(m.group(2).split())
        eps = None
        for e in _EPS_RE.finditer(body):
            if " ".join(e.group(2).split()).lower() == period.lower():
                eps = _tk(e.group(1))
        return {"nocfps": _tk(m.group(1)), "nocfps_prev": _tk(m.group(3)), "period": period, "eps_same_period": eps,
                "date": a.get("date"), "source": a.get("title")}
    return None


# ------------------------------------------------------------------ mutual fund NAV
_NAV_RX = re.compile(
    r"(?:close of (?:operation|business)|as on|as at)\s+(?:on\s+)?(?P<d>\d{1,2}[-/. ][A-Za-z]{3,9}[-/. ,]+\d{4}|[A-Za-z]{3,9}\.? \d{1,2},? \d{4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}),?\s+.{0,60}?reported.{0,40}?"
    r"Tk\.?\s*(?P<m>\d[\d,]*\.?\d*)\s*per unit on the basis of (?:current )?market price and Tk\.?\s*(?P<c>\d[\d,]*\.?\d*)\s*per unit on the basis of cost price",
    re.I | re.S)


def _nav_date(text, fallback=None):
    from datetime import datetime
    t = re.sub(r"\s+", " ", (text or "").strip().rstrip(",."))
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%B %d, %Y", "%B %d %Y", "%b. %d, %Y", "%d %B %Y", "%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%b %d, %Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    if fallback:
        for fmt in ("%d %b %Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(str(fallback).strip(), fmt).date().isoformat()
            except ValueError:
                pass
    return None


def fund_navs(announcements):
    """NAV per unit at market price and at cost from DSE's Daily/Weekly NAV notices, newest first.
    One value per date; a "Revised" notice replaces the first one."""
    by = {}
    for a in schema.dicts(announcements):
        title = a.get("title") or ""
        if "NAV" not in str(title).upper():
            continue
        m = _NAV_RX.search(a.get("body") or "")
        if not m:
            continue
        day = _nav_date(m.group("d"), a.get("date"))
        posted = _nav_date(None, a.get("date"))
        if day and posted and day > posted:   # a typo in the notice (a date after it was posted): use the posting date
            day = posted
        mk, ct = schema.pos(m.group("m")), schema.pos(m.group("c"))
        if not day or not mk or not ct or mk > 1e4 or ct > 1e4:
            continue
        if day in by and "revised" not in str(title).lower():
            continue
        by[day] = {"date": day, "market": mk, "cost": ct}
    return [by[k] for k in sorted(by, reverse=True)]
