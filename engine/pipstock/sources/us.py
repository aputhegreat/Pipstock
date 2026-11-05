"""US stocks: prices (Twelve Data, Alpha Vantage cross-check, Stooq backup)
and fundamentals from the SEC's free XBRL "company facts" API.

From the filings we take, per fiscal year (10-K, roughly 12-month periods):
diluted EPS, dividends declared per share, revenue and net income."""

import csv
import io
from datetime import date

from .. import load_config
from ..http import fetch, fetch_json, FetchError
from .prices import _ts, _key, px, vol
from .news import clean

CFG = load_config("sources")
PX = CFG["prices"]
SEC = CFG["sec"]

TAGS = {
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic"],
    "dps": ["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"],
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "net_income": ["NetIncomeLoss"],
}


def quote(sym):
    js = fetch_json(f"{PX['twelvedata']['base']}/quote?symbol={sym}&apikey={_key(PX['twelvedata']['key_env'])}", ttl=6 * 3600, fixture=f"twelvedata_quote_{sym}.json")
    return {"price": px(js["close"]), "ts": int(js.get("last_quote_at") or js.get("timestamp")), "source": "Twelve Data",
            "prev_close": px(js["previous_close"]) if js.get("previous_close") else None}


def quote_check(sym):
    js = fetch_json(f"{PX['alphavantage']['base']}?function=GLOBAL_QUOTE&symbol={sym}&apikey={_key(PX['alphavantage']['key_env'])}",
                    ttl=20 * 3600, fixture=f"alphavantage_us_{sym}.json")  # once a day per stock, after the close
    g = js["Global Quote"]
    return {"price": px(g["05. price"]), "ts": _ts(g["07. latest trading day"]) + 20 * 3600, "source": "Alpha Vantage",  # close ≈ 20:00 UTC
            "prev_close": px(g["08. previous close"]) if g.get("08. previous close") else None}


def daily(sym, n=300):
    try:
        js = fetch_json(f"{PX['twelvedata']['base']}/time_series?symbol={sym}&interval=1day&outputsize={n}&timezone=UTC&apikey={_key(PX['twelvedata']['key_env'])}",
                        ttl=43200, fixture=f"twelvedata_{sym}_1D.json")
        if js.get("status") == "error":
            raise FetchError(js.get("message"))
        rows = [{"t": _ts(v["datetime"]), "o": px(v["open"]), "h": px(v["high"]), "l": px(v["low"]), "c": px(v["close"]),
                 "v": vol(v.get("volume") or 0)} for v in js["values"]]
        return sorted(rows, key=lambda r: r["t"]), "Twelve Data"
    except (FetchError, KeyError):
        if not PX["stooq"].get("enabled", True):
            raise FetchError(f"no daily candles for {sym}: Twelve Data failed and Stooq is disabled")
        text = fetch(f"{PX['stooq']['base']}?s={sym.lower()}.us&i=d", ttl=3600, fixture=f"stooq_{sym}.csv")
        rows = [{"t": _ts(r["Date"]), "o": px(r["Open"]), "h": px(r["High"]), "l": px(r["Low"]), "c": px(r["Close"]),
                 "v": vol(r.get("Volume") or 0)} for r in csv.DictReader(io.StringIO(text))]
        return rows[-n:], "Stooq"


def cik_map():
    js = fetch_json(SEC["tickers"], ttl=7 * 86400, fixture="sec_company_tickers.json")
    return {v["ticker"].upper(): int(v["cik_str"]) for v in js.values()}


def _annual(facts, names, unit_hint):
    """Fiscal-year values from 10-K filings: one value per period end, latest filing wins."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    for name in names:
        units = gaap.get(name, {}).get("units", {})
        unit = next((u for u in units if unit_hint in u), None)
        if not unit:
            continue
        by_end = {}
        for x in units[unit]:
            if not x.get("form", "").startswith("10-K") or not x.get("start"):
                continue
            days = (date.fromisoformat(x["end"]) - date.fromisoformat(x["start"])).days
            if not 350 <= days <= 380:
                continue
            if x["end"] not in by_end or x.get("filed", "") > by_end[x["end"]].get("filed", ""):
                by_end[x["end"]] = x
        if by_end:
            return [{"end": k, "value": v["val"], "fy": v.get("fy")} for k, v in sorted(by_end.items())][-5:]
    return []


def fundamentals(sym, ciks=None):
    ciks = ciks or cik_map()
    cik = ciks.get(sym.upper())
    if not cik:
        raise FetchError(f"no CIK for {sym}")
    facts = fetch_json(SEC["facts"].format(cik=cik), ttl=86400, fixture=f"sec_facts_{cik}.json", min_interval=SEC["min_interval_s"])
    return {"cik": cik, "entity": clean(facts.get("entityName"), 120),
            "eps": _annual(facts, TAGS["eps"], "USD/shares"), "dps": _annual(facts, TAGS["dps"], "USD/shares"),
            "revenue": _annual(facts, TAGS["revenue"], "USD"), "net_income": _annual(facts, TAGS["net_income"], "USD")}
