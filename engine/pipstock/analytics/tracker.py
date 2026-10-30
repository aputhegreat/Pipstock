"""Signal lifecycle and track record.

States: PENDING -> TRIGGERED | EXPIRED | INVALIDATED
        TRIGGERED -> TP1 -> TP2 -> TP3, or STOPPED / BREAKEVEN
Rules (published on the methodology page):
  - entry fills on a touch of the worse edge of the zone
  - if one candle touches both the stop and a target, the stop counts
  - after TP1 the stop moves to entry (breakeven) when the plan says so
  - partial exits 50/30/20 at TP1/TP2/TP3; result is measured in R"""

PARTS = [0.5, 0.3, 0.2]


def evaluate(sig, candles):
    s = dict(sig)
    s.setdefault("state", "PENDING")
    s.setdefault("events", [])
    d = 1 if s["direction"] == "BUY" else -1
    lo, hi = s["entry"]
    fill = hi if d > 0 else lo  # first edge price reaches = the worse fill for the trader
    risk = abs(fill - s["sl"]) or 1e-9
    stop = s["sl"]
    hit = s.get("hit", 0)
    realised = s.get("realised", 0.0)
    for k in candles:
        if k["t"] <= s.get("last_t", s["created"]):
            continue
        s["last_t"] = k["t"]
        if s["state"] == "PENDING":
            if k["t"] > s["valid_until"]:
                s["state"] = "EXPIRED"; s["events"].append({"t": k["t"], "state": "EXPIRED"}); break
            broke = (k["c"] > s["sl"]) if d < 0 else (k["c"] < s["sl"])
            if broke:
                s["state"] = "INVALIDATED"; s["events"].append({"t": k["t"], "state": "INVALIDATED", "price": k["c"]}); break
            touched = k["h"] >= fill if d < 0 else k["l"] <= fill
            if touched:
                s["state"] = "TRIGGERED"; s["fill"] = fill; s["events"].append({"t": k["t"], "state": "TRIGGERED", "price": fill})
                # same candle may also hit the stop: conservative
                if (k["h"] >= stop) if d < 0 else (k["l"] <= stop):
                    s["state"] = "STOPPED"; realised = -1.0; s["events"].append({"t": k["t"], "state": "STOPPED", "price": stop}); break
            continue
        if s["state"] in ("TRIGGERED", "TP1", "TP2"):
            stop_hit = (k["h"] >= stop) if d < 0 else (k["l"] <= stop)
            if stop_hit:
                left = sum(PARTS[hit:])
                r = (stop - fill) * d / risk
                realised += left * r
                s["state"] = "BREAKEVEN" if hit and abs(stop - fill) < 1e-9 else "STOPPED"
                s["events"].append({"t": k["t"], "state": s["state"], "price": stop}); break
            while hit < len(s["tps"]):
                tp = s["tps"][hit]
                if (k["l"] <= tp) if d < 0 else (k["h"] >= tp):
                    realised += PARTS[hit] * abs(tp - fill) / risk
                    hit += 1
                    s["state"] = f"TP{hit}"
                    s["events"].append({"t": k["t"], "state": s["state"], "price": tp})
                    if hit == 1:
                        stop = fill  # breakeven
                else:
                    break
            if hit == len(s["tps"]):
                break
    s["hit"], s["realised"], s["stop_now"] = hit, round(realised, 2), stop
    s["closed"] = s["state"] in ("STOPPED", "BREAKEVEN", "EXPIRED", "INVALIDATED", f"TP{len(s['tps'])}")
    s["r"] = s["realised"] if s["state"] not in ("EXPIRED", "INVALIDATED", "PENDING") else None
    return s


def stats(signals):
    done = [x for x in signals if x.get("closed") and x.get("r") is not None]
    wins = [x["r"] for x in done if x["r"] > 0]
    losses = [x["r"] for x in done if x["r"] < 0]
    n = len(done)
    eq = peak = dd = 0.0
    streak = worst = 0
    for x in sorted(done, key=lambda z: z["created"]):
        eq += x["r"]; peak = max(peak, eq); dd = max(dd, peak - eq)
        streak = streak + 1 if x["r"] < 0 else 0; worst = max(worst, streak)
    aw = sum(wins) / len(wins) if wins else 0
    al = -sum(losses) / len(losses) if losses else 0
    wr = len(wins) / n if n else 0
    return {"published": len(signals), "closed": n, "win_rate": round(wr, 3), "avg_win_r": round(aw, 2), "avg_loss_r": round(al, 2),
            "expectancy_r": round(wr * aw - (len(losses) / n if n else 0) * al, 2),
            "profit_factor": round(sum(wins) / -sum(losses), 2) if losses else None,
            "max_drawdown_r": round(dd, 2), "longest_losing_streak": worst, "total_r": round(eq, 2),
            "enough_for_claims": n >= 30,
            "fill_rate": round(sum(1 for x in signals if x.get("fill") is not None) / len(signals), 2) if signals else 0}
