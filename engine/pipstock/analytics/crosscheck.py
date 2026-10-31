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
