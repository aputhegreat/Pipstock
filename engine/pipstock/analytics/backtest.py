"""Walk-forward backtest of the signal rules.

For every closed 1H bar the same build_plan() used live is run on the data
available at that moment (1H history and the 4H bars that had closed). A plan
is then followed bar by bar with the same tracker used for live signals, so
fills, partial targets, breakeven and "stop wins when one candle hits both"
are identical. One plan per instrument at a time, like the live conflict rule.

Limits (stated in the output): no economic-calendar filter (past calendars are
not stored), a fixed typical spread is charged once per triggered trade, and
the price check is assumed to pass."""

from collections import defaultdict

from . import signals as sigmod, tracker

WINDOW = 300          # bars of history given to the rules at each step (the live engine keeps 400)
WARMUP = 220


def run(key, c1h, c4h, spread=0.0):
    trades = []
    open_plan = None
    j4 = 0
    for i in range(WARMUP, len(c1h)):
        bar = c1h[i]
        if open_plan is not None:
            ev = tracker.evaluate(open_plan, [bar])
            open_plan = ev
            if ev.get("closed"):
                trades.append(_trade(key, ev, spread))
                open_plan = None
            continue
        if i == len(c1h) - 1:
            break
        now = bar["t"] + (bar["t"] - c1h[i - 1]["t"])  # the moment this bar closed
        while j4 < len(c4h) and c4h[j4]["t"] + 4 * 3600 <= now:
            j4 += 1
        htf = c4h[max(0, j4 - WINDOW):j4]
        if len(htf) < 60:
            continue
        plan, _ = sigmod.build_plan(key, "1H", c1h[max(0, i + 1 - WINDOW):i + 1], htf, [], {"status": "Verified"}, [], now)
        if plan:
            plan["state"], plan["last_t"] = "PENDING", bar["t"]
            open_plan = plan
    return trades


def _trade(key, ev, spread):
    r = ev.get("r")
    if r is not None and spread:
        fill = ev.get("fill", ev["entry"][1] if ev["direction"] == "BUY" else ev["entry"][0])
        risk = abs(fill - ev["sl"]) or 1e-9
        r = round(r - spread / risk, 3)
    return {"t": ev["created"], "key": key, "dir": ev["direction"], "setup": ev.get("setup"), "conviction": ev.get("conviction"),
            "state": ev["state"], "r": r, "closed": True, "created": ev["created"]}


def summarise(trades):
    s = tracker.stats(trades)
    filled = [t for t in trades if t["r"] is not None]
    s["published"] = len(trades)
    s["triggered"] = len(filled)
    s["expired_or_invalidated"] = len(trades) - len(filled)
    s["fill_rate"] = round(len(filled) / len(trades), 3) if trades else None
    s["enough_for_claims"] = len(filled) >= 30
    return s


def report(results, periods, spreads):
    allt = [t for ts in results.values() for t in ts]
    by_setup, by_conv = defaultdict(list), defaultdict(list)
    for t in allt:
        by_setup[t["setup"] or "other"].append(t)
        by_conv[t["conviction"] or "-"].append(t)
    return {"overall": summarise(allt),
            "by_instrument": {k: {**summarise(v), "period": periods.get(k)} for k, v in results.items()},
            "by_setup": {k: summarise(v) for k, v in by_setup.items()},
            "by_conviction": {k: summarise(v) for k, v in by_conv.items()},
            "equity": _equity(allt),
            "trades": sorted(allt, key=lambda t: t["t"])[-300:],
            "assumptions": {"spread_charged": spreads, "calendar_filter": False, "one_plan_per_instrument": True,
                            "stop_first_when_both_hit": True, "window_bars": WINDOW}}


def _equity(trades):
    eq, out = 0.0, []
    for t in sorted((t for t in trades if t["r"] is not None), key=lambda t: t["t"]):
        eq += t["r"]
        out.append([t["t"], round(eq, 2)])
    return out
