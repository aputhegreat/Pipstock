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

The Alerts page on the site checks alerts in the browser whenever fresh data loads. To get
them by Telegram even when the browser is closed, add three repository secrets
(Settings → Secrets and variables → Actions):

- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`: your bot (from @BotFather) and your chat.
- `PIPSTOCK_ALERTS`: the rules, copied with "Copy rules" on the Alerts page, for example
  `[{"sym":"GP","above":250,"below":230,"move":5,"news":true},{"sym":"XAUUSD","below":3800}]`.

After every run the engine (`engine/pipstock/alerts.py`) sends what fired: price levels and
daily moves at most once per Dhaka day, each DSE announcement once. `output/alerts_state.json`
keeps only hashes of what was sent, never your levels.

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
