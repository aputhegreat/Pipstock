"""Market structure: swing points, support/resistance zones, trend regime
and candlestick patterns. All rule-based and explainable: each output
carries the reasons that produced it."""

from .. import load_config
from . import indicators as ind

R = load_config("rules")


def swings(h, l, left=None, right=None):
    """Fractal swing highs/lows: a bar higher (lower) than `left` bars before and `right` after."""
    left = left or R["structure"]["fractal_left"]
    right = right or R["structure"]["fractal_right"]
    hi, lo = [], []
    for i in range(left, len(h) - right):
        if h[i] == max(h[i - left:i + right + 1]) and h[i] > max(h[i - left:i]):
            hi.append((i, h[i]))
        if l[i] == min(l[i - left:i + right + 1]) and l[i] < min(l[i - left:i]):
            lo.append((i, l[i]))
    return hi, lo


def zones(h, l, c, atr_now):
    """Cluster swing points within zone_merge_atr * ATR into zones and score them.
    Strength = touches, recency and how sharply price reacted there."""
    hi, lo = swings(h, l)
    pts = [(i, p, "H") for i, p in hi] + [(i, p, "L") for i, p in lo]
    pts.sort(key=lambda x: x[1])
    tol = R["structure"]["zone_merge_atr"] * atr_now
    clusters = []
    for i, p, k in pts:
        if clusters and p - clusters[-1]["hi"] <= tol and p - clusters[-1]["lo"] <= 1.0 * atr_now:
            z = clusters[-1]
            z["hi"], z["members"] = max(z["hi"], p), z["members"] + [(i, p, k)]
        else:
            clusters.append({"lo": p, "hi": p, "members": [(i, p, k)]})
    n, last = len(c), c[-1]
    out = []
    for z in clusters:
        touches = len(z["members"])
        if touches < R["structure"]["min_touches"] and max(m[0] for m in z["members"]) < n - 40:
            continue
        recency = max(m[0] for m in z["members"]) / max(1, n - 1)
        react = 0.0
        for i, p, k in z["members"]:
            seg = c[i:i + 6]
            if seg:
                react = max(react, abs((max(seg) if k == "L" else min(seg)) - p) / (atr_now or 1))
        lo_, hi_ = z["lo"], z["hi"]
        if hi_ - lo_ < 0.15 * atr_now:  # give single-price zones a little width
            mid = (lo_ + hi_) / 2
            lo_, hi_ = mid - 0.1 * atr_now, mid + 0.1 * atr_now
        strength = round(min(1.0, 0.25 * touches + 0.35 * recency + 0.1 * min(react, 4)), 2)
        out.append({"lo": lo_, "hi": hi_, "mid": (lo_ + hi_) / 2, "touches": touches, "strength": strength,
                    "kind": "resistance" if lo_ > last else "support" if hi_ < last else "inside"})
    k = R["structure"]["max_zones_each_side"]
    res = sorted([z for z in out if z["kind"] == "resistance"], key=lambda z: z["lo"])[:k]
    sup = sorted([z for z in out if z["kind"] == "support"], key=lambda z: -z["hi"])[:k]
    inside = [z for z in out if z["kind"] == "inside"]
    return {"resistance": res, "support": sup, "inside": inside}


def regime(h, l, c):
    """Trend vs range using ADX, EMA alignment, swing sequence and band width."""
    rg = R["regime"]
    a, pdi, ndi = ind.adx(h, l, c)
    ef, es = ind.ema(c, rg["ema_fast"]), ind.ema(c, rg["ema_slow"])
    _, _, _, bw = ind.bbands(c)
    adx_now, bw_now = a[-1] or 0, bw[-1] or 0
    bw_rank = ind.percentile_rank(bw[-120:], bw_now)
    hi, lo = swings(h, l)
    hh = len(hi) >= 2 and hi[-1][1] > hi[-2][1]
    hl = len(lo) >= 2 and lo[-1][1] > lo[-2][1]
    lh = len(hi) >= 2 and hi[-1][1] < hi[-2][1]
    ll = len(lo) >= 2 and lo[-1][1] < lo[-2][1]
    up_align = ef[-1] and es[-1] and c[-1] > ef[-1] > es[-1]
    dn_align = ef[-1] and es[-1] and c[-1] < ef[-1] < es[-1]
    reasons, score = [], 0
    if up_align:
        score += 1; reasons.append("price above the 20 and 50 averages")
    if dn_align:
        score -= 1; reasons.append("price below the 20 and 50 averages")
    if hh and hl:
        score += 1; reasons.append("higher highs and higher lows")
    if lh and ll:
        score -= 1; reasons.append("lower highs and lower lows")
    if (pdi[-1] or 0) > (ndi[-1] or 0):
        score += 0.5
    else:
        score -= 0.5
    trending = adx_now >= rg["adx_trend"]
    if trending:
        reasons.append(f"ADX {adx_now:.0f} shows a {'strong ' if adx_now >= rg['adx_strong'] else ''}trend")
    else:
        reasons.append(f"ADX {adx_now:.0f} shows no strong trend")
    if bw_rank < 20:
        reasons.append("Bollinger Bands are unusually narrow, so a breakout may be near")
    if trending and abs(score) < 1.5:  # strong movement but no consistent direction
        reasons = [r for r in reasons if not r.startswith("ADX")] + [f"ADX {adx_now:.0f} is high, but the direction keeps changing"]
    if trending and score >= 1.5:
        label = "uptrend"
    elif trending and score <= -1.5:
        label = "downtrend"
    elif score >= 1.5:
        label = "weak uptrend"
    elif score <= -1.5:
        label = "weak downtrend"
    else:
        label = "range"
    return {"label": label, "score": score, "adx": round(adx_now, 1), "bb_width_rank": round(bw_rank), "squeeze": bw_rank < 20,
            "ema_fast": ef[-1], "ema_slow": es[-1], "reasons": reasons}


def candle_patterns(o, h, l, c, atr_now, lookback=3):
    """Recognise common reversal/continuation candles in the last few bars."""
    found = []
    n = len(c)
    for i in range(max(1, n - lookback), n):
        body, rng = abs(c[i] - o[i]), h[i] - l[i] or 1e-9
        upper, lower = h[i] - max(o[i], c[i]), min(o[i], c[i]) - l[i]
        pb = abs(c[i - 1] - o[i - 1])
        ago = n - 1 - i
        if c[i] > o[i] and c[i - 1] < o[i - 1] and c[i] >= o[i - 1] and o[i] <= c[i - 1] and body > pb:
            found.append({"name": "bullish engulfing", "bias": 1, "bars_ago": ago})
        if c[i] < o[i] and c[i - 1] > o[i - 1] and o[i] >= c[i - 1] and c[i] <= o[i - 1] and body > pb:
            found.append({"name": "bearish engulfing", "bias": -1, "bars_ago": ago})
        if lower >= 2 * body and upper <= 0.35 * body + 0.1 * rng and rng > 0.6 * atr_now:
            found.append({"name": "hammer" if c[i] >= o[i] else "hanging man", "bias": 1 if c[i] >= o[i] else -1, "bars_ago": ago})
        if upper >= 2 * body and lower <= 0.35 * body + 0.1 * rng and rng > 0.6 * atr_now:
            found.append({"name": "shooting star" if c[i] <= o[i] else "inverted hammer", "bias": -1 if c[i] <= o[i] else 1, "bars_ago": ago})
        if body <= 0.1 * rng and rng > 0.5 * atr_now:
            found.append({"name": "doji", "bias": 0, "bars_ago": ago})
        if h[i] <= h[i - 1] and l[i] >= l[i - 1]:
            found.append({"name": "inside bar", "bias": 0, "bars_ago": ago})
    return found


def momentum(c, h, l):
    r = ind.rsi(c)[-1]
    m_line, m_sig, m_hist = ind.macd(c)
    k, d = ind.stoch(h, l, c)
    state = "neutral"
    if r is not None and r >= 70:
        state = "overbought"
    elif r is not None and r <= 30:
        state = "oversold"
    elif r is not None and r >= 55:
        state = "positive"
    elif r is not None and r <= 45:
        state = "negative"
    hist = [x for x in m_hist[-4:] if x is not None]
    turning = None
    if len(hist) >= 2:
        if hist[-2] < 0 <= hist[-1]:
            turning = "MACD crossed above its signal line"
        elif hist[-2] > 0 >= hist[-1]:
            turning = "MACD crossed below its signal line"
    # simple divergence: new price extreme without a new RSI extreme over 30 bars
    rs = ind.rsi(c)
    div = None
    if len(c) > 35 and rs[-1] is not None:
        w = slice(-30, -3)
        if c[-1] > max(c[w]) and rs[-1] < max(x for x in rs[w] if x is not None):
            div = "bearish divergence: price made a new high but RSI did not"
        elif c[-1] < min(c[w]) and rs[-1] > min(x for x in rs[w] if x is not None):
            div = "bullish divergence: price made a new low but RSI did not"
    return {"rsi": None if r is None else round(r, 1), "state": state, "macd_turn": turning, "stoch_k": None if k[-1] is None else round(k[-1]), "divergence": div}
