"""Price collectors. Each returns plain dicts so the analysis layer never
depends on a vendor's format.

Candle: {"t": unix seconds UTC (bar open), "o","h","l","c": float, "v": float}
Quote:  {"price": float, "ts": unix seconds of the source's own timestamp, "source": str}
"""

import csv
import math
import io
import os
import time
from datetime import datetime, timezone

from .. import load_config
from ..http import fetch, fetch_json, FetchError

SRC = load_config("sources")["prices"]
UNI = load_config("universe")["instruments"]

TD_INTERVAL = {"15m": "15min", "1H": "1h", "4H": "4h", "1D": "1day"}
BN_INTERVAL = {"15m": "15m", "1H": "1h", "4H": "4h", "1D": "1d"}


def px(x):
    """A price must be a finite number above zero; anything else is a broken response."""
    v = float(x)
    if not math.isfinite(v) or v <= 0:
        raise ValueError(f"bad price {x!r}")
    return v


def vol(x):
    v = float(x)
    return v if math.isfinite(v) and v >= 0 else 0.0


def _key(env):
    return os.environ.get(env or "", "")


def _ts(s):
    s = s.replace("Z", "")
    fmt = "%Y-%m-%d %H:%M:%S" if " " in s else "%Y-%m-%d"
    return int(datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).timestamp())


# ---------- Twelve Data (forex, gold) ----------
def twelvedata_candles(key, tf, n=400):
    cfg, sym = SRC["twelvedata"], UNI[key]["twelvedata"]
    url = f"{cfg['base']}/time_series?symbol={sym}&interval={TD_INTERVAL[tf]}&outputsize={n}&timezone=UTC&apikey={_key(cfg['key_env'])}"
    # cache lifetimes keep the free plan's 800 calls a day: 1H refreshes each 30-min run, 4H every 2 h, 1D twice a day
    js = fetch_json(url, ttl={"15m": 300, "1H": 1500, "4H": 7200, "1D": 43200}[tf], fixture=f"twelvedata_{key}_{tf}.json")
    if js.get("status") == "error":
        raise FetchError(js.get("message", "twelvedata error"))
    rows = [{"t": _ts(v["datetime"]), "o": px(v["open"]), "h": px(v["high"]), "l": px(v["low"]),
             "c": px(v["close"]), "v": vol(v.get("volume") or 0)} for v in js["values"]]
    return sorted(rows, key=lambda r: r["t"])


def twelvedata_quote(key):
    cfg, sym = SRC["twelvedata"], UNI[key]["twelvedata"]
    js = fetch_json(f"{cfg['base']}/quote?symbol={sym}&apikey={_key(cfg['key_env'])}", ttl=20, fixture=f"twelvedata_quote_{key}.json")
    return {"price": px(js["close"]), "ts": int(js.get("last_quote_at") or js.get("timestamp") or time.time()), "source": "Twelve Data"}


# ---------- Alpha Vantage (cross-check, small daily budget) ----------
def alphavantage_quote(key):
    cfg, spec = SRC["alphavantage"], UNI[key].get("alphavantage")
    if not spec:
        raise FetchError("no alphavantage mapping")
    q = "&".join(f"{k}={v}" for k, v in spec.items() if k != "from" and k != "to")
    if spec["function"] == "CURRENCY_EXCHANGE_RATE":
        q = f"function=CURRENCY_EXCHANGE_RATE&from_currency={spec['from']}&to_currency={spec['to']}"
    js = fetch_json(f"{cfg['base']}?{q}&apikey={_key(cfg['key_env'])}", ttl=8 * 3600, fixture=f"alphavantage_{key}.json")  # 4 pairs x 3 a day fits the free 25-call budget
    if "Realtime Currency Exchange Rate" in js:
        r = js["Realtime Currency Exchange Rate"]
        return {"price": px(r["5. Exchange Rate"]), "ts": _ts(r["6. Last Refreshed"]), "source": "Alpha Vantage"}
    # spot endpoints differ in shape: take the first numeric price field found
    flat = js.get("data", js)
    if isinstance(flat, list):
        flat = flat[0]
    for k, v in flat.items():
        if "price" in k.lower():
            ts = flat.get("timestamp") or flat.get("last_refreshed") or time.time()
            return {"price": px(v), "ts": _ts(ts) if isinstance(ts, str) else int(ts), "source": "Alpha Vantage"}
    raise FetchError("alphavantage: no price field")


# ---------- Binance public market data (crypto, no key) ----------
def binance_candles(key, tf, n=500):
    sym = UNI[key]["binance"]
    rows = fetch_json(f"{SRC['binance']['base']}/api/v3/klines?symbol={sym}&interval={BN_INTERVAL[tf]}&limit={n}",
                      ttl=30, fixture=f"binance_{key}_{tf}.json")
    return [{"t": int(r[0]) // 1000, "o": px(r[1]), "h": px(r[2]), "l": px(r[3]), "c": px(r[4]), "v": vol(r[5])} for r in rows]


def binance_quote(key):
    js = fetch_json(f"{SRC['binance']['base']}/api/v3/ticker/24hr?symbol={UNI[key]['binance']}", ttl=10, fixture=f"binance_quote_{key}.json")
    # the time is Binance's own (closeTime of the 24h window, i.e. the last trade), so an old copy is seen as old
    ts = int(js["closeTime"]) // 1000 if js.get("closeTime") else int(time.time())
    return {"price": px(js.get("lastPrice") or js["price"]), "ts": ts, "source": "Binance"}


# ---------- CoinGecko (crypto cross-check) ----------
def coingecko_quote(key):
    cfg, cid = SRC["coingecko"], UNI[key]["coingecko"]
    hdr = {"x-cg-demo-api-key": _key(cfg["key_env"])} if _key(cfg["key_env"]) else None
    js = fetch_json(f"{cfg['base']}/simple/price?ids={cid}&vs_currencies=usd&include_last_updated_at=true&include_24hr_change=true",
                    ttl=60, fixture=f"coingecko_{key}.json", headers=hdr)
    r = js[cid]
    return {"price": px(r["usd"]), "ts": int(r.get("last_updated_at", time.time())), "source": "CoinGecko", "chg24": r.get("usd_24h_change")}


# ---------- Stooq daily CSV (free long history backup) ----------
def stooq_daily(key):
    sym = UNI[key].get("stooq")
    if not sym:
        raise FetchError("no stooq symbol")
    text = fetch(f"{SRC['stooq']['base']}?s={sym}&i=d", ttl=3600, fixture=f"stooq_{key}.csv")
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        try:
            out.append({"t": _ts(r["Date"]), "o": px(r["Open"]), "h": px(r["High"]), "l": px(r["Low"]), "c": px(r["Close"]), "v": vol(r.get("Volume") or 0)})
        except (ValueError, KeyError):
            continue
    return out


# ---------- routing ----------
def long_history(key, tf):
    """Longer history for the backtest (cached for six days): Twelve Data up to 5,000 bars,
    Binance 1,000 bars per request, paged back three times."""
    m = UNI[key]["market"]
    if m == "crypto":
        sym, rows, end = UNI[key]["binance"], {}, None
        for page in range(3):
            url = f"{SRC['binance']['base']}/api/v3/klines?symbol={sym}&interval={BN_INTERVAL[tf]}&limit=1000" + (f"&endTime={end}" if end else "")
            got = fetch_json(url, ttl=6 * 86400, fixture=f"binance_{key}_{tf}.json")
            if not isinstance(got, list) or not got:
                break
            for r in got:
                rows[int(r[0]) // 1000] = {"t": int(r[0]) // 1000, "o": px(r[1]), "h": px(r[2]), "l": px(r[3]), "c": px(r[4]), "v": vol(r[5])}
            end = int(got[0][0]) - 1
            if len(got) < 1000:
                break
        return [rows[k] for k in sorted(rows)], "Binance"
    cfg, sym = SRC["twelvedata"], UNI[key]["twelvedata"]
    n = 5000 if tf == "1H" else 2500
    url = f"{cfg['base']}/time_series?symbol={sym}&interval={TD_INTERVAL[tf]}&outputsize={n}&timezone=UTC&apikey={_key(cfg['key_env'])}"
    js = fetch_json(url, ttl=6 * 86400, fixture=f"twelvedata_{key}_{tf}.json")
    if js.get("status") == "error":
        raise FetchError(js.get("message", "twelvedata error"))
    rows = [{"t": _ts(v["datetime"]), "o": px(v["open"]), "h": px(v["high"]), "l": px(v["low"]),
             "c": px(v["close"]), "v": vol(v.get("volume") or 0)} for v in js["values"]]
    return sorted(rows, key=lambda r: r["t"]), "Twelve Data"


def candles(key, tf):
    """Primary candles for an instrument. Returns (rows, source_name)."""
    m = UNI[key]["market"]
    tries = [("Binance", binance_candles)] if m == "crypto" else [("Twelve Data", twelvedata_candles)]
    if m != "crypto" and tf == "1D" and SRC["stooq"].get("enabled", True):
        tries.append(("Stooq", lambda k, _tf: stooq_daily(k)))
    err = None
    for name, fn in tries:
        try:
            rows = fn(key, tf)
            if len(rows) >= 60:
                return rows, name
        except FetchError as e:
            err = e
    raise FetchError(f"no candles for {key} {tf}: {err}")


def quotes(key):
    """Primary and cross-check quotes; either may be None if a source failed."""
    m = UNI[key]["market"]
    pairs = [(binance_quote, coingecko_quote)] if m == "crypto" else [(twelvedata_quote, alphavantage_quote)]
    out = []
    for fn in pairs[0]:
        try:
            out.append(fn(key))
        except (FetchError, KeyError, ValueError):
            out.append(None)
    return out
