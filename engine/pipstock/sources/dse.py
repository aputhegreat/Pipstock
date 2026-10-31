"""Dhaka Stock Exchange collector.

Order of preference for day-end prices:
  1. data/manual/dse_dayend.csv when present for that date (hand-entered, wins every time)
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
    for code, rec in man.items():
        prev = data.get(code, {})
        if prev and abs(prev.get("close", rec["close"]) - rec["close"]) > 1e-9:
            rec["mismatch"] = {"dse": prev.get("close"), "manual": rec["close"]}
        data[code] = {**prev, **rec}
    status["manual"] = {"rows": len(man)}
    return data, status


LABELS = {
    "sector": ["sector"], "category": ["market category"], "paid_up_mn": ["paid-up capital"], "face_value": ["face/par value", "face value"],
    "shares": ["total no. of outstanding securities", "total no. of outstanding shares"], "eps": ["eps", "earnings per share"],
    "nav": ["nav per share", "nav"], "pe": ["p/e"], "w52": ["52 weeks' moving range", "52 week"],
    "sponsor": ["sponsor/director"], "govt": ["govt"], "institute": ["institute"], "foreign": ["foreign"], "public": ["public"],
    "last_agm": ["last agm held on", "last agm"], "credit_rating": ["long term"],
}


def company(code):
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
