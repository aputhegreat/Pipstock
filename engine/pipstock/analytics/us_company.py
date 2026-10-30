"""US company analytics from SEC fiscal-year data plus daily prices:
valuation, dividend, growth, trend, flags and a 0-100 quality score."""

from . import indicators as ind
from . import structure as st


def _growth(series):
    if len(series) < 2 or not series[-2]["value"]:
        return None
    return 100 * (series[-1]["value"] - series[-2]["value"]) / abs(series[-2]["value"])


def analyse(sym, price, f, candles):
    eps = f["eps"][-1]["value"] if f.get("eps") else None
    dps = f["dps"][-1]["value"] if f.get("dps") else 0.0
    out = {"symbol": sym, "price": price, "fiscal_year_end": f["eps"][-1]["end"] if f.get("eps") else None}
    out["pe"] = round(price / eps, 1) if eps and eps > 0 else None
    out["dividend_yield"] = round(100 * dps / price, 2) if price else None
    out["payout_ratio"] = round(100 * dps / eps, 0) if eps and eps > 0 and dps else None
    out["eps_growth"] = None if _growth(f.get("eps", [])) is None else round(_growth(f["eps"]), 1)
    out["revenue_growth"] = None if _growth(f.get("revenue", [])) is None else round(_growth(f["revenue"]), 1)
    out["margin"] = round(100 * f["net_income"][-1]["value"] / f["revenue"][-1]["value"], 1) if f.get("net_income") and f.get("revenue") and f["revenue"][-1]["value"] else None
    flags = []
    if out["payout_ratio"] and out["payout_ratio"] > 90:
        flags.append({"id": "high_payout", "level": "warn", "text": f"Pays out {out['payout_ratio']:.0f}% of earnings as dividends, leaving little room to raise them"})
    if out["eps_growth"] is not None and out["eps_growth"] < -10:
        flags.append({"id": "eps_down", "level": "warn", "text": f"Earnings per share fell {abs(out['eps_growth']):.0f}% in the last fiscal year"})
    if eps is not None and eps <= 0:
        flags.append({"id": "loss", "level": "bad", "text": "The company lost money in its last fiscal year"})
    if out["pe"] and out["pe"] > 50:
        flags.append({"id": "rich", "level": "info", "text": f"P/E of {out['pe']:.0f} prices in strong future growth"})
    c = [x["c"] for x in candles]; h = [x["h"] for x in candles]; l = [x["l"] for x in candles]
    if len(c) >= 60:
        out["regime"] = st.regime(h, l, c)
        out["momentum"] = st.momentum(c, h, l)
        s200 = ind.sma(c, 200)[-1] if len(c) >= 200 else None
        out["vs_200d"] = None if not s200 else round(100 * (c[-1] - s200) / s200, 1)
        w = c[-252:]
        out["range_pos"] = round(100 * (c[-1] - min(w)) / ((max(w) - min(w)) or 1))
        out["chg_1d"] = round(100 * (c[-1] - c[-2]) / c[-2], 2)
    parts = {}
    if out["pe"]:
        parts["valuation"] = max(0, min(1, 1.4 - out["pe"] / 40))
    if out["eps_growth"] is not None:
        parts["growth"] = max(0, min(1, 0.5 + out["eps_growth"] / 40))
    if out["margin"] is not None:
        parts["profitability"] = max(0, min(1, out["margin"] / 30))
    if out.get("vs_200d") is not None:
        parts["trend"] = max(0, min(1, 0.5 + out["vs_200d"] / 30))
    out["score"] = round(100 * sum(parts.values()) / len(parts)) if parts else None
    if out["score"] is not None:
        out["score"] = max(0, out["score"] - sum({"bad": 25, "warn": 8, "info": 0}[x["level"]] for x in flags))
    out["parts"] = {k: round(v, 2) for k, v in parts.items()}
    out["flags"] = flags
    return out
