"""
Pipstock signal bot (Telegram): multi-timeframe + Fibonacci + EMA/RSI/ATR + past-similar-setup
statistics + news + TradingView-style chart. Rule-based, no AI model. General education only,
not financial advice, and no signal is guaranteed.

Run it from this folder (see README.md):
  python pipstock_signals.py            # stay running, scan every SCAN_MIN minutes
  python pipstock_signals.py --once     # scan once and exit (GitHub Actions / Task Scheduler / cron)
  python pipstock_signals.py --test     # send one test message and exit
Secrets come from the environment only: TELEGRAM_BOT_TOKEN, optional TELEGRAM_CHAT_ID,
optional EXNESS_SUFFIX (e.g. "m" for cent symbols such as XAUUSDm).
"""
import os, io, re, sys, json, time, asyncio, logging, datetime as dt
import numpy as np
import pandas as pd
import requests
import yfinance as yf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mplfinance as mpf
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes



def clean_secret(v):
    """A secret pasted on a phone often carries a line break, a space or quotes. Remove them."""
    return (v or "").strip().strip("\"'").strip()


def clean_token(v):
    v = clean_secret(v)
    return v[3:] if v.lower().startswith("bot") and v[3:4].isdigit() else v


TOKEN_RE = re.compile(r"\d{6,12}:[A-Za-z0-9_-]{30,}")
TOKEN = clean_token(os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("BOT_TOKEN"))
SUFFIX = os.environ.get("EXNESS_SUFFIX", "")
SCAN_MIN = 15          # অটো স্ক্যান (মিনিট)
MIN_SCORE = 6          # 8 এর মধ্যে কমপক্ষে কত চেক পাস করলে সিগন্যাল যাবে
MIN_QUALITY = int(os.environ.get("MIN_QUALITY") or 65)   # 100 এর মধ্যে গুণমান স্কোর; এর নিচে সিগন্যাল যাবে না
COOLDOWN_H = 4         # একই পেয়ার+দিকে আবার সিগন্যাল দেওয়ার আগে অপেক্ষা (state.json এ থাকে)
ATR_SL = 1.5           # SL = 1.5 x ATR
FIB = (0.236, 0.382, 0.5, 0.618, 0.786)
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")   # owner chat, pause flag, last-sent times (git-ignored)
DISCLAIMER = "⚠️ <i>General education only, not financial advice. কোনো সিগন্যালই লাভের গ্যারান্টি নয়। প্রতি ট্রেডে ব্যালেন্সের ১–২% এর বেশি ঝুঁকি নেবেন না।</i>"
DHAKA = dt.timezone(dt.timedelta(hours=6))
FF_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
logging.basicConfig(level=logging.INFO)
for _n in ("httpx", "httpcore", "telegram"):
    logging.getLogger(_n).setLevel(logging.WARNING)   # their INFO lines contain the bot token in the URL

PAIRS = {
    "XAUUSD": dict(yf="GC=F", base="XAU", cur=["USD"]),
    "BTCUSD": dict(yf="BTC-USD", base="BTC", cur=["USD"]),
    "EURUSD": dict(yf="EURUSD=X", base="EUR", cur=["EUR", "USD"]),
    "GBPUSD": dict(yf="GBPUSD=X", base="GBP", cur=["GBP", "USD"]),
    "USDJPY": dict(yf="JPY=X", base="USD", cur=["USD", "JPY"]),
}
DEC = {"XAUUSD": 2, "BTCUSD": 2, "USDJPY": 3}
TFS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1M"]
TF_W = {"1m": .5, "5m": .5, "15m": 1, "30m": 1, "1h": 2, "4h": 2.5, "1d": 3, "1w": 3, "1M": 2}
YF = {"1m": ("1m", "5d"), "5m": ("5m", "30d"), "15m": ("15m", "30d"), "30m": ("30m", "30d"),
      "1h": ("60m", "720d"), "4h": ("60m", "720d"), "1d": ("1d", "5y"),
      "1w": ("1wk", "10y"), "1M": ("1mo", "20y")}
MT5_TF = {"1m": "M1", "5m": "M5", "15m": "M15", "30m": "M30", "1h": "H1", "4h": "H4",
          "1d": "D1", "1w": "W1", "1M": "MN1"}

# ---------- Exness (MT5) থাকলে সেখান থেকে, না থাকলে Yahoo ----------
try:
    import MetaTrader5 as mt5
    MT5_OK = mt5.initialize()
except Exception:
    mt5, MT5_OK = None, False
logging.info("MT5 (Exness) data: %s", "ON" if MT5_OK else "OFF - Yahoo ব্যবহার হবে")

_cache = {}


def _from_mt5(name, tf):
    try:
        sym = name + SUFFIX
        mt5.symbol_select(sym, True)
        n = 20000 if tf in ("1h", "4h") else 4000
        rates = mt5.copy_rates_from_pos(sym, getattr(mt5, "TIMEFRAME_" + MT5_TF[tf]), 0, n)
        if rates is None or len(rates) == 0:
            return None
        df = pd.DataFrame(rates)
        df.index = pd.to_datetime(df["time"], unit="s")
        return df.rename(columns=str.title)[["Open", "High", "Low", "Close"]]
    except Exception:
        return None


def _from_yf(name, tf):
    try:
        interval, period = YF[tf]
        raw = yf.download(PAIRS[name]["yf"], period=period, interval=interval,
                          auto_adjust=True, progress=False)
        if raw is None or raw.empty:
            return None
        if isinstance(raw.columns, pd.MultiIndex):
            raw.columns = raw.columns.get_level_values(0)
        df = raw[["Open", "High", "Low", "Close"]].dropna()
        if tf == "4h":
            df = df.resample("4h").agg({"Open": "first", "High": "max", "Low": "min",
                                        "Close": "last"}).dropna()
        return df
    except Exception as e:
        logging.warning("yf %s %s: %s", name, tf, e)
        return None


def get_df(name, tf):
    key, now = (name, tf), time.time()
    if key in _cache and now - _cache[key][0] < 90:
        return _cache[key][1]
    df = _from_mt5(name, tf) if MT5_OK else None
    if df is None:
        df = _from_yf(name, tf)
    if df is not None and len(df) > 5:
        _cache[key] = (now, df)
    return df


def is_stale(df, name, hours=4):
    """Forex and gold are closed at weekends: an old last candle means no fresh signal. Crypto never closes."""
    if name == "BTCUSD":
        return False
    last = df.index[-1]
    if getattr(last, "tzinfo", None) is None:       # MT5 server time: no reliable zone, skip the check
        return False
    return (pd.Timestamp.now(tz="UTC") - last).total_seconds() > hours * 3600


# ---------- ইন্ডিকেটর ----------
def ind(df):
    d = df.copy()
    c = d["Close"]
    d["e20"] = c.ewm(span=20, adjust=False).mean()
    d["e50"] = c.ewm(span=50, adjust=False).mean()
    delta = c.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    dn = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    d["rsi"] = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    tr = pd.concat([d["High"] - d["Low"], (d["High"] - c.shift()).abs(),
                    (d["Low"] - c.shift()).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    return d


def tf_bias(d):
    r = d.iloc[-1]
    if r.e20 > r.e50 and r.rsi > 50:
        return 1
    if r.e20 < r.e50 and r.rsi < 50:
        return -1
    return 0


def sentiment(name, d1h):
    res = {}
    for tf in TFS:
        d = d1h if tf == "1h" else (lambda x: ind(x) if x is not None and len(x) > 60 else None)(get_df(name, tf))
        res[tf] = tf_bias(d) if d is not None else 0
    tot = sum(TF_W.values())
    score = sum(TF_W[t] * b for t, b in res.items()) / tot
    return res, score


def vol_label(ratio):
    return ("Low 🧊" if ratio < .7 else "Normal ✅" if ratio < 1.5 else
            "High 🔥" if ratio < 2.5 else "Extreme ⚠️")


# ---------- সাপোর্ট / রেজিস্ট্যান্স ----------
def sr_levels(df, price, n=250, w=6):
    x = df.tail(n)
    H, L = x["High"].values, x["Low"].values
    res = [H[i] for i in range(w, len(x) - w) if H[i] == H[i - w:i + w + 1].max()]
    sup = [L[i] for i in range(w, len(x) - w) if L[i] == L[i - w:i + w + 1].min()]
    r = min([v for v in res if v > price], default=None)
    s = max([v for v in sup if v < price], default=None)
    return s, r


# ---------- ব্যাকটেস্ট: অতীতে এমন অবস্থায় কী হয়েছিল ----------
def backtest(d, side, trend, pos_now, rsi_now, horizon=60):
    """Past bars in the same state (trend, Fibonacci position, RSI): how often did TP1/TP2/TP3
    come before the stop within `horizon` bars? If one bar hits both, the stop counts."""
    hi = d["High"].rolling(150).max()
    lo = d["Low"].rolling(150).min()
    pos = (d["Close"] - lo) / (hi - lo)
    tr = np.where(d["e20"] > d["e50"], 1, -1)
    m = (tr == trend) & ((pos - pos_now).abs() <= 0.08) & ((d["rsi"] - rsi_now).abs() <= 8)
    idx = np.flatnonzero(m.values[:-horizon])
    H, L, C, A = (d[k].values for k in ("High", "Low", "Close", "atr"))
    s = 1 if side == "BUY" else -1
    n = r1 = r2 = r3 = sl_first = 0
    last = -10
    for i in idx:
        if i - last < 6 or not A[i] > 0:
            continue
        last = i
        e, risk = C[i], A[i] * ATR_SL
        sl = e - s * risk
        tp = [e + s * risk * k for k in (1, 2, 3)]
        reached, stopped = 0, False
        for j in range(i + 1, min(i + horizon + 1, len(C))):
            if (L[j] <= sl) if s == 1 else (H[j] >= sl):
                stopped = True
                break
            reached = max(reached, sum((H[j] >= t) if s == 1 else (L[j] <= t) for t in tp))
            if reached == 3:
                break
        n += 1
        r1 += reached >= 1
        r2 += reached >= 2
        r3 += reached >= 3
        sl_first += (reached == 0 and stopped)
    if n == 0:
        return None
    return dict(n=n, k1=r1, k2=r2, k3=r3, tp1=100 * r1 / n, tp2=100 * r2 / n, tp3=100 * r3 / n, sl=100 * sl_first / n)


def wilson_low(k, n, z=1.28):
    """Cautious lower bound of a hit rate (about 90% confidence): a few lucky past trades must not look like an edge."""
    if n <= 0:
        return 0.0
    p = k / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return max(0.0, (centre - margin) / den)


def quality_score(checks_passed, bt):
    """0-100. 50 points from the 8 checks, 30 from how safely TP1 was reached in similar past setups, 20 from TP2.
    It rates the setup. It is NOT the chance that this trade wins."""
    q = checks_passed * 6.25
    if bt and bt["n"] >= 15:
        low1, low2 = wilson_low(bt["k1"], bt["n"]), wilson_low(bt["k2"], bt["n"])
        bt["low1"] = 100 * low1
        q += 30 * min(1, max(0, (low1 - .40) / .30)) + 20 * min(1, max(0, (low2 - .20) / .35))
    return int(round(min(100, q)))


# ---------- নিউজ ----------
_news = {"t": 0, "data": []}


def calendar():
    if time.time() - _news["t"] > 1800:
        try:
            r = requests.get(FF_URL, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            _news["data"], _news["t"] = r.json(), time.time()
        except Exception:
            pass
    return _news["data"]


def upcoming_news(name, hours=24):
    cur, now, out = PAIRS[name]["cur"], dt.datetime.now(dt.timezone.utc), []
    for e in calendar():
        if e.get("country") not in cur or e.get("impact") not in ("High", "Medium"):
            continue
        try:
            t = dt.datetime.fromisoformat(e["date"]).astimezone(dt.timezone.utc)
        except Exception:
            continue
        diff = (t - now).total_seconds() / 3600
        if -1 <= diff <= hours:
            out.append((diff, t, e))
    return sorted(out, key=lambda x: x[0])


def news_effect(name, e):
    c = e["country"]
    strong_up = (c == PAIRS[name]["base"])
    s_dir, w_dir = ("⬆️ উপরে", "⬇️ নিচে") if strong_up else ("⬇️ নিচে", "⬆️ উপরে")
    return f"{c} ডেটা ভালো হলে {name} সম্ভবত {s_dir}, খারাপ হলে {w_dir}"


# ---------- মূল বিশ্লেষণ ----------
def analyze(name):
    df = get_df(name, "1h")
    if df is None or len(df) < 250:
        return None
    if is_stale(df, name):
        return None
    d = ind(df)
    r = d.iloc[-1]
    price, atr, rsi = float(r["Close"]), float(r["atr"]), float(r["rsi"])
    vr = float(atr / d["atr"].tail(100).median())
    trend = 1 if r["e20"] > r["e50"] else -1
    out = dict(name=name, price=price, rsi=rsi, trend=trend, vol=vr, atr=atr, side=None, cand=None,
               src="Exness MT5" if MT5_OK else "Yahoo Finance")
    tail = d.tail(150)
    hi, lo = float(tail["High"].max()), float(tail["Low"].min())
    rng = hi - lo
    if rng <= 0:
        return out
    up_swing = tail["High"].values.argmax() > tail["Low"].values.argmin()
    if trend == 1 and up_swing:
        side, levels = "BUY", {k: hi - k * rng for k in FIB}
        zone = (hi - .618 * rng - .5 * atr, hi - .382 * rng + .5 * atr)
    elif trend == -1 and not up_swing:
        side, levels = "SELL", {k: lo + k * rng for k in FIB}
        zone = (lo + .382 * rng - .5 * atr, lo + .618 * rng + .5 * atr)
    else:
        return out
    out.update(hi=hi, lo=lo, fib=levels)
    if not (zone[0] <= price <= zone[1]):
        return out
    out["cand"] = side
    sgn = 1 if side == "BUY" else -1

    # বাকি টাইমফ্রেম, সেন্টিমেন্ট, ব্যাকটেস্ট, নিউজ
    d4, dd = get_df(name, "4h"), get_df(name, "1d")
    t4 = (1 if (lambda x: x.iloc[-1].e20 > x.iloc[-1].e50)(ind(d4)) else -1) if d4 is not None and len(d4) > 60 else 0
    td = (1 if (lambda x: x.iloc[-1].e20 > x.iloc[-1].e50)(ind(dd)) else -1) if dd is not None and len(dd) > 60 else 0
    sent, sscore = sentiment(name, d)
    pos_now = (price - lo) / rng
    bt = backtest(d, side, trend, pos_now, rsi, 60)
    news = upcoming_news(name, 24)
    near_news = any(0 <= x[0] <= 2 or -1 <= x[0] < 0 for x in news if x[2]["impact"] == "High")

    checks = [
        ("1H ট্রেন্ড", True),
        ("4H ট্রেন্ড একমত", t4 == sgn),
        ("Daily ট্রেন্ড একমত", td == sgn),
        ("RSI সুস্থ জোন", 40 <= rsi <= 62 if side == "BUY" else 38 <= rsi <= 60),
        ("মাল্টি-টাইমফ্রেম সেন্টিমেন্ট", sscore * sgn > 0.15),
        ("ভোলাটিলিটি স্বাভাবিক", vr < 2.0),
        ("আসন্ন বড় নিউজ নেই", not near_news),
        ("ইতিহাসে এজ আছে", bool(bt and bt["n"] >= 15 and bt["tp1"] >= 55)),
    ]
    score = sum(ok for _, ok in checks)
    quality = quality_score(score, bt)
    risk = atr * ATR_SL
    d_ = DEC.get(name, 5)
    sup, res = sr_levels(df, price)
    out.update(score=score, quality=quality, checks=checks, sent=sent, sscore=sscore, bt=bt, news=news,
               entry=round(price, d_), sl=round(price - sgn * risk, d_),
               tps=[round(price + sgn * risk * k, d_) for k in (1, 2, 3)], sup=sup, res=res, df=d)
    if score >= MIN_SCORE and quality >= MIN_QUALITY:
        out["side"] = side
    return out


# ---------- চার্ট (TradingView স্টাইল) ----------
def make_chart(s):
    name, d_ = s["name"], DEC.get(s["name"], 5)
    f = lambda v: f"{v:.{d_}f}"
    d = s["df"].tail(90)
    n, price = len(d), s["price"]
    sgn = 1 if s["side"] == "BUY" else -1
    mc = mpf.make_marketcolors(up="#26a69a", down="#ef5350", edge="inherit", wick="inherit")
    style = mpf.make_mpf_style(marketcolors=mc, facecolor="#131722", figcolor="#131722",
                               edgecolor="#2a2e39", gridcolor="#1e222d", gridstyle="-", y_on_right=True,
                               rc={"axes.labelcolor": "#b2b5be", "xtick.color": "#b2b5be",
                                   "ytick.color": "#b2b5be", "font.size": 8})
    fig, axes = mpf.plot(d[["Open", "High", "Low", "Close"]], type="candle", style=style,
                         returnfig=True, figsize=(10, 6.4), xrotation=0, ylabel="",
                         datetime_format="%d %b %H:%M", tight_layout=False)
    ax = axes[0]
    x = np.arange(n)
    ax.plot(x, d["e20"].values, color="#f5c542", lw=1, label="EMA20")
    ax.plot(x, d["e50"].values, color="#42a5f5", lw=1, label="EMA50")
    tp3, sl = s["tps"][2], s["sl"]
    span = max(abs(tp3 - price), abs(sl - price)) * 1.25
    ax.set_ylim(price - span, price + span)
    ax.set_xlim(-1, n + 17)
    ax.axhspan(price, tp3, color="#26a69a", alpha=.10)
    ax.axhspan(price, sl, color="#ef5350", alpha=.12)

    def tag(val, label, color, ls="-", lw=1.1, txt="white", xpos=n + .5):
        ax.axhline(val, color=color, ls=ls, lw=lw, alpha=.95)
        ax.text(xpos, val, f" {label} {f(val)} ", color=txt, va="center", fontsize=8, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.25", fc=color, ec="none"))

    for k, v in s["fib"].items():
        if price - span < v < price + span:
            ax.axhline(v, color="#ff9800", ls="--", lw=.7, alpha=.55)
            ax.text(0, v, f"Fib {k}", color="#ff9800", fontsize=7, va="bottom", alpha=.9)
    for v, lab in ((s["sup"], "SUP"), (s["res"], "RES")):
        if v and price - span < v < price + span:
            ax.axhline(v, color="#9598a1", ls="-.", lw=.8, alpha=.8)
            ax.text(n * .55, v, lab + " " + f(v), color="#9598a1", fontsize=7, va="bottom")
    for i, t in enumerate(s["tps"], 1):
        tag(t, f"TP{i}", "#089981")
    tag(sl, "SL", "#f23645")
    tag(price, ("BUY" if sgn == 1 else "SELL") + " NOW", "#2962ff", ls=":", lw=1.3)
    ax.text(.01, .97, f"{name} · 1H · {s['side']}   ({s['src']})", transform=ax.transAxes, color="#d1d4dc",
            fontsize=11, fontweight="bold", va="top")
    ax.text(.01, .925, "EMA20", transform=ax.transAxes, color="#f5c542", fontsize=8)
    ax.text(.07, .925, "EMA50", transform=ax.transAxes, color="#42a5f5", fontsize=8)
    fig.subplots_adjust(left=0.02, right=0.92, top=0.97, bottom=0.07)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=140, facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf


# ---------- টেলিগ্রাম পোস্ট ----------
EMO = {1: "🟢", -1: "🔴", 0: "⚪"}


def card(s):
    d_ = DEC.get(s["name"], 5)
    f = lambda v: f"{v:.{d_}f}"
    buy = s["side"] == "BUY"
    head = ("🟢🟢 <b>BUY SIGNAL</b> 🟢🟢" if buy else "🔴🔴 <b>SELL SIGNAL</b> 🔴🔴")
    bar = "▰" * s["score"] + "▱" * (8 - s["score"])
    sent_line = " ".join(f"{t}{EMO[b]}" for t, b in s["sent"].items())
    sc = s["sscore"]
    mood = "Bullish 📈" if sc > .15 else "Bearish 📉" if sc < -.15 else "Neutral ➖"
    fib_near = min(s["fib"].items(), key=lambda kv: abs(kv[1] - s["price"]))
    L = [head, f"💎 <b>{s['name']}</b>  |  ⏱ 1H  |  📡 {s['src']}", "",
         f"📍 <b>Entry:</b> <code>{f(s['entry'])}</code>",
         f"🛑 <b>SL:</b> <code>{f(s['sl'])}</code>",
         f"🎯 <b>TP1:</b> <code>{f(s['tps'][0])}</code>  (1R)",
         f"🎯 <b>TP2:</b> <code>{f(s['tps'][1])}</code>  (2R)",
         f"🎯 <b>TP3:</b> <code>{f(s['tps'][2])}</code>  (3R)", "",
         f"🏆 <b>Quality score: {s['quality']}/100</b>",
         f"🧮 <b>Confluence:</b> {bar} {s['score']}/8"]
    L += [("  " + ("✅ " if ok else "❌ ") + t) for t, ok in s["checks"]]
    L += ["", f"🌡 <b>সেন্টিমেন্ট:</b> {mood}", sent_line,
          f"⚡ <b>ভোলাটিলিটি:</b> {vol_label(s['vol'])} (ATR {f(s['atr'])})",
          f"🌀 <b>ফিবোনাচি:</b> দাম এখন Fib {fib_near[0]} ({f(fib_near[1])}) এর কাছে | Swing {f(s['lo'])} ↔ {f(s['hi'])}"]
    bt = s["bt"]
    if bt:
        low = f" (নিরাপদ নিম্নসীমা {bt['low1']:.0f}%)" if "low1" in bt else ""
        L += ["", f"📊 <b>অতীতে এমন অবস্থা</b> (২ বছর, {bt['n']} বার):",
              f"  TP1 পর্যন্ত পৌঁছেছে {bt['tp1']:.0f}%{low}",
              f"  TP2 {bt['tp2']:.0f}% | TP3 {bt['tp3']:.0f}% | সরাসরি SL {bt['sl']:.0f}%",
              "  <i>এটা অতীতের হার, এই ট্রেড জেতার সম্ভাবনার নিশ্চয়তা নয়।</i>"]
    else:
        L += ["", "📊 অতীতের যথেষ্ট ডেটা পাওয়া যায়নি"]
    if s["news"]:
        L += ["", "📰 <b>আসন্ন নিউজ ও সম্ভাব্য প্রভাব:</b>"]
        for diff, t, e in s["news"][:3]:
            tm = t.astimezone(DHAKA).strftime("%d %b %I:%M %p")
            imp = "🔴" if e["impact"] == "High" else "🟠"
            L.append(f"{imp} {e['country']} {e['title']} — {tm} (BD)")
            L.append(f"    ↳ {news_effect(s['name'], e)}")
    else:
        L += ["", "📰 ২৪ ঘণ্টায় বড় নিউজ নেই"]
    L += ["", DISCLAIMER]
    return "\n".join(L)


def status_line(s):
    d_ = DEC.get(s["name"], 5)
    tr = "Up 📈" if s["trend"] == 1 else "Down 📉"
    extra = f" | সেটআপ {s['score']}/8, Quality {s['quality']}/100" if "score" in s else ""
    return (f"• <b>{s['name']}</b> {s['price']:.{d_}f} | {tr} | RSI {s['rsi']:.0f} | "
            f"Vol {vol_label(s['vol'])}{extra}")


# ---------- বট ----------
def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f)
    try:
        os.chmod(STATE_FILE, 0o600)
    except Exception:
        pass


def owner_chat():
    """The only chat that gets signals: TELEGRAM_CHAT_ID if set, else the first chat that pressed /start."""
    env = clean_secret(os.environ.get("TELEGRAM_CHAT_ID"))
    if env.lstrip("-").isdigit():
        return int(env)
    return load_state().get("owner")


def recently_sent(key, hours=COOLDOWN_H):
    st = load_state()
    return time.time() - st.get("last", {}).get(key, 0) < hours * 3600


def mark_sent(key):
    st = load_state()
    st.setdefault("last", {})[key] = time.time()
    save_state(st)


async def send_signal(bot, chat, s):
    img = await asyncio.to_thread(make_chart, s)
    await bot.send_photo(chat, img, caption=f"{'🟢' if s['side'] == 'BUY' else '🔴'} {s['name']} {s['side']} | Entry {s['entry']} | Quality {s['quality']}/100")
    await bot.send_message(chat, card(s), parse_mode="HTML")


async def guard(u: Update):
    """True if this chat is the owner. Everyone else is refused."""
    o = owner_chat()
    if o is not None and u.effective_chat.id == o:
        return True
    await u.message.reply_text("🔒 এই বট প্রাইভেট।")
    return False


async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if owner_chat() is None:                       # first chat links itself, like the Pipstock alerts bot
        st = load_state(); st["owner"] = u.effective_chat.id; save_state(st)
    if not await guard(u):
        return
    st = load_state(); st["paused"] = False; save_state(st)
    await u.message.reply_text(
        f"✅ লিংক হয়েছে। প্রতি {SCAN_MIN} মিনিটে স্ক্যান, শুধু উঁচু মানের সিগন্যাল আসবে।\n"
        "/signal – এখনই স্ক্যান\n/signal XAUUSD – এক পেয়ার\n/pairs\n/pause – অটো সিগন্যাল বন্ধ\n/start – আবার চালু")


async def pause(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not await guard(u):
        return
    st = load_state(); st["paused"] = True; save_state(st)
    await u.message.reply_text("⏸ অটো সিগন্যাল বন্ধ। /start দিলে আবার চালু হবে।")


async def pairs(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if await guard(u):
        await u.message.reply_text("পেয়ার: " + ", ".join(PAIRS))


async def signal(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not await guard(u):
        return
    names = [a.upper() for a in c.args if a.upper() in PAIRS] or list(PAIRS)
    await u.message.reply_text("⏳ বিশ্লেষণ চলছে (সব টাইমফ্রেম + ব্যাকটেস্ট)...")
    lines, sent = [], 0
    for n in names:
        try:
            s = await asyncio.to_thread(analyze, n)
        except Exception as e:
            logging.warning("%s: %s", n, e); continue
        if not s:
            continue
        if s["side"]:
            await send_signal(c.bot, u.effective_chat.id, s); sent += 1
        else:
            lines.append(status_line(s))
    if lines:
        await u.message.reply_text("📋 <b>নো-ট্রেড / অপেক্ষা</b>\n" + "\n".join(lines), parse_mode="HTML")
    if not sent:
        await u.message.reply_text("এখন কোনো উঁচু মানের সেটআপ নেই। না থাকলে ট্রেড না করাই ভালো ✋")


async def scan_and_send(bot):
    chat = owner_chat()
    if chat is None or load_state().get("paused"):
        return 0
    sent = 0
    for n in PAIRS:
        try:
            s = await asyncio.to_thread(analyze, n)
        except Exception as e:
            logging.warning("%s: %s", n, e); continue
        if not s or not s["side"]:
            continue
        key = f"{n}:{s['side']}"
        if recently_sent(key):
            continue
        await send_signal(bot, chat, s)
        mark_sent(key)
        sent += 1
    return sent


async def auto_scan(c: ContextTypes.DEFAULT_TYPE):
    await scan_and_send(c.bot)


async def run_once(test=False):
    """Send-only mode (GitHub Actions, Task Scheduler). It never calls getUpdates, so it can share
    a bot token with the Pipstock engine's alerts bot."""
    from telegram import Bot
    chat = owner_chat()
    if chat is None:
        print("::warning::TELEGRAM_CHAT_ID is not set, nothing sent")
        return
    async with Bot(TOKEN) as bot:
        if test:
            await bot.send_message(chat, "✅ Pipstock signals connected. সেটআপ ঠিক আছে।")
            print("test message sent")
            return
        names = [n for n in PAIRS if await asyncio.to_thread(get_df, n, "1h") is not None]
        if not names:
            print("::warning::no price data for any pair (the data source may be blocking this runner)")
        n = await scan_and_send(bot)
        print(f"sent {n} signal(s)")


def fail(msg):
    print(f"::error::{msg}")
    raise SystemExit(1)


def main():
    if not TOKEN:
        fail("TELEGRAM_BOT_TOKEN is not set (Settings, Secrets and variables, Actions)")
    if not TOKEN_RE.fullmatch(TOKEN):
        fail("TELEGRAM_BOT_TOKEN has the wrong shape. It should look like 1234567890:AAxxxxxxxx with no spaces, "
             "quotes or line breaks. Copy it again from @BotFather and re-create the secret.")
    if "--once" in sys.argv or "--test" in sys.argv:
        try:
            asyncio.run(run_once(test="--test" in sys.argv))
        except SystemExit:
            raise
        except Exception as e:                       # short, token-free message instead of a long traceback
            msg = f"{type(e).__name__}: {e}".replace(TOKEN, "***")[:240]
            hint = ""
            if "InvalidToken" in msg or "Unauthorized" in msg:
                hint = " (Telegram rejected the token: wrong, revoked, or from another bot)"
            elif "Chat not found" in msg:
                hint = " (TELEGRAM_CHAT_ID is wrong, or you never pressed Start in this bot)"
            fail(msg + hint)
        return
    app = Application.builder().token(TOKEN).build()
    for cmd, fn in (("start", start), ("pause", pause), ("pairs", pairs), ("signal", signal)):
        app.add_handler(CommandHandler(cmd, fn))
    app.job_queue.run_repeating(auto_scan, interval=SCAN_MIN * 60, first=15)
    app.run_polling()


if __name__ == "__main__":
    main()
