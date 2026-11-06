# Pipstock

**Every pip. Every stock.** A bilingual (Bangla/English) trading research site for gold, forex, crypto, the Dhaka Stock Exchange and US stocks.

| Folder | What it is |
| --- | --- |
| `prototype/` | Clickable UI prototype (`index.html`, one file). Opened as is, it shows sample figures dated 30 Oct 2026. `build_live.py` writes a copy with the engine's latest real output inside it (prices, charts, news, calendar, brief, US stocks, open signals). |
| `engine/` | Background data engine in Python (standard library only): collects prices, filings, macro data and news, runs rule-based analysis and writes the JSON the site reads. No AI model is used. See `engine/README.md`. |
| `docs/` | The original investment chat summary the project started from. |
| `.claude/agents/ui-designer.md` | The UI designer agent used for the design pass. |
| `.github/workflows/` | Runs the engine's tests and then the engine every 2 hours (plus the DSE close, US close and daily brief), and commits `engine/output/`. |

## Run it

```bash
# engine, offline with sample data
cd engine && python3 tools/make_fixtures.py && python3 run.py all --offline && python3 -m unittest discover -s tests

# prototype with the engine's latest output (writes prototype/live/index.html)
python3 prototype/build_live.py

# prototype browser checks
cd prototype && npm install && npx playwright install chromium && npm test
```

## Before the scheduled workflow can run live

1. Add repository secrets: `TWELVEDATA_API_KEY`, `ALPHAVANTAGE_API_KEY` (and optionally `COINGECKO_API_KEY`).
2. Put a real contact email in `engine/config/sources.json` (the SEC requires one in every request).
3. The design skill (UI UX Pro Max, MIT licence) is not stored here; install it from `nextlevelbuilder/ui-ux-pro-max-skill` if you want the designer agent to use it.

General education only, not financial advice.

## Failure alerts

If a run fails, the workflow opens a GitHub issue labelled `engine-failure` (GitHub notifies you by email and in the app) and closes it after the next successful run. If a core source (prices, analysis, DSE, brief) reports an error, it opens a `source-down` issue the same way.

Optional Telegram alerts: create a bot with @BotFather, then add two repository secrets, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (Settings → Secrets and variables → Actions). Without them only the issues are used.

## Price and news alerts by Telegram

The Alerts page checks alerts in the browser whenever fresh data loads. For Telegram messages
when the browser is closed:

1. Create a bot with @BotFather and add its token as the repository secret
   `TELEGRAM_BOT_TOKEN` (Settings → Secrets and variables → Actions). This is the only step in
   GitHub: the token is the bot's password and never goes into the page.
2. On the Alerts page, enter the bot's username, press **Link Telegram** and press Start in
   Telegram. The first chat that does this is linked; other chats are refused.
3. Press **Copy and open Telegram** and send the copied line, for example
   `/alerts GP>250 GP<230 GP~5 GP:news XAUUSD<3800` (`>` at or above, `<` at or below,
   `~` daily move in %, `:news` new DSE announcements). `/list`, `/stop` and `/unlink` also work.
   Every Friday after the DSE week the bot also sends a weekly summary (DSEX, your list with the
   week's change, coming record dates and AGMs, the week's signals); `/weekly off` stops it.

The bot has no server of its own: each engine run (`engine/pipstock/alerts.py`) reads the
messages sent since the last run, answers them, checks the alerts and sends what fired. Replies
therefore come with the next run; "Run workflow" on the engine makes it immediate. Price and
move alerts fire at most once per Dhaka day, each announcement once. The linked chat, the rules
and what was sent are kept in `engine/cache/telegram/` (restored between runs by the Actions
cache), never in `output/`. Setting `TELEGRAM_CHAT_ID` and `PIPSTOCK_ALERTS` (JSON rules) as
secrets works instead of linking.

## Premium payments and activation codes

For now Premium is paid in USDT on BNB Smart Chain (BEP20) to the address on the Plans page; buyers
send the transaction ID to @pipstock on Telegram. To switch a buyer's Premium on:

1. Check the payment in Binance (Wallet > Deposit history): right coin, right network, enough USDT.
2. GitHub > Actions > **premium-code** > Run workflow: choose the plan (month, year or student),
   paste the TxID for your record, run it.
3. Open the finished run; its summary shows the code (`PS1.…`). Send it to the buyer, who pastes it
   on the Plans page under *Have an activation code?*. It works on every device they enter it on.

After a refund, or to look a buyer up: GitHub > Actions > **premium-admin** > Run workflow, with
their username and `revoke` (or `show`). Premium ends at once; the codes that account used are
marked refunded and can never bring it back. The buyer's devices drop Premium the next time
Pipstock opens. A Telegram note confirms it.

Codes are signed (ECDSA P-256) with the private key in the secret `PIPSTOCK_LICENSE_KEY`; the site
and the server hold only the public key, so a code cannot be made or lengthened without that secret
(`engine/tools/license.py`). The buyer enters the code while signed in to their free Pipstock
account (Profile > Cloud sync). The server (`functions/api/sync`, actions `license` and `plan`)
ties the code to that account: it works on every device signed in to it and is refused for any
other account, even after the first account is deleted. A D1 database (created by the site
workflow when the Cloudflare token has "D1: Edit") makes that hold even for two accounts entering
one code at the same moment. A new code adds its full length to the
time left. Each start asks the server again, so an edited date on a device is put back. On the live
site the Free/Premium preview switch is gone; it still works on a local copy and in tests.

The Premium features themselves run in the visitor's browser on public data, so a technical person
who rewrites the page code on their own device can still unlock them for themselves; that does not
affect anyone else, and stopping it would mean moving those features onto a server.

## Cloud sync (sign in on several devices)

Profile → "Sync across devices" keeps the portfolio, alerts, watchlist and settings the same on
every device signed in with the same username and password. It is end-to-end encrypted: the
browser turns username + password into an encryption key and a separate login key (PBKDF2-SHA256,
310,000 rounds); only the login key's salted hash and the AES-GCM ciphertext reach the server, so
nobody else can read the data and a forgotten password cannot be reset.

The server is a Cloudflare Pages Function (`prototype/functions/api/sync/[action].js`) with a KV
namespace `pipstock-sync`, created by the site workflow on its first run. For that the Cloudflare
token needs one more permission: **Account → Workers KV Storage → Edit**. Without it the site is
still published and sync stays off. Limits: 60 requests an hour per IP and action, 10 wrong
passwords lock an account for 15 minutes, 3 new accounts a day per IP, 1 MB of data per account.

## Where the data lives

Engine output is published to the `data` branch, one commit that is replaced on every run, so the repository does not grow. To build the prototype with it locally:

```bash
git fetch origin data && mkdir -p engine/output && git archive FETCH_HEAD | tar -x -C engine/output
python3 prototype/build_live.py
```

## Quality checks

Every push runs `.github/workflows/checks.yml`: static checks, all engine tests (including
`engine/tests/test_robustness.py`, which feeds broken and missing data to every job), an offline
engine run that must finish with no job or item errors, the page build, and all browser tests
(`prototype/tests/run_all.py`, including `fuzz.js`, which opens every screen with broken data).

How the code stays safe with bad data:
- **Validate at the edge**: `engine/pipstock/schema.py` turns every outside value (DSE, feeds,
  saved files) into the expected type; the page does the same with `cleanLive` and `cleanDetail`.
- **Isolate items**: one bad company, instrument or story is logged in `status.json`
  (`item_errors`) and skipped; the rest of the job carries on.
- **Guard publishing**: a run that cannot restore the last output stops, and a run whose DSE
  data is much smaller than before is not published.
