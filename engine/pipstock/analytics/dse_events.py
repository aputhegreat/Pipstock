"""Dividend declarations, record dates and AGMs from DSE company news.

DSE publishes each board decision as a news item ("Dividend Declaration"), sometimes split into
parts marked "(cont.)". This reads them into dated events for the stock calendar. Same rules as
the Dividend income page (prototype/index.html, dvParse/dvAll), kept in step by the tests."""

import re
from datetime import date

MON = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def parse_date(s):
    """'19.11.2026', '15-Nov-2026', 'November 15, 2026', '15 November 2026', '29 Oct 2026' -> date or None."""
    s = str(s or "")
    try:
        m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", s)
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", s)
        if m and m.group(1).lower() in MON:
            return date(int(m.group(3)), MON[m.group(1).lower()], int(m.group(2)))
        m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?[\s-]+([A-Za-z]{3})[a-z]*\.?,?[\s-]+(\d{4})", s)
        if m and m.group(2).lower() in MON:
            return date(int(m.group(3)), MON[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None
    return None


def _after(body, pattern, strip):
    m = re.search(pattern, body, re.I)
    return parse_date(re.sub(strip, "", body[m.start():m.start() + 60], flags=re.I)) if m else None


def parse(item):
    """One declaration news item -> dict, or None when it is not a declaration."""
    body = str(item.get("body") or "")
    rec = re.search(r"recommended\s+([^.]*(?:\.\d+[^.]*)*)", body, re.I)
    txt = rec.group(1) if rec else body
    none = bool(re.match(r"\s*no\s+dividend", txt, re.I))
    cash = re.search(r"([\d.]+)\s*%\s*(?:final\s+|interim\s+)?cash", txt, re.I) or re.search(r"cash\s+dividend[^.]{0,80}?(?:rate\s+of|@)\s*([\d.]+)\s*%", txt, re.I)
    stock = re.search(r"([\d.]+)\s*%\s*(?:final\s+|interim\s+)?(?:stock|bonus)", txt, re.I)
    if not (none or cash or stock):
        return None
    try:
        c, s = (float(cash.group(1)) if cash else 0.0), (float(stock.group(1)) if stock else 0.0)
    except ValueError:
        return None
    return {"decl": parse_date(item.get("date")), "none": none, "cash": c, "stock": s,
            "interim": bool(re.search(r"interim", txt + " " + str(item.get("title") or ""), re.I)),
            "record": _after(body, r"record\s*date", r"^record\s*date\s*[:\-]?"),
            "agm": _after(body, r"date\s+of\s+(?:the\s+)?agm", r"^date\s+of\s+(?:the\s+)?agm\s*[:\-]?")}


def declarations(events):
    """All declarations of one company, newest first, split news joined and repeats dropped."""
    groups = {}
    for e in (events or {}).get("dividend") or []:
        if isinstance(e, dict):
            groups.setdefault((e.get("date"), e.get("title")), []).append(str(e.get("body") or ""))
    out = []
    for (d, title), parts in groups.items():
        if re.search(r"disburs", str(title or ""), re.I):
            continue
        body = re.sub(r"\(cont\.\)\s*\(Cont\. News of [^)]*\):", " ", " ".join(reversed(parts)), flags=re.I)
        if not re.search(r"declar|recommend", f"{title} {body}", re.I):
            continue
        p = parse({"date": d, "title": title, "body": body})
        if p and p["decl"]:
            out.append(p)
    out.sort(key=lambda x: x["decl"], reverse=True)
    keep = []
    for x in out:
        o = next((y for y in keep if abs((y["decl"] - x["decl"]).days) < 3 and y["interim"] == x["interim"]), None)
        if o is None:
            keep.append(x)
        elif not o["record"] and x["record"]:
            keep[keep.index(o)] = x
    return keep


def _what(d):
    if d["none"]:
        return "no dividend"
    parts = []
    if d["cash"]:
        parts.append(f"{d['cash']:g}% cash")
    if d["stock"]:
        parts.append(f"{d['stock']:g}% stock")
    return (" + ".join(parts)) + (" interim" if d["interim"] else "")


def calendar(code, events, today, back_days=14, ahead_days=120):
    """Calendar items for one company: declarations from the last two weeks, record dates and AGMs ahead."""
    items = []
    for d in declarations(events):
        if (today - d["decl"]).days > 400:
            break
        w = _what(d)
        if 0 <= (today - d["decl"]).days <= back_days:
            items.append({"d": d["decl"].isoformat(), "k": "div", "ev": f"{code} declares {w}" if not d["none"] else f"{code}: no dividend declared", "imp": 2})
        if d["record"] and not d["none"] and -back_days <= (d["record"] - today).days <= ahead_days:
            items.append({"d": d["record"].isoformat(), "k": "record", "ev": f"{code} record date ({w}): hold the shares at the end of this day", "imp": 2})
        if d["agm"] and -back_days <= (d["agm"] - today).days <= ahead_days:
            items.append({"d": d["agm"].isoformat(), "k": "agm", "ev": f"{code} AGM" + (f" (votes on {w})" if not d["none"] else ""), "imp": 1})
    return [{**x, "t": "—", "m": "dse", "sym": code, "real": 1} for x in items]
