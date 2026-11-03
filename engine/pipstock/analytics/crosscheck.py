"""Two-source price verification. Produces the badge the site shows next to
every price: Verified, Single-source, Mismatch or Stale."""

import time

from .. import load_config

CC = load_config("sources")["crosscheck"]


def tolerance(key, price):
    t = CC["tolerance"].get(key) or CC["tolerance"]["dse"]
    if "pct" in t:
        return price * t["pct"] / 100
    return t["pips"] * t["pip"]


def verify(key, a, b, now=None):
    now = now or time.time()
    srcs = [q for q in (a, b) if q]
    if not srcs:
        return {"status": "Unavailable", "price": None, "sources": []}
    main = srcs[0]
    res = {"price": main["price"], "ts": main["ts"], "sources": [q["source"] for q in srcs]}
    if main["ts"] > now + 300:  # a clock in the future is as untrustworthy as an old one
        res["status"] = "Stale"
        res["note"] = "source timestamp is in the future"
        return res
    if now - main["ts"] > CC["stale_after_s"]:
        res["status"] = "Stale"
        res["age_s"] = int(now - main["ts"])
        return res
    if len(srcs) == 1:
        res["status"] = "Single-source"
        return res
    gap = abs(a["price"] - b["price"])
    tol = tolerance(key, a["price"])
    res.update({"other": b["price"], "gap": gap, "tolerance": tol})
    if abs(a["ts"] - b["ts"]) > max(CC["max_age_gap_s"], 300):
        res["status"] = "Single-source"
        res["note"] = "second source too old to compare"
    elif gap <= tol:
        res["status"] = "Verified"
    else:
        res["status"] = "Mismatch"
        res["note"] = f"sources differ by {gap:.5g}, above the {tol:.5g} limit"
    return res


def verify_at_time(res, key, b, candles):
    """When the second quote is hours old, check it against the main source's own 1-hour candle for
    that moment: the two sources agree if the second price lies inside that hour's low-high range
    (plus the usual tolerance). This is a real comparison at the same time, not a guess.
    `candles` are the main source's 1H bars as {t, o, h, l, c}. Returns the updated result."""
    if res.get("note") != "second source too old to compare" or not b or not candles:
        return res
    t = b["ts"]
    bar = next((c for c in candles if c["t"] <= t < c["t"] + 3600), None)
    if not bar:
        return res
    tol = tolerance(key, b["price"])
    lo, hi = bar["l"] - tol, bar["h"] + tol
    res = dict(res, checked_at=int(t), check_range=[bar["l"], bar["h"]])
    if lo <= b["price"] <= hi:
        res["status"] = "Verified"
        res["note"] = f"{b['source']} agreed at {time.strftime('%H:%M UTC', time.gmtime(t))} (inside that hour's range)"
    else:
        res["status"] = "Mismatch"
        res["note"] = f"{b['source']} {b['price']:.5g} at {time.strftime('%H:%M UTC', time.gmtime(t))} is outside that hour's range {bar['l']:.5g}-{bar['h']:.5g}"
    return res
