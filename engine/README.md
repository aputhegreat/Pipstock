# Pipstock engine

The background scripts behind Pipstock. They collect prices (forex, gold, crypto, DSE and US stocks), US company filings, macro data, positioning, economic events and news from the internet, analyse them with fixed rules, and write JSON files that the website reads.

**No AI model is used anywhere.** Every number comes from a source, and every sentence comes from rules plus sentence templates. The wording changes from day to day, but the same inputs always produce the same text, so every report can be checked and reproduced. Describe this on the site as "automated analysis", not "AI analysis".

## Quick start

```bash
python3 tools/make_fixtures.py        # sample data in each source's real format
python3 run.py all --offline          # full run without internet
python3 -m unittest discover -s tests # 27 tests
```

On a server with internet, set the API keys and run `python3 run.py all`. Python 3.10+ with only the standard library; nothing to install.

| Variable | Needed for | Where to get it |
| --- | --- | --- |
| `TWELVEDATA_API_KEY` | Gold and forex prices and candles | twelvedata.com (free tier about 800 calls a day) |
| `ALPHAVANTAGE_API_KEY` | Second price for the cross-check | alphavantage.co (free tier about 25 calls a day, so cross-checks run 3 times a day for forex and once a day for US stocks; a paid key allows more) |
| `COINGECKO_API_KEY` | Optional, BTC cross-check | coingecko.com (demo key) |

Binance, the SEC, FRED, CFTC, the Fear & Greed index, the calendar feed, news feeds and DSE pages need no key.

## What runs

| Job | What it does | Writes |
| --- | --- | --- |
| `prices` | Quote from two sources per instrument; Verified / Single-source / Mismatch / Stale badge | `quotes.json` |
| `candles` | 1H, 4H and 1D candles (Twelve Data, Binance; Stooq backup for daily) | `candles.json` |
| `macro` | 8 FRED series (yields, real yields, dollar, GVZ, VIX, Brent), CFTC positioning for 5 markets, crypto Fear & Greed | `macro.json` |
| `calendar` | This week's economic events, impact 1–3 | `calendar.json` |
| `news` | 15 feeds (adds MarketWatch, CNBC and SEC press releases) plus DSE disclosures → duplicates merged → tagged to assets, DSE companies and US companies → tone → direction rules → importance → News / Impact / What to watch cards in English and Bangla | `news.json` |
| `analysis` | Per instrument: trend regime, support/resistance zones, momentum, candle patterns, no-trade zone, drivers, news; picks at most one plan; writes the report | `analysis.json` |
| `track` | Follows every published plan candle by candle to TP, stop, breakeven, expiry or cancel; win rate, expectancy, drawdown | `track_record.json` |
| `us` | 10 US stocks: quote with cross-check, daily candles (Stooq backup), fiscal-year EPS, dividends, revenue and net income from SEC filings; P/E, yield, payout, growth, margin, trend vs 200-day average, flags, 0–100 score, company note | `us.json` |
| `dse` | Day-end prices (manual CSV wins over the DSE page), company pages, sector P/E medians, dividend maths in taka, free float, liquidity, flags, 0–100 quality score, company notes | `dse.json` |
| `brief` | Daily brief: title, five macro lines, market table, DSE line, yesterday's results, DST-aware session times | `brief.json` |
| `all` | Everything in order, plus portfolio reviews for `data/portfolios/*.json` | all of the above |

Each output file has `generated_at` and `sources`. `output/status.json` records every job's last success or error, so the site can show "last updated" and fall back to the last good data. Signals and day-end prices are also appended to `output/history/*.jsonl` and never edited.

## How the analysis works

- **Price checks** (`analytics/crosscheck.py`): both quotes within 60 seconds of each other; limits 0.05% gold, 3 pips forex, 0.15% BTC, exact match for DSE.
- **Structure** (`analytics/structure.py`): swing points become zones scored by touches, recency and reaction. Trend regime from ADX, 20/50 EMA alignment, swing sequence and Bollinger width. Eight candle patterns. RSI/MACD state and divergence.
- **Plans** (`analytics/signals.py`): three setups (pullback with the higher-timeframe trend, retest of a broken level, range fade). Stop beyond the zone, kept between 1 and 3 ATR. Targets at the next zones, otherwise 1.5R / 2.5R / 3.5R. Conviction score from trend alignment, zone strength, R:R, momentum and event risk; only A and B are published. Checks before publishing: no-trade zone, conflicting plans, minimum R:R, stop distance, price check, news in the window. All numbers are in `config/rules.json`.
- **Tracking** (`analytics/tracker.py`): fills at the worse edge of the zone; if one candle hits both stop and target, the stop counts; 50/30/20 exits; stop to entry after TP1.
- **News** (`news/`): word-bigram duplicate merging; asset and company dictionaries (with Bangla names); finance word list with negation and intensity; 19 direction rules (they cover gold, forex, BTC, ETH, US stocks and the DSE) that only fire for the right economy (a hawkish ECB story is not treated as Fed news); importance from source weight, matches, rules, number of outlets, tone and age.
- **Writing** (`nlg/`): picks the most important facts, orders them headline → structure → momentum → drivers → news → plan → risks, and writes them with several wordings per idea in English and Bangla. Prices stay in Latin digits in both languages.

## Data rules

- News: headline, link, source, time and our own impact text only; article text is never copied.
- SEC: every request carries a User-Agent with a contact email, as the SEC requires, and stays well under its 10-requests-a-second limit. Update the email in `config/sources.json`.
- DSE: pages are fetched slowly (one request every 4 seconds), with robots.txt respected and DSE credited as the source. DSE claims copyright over its data, so if DSE objects, switch to `data/manual/dse_dayend.csv` (hand entry), which always wins over the scraped page.
- The calendar uses an unofficial feed; keep overrides in `data/manual/` and consider a paid calendar later.

## Scheduling

- `deploy/crontab.txt`: a server schedule that stays inside Twelve Data's free limit.
- `.github/workflows/pipstock-engine.yml`: the same on GitHub Actions. The every-2-hours run is started by cron-job.org through `https://pipstock.pages.dev/api/cron/engine` (at most once in 100 minutes), because GitHub's own timer was often hours late; the DSE close, US close and daily-brief times stay on GitHub's timer. Each run tests, runs the engine, then publishes `output/`.

## Web push alerts

The Alerts page can turn on notifications for a device. The browser subscribes with the site's VAPID key (made on first use by `prototype/functions/api/push` and kept in the `pipstock-sync` KV namespace), and the subscription is stored with the person's alert rules, nothing else. After every deploy the `pipstock-site` workflow runs `tools/push_send.py`: it reads the subscriptions through the Cloudflare API, checks each one's rules with the same code as the Telegram alerts (`pipstock/alerts.py`), and sends one notification per browser whose alerts fired, encrypted for that browser (`pipstock/webpush.py`, RFC 8291 and RFC 8292; tested against the RFC's own example). A browser that unsubscribed is removed; an alert is sent at most once per Dhaka day. No new secret is needed: the existing Cloudflare token is used.

## Not yet covered

- US earnings dates, ex-dividend dates and analyst estimates: no free source that can be cross-checked, so the site shows none rather than guessing.
- Block trades on the DSE: no reliable public feed; the "Who is buying" page says so.
- Live tests against the real sites run in the GitHub workflows (this build sandbox has no access to most of them); `output/status.json` records every job's last success or error.
