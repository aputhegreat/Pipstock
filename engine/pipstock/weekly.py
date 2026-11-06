"""The weekly Telegram summary: once a week, after DSE's last trading day (Thursday), the linked
chat gets one message with the week's DSEX move, every symbol in its alert list with the week's
change, the record dates and AGMs coming up for its DSE shares, and the signals published that
week. Everything comes from the engine's own output files; nothing here guesses a number, and a
symbol with no price history is shown with today's price only.

It goes out with the first engine run from Friday noon (Dhaka) onwards, at most once per week.
/weekly off in Telegram stops it, /weekly on starts it again."""

from datetime import date, timedelta

from . import schema, store
from .timeutil import to_dhaka

SEND_FROM_HOUR = 12      # Friday noon in Dhaka: DSE's week is over, the day-end data is in
MAX_SYMBOLS = 25
WEEK_S = 7 * 86400
SITE = "https://pipstock.pages.dev"


def week_key(now):
    """The Friday that this week's summary belongs to, or None while it is not yet due."""
    d = to_dhaka(now)
    wd = d.weekday()                       # Monday 0 ... Friday 4, Saturday 5, Sunday 6
    if wd == 4 and d.hour < SEND_FROM_HOUR:
        return None
    if wd not in (4, 5):                   # sent on Friday or, if every Friday run failed, Saturday
        return None
    return (d.date() - timedelta(days=wd - 4)).isoformat()


def _pct(a, b):
    return (a / b - 1) * 100 if a and b and b > 0 else None


def _week_change(points):
    """points: [(ts, close)] oldest first. Change from the last close a week or more before the newest."""
    pts = [(t, c) for t, c in points if isinstance(t, (int, float)) and schema.pos(c)]
    if len(pts) < 2:
        return None
    last_t, last_c = pts[-1]
    before = [c for t, c in pts if t <= last_t - WEEK_S + 3600]
    return _pct(last_c, before[-1]) if before else None


def _dse_points(code):
    d = schema.as_dict(store.read("dse/" + code, {}))
    out = []
    for row in d.get("candles") or []:
        if isinstance(row, list) and len(row) >= 5:
            out.append((row[0], row[4]))
    return out, d


def _bar_points(bars):
    return [(b.get("t"), b.get("c")) for b in bars or [] if isinstance(b, dict)]


def _fmt(x):
    return f"{x:,.2f}" if x < 1000 else f"{x:,.1f}"


def _chg(p):
    return "n/a" if p is None else f"{p:+.1f}%"


def build(rules, today, now_ts, dse=None, analysis=None, us=None, candles=None, track=None):
    """The summary text. today is the Dhaka date (date); now_ts the current UNIX time."""
    dse = schema.as_dict(dse if dse is not None else store.read("dse", {}))
    analysis = schema.as_dict(analysis if analysis is not None else store.read("analysis", {}))
    us = schema.as_dict(us if us is not None else store.read("us", {}))
    candles = schema.as_dict(candles if candles is not None else store.read("candles", {}))
    track = schema.as_dict(track if track is not None else store.read("track_record", {}))
    lines = [f"Pipstock weekly summary, week to {today.strftime('%d %b %Y')}"]

    m = schema.as_dict(dse.get("market"))
    hist = [h for h in m.get("history") or [] if isinstance(h, list) and len(h) >= 2]
    if hist:
        pts = []
        for h in hist:
            try:
                pts.append((date.fromisoformat(str(h[0])).toordinal() * 86400, h[1]))
            except ValueError:
                continue
        wk = _week_change(pts)
        last = schema.pos(hist[-1][1])
        if last:
            adv, dec = schema.num(m.get("advancers")), schema.num(m.get("decliners"))
            breadth = f" · last day {int(adv)} up, {int(dec)} down" if adv is not None and dec is not None else ""
            lines.append(f"\nDSEX {_fmt(last)} ({_chg(wk)} this week){breadth}")

    companies = schema.as_dict(dse.get("companies"))
    inst = {(schema.text(v.get("label"), 20) or k).upper(): k for k, v in schema.as_dict(analysis.get("instruments")).items() if isinstance(v, dict)}
    usc = schema.as_dict(us.get("companies"))
    syms, seen = [], set()
    for r in rules or []:
        s = str(r.get("sym") or "").upper()
        if s and s != "IPO" and s not in seen:
            seen.add(s)
            syms.append(s)
    rows, events = [], []
    for s in syms[:MAX_SYMBOLS]:
        if s in companies:
            c = schema.as_dict(companies[s])
            price = schema.pos(c.get("price"))
            pts, detail = _dse_points(s)
            if price:
                rows.append(f"• {s} Tk {_fmt(price)} ({_chg(_week_change(pts))})" + (" unverified price" if c.get("price_check") else ""))
            try:
                from .analytics import dse_events
                ev = schema.as_dict(detail.get("events"))
                events += [e for e in dse_events.calendar(s, ev, today, back_days=0, ahead_days=14) if e["k"] in ("record", "agm")]
            except Exception:  # noqa: BLE001 - an odd announcement must not stop the summary
                pass
        elif s in inst:
            k = inst[s]
            i = schema.as_dict(schema.as_dict(analysis.get("instruments")).get(k))
            price = schema.pos(i.get("price"))
            if price:
                rows.append(f"• {s} {_fmt(price)} ({_chg(_week_change(_bar_points(schema.as_dict(candles.get(k)).get('1D'))))})")
        elif s in usc:
            c = schema.as_dict(usc[s])
            price = schema.pos(c.get("price"))
            if price:
                rows.append(f"• {s} ${_fmt(price)} ({_chg(_week_change(_bar_points(c.get('candles'))))})")
        else:
            rows.append(f"• {s}: no price in this week's data")
    if rows:
        lines.append("\nYour list (change over the week):")
        lines += rows
        if len(syms) > MAX_SYMBOLS:
            lines.append(f"…and {len(syms) - MAX_SYMBOLS} more")
    else:
        lines.append("\nNo symbols in your alert list yet. The Alerts page on Pipstock writes the /alerts line for you.")

    if events:
        lines.append("\nComing up in the next two weeks (DSE):")
        for e in sorted(events, key=lambda e: e["d"])[:10]:
            lines.append(f"• {date.fromisoformat(e['d']).strftime('%a %d %b')}: {e['ev']}")

    sig = [s for s in track.get("signals") or [] if isinstance(s, dict) and isinstance(s.get("published_at"), (int, float))
           and now_ts - WEEK_S <= s["published_at"] <= now_ts]
    if sig:
        closed = [s for s in sig if s.get("closed") and isinstance(s.get("r"), (int, float))]
        tail = f"; {len(closed)} closed, total {sum(s['r'] for s in closed):+.1f}R" if closed else "; none closed yet"
        lines.append(f"\nSignals published this week: {len(sig)}{tail}. Every signal, including losses: {SITE}/#archive")

    lines.append(f"\nDetails: {SITE} · For research and education only, not advice to trade. Send /weekly off to stop this summary.")
    return "\n".join(lines)
