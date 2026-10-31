"""Macro, positioning and sentiment collectors: FRED (CSV, no key),
CFTC Commitments of Traders, and the crypto Fear & Greed index."""

import csv
import io
import urllib.parse
from datetime import datetime, timezone

from .. import load_config
from ..http import fetch, fetch_json, FetchError
from .news import clean

CFG = load_config("sources")


def fred_series(sid, limit=400):
    """Return [(date_iso, value)] oldest first, skipping missing '.' values."""
    base = CFG["macro"]["fred_csv"]["base"]
    text = fetch(f"{base}?id={sid}", ttl=6 * 3600, fixture=f"fred_{sid}.csv")
    rows = []
    for r in csv.reader(io.StringIO(text)):
        if len(r) < 2 or not r[0][:4].isdigit() or r[1] in (".", ""):
            continue
        rows.append((r[0], float(r[1])))
    return rows[-limit:]


def macro_snapshot():
    """Latest value, 1-week and 1-month change for every configured FRED series."""
    out, errors = {}, []
    for sid, label in CFG["macro"]["fred_csv"]["series"].items():
        try:
            s = fred_series(sid)
        except FetchError as e:
            errors.append(f"{sid}: {e}")
            continue
        if len(s) < 25:
            continue
        last_d, last = s[-1]
        wk = s[-6][1] if len(s) > 6 else None
        mo = s[-22][1] if len(s) > 22 else None
        out[sid] = {"label": label, "date": last_d, "value": last,
                    "chg_1w": None if wk is None else round(last - wk, 4),
                    "chg_1m": None if mo is None else round(last - mo, 4),
                    "hist": [v for _, v in s[-60:]]}
    return out, errors


def cftc_positioning(market_name, weeks=156):
    """Large speculators' (non-commercial) net position, weekly change and
    where this week sits in its 3-year range (0 = most short, 100 = most long)."""
    cfg = CFG["positioning"]["cftc"]
    q = urllib.parse.urlencode({
        "$where": f"market_and_exchange_names='{market_name}'",
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": weeks,
        "$select": "report_date_as_yyyy_mm_dd,noncomm_positions_long_all,noncomm_positions_short_all,open_interest_all",
    })
    slug = market_name.split(" ")[0].lower()
    rows = fetch_json(f"{cfg['base']}?{q}", ttl=12 * 3600, fixture=f"cftc_{slug}.json")
    if not rows:
        raise FetchError("cftc: no rows")
    nets = [int(float(r["noncomm_positions_long_all"])) - int(float(r["noncomm_positions_short_all"])) for r in rows]
    lo, hi = min(nets), max(nets)
    return {"date": rows[0]["report_date_as_yyyy_mm_dd"][:10], "net": nets[0],
            "chg": nets[0] - nets[1] if len(nets) > 1 else 0,
            "pctile": round(100 * (nets[0] - lo) / (hi - lo), 0) if hi > lo else 50,
            "open_interest": int(float(rows[0]["open_interest_all"]))}


def fear_greed():
    js = fetch_json(CFG["sentiment"]["fear_greed"]["url"], ttl=3600, fixture="fear_greed.json")
    d = js["data"]
    return {"value": int(d[0]["value"]), "label": clean(d[0]["value_classification"], 40),
            "prev": int(d[1]["value"]) if len(d) > 1 else None,
            "week_ago": int(d[7]["value"]) if len(d) > 7 else None,
            "ts": int(d[0]["timestamp"])}


def economic_calendar():
    """This week's events, normalised. Impact: 3 high, 2 medium, 1 low."""
    js = fetch_json(CFG["calendar"]["ff_weekly"]["url"], ttl=1800, fixture="calendar_week.json")
    imp = {"High": 3, "Medium": 2, "Low": 1}
    out = []
    for e in js:
        if e.get("impact") not in imp:
            continue
        dt = datetime.fromisoformat(e["date"]).astimezone(timezone.utc)
        out.append({"ts": int(dt.timestamp()), "country": clean(e.get("country"), 8), "title": clean(e.get("title"), 160),
                    "impact": imp[e["impact"]], "forecast": e.get("forecast") or None, "previous": e.get("previous") or None,
                    "actual": e.get("actual") or None})
    return sorted(out, key=lambda x: x["ts"])
