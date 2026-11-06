"""Price, daily-move and news alerts, sent by Telegram after each engine run.

Setting up needs one GitHub secret, TELEGRAM_BOT_TOKEN. Everything else happens in Telegram:

  /start            links the chat to Pipstock (the first chat to do so; the Alerts page
                    opens this with a link)
  /alerts GP>250 GP<230 GP~5 GP:news XAUUSD<3800
                    replaces the alert list (> at or above, < at or below, ~ daily move in %,
                    :news new DSE announcements). The Alerts page copies this line for you.
  /weekly on|off    the Friday summary of the week (on by default; see pipstock/weekly.py)
  /list  /stop  /unlink  /help

The bot has no server: each engine run reads the messages sent since the last run, answers
them, then checks the alerts. Replies therefore arrive with the next run.

Instead of linking, TELEGRAM_CHAT_ID and PIPSTOCK_ALERTS (JSON rules) can be set as secrets.
A price or move alert fires at most once per Dhaka day while its condition holds; a news alert
once per story. The chat ID, the rules and what was sent are kept in engine/cache/telegram/
(restored between runs by the Actions cache), never in output/, which is published."""

import hashlib
import json
import os
import re
import urllib.parse
import urllib.request

from . import path, schema, store
from .http import offline, redact
from .timeutil import to_dhaka, utcnow

MAX_RULES = 200
NEWS_MAX_AGE_S = 48 * 3600
KEEP_DAYS = 30
SYM = r"[A-Z0-9&.\-]{1,20}"
IPO_WORDS = re.compile(r"\bIPOs?\b|initial public offer|public offer|subscription|lottery|prospectus|book[- ]?building|bidding|cut-?off price|newly listed|commence trading", re.I)
HELP = ("Pipstock alerts. Send:\n"
        "/alerts GP>250 GP<230 GP~5 GP:news XAUUSD<3800 XAUUSD:signals IPO:news\n"
        "  > at or above, < at or below, ~ daily move in %, :news new DSE announcements, :signals new Pipstock signals, IPO:news any IPO notice\n"
        "/list shows your alerts, /stop removes them, /weekly off stops the Friday summary, /unlink disconnects this chat.\n"
        "The Alerts page on Pipstock writes the /alerts line for you. Replies come with the next data update.")


# ------------------------------------------------------------------ rules
GREETING = ("✅ Pipstock সংযুক্ত হয়েছে। আপনার অ্যালার্ট এখন থেকে এখানে আসবে।\n"
            "✅ Pipstock is connected. Your alerts will arrive here.")


def _rule(sym, above=None, below=None, move=None, news=False, signals=False):
    return {"sym": sym.upper(), "above": schema.pos(above), "below": schema.pos(below), "move": schema.pos(move), "news": news is True,
            "signals": signals is True}


def clean_rules(rules):
    out = []
    for r in schema.dicts(rules):
        sym = schema.text(r.get("sym"), 20)
        if not sym or not re.fullmatch(SYM, sym.upper()):
            continue
        rule = _rule(sym, r.get("above"), r.get("below"), r.get("move"), r.get("news"), r.get("signals"))
        if rule["move"] and rule["move"] > 50:
            rule["move"] = None
        if rule["above"] or rule["below"] or rule["move"] or rule["news"] or rule["signals"]:
            out.append(rule)
    return out[:MAX_RULES]


def load_rules(raw=None):
    """Rules from the PIPSTOCK_ALERTS secret or config/alerts.json. Text that is not JSON is an error."""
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
    return clean_rules(data.get("alerts") if isinstance(data, dict) else data)


def parse_alerts(text):
    """'/alerts GP>250 GP~5 GP:news' (or a JSON list) -> (rules, unreadable parts)."""
    body = re.sub(r"^/alerts(@\w+)?", "", text.strip(), flags=re.I).strip()
    if body.startswith("["):
        try:
            return clean_rules(json.loads(body)), []
        except ValueError:
            return [], [body[:40]]
    by, bad = {}, []
    for tok in re.split(r"[\s,;]+", body):
        if not tok:
            continue
        t = tok.upper().replace("±", "~").replace("≥", ">").replace("≤", "<").replace(">=", ">").replace("<=", "<")
        m = re.fullmatch(rf"({SYM})(>|<|~)(\d+(?:\.\d+)?)%?", t)
        n = re.fullmatch(rf"({SYM}):(NEWS|SIGNALS?)", t)
        if m:
            r = by.setdefault(m.group(1), _rule(m.group(1)))
            r[{">": "above", "<": "below", "~": "move"}[m.group(2)]] = float(m.group(3)) or None
        elif n:
            by.setdefault(n.group(1), _rule(n.group(1)))["news" if n.group(2) == "NEWS" else "signals"] = True
        else:
            bad.append(tok[:30])
    return clean_rules(list(by.values())), bad


def describe(rules):
    if not rules:
        return "No alerts set."
    lines = []
    for r in rules:
        p = []
        if r["above"]:
            p.append(f"at or above {r['above']:g}")
        if r["below"]:
            p.append(f"at or below {r['below']:g}")
        if r["move"]:
            p.append(f"moves {r['move']:g}% in a day")
        if r["news"]:
            p.append("new announcement")
        if r.get("signals"):
            p.append("new signal or signal update")
        lines.append(f"• {r['sym']}: " + ", ".join(p))
    return "\n".join(lines)


# ------------------------------------------------------------------ prices
def _day(ts):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat() if isinstance(ts, (int, float)) and ts > 0 else None


def quotes(dse=None, analysis=None, us=None):
    """{SYMBOL: {price, chg, day}} from the engine's own output files. `day` is the trading day the
    price belongs to, so a closed market (weekend, DSE Friday) does not repeat yesterday's alert."""
    q = {}
    dse_day = schema.text(schema.as_dict(schema.as_dict(dse).get("market")).get("date"), 10)
    for code, c in schema.as_dict(schema.as_dict(dse).get("companies")).items():
        c = schema.as_dict(c)
        p = schema.pos(c.get("price"))
        if p and not c.get("price_check"):   # a price outside DSE's daily limit is unverified: no alert on it
            q[str(code).upper()] = {"price": p, "chg": schema.num(c.get("change_pct")), "cur": "Tk ", "day": dse_day}
    for key, i in schema.as_dict(schema.as_dict(analysis).get("instruments")).items():
        i = schema.as_dict(i)
        p = schema.pos(i.get("price"))
        if p:
            q[(schema.text(i.get("label"), 20) or str(key)).upper()] = {"price": p, "chg": schema.num(i.get("change_pct")), "cur": "",
                                                                       "day": _day(schema.num(schema.as_dict(i.get("check")).get("ts")))}
    for sym, c in schema.as_dict(schema.as_dict(us).get("companies")).items():
        c = schema.as_dict(c)
        p = schema.pos(c.get("price"))
        if p:
            q[str(sym).upper()] = {"price": p, "chg": schema.num(c.get("chg_1d")), "cur": "$",
                                   "day": _day(schema.num(schema.as_dict(c.get("check")).get("ts")))}
    return q


def _fmt(x):
    return f"{x:,.2f}" if x < 1000 else f"{x:,.1f}"


def _key(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def evaluate(rules, q, stories, today, seen, now_ts, signals=None):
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
            day = x.get("day") or today   # the price's own trading day: the same day's alert is never sent twice
            if r["above"] and p >= r["above"]:
                fire(f"{sym}|above|{r['above']}|{day}", f"{sym} is at {cur}{_fmt(p)}, at or above your {cur}{_fmt(r['above'])} level.")
            if r["below"] and p <= r["below"]:
                fire(f"{sym}|below|{r['below']}|{day}", f"{sym} is at {cur}{_fmt(p)}, at or below your {cur}{_fmt(r['below'])} level.")
            if r["move"] and x["chg"] is not None and abs(x["chg"]) >= r["move"]:
                fire(f"{sym}|move|{r['move']}|{day}", f"{sym} moved {x['chg']:+.2f}%{' today' if day == today else ' on ' + day} (your alert: {r['move']:g}% either way). Now {cur}{_fmt(p)}.")
        if r["news"]:
            for s in schema.dicts(stories):
                if sym == "IPO":   # IPO:news = any IPO notice (subscription, lottery, first trading day)
                    if not IPO_WORDS.search(f"{s.get('title') or ''} {s.get('summary') or ''}"):
                        continue
                elif sym not in [str(c).upper() for c in schema.as_list(s.get("companies"))]:
                    continue
                ts = schema.num(s.get("ts"))
                if ts is None or now_ts - ts > NEWS_MAX_AGE_S:
                    continue
                title = schema.text(s.get("title"), 200) or ""
                link = schema.text(s.get("link"), 300) or ""
                if not title:
                    continue
                fire(f"{sym}|news|{link or title}", f"{sym} news: {title}" + (f" {link}" if link.startswith("https://") else ""))
        if r.get("signals"):
            for g in schema.dicts(signals):
                key = schema.text(g.get("key"), 20) or ""
                if key.upper() != sym:
                    continue
                when = max(schema.num(g.get("last_t")) or 0, schema.num(g.get("published_at")) or 0, schema.num(g.get("created")) or 0)
                if not when or now_ts - when > NEWS_MAX_AGE_S:
                    continue
                sid, state = schema.text(g.get("id"), 30) or "?", schema.text(g.get("state"), 20) or "?"
                side, stop = schema.text(g.get("direction"), 5) or "", schema.num(g.get("sl"))
                fire(f"{sym}|signal|{sid}|{state}", f"{sym}: {side} signal {sid} is {state.lower()}" + (f" (stop {_fmt(stop)})." if stop else "."))
    return msgs, keys


# ------------------------------------------------------------------ Telegram
class Telegram:
    """Minimal Bot API client. Errors never contain the token."""

    def __init__(self, token, timeout=15):
        self.token, self.timeout = token, timeout

    def call(self, method, **params):
        body = urllib.parse.urlencode({k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in params.items()}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/{method}", data=body, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 - fixed https host
                data = json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(redact(f"Telegram {method} failed: {type(e).__name__}: {e}").replace(self.token, "***")) from None
        if not isinstance(data, dict) or not data.get("ok"):
            desc = str(data.get("description", "")) if isinstance(data, dict) else ""
            raise RuntimeError(f"Telegram {method} refused: {desc.replace(self.token, '***')[:120]}")
        return data.get("result")

    def updates(self, offset):
        return schema.dicts(self.call("getUpdates", offset=offset, timeout=0, allowed_updates=["message"]))

    def send(self, chat, text):
        self.call("sendMessage", chat_id=chat, text=text[:3900], disable_web_page_preview="true")
        return True


def state_file():
    return os.environ.get("PIPSTOCK_TG_STATE") or path("cache", "telegram", "state.json")


def load_state():
    try:
        with open(state_file(), encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    s = schema.as_dict(s)
    chat = s.get("chat")
    return {"offset": int(schema.num(s.get("offset")) or 0), "chat": chat if isinstance(chat, int) else None,
            "rules": clean_rules(s.get("rules")) if s.get("rules") is not None else None,
            "seen": {k: v for k, v in schema.as_dict(s.get("seen")).items() if isinstance(v, str)},
            "greeted": s.get("greeted") if isinstance(s.get("greeted"), int) else None,
            "weekly_sent": s.get("weekly_sent") if isinstance(s.get("weekly_sent"), str) else None,
            "weekly_off": s.get("weekly_off") is True,
            "prev_owner": s.get("prev_owner") if isinstance(s.get("prev_owner"), int) else None}


def save_state(s):
    p = state_file()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def handle_messages(bot, state, fixed_chat=None):
    """Answer the commands sent since the last run. Returns a count of what was done."""
    done = {"new_links": 0, "updated": 0, "refused": 0, "reply_errors": 0}
    told = set()

    class _Safe:   # one reply that fails (a user blocked the bot, a rate limit) must not stop the alerts
        def send(self, cid, text):
            try:
                bot.send(cid, text)
            except Exception:  # noqa: BLE001
                done["reply_errors"] += 1
    reply = _Safe()
    for u in bot.updates(state["offset"]):
        uid = schema.num(u.get("update_id"))
        if uid is not None:
            state["offset"] = max(state["offset"], int(uid) + 1)
        msg = schema.as_dict(u.get("message"))
        chat = schema.as_dict(msg.get("chat"))
        cid, text = chat.get("id"), schema.text(msg.get("text"), 2000) or ""
        if not isinstance(cid, int) or chat.get("type") != "private" or not text.startswith("/"):
            continue
        cmd = text.split()[0].split("@")[0].lower()
        owner = fixed_chat or state["chat"]
        if cmd == "/start":
            if owner is None and state.get("prev_owner") not in (None, cid):
                done["refused"] += 1   # after /unlink only the same chat may link again; another owner needs TELEGRAM_CHAT_ID
                reply.send(cid, "This Pipstock bot is already linked to another chat.")
                continue
            if owner is None:
                state["chat"] = cid
                done["new_links"] += 1
                state["greeted"] = cid
                reply.send(cid, "Linked to Pipstock. Your alerts will come here.\n\n" + HELP)
            elif owner == cid:
                reply.send(cid, "This chat is already linked to Pipstock.\n\n" + HELP)
            else:
                done["refused"] += 1
                reply.send(cid, "This Pipstock bot is already linked to another chat.")
            continue
        if owner != cid:
            if cid not in told:   # strangers get one answer per run, so they cannot make the bot spend its limits
                told.add(cid)
                reply.send(cid, "This chat is not linked. Open the link on the Pipstock Alerts page, or send /start.")
            continue
        if cmd == "/alerts":
            rules, bad = parse_alerts(text)
            if not rules and bad:
                reply.send(cid, "Could not read: " + ", ".join(bad[:5]) + "\n\n" + HELP)
                continue
            state["rules"] = rules
            done["updated"] += 1
            reply.send(cid, "Alerts saved:\n" + describe(rules) + (("\nSkipped: " + ", ".join(bad[:5])) if bad else ""))
        elif cmd == "/list":
            reply.send(cid, describe(state["rules"] or []))
        elif cmd == "/weekly":
            arg = (text.split() + [""])[1].lower()
            if arg in ("off", "on"):
                state["weekly_off"] = arg == "off"
            reply.send(cid, "Weekly summary is " + ("off. Send /weekly on to start it again." if state["weekly_off"]
                                                 else "on. It comes every Friday after the DSE week. Send /weekly off to stop it."))
        elif cmd == "/stop":
            state["rules"] = []
            reply.send(cid, "All alerts removed.")
        elif cmd == "/unlink":
            state["chat"], state["rules"], state["prev_owner"], state["greeted"] = None, None, cid, None
            reply.send(cid, "Unlinked. Send /start to link again.")
        else:
            reply.send(cid, HELP)
    return done


def run(stories=None, dse=None, analysis=None, us=None, bot=None):
    """Answer bot commands, check every rule against the latest output and send what fired."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    fixed = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    fixed = int(fixed) if re.fullmatch(r"-?\d{1,20}", fixed) else None
    state = load_state()
    online = bool(token) and not offline()
    if bot is None and online:
        bot = Telegram(token)
    try:
        done = handle_messages(bot, state, fixed) if bot else {}
        chat = fixed or state["chat"]
        if bot and chat is not None and state.get("greeted") != chat:
            bot.send(chat, GREETING)  # once per chat, so the owner sees the connection works
            state["greeted"] = chat
        rules = state["rules"] if state["rules"] is not None else load_rules()
        status = {"linked": chat is not None, "rules": len(rules), "fired": 0, "sent": 0, **done}
        if rules:
            dse = dse if dse is not None else store.read("dse", {})
            analysis = analysis if analysis is not None else store.read("analysis", {})
            us = us if us is not None else store.read("us", {})
            stories = stories if stories is not None else schema.as_dict(store.read("news", {})).get("stories")
            now = utcnow()
            today = to_dhaka(now).date().isoformat()
            oldest = _days_ago(today, KEEP_DAYS)
            state["seen"] = {k: v for k, v in state["seen"].items() if v >= oldest}
            track = schema.as_dict(store.read("track_record", {})).get("signals") if any(r.get("signals") for r in rules) else None
            msgs, keys = evaluate(rules, quotes(dse, analysis, us), stories, today, state["seen"], now.timestamp(), signals=track)
            status["fired"] = len(msgs)
            if msgs and bot and chat is not None:
                bot.send(chat, "Pipstock alerts\n" + "\n".join("• " + m for m in msgs) + "\n\nFor research and education only, not advice to trade.")
                status["sent"] = len(msgs)
                for k in keys:
                    state["seen"][k] = today
        status["weekly"] = _weekly(bot, chat, state, rules, now=utcnow())
        return status
    finally:
        save_state(state)  # keeps the message offset and links even when a send failed


def _weekly(bot, chat, state, rules, now):
    """Send this week's summary once, from Friday noon in Dhaka. Returns what happened, for status.json."""
    from . import weekly
    key = weekly.week_key(now)
    if state.get("weekly_off"):
        return "off"
    if not key or state.get("weekly_sent") == key:
        return "sent" if key else "not due"
    if not bot or chat is None:
        return "not linked"
    bot.send(chat, weekly.build(rules, to_dhaka(now).date(), now.timestamp()))
    state["weekly_sent"] = key
    return "sent"


def _days_ago(today, n):
    from datetime import date, timedelta
    return (date.fromisoformat(today) - timedelta(days=n)).isoformat()
