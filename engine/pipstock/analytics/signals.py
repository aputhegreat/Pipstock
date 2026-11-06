"""Rule-based trade plans.

Three setups, each fully explainable:
  pullback  - trade with the higher-timeframe trend from the nearest zone
  retest    - a zone broke in the last few bars; trade the return to it
  fade      - in a range, fade the edge back toward the middle
Every candidate gets ATR-based stops, zone-based targets, a conviction score
and the pre-publish checks. Only grade A and B plans are published."""

import re
from datetime import datetime, timezone

from .. import load_config
from . import indicators as ind
from . import structure as st

RL = load_config("rules")
SG = RL["signals"]
UNI = load_config("universe")["instruments"]


def _rr(entry_mid, sl, tp):
    risk = abs(entry_mid - sl)
    return abs(tp - entry_mid) / risk if risk else 0.0


def _targets(direction, entry_mid, sl, zs, atr):
    """Next zones in the trade direction, else fixed R multiples."""
    risk = abs(entry_mid - sl)
    side = zs["support"] if direction == "SELL" else zs["resistance"]
    tps = []
    for z in side:
        edge = z["hi"] if direction == "SELL" else z["lo"]  # aim just before the zone
        tp = edge + 0.1 * atr if direction == "SELL" else edge - 0.1 * atr
        if (direction == "SELL" and tp < entry_mid - 0.8 * risk) or (direction == "BUY" and tp > entry_mid + 0.8 * risk):
            tps.append(tp)
    mult = [1.5, 2.5, 3.5]
    while len(tps) < 3:
        m = mult[len(tps)]
        cand = entry_mid - m * risk if direction == "SELL" else entry_mid + m * risk
        if tps and ((direction == "SELL" and cand >= tps[-1]) or (direction == "BUY" and cand <= tps[-1])):
            cand = tps[-1] - risk if direction == "SELL" else tps[-1] + risk
        tps.append(cand)
    return tps[:3]


def _stop(direction, zone, atr):
    buf = SG["stop_buffer_atr"] * atr
    return zone["hi"] + buf if direction == "SELL" else zone["lo"] - buf


def _clamp_stop(direction, entry_mid, sl, atr):
    d = abs(entry_mid - sl)
    lo, hi = SG["stop_atr_min"] * atr, SG["stop_atr_max"] * atr
    d = min(max(d, lo), hi)
    return entry_mid + d if direction == "SELL" else entry_mid - d


_WHY_BN = {"higher-timeframe downtrend": "বড় টাইমফ্রেমে নিম্নমুখী ধারা", "higher-timeframe uptrend": "বড় টাইমফ্রেমে ঊর্ধ্বমুখী ধারা",
           "support broke in the last five bars and now acts as resistance": "শেষ পাঁচ বারে সাপোর্ট ভেঙেছে, এখন তা রেজিস্ট্যান্স",
           "resistance broke in the last five bars and now acts as support": "শেষ পাঁচ বারে রেজিস্ট্যান্স ভেঙেছে, এখন তা সাপোর্ট",
           "market is ranging": "বাজার একটি সীমার মধ্যে ঘুরছে", "price is near the top of the range": "দাম সীমার ওপরের দিকে",
           "price is near the bottom of the range": "দাম সীমার নিচের দিকে"}


def _why_bn(w):
    """The Bangla of one reason; the touch-count reasons carry their number."""
    if w in _WHY_BN:
        return _WHY_BN[w]
    m = re.match(r"nearest (resistance|support) has (\d+) touches", w)
    if m:
        return f"নিকটতম {'রেজিস্ট্যান্সে' if m.group(1) == 'resistance' else 'সাপোর্টে'} {m.group(2)} বার দাম ছুঁয়েছে"
    return w

def candidates(c, h, l, o, atr, zs, reg, htf_reg):
    last = c[-1]
    out = []
    htf_dir = 1 if "uptrend" in htf_reg["label"] else -1 if "downtrend" in htf_reg["label"] else 0
    ltf_dir = 1 if "uptrend" in reg["label"] else -1 if "downtrend" in reg["label"] else 0
    width = SG["entry_zone_atr"] * atr

    def plan(setup, direction, zone, why):
        if direction == "SELL":
            e_lo, e_hi = max(zone["lo"], last + 0.2 * atr), max(zone["lo"], last + 0.2 * atr) + width
        else:
            e_hi = min(zone["hi"], last - 0.2 * atr)
            e_lo = e_hi - width
        mid = (e_lo + e_hi) / 2
        sl = _clamp_stop(direction, mid, _stop(direction, {"lo": e_lo, "hi": e_hi} if setup != "fade" else zone, atr), atr)
        tps = _targets(direction, mid, sl, zs, atr)
        out.append({"setup": setup, "direction": direction, "entry": [e_lo, e_hi], "sl": sl, "tps": tps, "zone": zone,
                    "why": why, "why_bn": [_why_bn(w) for w in why], "htf_dir": htf_dir, "ltf_dir": ltf_dir})

    res, sup = zs["resistance"], zs["support"]
    # 1. pullback with the higher-timeframe trend
    if htf_dir < 0 and res and res[0]["lo"] - last < 3 * atr:
        plan("pullback", "SELL", res[0], ["higher-timeframe downtrend", f"nearest resistance has {res[0]['touches']} touches"])
    if htf_dir > 0 and sup and last - sup[0]["hi"] < 3 * atr:
        plan("pullback", "BUY", sup[0], ["higher-timeframe uptrend", f"nearest support has {sup[0]['touches']} touches"])
    # 2. breakout-retest: a zone crossed by a close within the last 5 bars
    for z in res + sup + zs["inside"]:
        crossed_down = any(c[i] < z["lo"] <= c[i - 1] for i in range(len(c) - 5, len(c)))
        crossed_up = any(c[i] > z["hi"] >= c[i - 1] for i in range(len(c) - 5, len(c)))
        if crossed_down and last < z["lo"] and z["lo"] - last < 2 * atr:
            plan("retest", "SELL", z, ["support broke in the last five bars and now acts as resistance"])
        if crossed_up and last > z["hi"] and last - z["hi"] < 2 * atr:
            plan("retest", "BUY", z, ["resistance broke in the last five bars and now acts as support"])
    # 3. range fade
    if reg["label"] == "range" and res and sup:
        if res[0]["lo"] - last < 1.5 * atr:
            plan("fade", "SELL", res[0], ["market is ranging", "price is near the top of the range"])
        if last - sup[0]["hi"] < 1.5 * atr:
            plan("fade", "BUY", sup[0], ["market is ranging", "price is near the bottom of the range"])
    return out


def score(p, mom, events_clear):
    w = SG["conviction_weights"]
    d = 1 if p["direction"] == "BUY" else -1
    align = 1.0 if p["htf_dir"] == d and p["ltf_dir"] == d else 0.6 if p["htf_dir"] == d else 0.5 if p["setup"] == "fade" else 0.2
    mid = sum(p["entry"]) / 2
    rr1 = _rr(mid, p["sl"], p["tps"][0])
    m = 0.5
    if mom["rsi"] is not None:
        if d < 0:
            m = 1.0 if mom["rsi"] > 45 else 0.6 if mom["rsi"] > 32 else 0.2  # selling into oversold is weak
        else:
            m = 1.0 if mom["rsi"] < 55 else 0.6 if mom["rsi"] < 68 else 0.2
    s = (w["trend_alignment"] * align + w["zone_strength"] * p["zone"]["strength"] + w["rr"] * min(rr1 / 2.5, 1)
         + w["momentum"] * m + w["event_clear"] * (1 if events_clear else 0))
    return round(s, 3), rr1


def no_trade_zone(zs, atr):
    """The gap between the nearest support and resistance when it is too
    narrow to trade: neither side offers room for 1R."""
    if zs["support"] and zs["resistance"]:
        lo, hi = zs["support"][0]["hi"], zs["resistance"][0]["lo"]
        if 0 < hi - lo < 2.5 * atr:
            return [lo, hi]
    return None


def checks(p, ntz, others, xc_status, atr, events_in_window):
    mid = sum(p["entry"]) / 2
    out = []
    inside = ntz and not (p["entry"][1] < ntz[0] or p["entry"][0] > ntz[1])
    out.append({"id": "no_trade_zone", "ok": not inside, "text": "Entry outside no-trade zone" if not inside else "Entry overlaps the no-trade zone",
                "bn": "এন্ট্রি নো-ট্রেড জোনের বাইরে" if not inside else "এন্ট্রি নো-ট্রেড জোনের সঙ্গে মিশে আছে"})
    conflict = False
    for o in others:
        if o["direction"] != p["direction"]:
            for tp in p["tps"]:
                if o["entry"][0] <= tp <= o["entry"][1]:
                    conflict = True
    out.append({"id": "conflict", "ok": not conflict, "text": "No conflicting plan" if not conflict else "A target runs into another plan's entry zone",
                "bn": "বিরোধী কোনো প্ল্যান নেই" if not conflict else "একটি টার্গেট অন্য প্ল্যানের এন্ট্রি জোনে পড়ে"})
    rr1 = _rr(mid, p["sl"], p["tps"][0])
    out.append({"id": "rr", "ok": rr1 >= SG["min_rr_tp1"], "text": f"R:R to TP1 is 1:{rr1:.1f}", "bn": f"TP1 পর্যন্ত R:R ১:{rr1:.1f}"})
    sd = abs(mid - p["sl"]) / atr
    out.append({"id": "stop_atr", "ok": SG["stop_atr_min"] - 1e-6 <= sd <= SG["stop_atr_max"] + 1e-6, "text": f"Stop is {sd:.1f}× ATR away", "bn": f"স্টপ {sd:.1f}× ATR দূরে"})
    out.append({"id": "price_check", "ok": xc_status in ("Verified", "Single-source"), "warn": xc_status == "Single-source",
                "text": {"Verified": "Two-source price", "Single-source": "Single-source price"}.get(xc_status, f"Price {xc_status.lower()}"),
                "bn": {"Verified": "দুই উৎসে মেলানো দাম", "Single-source": "এক উৎসের দাম"}.get(xc_status, "দাম যাচাই হয়নি")})
    out.append({"id": "events", "ok": True, "warn": bool(events_in_window),
                "text": "No high-impact event in the entry window" if not events_in_window else "High-impact event in the window: " + ", ".join(e["title"] for e in events_in_window[:2]),
                "bn": "এন্ট্রির সময়ে বড় কোনো ইভেন্ট নেই" if not events_in_window else "এন্ট্রির সময়ে বড় ইভেন্ট: " + ", ".join(e["title"] for e in events_in_window[:2])})
    return out


def build_plan(key, tf, candles, htf_candles, events, quote_check, active_others, now_ts):
    o = [x["o"] for x in candles]; h = [x["h"] for x in candles]; l = [x["l"] for x in candles]; c = [x["c"] for x in candles]
    atr = ind.atr(h, l, c)[-1]
    zs = st.zones(h, l, c, atr)
    reg = st.regime(h, l, c)
    hh = [x["h"] for x in htf_candles]; hl = [x["l"] for x in htf_candles]; hc = [x["c"] for x in htf_candles]
    htf = st.regime(hh, hl, hc)
    mom = st.momentum(c, h, l)
    pats = st.candle_patterns(o, h, l, c, atr)
    ntz = no_trade_zone(zs, atr)
    bar = candles[-1]["t"] - candles[-2]["t"]
    expiry = now_ts + SG["expiry_bars"].get(tf, 12) * bar
    window = [e for e in events if e["impact"] >= 3 and now_ts <= e["ts"] <= expiry]
    best = None
    for p in candidates(c, h, l, o, atr, zs, reg, htf):
        s, rr1 = score(p, mom, not window)
        p.update({"score": s, "rr1": rr1})
        p["checks"] = checks(p, ntz, active_others, quote_check.get("status", "Single-source"), atr, window)
        if all(ch["ok"] for ch in p["checks"]) and (best is None or s > best["score"]):
            best = p
    ctx = {"atr": atr, "zones": zs, "regime": reg, "htf_regime": htf, "momentum": mom, "patterns": pats, "no_trade_zone": ntz, "events_in_window": window}
    if not best or best["score"] < 0.5:
        return None, ctx
    best["conviction"] = "A" if best["score"] >= 0.7 else "B"
    best["valid_until"] = expiry
    best["tf"] = tf
    best["key"] = key
    best["created"] = now_ts
    best["id"] = "PS-" + datetime.fromtimestamp(now_ts, timezone.utc).strftime("%m%d") + "-" + key[:3].upper()
    best["management"] = "Close 50% at TP1 and move the stop to entry; 30% at TP2; 20% at TP3"
    best["invalidation"] = f"{tf} close {'above' if best['direction'] == 'SELL' else 'below'} {best['sl']:.{UNI[key]['dec']}f}"
    best["management_bn"] = "TP1-এ ৫০% বন্ধ করে স্টপ এন্ট্রিতে আনুন; TP2-এ ৩০%; TP3-এ ২০%"
    best["invalidation_bn"] = f"{tf} ক্লোজ {best['sl']:.{UNI[key]['dec']}f}-এর {'ওপরে' if best['direction'] == 'SELL' else 'নিচে'}"
    return best, ctx
