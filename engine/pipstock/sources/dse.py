"""Dhaka Stock Exchange collector.

Order of preference for day-end prices:
  1. data/manual/dse_dayend.csv for today's date (hand-entered corrections win; older rows only fill gaps)
  2. DSE's own price feed on dse.com.bd (JSON, main PUBLIC board)
  3. the legacy DSE latest-price page on old.dsebd.org, fetched slowly with attribution
Company fundamentals come from the DSE company page. Every value records
where it came from, so the site can show a source badge."""

import csv
import os
import re
from html.parser import HTMLParser

from .. import load_config, path
from ..http import fetch, fetch_json, FetchError
from .news import clean

CFG = load_config("sources")["dse"]
NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")  # linear-time; the old pattern backtracked on long comma runs


def num(s):
    if s is None:
        return None
    m = NUM.search(str(s)[:64].replace("−", "-"))
    return float(m.group().replace(",", "")) if m else None


class Table(HTMLParser):
    """Collects every table as a list of rows of cell text."""

    def __init__(self):
        super().__init__()
        self.tables, self.row, self.cell, self.depth, self.in_cell = [], [], "", 0, False

    def handle_starttag(self, tag, a):
        if tag == "table":
            self.tables.append([])
            self.depth += 1
        elif tag in ("td", "th"):
            self.in_cell, self.cell = True, ""
        elif tag == "tr":
            self.row = []

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.row.append(" ".join(self.cell.split()))
            self.in_cell = False
        elif tag == "tr" and self.tables and self.row:
            self.tables[-1].append(self.row)
        elif tag == "table":
            self.depth -= 1

    def handle_data(self, d):
        if self.in_cell:
            self.cell += d


def manual_dayend():
    p = path(CFG["manual_csv"])
    if not os.path.exists(p):
        return {}
    out = {}
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["code"].upper()] = {"date": r["date"], "close": float(r["close"]), "ycp": num(r.get("ycp")),
                                      "high": num(r.get("high")), "low": num(r.get("low")), "volume": num(r.get("volume")),
                                      "value_mn": num(r.get("value_mn")), "trades": num(r.get("trades")), "source": "Manual entry"}
    return out


def latest_prices():
    """Parse the DSE latest share price table: code, LTP, high, low, close, YCP, change, trades, value (mn), volume."""
    text = fetch(CFG["base"] + CFG["pages"]["latest"], ttl=900, fixture="dse_latest.html", min_interval=CFG["min_interval_s"])
    t = Table()
    t.feed(text)
    best = max(t.tables, key=len) if t.tables else []
    out = {}
    for r in best:
        if len(r) < 10 or not r[0].strip().isdigit():
            continue
        code = r[1].strip().upper()
        out[code] = {"ltp": num(r[2]), "high": num(r[3]), "low": num(r[4]), "close": num(r[5]), "ycp": num(r[6]),
                     "change": num(r[7]), "trades": num(r[8]), "value_mn": num(r[9]), "volume": num(r[10]) if len(r) > 10 else None,
                     "source": "DSE"}
    return out


def api_prices():
    """DSE's JSON price feed: {"cols": [...], "rows": [[...], ...]}; only the main PUBLIC board, as on the old page."""
    d = fetch_json(CFG["api_prices"], ttl=900, fixture="dse_api_prices.json", min_interval=CFG["min_interval_s"],
                   headers={"Accept": "application/json"})
    if not isinstance(d, dict) or not isinstance(d.get("cols"), list) or not isinstance(d.get("rows"), list):
        raise FetchError("DSE price feed: unexpected shape")
    cols = [str(c) for c in d["cols"]]
    out = {}
    for values in d["rows"][:2000]:
        if not isinstance(values, list):
            continue
        r = dict(zip(cols, values))
        if r.get("board", "PUBLIC") != "PUBLIC":
            continue
        code = clean(str(r.get("code") or ""), 20).upper()
        if not re.fullmatch(r"[A-Z0-9&.\-]{1,20}", code):
            continue
        f = lambda k: num(str(r[k])) if r.get(k) not in (None, "") else None
        ltp, ycp, close = f("ltp"), f("ycp"), f("close")
        rec = {"ltp": ltp, "high": f("high"), "low": f("low"), "close": close or ltp, "ycp": ycp,
               "change": round(ltp - ycp, 2) if ltp and ycp else None, "trades": f("trades"), "value_mn": f("value"),
               "volume": f("volume"), "source": "DSE (dse.com.bd)"}
        if rec["close"] and rec["close"] > 0:
            out[code] = rec
    if not out:
        raise FetchError("DSE price feed: no rows")
    return out


def dayend():
    """DSE price feed, then the legacy page; manual entries merged on top (manual wins)."""
    data, status = {}, {}
    for name, fn in (("dse_api", api_prices), ("dse_page", latest_prices)):
        try:
            data = fn()
            status[name] = {"ok": True, "rows": len(data)}
            break
        except (FetchError, FileNotFoundError) as e:
            status[name] = {"ok": False, "error": str(e)[:160]}
    man = manual_dayend()
    from datetime import datetime, timedelta, timezone
    today = datetime.now(timezone(timedelta(hours=6))).strftime("%Y-%m-%d")
    used = 0
    for code, rec in man.items():
        prev = data.get(code, {})
        if prev and rec.get("date", "") < today:
            continue  # a hand entry from an earlier day never overrides the live feed
        used += 1
        if prev and abs(prev.get("close", rec["close"]) - rec["close"]) > 1e-9:
            rec["mismatch"] = {"dse": prev.get("close"), "manual": rec["close"]}
        data[code] = {**prev, **rec}
    status["manual"] = {"rows": len(man), "used": used}
    return data, status


LABELS = {
    "sector": ["sector"], "category": ["market category"], "paid_up_mn": ["paid-up capital"], "face_value": ["face/par value", "face value"],
    "shares": ["total no. of outstanding securities", "total no. of outstanding shares"], "eps": ["eps", "earnings per share"],
    "nav": ["nav per share", "nav"], "pe": ["p/e"], "w52": ["52 weeks' moving range", "52 week"],
    "sponsor": ["sponsor/director"], "govt": ["govt"], "institute": ["institute"], "foreign": ["foreign"], "public": ["public"],
    "last_agm": ["last agm held on", "last agm"], "credit_rating": ["long term"],
}


_RSC_CHUNK = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', re.S)
_RSC_REF = re.compile(r"\$([0-9a-f]+)((?::[^:]{1,60}){0,8})")


def rsc_rows(text):
    """Decode a Next.js page's inline RSC payload into {row id: value} (non-JSON rows kept as strings)."""
    import json
    data = "".join(json.loads(f'"{c}"') for c in _RSC_CHUNK.findall(text)).encode("utf-8")
    rows, i = {}, 0
    while i < len(data) and len(rows) < 20000:
        colon = data.find(b":", i)
        if colon < 0 or colon - i > 16:
            break
        rid, j = data[i:colon].decode("utf-8", "replace").strip(), colon + 1
        if data[j:j + 1] == b"T":  # text row: length in hex bytes
            comma = data.find(b",", j)
            try:
                end = comma + 1 + int(data[j + 1:comma], 16)
            except ValueError:
                break
            rows[rid] = data[comma + 1:end].decode("utf-8", "replace")
            i = end
            continue
        nl = data.find(b"\n", j)
        end = len(data) if nl < 0 else nl
        raw = data[j:end].decode("utf-8", "replace")
        try:
            rows[rid] = json.loads(raw)
        except ValueError:
            rows[rid] = raw
        i = end + 1
    return rows


def _resolve(v, rows, depth=0):
    """Replace "$<id>" references (bounded depth, no paths into React trees)."""
    if depth > 6:
        return None
    if isinstance(v, dict):
        return {k: _resolve(x, rows, depth + 1) for k, x in list(v.items())[:200]}
    if isinstance(v, list):
        return [_resolve(x, rows, depth + 1) for x in v[:200]]
    if isinstance(v, str) and v.startswith("$"):
        if v == "$undefined":
            return None
        m = _RSC_REF.fullmatch(v)
        if m and not m.group(2) and m.group(1) in rows:
            return _resolve(rows[m.group(1)], rows, depth + 1)
    return v


def _find_company(rows, code):
    stack = list(rows.values())
    seen = 0
    while stack and seen < 200000:
        cur = stack.pop()
        seen += 1
        if isinstance(cur, dict):
            if str(cur.get("code", "")).upper() == code and ("authorizedCapital" in cur or ("isin" in cur and ("sector" in cur or "listingYear" in cur))):
                return cur
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def _pick(d, *names):
    low = {k.lower(): v for k, v in d.items()}
    for n in names:
        if n.lower() in low and low[n.lower()] not in (None, ""):
            return low[n.lower()]
    return None


def _scalar(v):
    """A number from a plain value or from a small object such as {"value": 5.6} / {"basic": 5.6}."""
    if isinstance(v, dict):
        for k in ("value", "basic", "annualized", "current", "latest", "amount", "ttm"):
            if k in v and not isinstance(v[k], (dict, list)):
                return num(v[k]) if v[k] not in (None, "") else None
        return None
    if isinstance(v, list):
        return _scalar(v[-1]) if v else None
    return num(v) if v not in (None, "") and not isinstance(v, bool) else None


def company_new(code):
    """Company details from the dse.com.bd company page (Next.js payload)."""
    from urllib.parse import quote
    text = fetch(CFG["company_new"].format(code=quote(code)), ttl=24 * 3600, fixture=f"dse_company_new_{code}.html",
                 min_interval=CFG["min_interval_s"])
    rows = rsc_rows(text)
    c = _find_company(rows, code)
    if c is None:
        raise FetchError(f"DSE company page: {code} not found")
    c = _resolve(c, rows)
    out = {"code": code, "source": "DSE company page (dse.com.bd)"}
    for f, names in (("sector", ("sector", "sectorName")), ("category", ("marketCategory", "category")),
                     ("last_agm", ("lastAgmDate", "lastAgm", "agmDate")), ("credit_rating", ("creditRating",))):
        v = _pick(c, *names)
        if isinstance(v, dict):
            v = _pick(v, "longTerm", "name", "label")
        if isinstance(v, (str, int, float)):
            out[f] = clean(str(v), 80)
    for f, names in (("face_value", ("faceValue", "parValue")), ("paid_up_mn", ("paidUpCapital",)),
                     ("shares", ("totalOutstandingSecurities", "outstandingSecurities", "totalSecurities", "outstandingShares")),
                     ("eps", ("eps", "epsBasic", "basicEps")), ("nav", ("nav", "navPerShare", "bookValue")), ("pe", ("pe", "peRatio")),
                     ("w52_high", ("weekHigh52",)), ("w52_low", ("weekLow52",)), ("free_float_pct", ("freeFloat",)),
                     ("market_cap_mn", ("marketCap",)), ("dividend_yield", ("dividendYield",))):
        v = _scalar(_pick(c, *names))
        if v is not None:
            out[f] = v
    dh = _pick(c, "dividendHistory")
    if isinstance(dh, list):
        divs = []
        for d in dh[:15]:
            if isinstance(d, dict) and num(d.get("year")) is not None:
                divs.append({"year": int(num(d["year"])), "cash_pct": num(d.get("cash")) or 0.0, "stock_pct": num(d.get("stock")) or 0.0})
        if divs:
            out["dividends"] = sorted(divs, key=lambda x: -x["year"])  # newest first, as the analysis expects
    sp = _pick(c, "sharePattern", "shareholding")
    if isinstance(sp, list) and sp and isinstance(sp[-1], dict):
        last = sp[-1]  # the page lists the oldest first; dates are free text such as "Dec 31, 2025 (year ended)"
        pat = last.get("pattern") if isinstance(last.get("pattern"), dict) else last
        for f, names in (("sponsor", ("sponsor", "sponsorDirector")), ("govt", ("govt", "government")),
                         ("institute", ("institute", "institution")), ("foreign", ("foreign",)), ("public", ("public",))):
            v = _pick(pat, *names) if isinstance(pat, dict) else None
            if num(v) is not None:
                out[f] = num(v)
    out["profile"] = profile(c)
    return out


def _https(u):
    u = clean(str(u or ""), 300)
    if not u or u.upper() == "N/A":
        return None
    if u.lower().startswith("https://"):
        pass
    elif re.match(r"^[a-z][a-z0-9+.-]*:", u, re.I):
        return None  # http:, javascript:, mailto: and every other scheme
    else:
        u = "https://" + u
    return u if re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}(?:[/?#][^\s<>\"']*)?", u, re.I) else None


def _txt(v, n=200):
    return clean(str(v), n) if isinstance(v, (str, int, float)) and str(v).strip() and str(v).strip().upper() != "N/A" else None


def _n(v):
    return None if v in (None, "") or isinstance(v, bool) else num(v)


def profile(c):
    """Everything the company page shows, cleaned and bounded. Money as on DSE: capital in BDT mn."""
    g = c.get
    sq = g("sessionQuote") if isinstance(g("sessionQuote"), dict) else {}
    cs = g("companySecretary") if isinstance(g("companySecretary"), dict) else {}
    loan = g("loanStatus") if isinstance(g("loanStatus"), dict) else {}
    cr = g("creditRating")
    pr = {
        "basic": {k: _txt(g(f), 120) for k, f in (("name", "name"), ("code", "code"), ("sector", "sector"), ("category", "category"),
                                                 ("board", "board"), ("isin", "isin"), ("scrip_code", "scripCode"), ("type", "instrumentType"),
                                                 ("listing_year", "listingYear"), ("status", "operationalStatus"), ("year_end", "yearEnd"),
                                                 ("last_agm", "agmDate"), ("electronic", "electronicShare"), ("otc", "otcStatus"))},
        "stats": {k: _n(g(f) if f in c else sq.get(f)) for k, f in (("price", "price"), ("change", "change"), ("change_pct", "changePct"),
                                                                   ("prev_close", "prevClose"), ("open", "open"), ("high", "high"), ("low", "low"),
                                                                   ("volume", "volume"), ("trades", "trades"), ("market_cap", "marketCap"),
                                                                   ("free_float_mcap", "freeFloatMarketCap"), ("free_float_pct", "freeFloat"),
                                                                   ("high_52w", "weekHigh52"), ("low_52w", "weekLow52"), ("market_lot", "marketLot"),
                                                                   ("face_value", "faceValue"))},
        "capital": {"authorized_mn": _n(g("authorizedCapital")),
                    "paid_up_mn": round(_n(g("paidUpCapital")) / 1e6, 2) if _n(g("paidUpCapital")) and _n(g("paidUpCapital")) > 1e6 else _n(g("paidUpCapital")),
                    "reserve_mn": _n(g("reserveWithoutOci")), "oci_mn": _n(g("otherComprehensiveIncome")),
                    "loan_short_mn": _n(loan.get("shortTerm")), "loan_long_mn": _n(loan.get("longTerm")),
                    "credit_rating": _txt(cr.get("longTerm") if isinstance(cr, dict) else cr, 40),
                    "credit_rating_short": _txt(cr.get("shortTerm"), 40) if isinstance(cr, dict) else None},
        "ratios": {"pe": _n(g("pe")), "eps": _n(g("eps")), "nav": _n(g("nav")), "book_value": _n(g("bookValue")),
                   "dividend_yield": _n(g("dividendYield"))},
        "contact": {"head_office": _txt(g("hq"), 200), "registered_office": _txt(g("registeredOffice"), 200), "factory": _txt(g("factoryAddress"), 200),
                    "phone": _txt(g("phone"), 60), "fax": _txt(g("fax"), 60), "email": _txt(g("email"), 80), "website": _https(g("website")),
                    "secretary": {k: _txt(cs.get(k), 80) for k in ("name", "email", "phone", "cell")},
                    "psi_url": _https(g("psiUrl")), "reports_url": _https(g("financialStatementsUrl"))},
        "as_of": _txt(g("lastPriceUpdate") or g("asOfDate"), 30),
    }
    sq_val = _n(sq.get("valueMn"))
    if sq_val is not None:
        pr["stats"]["value_mn"] = sq_val
    pt = g("peUnauditedTable") if isinstance(g("peUnauditedTable"), dict) else {}
    for key, name in (("basic", "pe_unaudited"), ("trailing", "pe_trailing")):
        xs = [x for x in (pt.get(key) or []) if isinstance(x, (int, float))]
        if xs:
            pr["ratios"][name] = xs[-1]
    pa = g("peAuditedTable") if isinstance(g("peAuditedTable"), dict) else {}
    xs = [x for x in (pa.get("basic") or []) if isinstance(x, (int, float))]
    if xs:
        pr["ratios"]["pe_audited"] = xs[-1]
    fin = []
    for r in (g("multiYearFinancials") or [])[:15]:
        if isinstance(r, dict) and _n(r.get("year")):
            fin.append({"year": int(_n(r["year"])), "eps": _n(r.get("epsBasic") if r.get("epsBasic") is not None else r.get("epsContBasicOriginal")),
                        "eps_diluted": _n(r.get("epsDiluted")), "nav": _n(r.get("nav")), "profit_mn": _n(r.get("profitForYear") or r.get("profit")),
                        "comprehensive_mn": _n(r.get("comprehensive")), "oci_mn": _n(r.get("oci")), "pe": _n(r.get("pe")),
                        "dividend_pct": _n(r.get("dividendPct")), "dividend_yield": _n(r.get("dividendYield"))})
    pr["financials"] = sorted(fin, key=lambda x: x["year"])
    im = g("interimFinancials") if isinstance(g("interimFinancials"), dict) else {}
    cols = ("q1", "q2", "half", "q3", "nine")
    pe_ = im.get("periodEnds") if isinstance(im.get("periodEnds"), dict) else {}
    pr["interim"] = {"period_ends": {k: _txt(pe_.get(k), 10) for k in cols},
                     "rows": [{"metric": _txt(r.get("metric"), 80), **{k: _n(r.get(k)) for k in cols}}
                              for r in (im.get("rows") or [])[:20] if isinstance(r, dict) and r.get("metric")]}
    pr["dividends"] = sorted([{"year": int(_n(d["year"])), "cash_pct": _n(d.get("cash")) or 0, "stock_pct": _n(d.get("stock")) or 0,
                               "yield_pct": _n(d.get("yieldPct")), "rights": _txt(d.get("rights"), 40)}
                              for d in (g("dividendHistory") or [])[:20] if isinstance(d, dict) and _n(d.get("year"))], key=lambda x: -x["year"])
    sp = []
    for r in (g("sharePattern") or [])[:12]:
        pt2 = r.get("pattern") if isinstance(r, dict) and isinstance(r.get("pattern"), dict) else None
        if pt2:
            sp.append({"date": _txt(r.get("date"), 40), "sponsor": _n(_pick(pt2, "sponsor", "sponsorDirector")), "government": _n(_pick(pt2, "government", "govt")),
                       "institution": _n(_pick(pt2, "institution", "institute")), "foreign": _n(pt2.get("foreign")), "public": _n(pt2.get("public"))})
    pr["shareholding"] = sp
    pr["pe_trend"] = [{"date": _txt(r.get("date"), 12), "audited": _n(r.get("audited")), "unaudited": _n(r.get("unaudited"))}
                      for r in (g("peTrend") or [])[-40:] if isinstance(r, dict)]
    pr["announcements"] = [{"type": _txt(a.get("type"), 30), "date": _txt(a.get("date"), 20), "title": _txt(a.get("summary"), 160),
                            "body": _txt(a.get("body"), 600)} for a in (g("recentAnnouncements") or [])[:40] if isinstance(a, dict) and a.get("summary")]
    return pr


def history(code, days=400):
    """Daily OHLCV from DSE's day-end archive (dse.com.bd), oldest first."""
    from datetime import datetime, timedelta, timezone
    from urllib.parse import urlencode
    today = datetime.now(timezone(timedelta(hours=6))).date()
    params = {"from": (today - timedelta(days=days)).isoformat(), "to": today.isoformat(), "inst": code}
    rows, page = [], 1
    while page <= 5:
        q = dict(params, **({"page": page} if page > 1 else {}))
        d = fetch_json(CFG["api_dayend"] + "?" + urlencode(q), ttl=12 * 3600, fixture=f"dse_dayend_{code}_{page}.json",
                       min_interval=CFG["min_interval_s"], headers={"Accept": "application/json"})
        got = d.get("rows") if isinstance(d, dict) else None
        if not isinstance(got, list):
            raise FetchError("DSE day-end archive: unexpected shape")
        rows += got
        size, total = d.get("pageSize") or len(got), d.get("total") or 0
        if not got or not size or page * size >= total:
            break
        page += 1
    out = {}
    for r in rows:
        if not isinstance(r, dict) or str(r.get("tradingCode", code)).upper() != code:
            continue
        day = _txt(r.get("date"), 10)
        o, h, l, c = (_n(r.get(k)) for k in ("openp", "high", "low", "closep"))
        if not day or not c or c <= 0:
            continue
        try:
            t = int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
        except ValueError:
            continue
        o = o or c
        out[t] = {"t": t, "o": o, "h": max(h or c, o, c), "l": min(l or c, o, c), "c": c, "v": _n(r.get("volume")) or 0,
                  "y": _n(r.get("ycp"))}  # DSE's previous close for that day: it moves on record dates of bonus/rights
    return [out[k] for k in sorted(out)]


def market_history(days=120):
    """Daily market summary from dse.com.bd: date, DSEX/DSES/DS30/DGEN, trades, volume, value (BDT mn), market cap (BDT).
    Oldest first."""
    from datetime import datetime, timedelta, timezone
    from urllib.parse import urlencode
    today = datetime.now(timezone(timedelta(hours=6))).date()
    params = {"from": (today - timedelta(days=days)).isoformat(), "to": today.isoformat()}
    rows, page = [], 1
    while page <= 5:
        q = dict(params, **({"page": page} if page > 1 else {}))
        d = fetch_json(CFG["api_market_info"] + "?" + urlencode(q), ttl=1800, fixture=f"dse_market_info_{page}.json",
                       min_interval=CFG["min_interval_s"], headers={"Accept": "application/json"})
        got = d.get("rows") if isinstance(d, dict) else None
        if not isinstance(got, list):
            raise FetchError("DSE market summary: unexpected shape")
        rows += got
        size, total = d.get("pageSize") or len(got), d.get("total") or 0
        if not got or not size or page * size >= total:
            break
        page += 1
    out = {}
    for r in rows:
        if not isinstance(r, dict):
            continue
        day = _txt(r.get("date"), 10)
        dsex = _n(r.get("dsex"))
        if not day or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or not dsex or dsex <= 0:
            continue
        out[day] = {"date": day, "dsex": dsex, "dses": _n(r.get("dses")), "ds30": _n(r.get("ds30")), "dgen": _n(r.get("dgen")),
                    "trades": _n(r.get("trades")), "volume": _n(r.get("volume")), "value_mn": _n(r.get("value")),
                    "market_cap": _n(r.get("marketCap"))}
    return [out[k] for k in sorted(out)]


def market_phase():
    """Session phase from dse.com.bd ("open", "closed", "pre_open", ...), or None."""
    d = fetch_json(CFG["api_market"], ttl=300, fixture="dse_market.json", min_interval=CFG["min_interval_s"],
                   headers={"Accept": "application/json"})
    ph = (d.get("session") or {}).get("phase") if isinstance(d, dict) and isinstance(d.get("session"), dict) else None
    return _txt(ph, 20)


def company(code):
    """New DSE site first, then the legacy page."""
    try:
        return company_new(code)
    except (FetchError, FileNotFoundError, ValueError):
        return company_old(code)


def company_old(code):
    """Best-effort parse of the DSE company page into a flat dict."""
    url = CFG["base"] + CFG["pages"]["company"].format(code=code)
    text = fetch(url, ttl=24 * 3600, fixture=f"dse_company_{code}.html", min_interval=CFG["min_interval_s"])
    t = Table()
    t.feed(text)
    flat = {}
    for tbl in t.tables:
        for r in tbl:
            for i in range(0, len(r) - 1):
                k = r[i].lower().strip(" :")
                for field, keys in LABELS.items():
                    if field not in flat and any(k.startswith(x) for x in keys):
                        flat[field] = r[i + 1]
    out = {"code": code, "source": "DSE company page"}
    for f in ("paid_up_mn", "face_value", "shares", "eps", "nav", "pe", "sponsor", "govt", "institute", "foreign", "public"):
        if f in flat:
            out[f] = num(flat[f])
    for f in ("sector", "category", "last_agm", "credit_rating"):
        if f in flat:
            out[f] = clean(flat[f], 80)
    if "w52" in flat:
        a = [num(x) for x in flat["w52"].split("-") if num(x) is not None]
        if len(a) == 2:
            out["w52_low"], out["w52_high"] = min(a), max(a)
    return out
