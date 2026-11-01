"""Type guards for every value that enters the engine from outside.

External data (DSE, feeds, saved output files) can hold null, text where a number
belongs, a dict where a list belongs, or broken rows. Instead of checking at every
use, the sources and the saved-file reader pass records through these functions,
which return the expected types or a safe default. Analysis code can then trust
its inputs."""

import math
import re

_NUM = re.compile(r"^\s*\(?\s*-?[\d,]*\.?\d+\s*\)?\s*%?\s*$")


def num(x):
    """A finite float, or None. Accepts numbers and numeric text such as "1,234.5" or "(0.57)"."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x) if math.isfinite(x) and abs(x) < 1e15 else None
    if isinstance(x, str) and _NUM.match(x):
        t = x.strip().rstrip("%").strip()
        neg = t.startswith("(") and t.endswith(")")
        try:
            v = float(t.strip("() ").replace(",", ""))
        except ValueError:
            return None
        v = -v if neg else v
        return v if math.isfinite(v) and abs(v) < 1e15 else None
    return None


def pos(x):
    """A finite number above zero, or None (prices, volumes)."""
    v = num(x)
    return v if v is not None and v > 0 else None


def text(x, n=500):
    """A non-empty string (numbers become text), or None."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        return str(x) if math.isfinite(x) else None
    if isinstance(x, str):
        t = x.strip()
        return t[:n] if t else None
    return None


def as_dict(x):
    return x if isinstance(x, dict) else {}


def as_list(x):
    return x if isinstance(x, list) else []


def dicts(x):
    """Only the dict items of a list."""
    return [i for i in as_list(x) if isinstance(i, dict)]


def candle_rows(rows, width=6):
    """[[t, o, h, l, c, v(, ycp)], ...]: drops rows that are not lists of numbers with a positive close."""
    out = []
    for r in as_list(rows):
        if not isinstance(r, list) or len(r) < width:
            continue
        t, o, h, l, c, v = (num(x) for x in r[:6])
        if t is None or c is None or c <= 0:
            continue
        o = o if o and o > 0 else c
        h = max(x for x in (h, o, c) if x is not None)
        l = min(x for x in (l, o, c) if x is not None and x > 0)
        row = [int(t), o, h, l, c, v if v is not None and v >= 0 else 0]
        if len(r) > 6:
            row.append(pos(r[6]))
        out.append(row)
    out.sort(key=lambda r: r[0])
    return out


COMPANY_NUM = ("close", "ltp", "high", "low", "ycp", "change", "trades", "value_mn", "volume", "pe", "eps", "nav", "nocfps", "nocfps_eps",
               "face_value", "paid_up_mn", "shares", "public", "institute", "foreign", "govt", "sponsor", "w52_low", "w52_high",
               "free_float_pct", "market_cap_mn", "dividend_yield", "avg_volume_20", "avg_value_mn_20")
COMPANY_TEXT = ("code", "name", "sector", "category", "source", "date", "last_agm", "credit_rating")


def company(rec):
    """A company record (price feed row merged with company-page fields) with checked types."""
    rec = as_dict(rec)
    out = {k: v for k, v in rec.items() if k not in COMPANY_NUM and k not in COMPANY_TEXT and k != "dividends"}
    for k in COMPANY_NUM:
        if k in rec:
            out[k] = num(rec[k])
    for k in ("close", "ltp", "face_value"):
        if out.get(k) is not None and out[k] <= 0:
            out[k] = None
    for k in COMPANY_TEXT:
        if k in rec:
            out[k] = text(rec[k], 120)
    if "dividends" in rec:
        out["dividends"] = [{"year": int(y), "cash_pct": num(d.get("cash_pct")) or 0.0, "stock_pct": num(d.get("stock_pct")) or 0.0}
                            for d in dicts(rec["dividends"]) for y in [num(d.get("year"))] if y]
    if isinstance(rec.get("mismatch"), dict):
        out["mismatch"] = rec["mismatch"]
    elif "mismatch" in rec:
        out["mismatch"] = None
    return out


def announcements(items):
    return [{"type": text(a.get("type"), 30), "date": text(a.get("date"), 20), "title": text(a.get("title"), 160),
             "body": text(a.get("body"), 900)} for a in dicts(items)]


def profile(p):
    """The company-page profile: each section has the right container type."""
    p = as_dict(p)
    out = dict(p)
    for k in ("basic", "stats", "capital", "ratios", "contact", "interim"):
        out[k] = as_dict(p.get(k))
    for k in ("financials", "dividends", "shareholding", "pe_trend"):
        out[k] = dicts(p.get(k))
    out["announcements"] = announcements(p.get("announcements"))
    return out


def dse_doc(d):
    """A saved per-company file (output/dse/CODE.json) with every field in its expected type."""
    d = as_dict(d)
    out = dict(d)
    out["errors"] = as_dict(d.get("errors"))
    out["company"] = as_dict(d.get("company"))
    out["profile"] = profile(d.get("profile")) if d.get("profile") else {}
    out["candles"] = candle_rows(d.get("candles"))
    for k in ("profile_at", "history_at"):
        v = num(d.get(k))
        out[k] = int(v) if v and v > 0 else None
    out["xcheck"] = as_dict(d.get("xcheck")) or None
    out["cash_flow"] = as_dict(d.get("cash_flow")) or None
    return out


def feed_row(r):
    """One row of DSE's price feed."""
    r = as_dict(r)
    out = {k: num(r.get(k)) for k in ("ltp", "high", "low", "close", "ycp", "change", "trades", "value_mn", "volume", "open")}
    for k in ("ltp", "close", "open"):
        if out[k] is not None and out[k] <= 0:
            out[k] = None
    out["source"] = text(r.get("source"), 60)
    for k, v in r.items():
        if k not in out and k in ("date", "mismatch"):
            out[k] = v
    return out
