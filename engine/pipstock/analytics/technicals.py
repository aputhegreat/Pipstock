"""Daily technical summary for a share: averages, momentum, volatility, range and levels.

Input: daily candles [{"t","o","h","l","c","v"}] oldest first. Every value is
plain arithmetic on those candles (no model), rounded for display."""

from . import indicators as ind, structure as st


def _r(x, nd=2):
    return None if x is None else round(x, nd)


def _ret(c, n):
    return _r(100 * (c[-1] - c[-1 - n]) / c[-1 - n]) if len(c) > n and c[-1 - n] else None


def summary(candles):
    if not candles or len(candles) < 30:
        return None
    o = [x["o"] for x in candles]; h = [x["h"] for x in candles]; l = [x["l"] for x in candles]
    c = [x["c"] for x in candles]; v = [x.get("v") or 0 for x in candles]
    last = c[-1]
    out = {"bars": len(c), "last": last}
    for n in (20, 50, 200):
        s = ind.sma(c, n)[-1] if len(c) >= n else None
        out[f"sma{n}"] = _r(s)
        out[f"vs_sma{n}"] = _r(100 * (last - s) / s) if s else None
    out["ema20"] = _r(ind.ema(c, 20)[-1])
    out["rsi14"] = _r(ind.rsi(c)[-1], 1)
    ml, ms, mh = ind.macd(c)
    out["macd"], out["macd_signal"], out["macd_hist"] = _r(ml[-1], 3), _r(ms[-1], 3), _r(mh[-1], 3)
    k, d = ind.stoch(h, l, c)
    out["stoch_k"], out["stoch_d"] = _r(k[-1], 1), _r(d[-1], 1)
    a, _, _ = ind.adx(h, l, c)
    out["adx"] = _r(a[-1], 1)
    at = ind.atr(h, l, c)[-1]
    out["atr14"], out["atr_pct"] = _r(at), _r(100 * at / last) if at and last else None
    up, mid, lo, _ = ind.bbands(c)
    out["bb_upper"], out["bb_lower"] = _r(up[-1]), _r(lo[-1])
    w = candles[-252:]
    hi52, lo52 = max(x["h"] for x in w), min(x["l"] for x in w)
    out["high_52w"], out["low_52w"] = _r(hi52), _r(lo52)
    out["range_pos"] = round(100 * (last - lo52) / ((hi52 - lo52) or 1))
    out["returns"] = {"1w": _ret(c, 5), "1m": _ret(c, 21), "3m": _ret(c, 63), "6m": _ret(c, 126), "1y": _ret(c, 250)}
    vv = [x for x in v[-21:-1] if x]
    out["avg_volume20"] = round(sum(vv) / len(vv)) if vv else None
    out["volume_vs_avg"] = _r(v[-1] / out["avg_volume20"], 2) if out["avg_volume20"] and v[-1] else None
    p = ind.pivots_classic(h[-1], l[-1], c[-1])
    out["pivots"] = {k2: _r(x) for k2, x in p.items()}
    if len(c) >= 60:
        reg = st.regime(h, l, c)
        out["regime"] = {"label": reg.get("label"), "reasons": reg.get("reasons", [])[:3]}
        mo = st.momentum(c, h, l)
        out["momentum"] = {"state": mo.get("state"), "macd_turn": mo.get("macd_turn"), "divergence": mo.get("divergence")}
        z = st.zones(h, l, c, at or (last * 0.02))
        pick = lambda kind: [[_r(x["lo"]), _r(x["hi"])] for x in sorted(z.get(kind, []), key=lambda q: abs(q["mid"] - last))[:3]]
        out["support"], out["resistance"] = pick("support"), pick("resistance")
    signals = []
    if out["rsi14"] is not None:
        signals.append(["RSI 14", out["rsi14"], "overbought" if out["rsi14"] >= 70 else "oversold" if out["rsi14"] <= 30 else "neutral"])
    if out["macd_hist"] is not None:
        signals.append(["MACD histogram", out["macd_hist"], "bullish" if out["macd_hist"] > 0 else "bearish"])
    for n in (20, 50, 200):
        if out[f"sma{n}"]:
            signals.append([f"SMA {n}", out[f"sma{n}"], "bullish" if last > out[f"sma{n}"] else "bearish"])
    if out["stoch_k"] is not None:
        signals.append(["Stochastic %K", out["stoch_k"], "overbought" if out["stoch_k"] >= 80 else "oversold" if out["stoch_k"] <= 20 else "neutral"])
    if out["adx"] is not None:
        signals.append(["ADX 14", out["adx"], "strong trend" if out["adx"] >= 25 else "weak trend"])
    out["signals"] = signals
    bull = sum(1 for s in signals if s[2] == "bullish"); bear = sum(1 for s in signals if s[2] == "bearish")
    out["tally"] = {"bullish": bull, "bearish": bear, "neutral": len(signals) - bull - bear}
    return out
