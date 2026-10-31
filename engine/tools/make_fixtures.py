#!/usr/bin/env python3
"""Build offline fixtures that mimic each source's real response format, so
the full pipeline can be tested without internet. Prices are synthetic
random walks ending at the 30 Oct 2026 levels; headlines are samples."""

import csv
import io
import json
import math
import os
import random
import zlib
import time
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FX = os.path.join(ROOT, "fixtures")
os.makedirs(FX, exist_ok=True)
NOW = int(time.time())
LEVELS = {"xauusd": (3988.35, 0.012, -0.6), "btcusd": (77554, 0.03, -0.5), "eurusd": (1.1180, 0.005, 0.2), "gbpusd": (1.3390, 0.005, 0.0), "usdjpy": (157.50, 0.005, 0.3), "ethusd": (2242.50, 0.04, -0.5)}
TF = {"1H": 3600, "4H": 14400, "1D": 86400}


def w(name, text):
    with open(os.path.join(FX, name), "w", encoding="utf-8") as f:
        f.write(text if isinstance(text, str) else json.dumps(text, indent=1))


def walk(key, tf, n=400):
    price, vol, drift = LEVELS[key]
    rnd = random.Random(zlib.crc32(f"{key}{tf}".encode()))
    step = TF[tf]
    bv = vol * math.sqrt(step / 86400)
    rets = [rnd.gauss(drift * bv * 0.08, bv) for _ in range(n)]
    # add a swing structure: rise then fall, so zones and trends exist
    for i in range(n):
        rets[i] += bv * 0.25 * math.sin(i / 23.0) * (1 if i < n * 0.8 else -1)
        if key == "xauusd" and i > n - 40:
            rets[i] -= bv * 0.35  # gold sold off into the 30 Oct close
        if key == "btcusd" and i > n - 150:
            rets[i] -= bv * 0.2
    lg, acc = [], 0.0
    for r in rets:
        acc += r
        lg.append(acc)
    shift = math.log(price) - lg[-1]
    end = NOW - NOW % step
    rows, prev = [], math.exp(lg[0] + shift)
    for i in range(n):
        c = math.exp(lg[i] + shift)
        o = prev
        h = max(o, c) * (1 + abs(rnd.gauss(0, bv * 0.35)))
        l = min(o, c) * (1 - abs(rnd.gauss(0, bv * 0.35)))
        rows.append((end - (n - 1 - i) * step, o, h, l, c, abs(rnd.gauss(1000, 300))))
        prev = c
    return rows


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def agg(rows, step):
    out = {}
    for t, o, h, l, c, v in rows:
        b = t - t % step
        if b not in out:
            out[b] = [b, o, h, l, c, v]
        else:
            r = out[b]; r[2] = max(r[2], h); r[3] = min(r[3], l); r[4] = c; r[5] += v
    return [tuple(x) for x in out.values()]


for key in LEVELS:
    base = walk(key, "1H", 24 * 260)
    sets = {"1H": base[-400:], "4H": agg(base, 14400)[-400:], "1D": agg(base, 86400)[-260:]}
    for tf in TF:
        rows = sets[tf]
        if key in ("btcusd", "ethusd"):
            w(f"binance_{key}_{tf}.json", [[t * 1000, f"{o:.2f}", f"{h:.2f}", f"{l:.2f}", f"{c:.2f}", f"{v:.3f}", (t + TF[tf]) * 1000 - 1] for t, o, h, l, c, v in rows])
        else:
            w(f"twelvedata_{key}_{tf}.json", {"meta": {"symbol": key}, "status": "ok",
                                              "values": [{"datetime": iso(t), "open": f"{o:.5f}", "high": f"{h:.5f}", "low": f"{l:.5f}", "close": f"{c:.5f}"} for t, o, h, l, c, v in reversed(rows)]})
            if tf == "1D":
                buf = io.StringIO()
                cw = csv.writer(buf)
                cw.writerow(["Date", "Open", "High", "Low", "Close", "Volume"])
                for t, o, h, l, c, v in rows:
                    cw.writerow([iso(t)[:10], f"{o:.5f}", f"{h:.5f}", f"{l:.5f}", f"{c:.5f}", 0])
                w(f"stooq_{key}.csv", buf.getvalue())
    p = LEVELS[key][0]
    if key in ("btcusd", "ethusd"):
        w(f"binance_quote_{key}.json", {"symbol": key[:3].upper() + "USDT", "price": f"{p:.2f}"})
        w(f"coingecko_{key}.json", {("bitcoin" if key == "btcusd" else "ethereum"): {"usd": p * 1.0004, "last_updated_at": NOW - 20, "usd_24h_change": -2.1}})
    else:
        w(f"twelvedata_quote_{key}.json", {"symbol": key, "close": f"{p}", "timestamp": NOW - 5})
        other = p * (1.0002 if key != "xauusd" else 1.0001)
        if key == "xauusd":
            w(f"alphavantage_{key}.json", {"data": [{"symbol": "GOLD", "price": f"{other:.2f}", "timestamp": iso(NOW - 30)}]})
        else:
            frm, to = key[:3].upper(), key[3:].upper()
            w(f"alphavantage_{key}.json", {"Realtime Currency Exchange Rate": {"1. From_Currency Code": frm, "3. To_Currency Code": to,
                                                                              "5. Exchange Rate": f"{other:.5f}", "6. Last Refreshed": iso(NOW - 40)}})

# FRED: weekly-ish daily series ending at plausible levels
FRED = {"DFII10": (2.05, 0.12), "DGS10": (4.90, 0.15), "DGS2": (4.35, 0.10), "T10YIE": (2.62, 0.03), "DTWEXBGS": (127.4, 0.8),
        "GVZCLS": (24.6, 3.5), "VIXCLS": (21.8, 3.0), "DCOILBRENTEU": (101.3, 4.0)}
for sid, (last, wk) in FRED.items():
    rnd = random.Random(sid)
    vals, v = [], last - wk * 3
    for i in range(300):
        v += rnd.gauss(wk / 5, wk / 4) / 3
        vals.append(v)
    shift = last - vals[-1]
    start = datetime(2026, 10, 30) - timedelta(days=len(vals))
    lines = ["observation_date," + sid] + [f"{(start + timedelta(days=i)).date()},{x + shift:.2f}" for i, x in enumerate(vals)]
    lines.insert(len(lines) - 3, f"{(start + timedelta(days=len(vals) - 3)).date()},.")  # a missing value, as FRED does
    w(f"fred_{sid}.csv", "\n".join(lines) + "\n")

for slug, base in {"gold": 210000, "euro": 65000, "japanese": -42000, "british": 18000, "bitcoin": 1200}.items():
    rnd = random.Random(slug)
    rows, net = [], base
    for i in range(156):
        net += rnd.gauss(0, abs(base) * 0.06)
        long_ = max(1000, int(abs(base) * 1.4 + net / 2))
        rows.append({"report_date_as_yyyy_mm_dd": (datetime(2026, 10, 27) - timedelta(weeks=i)).strftime("%Y-%m-%dT00:00:00.000"),
                     "noncomm_positions_long_all": str(long_), "noncomm_positions_short_all": str(max(0, long_ - int(net))),
                     "open_interest_all": str(int(abs(base) * 4))})
    w(f"cftc_{slug}.json", rows)

w("fear_greed.json", {"data": [{"value": str(v), "value_classification": c, "timestamp": str(NOW - i * 86400)} for i, (v, c) in enumerate(
    [(30, "Fear"), (34, "Fear"), (41, "Fear"), (45, "Fear"), (49, "Neutral"), (51, "Neutral"), (52, "Neutral"), (51, "Neutral")])]})

ev = []
for d, (title, cty, imp) in enumerate([("Unemployment Claims", "USD", "Medium"), ("ISM Manufacturing PMI", "USD", "High"), ("ECB President Lagarde Speaks", "EUR", "Medium"),
                                       ("ADP Non-Farm Employment Change", "USD", "Medium"), ("BOJ Core CPI y/y", "JPY", "Low"), ("Non-Farm Payrolls", "USD", "High"),
                                       ("Average Hourly Earnings m/m", "USD", "High"), ("UK GDP m/m", "GBP", "Medium")]):
    t = datetime.fromtimestamp(NOW, timezone.utc) + timedelta(hours=10 + d * 14)
    ev.append({"title": title, "country": cty, "date": t.isoformat(), "impact": imp, "forecast": "", "previous": ""})
w("calendar_week.json", ev)


def rss(items):
    out = ['<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>sample</title>']
    for i, (t, d) in enumerate(items):
        pub = datetime.fromtimestamp(NOW - (i + 1) * 2700, timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
        out.append(f"<item><title>{t}</title><link>https://example.com/{zlib.crc32(t.encode()) % 10**8}</link><pubDate>{pub}</pubDate><description><![CDATA[<p>{d}</p>]]></description></item>")
    return "".join(out) + "</channel></rss>"


NEWS = {
    "fxstreet": [("Gold slides below $4,000 as Treasury yields jump on hawkish Fed bets", "Markets price a Fed rate hike by year-end after strong data."),
                 ("EUR/USD holds gains as ECB signals hike in December", "Lagarde hawkish remarks lift the euro."),
                 ("USD/JPY: Japan warns on intervention as yen weakens past 157", "Officials issue a currency warning.")],
    "investing-fx": [("Dollar firms after US GDP beat, jobless claims fell to 194,000", "Strong data supports the dollar.")],
    "investing-commod": [("Gold falls below $4,000 as Treasury yields jump on hawkish Fed bets", "Bullion drops as real yields rise."),
                         ("Oil holds above $100 amid Iran tension", "Brent steady as conflict risk lingers.")],
    "kitco": [("Gold ETF outflows accelerate as rate hike odds climb", "Holdings fell for a fourth day.")],
    "coindesk": [("Bitcoin drops below $78,000 after exchange hack sparks fear", "Funds were drained from hot wallets in an exploit."),
                 ("Ether slides 4% as Ethereum ETF outflows extend to a third day", "Ethereum funds saw outflows."),
                 ("Spot bitcoin ETF outflows hit $420 million in a day", "Outflows from US spot ETFs.")],
    "cointelegraph": [("Bitcoin price slides as Binance hack fears spread", "Traders cut risk after the breach.")],
    "fed": [("Federal Reserve issues FOMC statement", "The Committee decided to maintain the target range; two members preferred a rate hike.")],
    "ecb": [("Monetary policy decisions", "The Governing Council decided to keep the three key ECB interest rates unchanged.")],
    "tbs-stocks": [("Stocks fall for second day as turnover thins", "DSEX lost 0.29% as investors stayed cautious."),
                   ("Grameenphone Q3 profit flat, revenue rose 0.2%", "Grameenphone posted EPS of Tk 5.60 for July-September.")],
    "dailystar-biz": [("Remittance up 10% in October, record inflow nears $2.5 billion", "Remittance inflow rose year on year."),
                      ("BSEC fines four brokerages for bending margin rules", "The regulator imposed penalties.")],
    "fe-stock": [("ACI declares 15% cash, 5% stock dividend", "ACI's board recommended dividend for the year."),
                 ("Square Pharma profit rose 8% in Q1", "Square Pharmaceuticals reported higher earnings.")],
    "prothomalo-biz": [("পুঁজিবাজারে টানা দ্বিতীয় দিনের দরপতন", "ডিএসইর প্রধান সূচক কমেছে।")],
}
NEWS.update({
    "marketwatch": [("Stocks fall as Treasury yields jump; Nasdaq leads losses", "Wall Street retreated as hawkish Fed bets lifted yields."),
                    ("Apple's iPhone sales beat estimates, shares edge lower", "Apple reported higher revenue in its fiscal fourth quarter.")],
    "cnbc-markets": [("Nvidia slides 3% as chip stocks retreat from records", "Semiconductor shares fell."),
                     ("JPMorgan profit rose 9% on higher trading revenue", "JPMorgan Chase beat estimates.")],
    "sec-press": [("SEC charges trading firm over misleading disclosures", "The Commission announced charges.")]})
for fid, items in NEWS.items():
    w(f"news_{fid}.xml", rss(items))

w("dse_news.html", "<table>" + "".join(
    f"<tr><th>Trading Code:</th><td>{c}</td></tr><tr><th>News Title:</th><td>{t}</td></tr><tr><th>News:</th><td>{n}</td></tr><tr><th>Post Date:</th><td>2026-10-29</td></tr>"
    for c, t, n in [("SAPORTL", "Dividend Declaration", "The Board recommended 25% cash dividend. Record date: 23.11.2026."),
                    ("GP", "Q3 Financials", "EPS was Tk 5.60 for July-September 2026 as against Tk 5.62. NOCFPS was Tk 9.10."),
                    ("KEYACOSMET", "Category change", "The company has been placed in Z category.")]) + "</table>")

DSE = {"GP": (238.0, 239.0, "Telecom", "A", 11.2, 26.1, 5.6, 42.5, 90.0, 0.0, 6.5, 0.8, 2.7, 236.0, 286.1),
       "SQURPHARMA": (214.6, 213.9, "Pharmaceuticals & Chemicals", "A", 9.8, 134.0, 21.9, 61.2, 34.4, 0.0, 33.1, 15.6, 16.9, 198, 236),
       "BATBC": (362.4, 364.6, "Food & Allied", "A", 12.6, 74.0, 28.8, 18.3, 72.9, 0.6, 10.1, 6.2, 10.2, 340, 440),
       "BRACBANK": (52.3, 51.7, "Bank", "A", 7.4, 47.5, 7.1, 88.0, 46.2, 0.0, 22.0, 25.1, 6.7, 36, 55),
       "ROBI": (27.9, 28.0, "Telecom", "A", 21.5, 12.7, 1.3, 12.1, 90.0, 0.0, 6.0, 1.0, 3.0, 26, 33),
       "LHBL": (58.1, 57.8, "Cement", "A", 10.4, 17.6, 5.6, 15.8, 63.7, 0.0, 18.2, 6.4, 11.7, 50, 68),
       "RENATA": (512.7, 518.4, "Pharmaceuticals & Chemicals", "A", 24.3, 205.0, 21.1, 7.4, 51.2, 0.0, 30.1, 3.2, 15.5, 480, 690),
       "BXPHARMA": (112.5, 111.5, "Pharmaceuticals & Chemicals", "A", 8.1, 125.0, 13.9, 26.4, 30.8, 0.0, 30.5, 20.1, 18.6, 98, 130),
       "OLYMPIC": (146.2, 146.6, "Food & Allied", "A", 15.9, 40.6, 9.2, 6.2, 43.4, 0.0, 31.2, 15.1, 10.3, 132, 170),
       "ISLAMIBANK": (34.0, 34.0, "Bank", "A", 6.2, 42.5, 5.5, 4.1, 62.0, 0.0, 20.0, 4.0, 14.0, 30, 41),
       "KEYACOSMET": (6.1, 5.95, "Miscellaneous", "Z", None, 6.0, -0.4, 0.3, 20.0, 0.0, 25.0, 0.0, 55.0, 4.8, 9.4)}
rows = []
for i, (code, v) in enumerate(DSE.items(), 1):
    close, ycp = v[0], v[1]
    vol = int(v[7] * 1e6 / close)
    rows.append(f"<tr><td>{i}</td><td><a>{code}</a></td><td>{close}</td><td>{close * 1.01:.1f}</td><td>{close * 0.99:.1f}</td><td>{close}</td><td>{ycp}</td><td>{close - ycp:+.1f}</td><td>{vol // 120}</td><td>{v[7]}</td><td>{vol:,}</td></tr>")
w("dse_latest.html", "<html><body><table><tr><th>#</th><th>TRADING CODE</th><th>LTP*</th><th>HIGH</th><th>LOW</th><th>CLOSEP*</th><th>YCP*</th><th>CHANGE</th><th>TRADE</th><th>VALUE (mn)</th><th>VOLUME</th></tr>" + "".join(rows) + "</table></body></html>")
api_rows = []
for code, v in DSE.items():
    close, ycp = v[0], v[1]
    vol = int(v[7] * 1e6 / close)
    api_rows.append([code, "PUBLIC", close, round(close * 1.01, 1), round(close * 0.99, 1), close, ycp, round(100 * (close - ycp) / ycp, 2), vol // 120, v[7], vol])
api_rows.append(["GP", "BLOCK", 230.0, 230.0, 230.0, 230.0, 237.0, -2.95, 1, 2.3, 10000])  # other boards are ignored
w("dse_api_prices.json", json.dumps({"cols": ["code", "board", "ltp", "high", "low", "close", "ycp", "percent", "trades", "value", "volume"], "rows": api_rows}))
for code, v in DSE.items():
    w(f"dse_company_{code}.html", "<html><body><table>" + "".join(f"<tr><td>{k}</td><td>{val}</td></tr>" for k, val in [
        ("Sector", v[2]), ("Market Category", v[3]), ("Face/par Value", 10), ("P/E", v[4] if v[4] else "n/a"), ("NAV Per Share", v[5]),
        ("EPS", v[6]), ("52 Weeks' Moving Range", f"{v[13]} - {v[14]}"), ("Sponsor/Director", v[8]), ("Govt", v[9]), ("Institute", v[10]),
        ("Foreign", v[11]), ("Public", v[12]), ("Last AGM held on", "2026-04-20")]) + "</table></body></html>")
print(f"fixtures written to {FX}: {len(os.listdir(FX))} files")


# ---------- US stocks: Twelve Data daily + quote, Alpha Vantage GLOBAL_QUOTE, SEC company facts
US = {"AAPL": (241.80, 320193, [5.61, 6.11, 6.08, 6.75], [0.94, 0.96, 1.00, 1.03], [383e9, 391e9, 416e9, 436e9], [97e9, 94e9, 112e9, 118e9]),
      "MSFT": (498.20, 789019, [9.68, 11.80, 12.35, 14.60], [2.79, 3.00, 3.32, 3.64], [212e9, 245e9, 282e9, 318e9], [72e9, 88e9, 102e9, 112e9]),
      "NVDA": (182.40, 1045810, [0.17, 1.19, 2.94, 4.10], [0.016, 0.016, 0.034, 0.04], [27e9, 61e9, 130e9, 205e9], [4.4e9, 30e9, 73e9, 102e9]),
      "AMZN": (221.60, 1018724, [-0.27, 2.90, 5.53, 6.40], [0, 0, 0, 0], [514e9, 575e9, 638e9, 700e9], [-2.7e9, 30e9, 59e9, 70e9]),
      "GOOGL": (247.30, 1652044, [4.56, 5.80, 8.04, 9.90], [0, 0, 0.60, 0.82], [283e9, 307e9, 350e9, 395e9], [60e9, 74e9, 100e9, 120e9]),
      "META": (702.50, 1326801, [8.59, 14.87, 23.86, 25.70], [0, 0, 2.00, 2.10], [117e9, 135e9, 165e9, 192e9], [23e9, 39e9, 62e9, 67e9]),
      "TSLA": (418.90, 1318605, [3.62, 4.30, 2.04, 1.60], [0, 0, 0, 0], [81e9, 97e9, 98e9, 96e9], [12.6e9, 15e9, 7.1e9, 5.6e9]),
      "JPM": (298.40, 19617, [12.09, 16.23, 19.75, 20.40], [4.00, 4.10, 4.80, 5.60], [128e9, 158e9, 177e9, 182e9], [37.7e9, 49.6e9, 58.5e9, 59e9]),
      "KO": (69.80, 21344, [2.19, 2.47, 2.46, 2.73], [1.76, 1.84, 1.94, 2.04], [43e9, 46e9, 47e9, 48e9], [9.5e9, 10.7e9, 10.6e9, 11.8e9]),
      "JNJ": (184.10, 200406, [6.73, 13.76, 5.79, 8.70], [4.45, 4.70, 4.91, 5.10], [80e9, 85e9, 89e9, 93e9], [17.9e9, 35.2e9, 14.1e9, 21e9])}
tick = {}
for i, (sym, (px, cik, eps, dps, rev, ni)) in enumerate(US.items()):
    tick[str(i)] = {"cik_str": cik, "ticker": sym, "title": sym}
    rnd = random.Random(zlib.crc32(sym.encode()))
    lg, acc = [], 0.0
    for k in range(300):
        acc += rnd.gauss(0.0004, 0.017)
        lg.append(acc)
    shift = math.log(px) - lg[-1]
    day = datetime(2026, 10, 29)
    days = []
    while len(days) < 300:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    days.reverse()
    vals, prev = [], math.exp(lg[0] + shift)
    for d, x in zip(days, lg):
        c = math.exp(x + shift); o = prev; prev = c
        vals.append({"datetime": d.strftime("%Y-%m-%d"), "open": f"{o:.2f}", "high": f"{max(o, c) * 1.006:.2f}", "low": f"{min(o, c) * 0.994:.2f}", "close": f"{c:.2f}", "volume": str(int(rnd.uniform(2e7, 6e7)))})
    w(f"twelvedata_{sym}_1D.json", {"meta": {"symbol": sym}, "status": "ok", "values": list(reversed(vals))})
    last_close = datetime(2026, 10, 29, 20, 0, tzinfo=timezone.utc)
    w(f"twelvedata_quote_{sym}.json", {"symbol": sym, "close": f"{px}", "previous_close": vals[-2]["close"], "timestamp": int(last_close.timestamp())})
    w(f"alphavantage_us_{sym}.json", {"Global Quote": {"01. symbol": sym, "05. price": f"{px * 1.0003:.4f}", "07. latest trading day": "2026-10-29"}})
    def series(values, unit):
        out = []
        for j, val in enumerate(values):
            fy = 2022 + j
            out.append({"start": f"{fy - 1}-10-01", "end": f"{fy}-09-30", "val": val, "fy": fy, "fp": "FY", "form": "10-K", "filed": f"{fy}-11-01"})
            out.append({"start": f"{fy}-07-01", "end": f"{fy}-09-30", "val": val / 4, "fy": fy, "fp": "Q4", "form": "10-K", "filed": f"{fy}-11-01"})
        return {"units": {unit: out}}
    w(f"sec_facts_{cik}.json", {"cik": cik, "entityName": sym, "facts": {"us-gaap": {
        "EarningsPerShareDiluted": series(eps, "USD/shares"), "CommonStockDividendsPerShareDeclared": series(dps, "USD/shares"),
        "Revenues": series(rev, "USD"), "NetIncomeLoss": series(ni, "USD")}}})
w("sec_company_tickers.json", tick)
print("US and ETH fixtures written")
