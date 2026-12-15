# Pipstock signal bot

A private Telegram bot that scans XAUUSD, BTCUSD, EURUSD, GBPUSD and USDJPY and posts a chart
image and a signal card when a setup passes its checks. Rule-based, no AI model.
**General education only, not financial advice. No signal is guaranteed.**

It can run in two places. **On GitHub Actions** (`.github/workflows/signals.yml`) it sends to the same
Telegram bot as the engine alerts, with Yahoo Finance prices and no computer left on. **On your own computer**
it can read Exness MT5 prices. Either way it is separate from the website engine, so it does not use the
engine's Twelve Data / Alpha Vantage limits. With the Exness MT5 terminal open it reads Exness's own prices and all nine timeframes
(1m to Monthly); without it, it falls back to Yahoo Finance (hourly and slower, small price
differences, an unofficial source).

## What a signal contains
- Entry, SL and three targets (1R, 2R, 3R); SL = 1.5 x ATR.
- A pullback setup only: the 1H trend (EMA 20/50) and the price inside the 0.382 to 0.618 Fibonacci zone of the last 150 bars.
- Eight checks (score x/8, at least 6 to send): 1H, 4H and Daily trend, RSI, weighted sentiment of 9 timeframes, volatility, no big news within 2 hours, and a past-edge check.
- Past similar setups: in about 2 years of 1H candles, the bars with the same trend, Fibonacci position and RSI; how often TP1/TP2/TP3 came before the stop (if one candle hits both, the stop counts). Not a forecast.
- Upcoming USD/EUR/GBP/JPY news (this week's calendar) with the likely effect on the pair.
- Chart: dark TradingView-style candles, EMA 20/50, Fibonacci, support/resistance, price in the middle with Entry, SL and TP1 to TP3.

## On GitHub Actions (same bot, no computer needed)
1. Secrets `TELEGRAM_BOT_TOKEN` (the existing bot) and `TELEGRAM_CHAT_ID` (your chat; get it from @userinfobot) in Settings, Secrets and variables, Actions. The engine already uses both names.
2. Actions tab, **pipstock-signals**, Run workflow with **test** ticked. A test message should arrive in the bot.
3. After that it runs by itself twice an hour on weekdays (GitHub's timer can be late). The workflow only sends; it never reads messages, so the engine's alerts bot keeps working.
Do not run the polling mode (`python pipstock_signals.py` without a flag) on your computer with this same token: two programs reading one bot's messages block each other.

## On your own computer (Exness prices)
```bash
cd signalbot
pip install -r requirements.txt
```
1. Create a bot with @BotFather and copy the token.
2. Set the environment variables from `.env.example` (Windows: `set TELEGRAM_BOT_TOKEN=...`). `EXNESS_SUFFIX=m` for cent symbols.
3. Open and log in to the Exness MT5 terminal (Windows) for Exness prices.
4. `python pipstock_signals.py`, then send `/start` to the bot. The first chat to do this becomes the only chat the bot talks to (or set `TELEGRAM_CHAT_ID`).

Commands: `/signal` (scan now), `/signal XAUUSD`, `/pairs`, `/pause`, `/start`.
To run on a schedule instead of staying open, use `python pipstock_signals.py --once` from Windows Task Scheduler or cron every 15 minutes. The same pair and side is not sent again for 4 hours.

## Settings (top of `pipstock_signals.py`)
`SCAN_MIN`, `MIN_SCORE`, `COOLDOWN_H`, `ATR_SL`, and the `PAIRS` table.

## Tests
`python -m unittest discover -s tests` (offline; synthetic candles, a fake Telegram bot).

## Safety
The token and chat id live only in the environment; `state.json` (owner chat, pause flag, last-sent times) is git-ignored.
Use a demo account first. Do not risk more than 1 to 2% of your balance on one trade.
