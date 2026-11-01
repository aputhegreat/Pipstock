"""Price, daily-move and news alerts, sent by Telegram after each engine run.

Rules come from the PIPSTOCK_ALERTS secret (JSON), or else from config/alerts.json:

    [{"sym": "GP", "above": 250, "below": 230, "move": 5, "news": true},
     {"sym": "XAUUSD", "below": 3800}]

The Alerts screen on the site exports exactly this format. A price or move alert fires
at most once per Dhaka day while its condition holds; a news alert fires once per story.
output/alerts_state.json keeps only short hashes of what was sent, never the levels,
because output/ is published."""

import hashlib
import json
import os
import urllib.parse
import urllib.request

from . import path, schema, store
from .http import offline, redact
from .timeutil import to_dhaka, utcnow

MAX_RULES = 200
NEWS_MAX_AGE_S = 48 * 3600
KEEP_DAYS = 30


def load_rules(raw=None):
    """Checked list of rules. Bad entries are dropped; text that is not JSON is an error."""
    if raw is None:
        raw = os.environ.get("PIPSTOCK_ALERTS", "").strip()
    if not raw:
        p = path("config", "alerts.json")
        if not os.path.exists(p):
            return []
        with open(p, encoding="utf-8") as f:
            raw = f.read()
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise ValueError(f"alert rules are not valid JSON: {e}") from None
    rules = data.get("alerts") if isinstance(data, dict) else data
    out = []
    for r in schema.dicts(rules):
        sym = schema.text(r.get("sym"), 20)
        if not sym:
            continue
        rule = {"sym": sym.upper(), "above": schema.pos(r.get("above")), "below": schema.pos(r.get("below")),
                "move": schema.pos(r.get("move")), "news": r.get("news") is True}
        if rule["above"] or rule["below"] or rule["move"] or rule["news"]:
            out.append(rule)
    return out[:MAX_RULES]


def quotes(dse=None, analysis=None, us=None):
    """{SYMBOL: {price, chg}} from the engine's own output files."""
    q = {}
    for code, c in schema.as_dict(schema.as_dict(dse).get("companies")).items():
        c = schema.as_dict(c)
        p = schema.pos(c.get("price"))
        if p:
            q[str(code).upper()] = {"price": p, "chg": schema.num(c.get("change_pct")), "cur": "Tk "}
    for key, i in schema.as_dict(schema.as_dict(analysis).get("instruments")).items():
        i = schema.as_dict(i)
        p = schema.pos(i.get("price"))
        if p:
            q[(schema.text(i.get("label"), 20) or str(key)).upper()] = {"price": p, "chg": schema.num(i.get("change_pct")), "cur": ""}
    for sym, c in schema.as_dict(schema.as_dict(us).get("companies")).items():
        c = schema.as_dict(c)
        p = schema.pos(c.get("price"))
        if p:
            q[str(sym).upper()] = {"price": p, "chg": schema.num(c.get("chg_1d")), "cur": "$"}
    return q


def _fmt(x):
    return f"{x:,.2f}" if x < 1000 else f"{x:,.1f}"


def _key(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def evaluate(rules, q, stories, today, seen, now_ts):
    """Messages for alerts whose condition holds and that were not sent before. Returns (messages, keys)."""
    msgs, keys = [], []

    def fire(key, text):
        h = _key(key)
        if h in seen or h in keys:
            return
        keys.append(h)
        msgs.append(text)

    for r in rules:
        sym, x = r["sym"], q.get(r["sym"])
        if x:
            p, cur = x["price"], x["cur"]
            if r["above"] and p >= r["above"]:
                fire(f"{sym}|above|{r['above']}|{today}", f"{sym} is at {cur}{_fmt(p)}, at or above your {cur}{_fmt(r['above'])} level.")
            if r["below"] and p <= r["below"]:
                fire(f"{sym}|below|{r['below']}|{today}", f"{sym} is at {cur}{_fmt(p)}, at or below your {cur}{_fmt(r['below'])} level.")
            if r["move"] and x["chg"] is not None and abs(x["chg"]) >= r["move"]:
                fire(f"{sym}|move|{r['move']}|{today}", f"{sym} moved {x['chg']:+.2f}% today (your alert: {r['move']:g}% either way). Now {cur}{_fmt(p)}.")
        if r["news"]:
            for s in schema.dicts(stories):
                if sym not in [str(c).upper() for c in schema.as_list(s.get("companies"))]:
                    continue
                ts = schema.num(s.get("ts"))
                if ts is None or now_ts - ts > NEWS_MAX_AGE_S:
                    continue
                title = schema.text(s.get("title"), 200) or ""
                link = schema.text(s.get("link"), 300) or ""
                if not title:
                    continue
                fire(f"{sym}|news|{link or title}", f"{sym} news: {title}" + (f" {link}" if link.startswith("https://") else ""))
    return msgs, keys


def send_telegram(token, chat, text, timeout=15):
    body = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https host
        return 200 <= r.status < 300


def run(stories=None, dse=None, analysis=None, us=None, sender=send_telegram):
    """Check every rule against the latest output and send what fired. Returns a status dict."""
    rules = load_rules()
    if not rules:
        return {"rules": 0, "fired": 0, "sent": 0, "delivery": "none"}
    dse = dse if dse is not None else store.read("dse", {})
    analysis = analysis if analysis is not None else store.read("analysis", {})
    us = us if us is not None else store.read("us", {})
    stories = stories if stories is not None else schema.as_dict(store.read("news", {})).get("stories")
    now = utcnow()
    today = to_dhaka(now).date().isoformat()
    state = schema.as_dict(store.read("alerts_state", {}))
    seen = {k: v for k, v in schema.as_dict(state.get("seen")).items() if isinstance(v, str) and v >= _days_ago(today, KEEP_DAYS)}
    msgs, keys = evaluate(rules, quotes(dse, analysis, us), stories, today, seen, now.timestamp())
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    delivery = "telegram" if token and chat else "none"
    sent = 0
    if msgs and delivery == "telegram" and not offline():
        text = "Pipstock alerts\n" + "\n".join("• " + m for m in msgs)
        if len(text) > 3900:
            text = text[:3890] + "\n…"
        try:
            ok = sender(token, chat, text)
        except Exception as e:  # noqa: BLE001 - report without the token
            raise RuntimeError(redact(f"Telegram send failed: {type(e).__name__}: {e}").replace(token, "***")) from None
        if not ok:
            raise RuntimeError("Telegram send failed")
        sent = len(msgs)
        for k in keys:
            seen[k] = today
    store.write("alerts_state", {"seen": seen})
    return {"rules": len(rules), "fired": len(msgs), "sent": sent, "delivery": delivery}


def _days_ago(today, n):
    from datetime import date, timedelta
    return (date.fromisoformat(today) - timedelta(days=n)).isoformat()
