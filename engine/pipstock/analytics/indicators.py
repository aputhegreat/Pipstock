"""Technical indicators on plain Python lists. Each returns a list aligned
with the input; positions without enough history are None."""

import math


def sma(x, n):
    out, s = [None] * len(x), 0.0
    for i, v in enumerate(x):
        s += v
        if i >= n:
            s -= x[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(x, n):
    out, k, e = [None] * len(x), 2 / (n + 1), None
    for i, v in enumerate(x):
        e = v if e is None else v * k + e * (1 - k)
        if i >= n - 1:
            out[i] = e
    return out


def rma(x, n):
    """Wilder's moving average (used by RSI, ATR, ADX)."""
    out, r = [None] * len(x), None
    for i, v in enumerate(x):
        if v is None:
            continue
        if i < n - 1:
            continue
        if r is None:
            seed = [y for y in x[i - n + 1:i + 1] if y is not None]
            r = sum(seed) / len(seed)
        else:
            r = (r * (n - 1) + v) / n
        out[i] = r
    return out


def stdev(x, n):
    out = [None] * len(x)
    for i in range(n - 1, len(x)):
        w = x[i - n + 1:i + 1]
        m = sum(w) / n
        out[i] = math.sqrt(sum((v - m) ** 2 for v in w) / n)
    return out


def rsi(c, n=14):
    up = [0.0] + [max(c[i] - c[i - 1], 0) for i in range(1, len(c))]
    dn = [0.0] + [max(c[i - 1] - c[i], 0) for i in range(1, len(c))]
    au, ad = rma(up, n), rma(dn, n)
    return [None if a is None or b is None else (100.0 if b == 0 else 100 - 100 / (1 + a / b)) for a, b in zip(au, ad)]


def true_range(h, l, c):
    return [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]


def atr(h, l, c, n=14):
    return rma(true_range(h, l, c), n)


def bbands(c, n=20, k=2.0):
    m, s = sma(c, n), stdev(c, n)
    up = [None if a is None else a + k * b for a, b in zip(m, s)]
    lo = [None if a is None else a - k * b for a, b in zip(m, s)]
    width = [None if a is None or a == 0 else (u - d) / a for a, u, d in zip(m, up, lo)]
    return m, up, lo, width


def macd(c, fast=12, slow=26, sig=9):
    f, s = ema(c, fast), ema(c, slow)
    line = [None if a is None or b is None else a - b for a, b in zip(f, s)]
    start = next((i for i, v in enumerate(line) if v is not None), len(line))
    sl = [None] * start + ema([v for v in line[start:]], sig)
    hist = [None if a is None or b is None else a - b for a, b in zip(line, sl)]
    return line, sl, hist


def adx(h, l, c, n=14):
    pdm = [0.0] + [max(h[i] - h[i - 1], 0) if h[i] - h[i - 1] > l[i - 1] - l[i] else 0.0 for i in range(1, len(h))]
    ndm = [0.0] + [max(l[i - 1] - l[i], 0) if l[i - 1] - l[i] > h[i] - h[i - 1] else 0.0 for i in range(1, len(h))]
    tr = rma(true_range(h, l, c), n)
    pdi = [None if t in (None, 0) or p is None else 100 * p / t for p, t in zip(rma(pdm, n), tr)]
    ndi = [None if t in (None, 0) or q is None else 100 * q / t for q, t in zip(rma(ndm, n), tr)]
    dx = [None if a is None or b is None or a + b == 0 else 100 * abs(a - b) / (a + b) for a, b in zip(pdi, ndi)]
    return rma(dx, n), pdi, ndi


def stoch(h, l, c, n=14, d=3):
    k = [None] * len(c)
    for i in range(n - 1, len(c)):
        hh, ll = max(h[i - n + 1:i + 1]), min(l[i - n + 1:i + 1])
        k[i] = 50.0 if hh == ll else 100 * (c[i] - ll) / (hh - ll)
    start = n - 1
    dd = [None] * start + sma(k[start:], d)
    return k, dd


def pivots_classic(h, l, c):
    """Floor pivots from the previous completed bar (use daily bars)."""
    p = (h + l + c) / 3
    return {"P": p, "R1": 2 * p - l, "S1": 2 * p - h, "R2": p + (h - l), "S2": p - (h - l), "R3": h + 2 * (p - l), "S3": l - 2 * (h - p)}


def zscore(x, n=20):
    m, s = sma(x, n), stdev(x, n)
    return [None if a is None or not b else (v - a) / b for v, a, b in zip(x, m, s)]


def slope(x, n=10):
    """Least-squares slope of the last n values, as % of the latest value per bar."""
    w = [v for v in x[-n:] if v is not None]
    if len(w) < 3:
        return 0.0
    k = len(w)
    mx, my = (k - 1) / 2, sum(w) / k
    num = sum((i - mx) * (v - my) for i, v in enumerate(w))
    den = sum((i - mx) ** 2 for i in range(k))
    return 100 * (num / den) / w[-1] if den and w[-1] else 0.0


def percentile_rank(x, v):
    xs = [a for a in x if a is not None]
    return 100 * sum(1 for a in xs if a <= v) / len(xs) if xs else 50.0
