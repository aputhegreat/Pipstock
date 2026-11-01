"""Taka exchange rates and the Bangladesh gold price reference.

Exchange rates: ExchangeRate-API's open endpoint (daily, no key, attribution required:
https://www.exchangerate-api.com) is the main source; Alpha Vantage's realtime USD/BDT is a
cross-check when its key is set. Both are market mid-rates, not Bangladesh Bank's own rate.

Gold: BAJUS (Bangladesh Jewellers Association) sets the retail price; it has no data feed,
so its latest announcement is kept in config/gold_bd.json with the date and the news sources
that reported it. The page sets it against the international price converted to taka."""

import os

from .. import load_config, schema
from ..http import FetchError, fetch_json

CORRIDORS = ["USD", "SAR", "AED", "MYR", "GBP", "EUR", "KWD", "QAR", "OMR", "SGD", "CAD", "AUD", "JPY", "INR", "CNY"]


def erapi():
    js = fetch_json("https://open.er-api.com/v6/latest/USD", ttl=6 * 3600, fixture="erapi_usd.json")
    if not isinstance(js, dict) or js.get("result") != "success":
        raise FetchError("exchangerate-api: no result")
    rates = schema.as_dict(js.get("rates"))
    bdt = schema.pos(rates.get("BDT"))
    if not bdt or not 80 < bdt < 250:   # outside any plausible range for USD/BDT
        raise FetchError(f"exchangerate-api: implausible USD/BDT {bdt}")
    out = {}
    for c in CORRIDORS:
        r = schema.pos(rates.get(c))
        if r:
            out[c] = round(bdt / r, 4)   # taka per one unit of the currency
    return {"bdt": out, "updated": schema.text(js.get("time_last_update_utc"), 60), "next": schema.text(js.get("time_next_update_utc"), 60)}


def alphavantage_usdbdt():
    key = os.environ.get("ALPHAVANTAGE_API_KEY", "").strip()
    if not key and os.environ.get("PIPSTOCK_OFFLINE") != "1":
        return None
    js = fetch_json(f"https://www.alphavantage.co/query?function=CURRENCY_EXCHANGE_RATE&from_currency=USD&to_currency=BDT&apikey={key}",
                    ttl=20 * 3600, fixture="alphavantage_usdbdt.json")   # once a day: the free plan allows 25 calls
    r = schema.as_dict(schema.as_dict(js).get("Realtime Currency Exchange Rate"))
    v = schema.pos(r.get("5. Exchange Rate"))
    return {"usd_bdt": round(v, 4), "at": schema.text(r.get("6. Last Refreshed"), 30)} if v and 80 < v < 250 else None


def gold_reference():
    g = schema.as_dict(load_config("gold_bd"))
    prices = {k: schema.pos(v) for k, v in schema.as_dict(g.get("bajus_per_bhori")).items()}
    return {"bajus_per_bhori": {k: v for k, v in prices.items() if v}, "effective": schema.text(g.get("effective"), 40),
            "sources": [s for s in schema.dicts(g.get("sources")) if str(s.get("url", "")).startswith("https://")],
            "note": schema.text(g.get("note"), 300)}
