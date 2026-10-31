# Security and privacy

Review date: 30 Oct 2026. Covers `engine/`, `.github/workflows/` and `prototype/`.

## Fixed

| Area | Problem | Fix |
| --- | --- | --- |
| Secrets | The first live run wrote a Twelve Data key into `engine/output/status.json` (error messages contained the full URL) | All errors pass through `redact()` (`apikey=***`); the file was scrubbed; the workflow now refuses to publish if any secret value or key-like string appears in `output/` |
| Personal data | Portfolio reviews were written to `output/` and would be published | Reviews go to `engine/private/` (git-ignored, file mode 600); `data/portfolios/*.json` is git-ignored except the example; the workflow refuses to publish portfolio data |
| Feed content | Entity-encoded tags in RSS (`&lt;script&gt;`) survived cleaning; `javascript:` links were kept | Decode first, strip tags twice, drop control characters, replace stray `<` `>`; only `http(s)` links are kept |
| XML | RSS parsed with a DTD could be used for entity-expansion attacks | Feeds containing `<!DOCTYPE` or `<!ENTITY` are refused |
| HTTP | Plain `http://`, redirects to `http://`, and unbounded response size were allowed | HTTPS only (including after redirects); responses over 40 MB are refused |
| Workflow | Actions referenced by moving tags; write permission for every job; bot used a made-up email | Actions pinned to commit SHAs; default `contents: read`, write only for the run job on `main`; GitHub's noreply bot identity |
| Prototype | Chart library loaded without an integrity check; some values from browser storage were inserted unescaped | Subresource Integrity (sha384) on the library and its fallback; stored portfolio, watchlist and journal entries are validated on load and escaped on output |
| Privacy | No way to remove locally stored data | Profile & settings → "Delete my data from this device" |

### Second, independent review (31 Oct 2026)

An independent review agent re-checked everything above with proof-of-concept scripts. It found nothing critical; every finding below was reproduced, fixed and re-tested.

| Severity | Finding | Fix |
| --- | --- | --- |
| Medium | HTTPS-only could be bypassed through an https→http→https redirect chain, and the CoinGecko key header was sent along to every redirect target | A redirect handler refuses any non-HTTPS target and drops key headers when the host changes; robots.txt uses the same rules and a 512 KB cap |
| Low | Broker, platform, profile limits and price alerts read back from browser storage reached the page unescaped (stored XSS on Brokers, Profile and Home) | Every stored value is checked against allowed lists or coerced to a bounded number on load; routing ignores names such as `__proto__` |
| Low | The DOCTYPE check could be bypassed with a UTF-16 body or a DOCTYPE after 4 KB | The XML parser itself is asked for any DOCTYPE or entity declaration, anywhere, in any encoding |
| Low | `NaN`/`Infinity` could reach the JSON output (invalid JSON); a zero price stopped the analysis job; a future timestamp was never marked stale | Prices must be finite and above zero; output writes non-finite numbers as `null`; future timestamps count as stale |
| Low | Calendar, DSE company and SEC text fields were not cleaned like news text | The same `clean()` is applied to every external string |
| Low | A news headline containing text like `token=ABCDEFGH` would block publishing | The pattern check runs only on `status.json`; exact secret values are still checked across all output |
| Low | The DSE number reader could take minutes on a malicious page | Linear-time pattern and a 64-character cap |
| Info | The write token sat on disk while tests and the engine ran | `persist-credentials: false`; the token is used only in the publish step |

Tests: `engine/tests/test_engine.py` (`Security`, `Redaction`, `Http`) and an injection test of the prototype (a script planted in browser storage did not run).

## Owner actions

1. **Rotate the Twelve Data key** (it is still in git history at commit `1c2de6e`), then update the `TWELVEDATA_API_KEY` secret. A rotated key is harmless in history; rewriting history is optional.
2. Turn on two-factor authentication for the GitHub account.
3. If the repository is ever made public: the commit author email is `bangla.apu@gmail.com`; switch to your GitHub noreply address first.

## Before the real site launches

- Serve over HTTPS with a Content-Security-Policy (scripts only from your own domain plus the pinned chart library with SRI), `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`.
- Store accounts, portfolios and journals in a database with per-user access control and encryption at rest; never in the repository or `output/`.
- Exchange API keys (for example Binance): accept read-only keys only, verify their permissions with the exchange, encrypt them, and never show them back.
- Rate-limit logins and forms; hash passwords with a modern algorithm (Argon2 or bcrypt) or use a trusted sign-in provider.
- Payment details never touch Pipstock servers: SSLCommerz and the card processor handle them.
- Publish a privacy policy: what is stored, why, for how long, and how to delete it (Bangladesh, plus GDPR for EU visitors).
