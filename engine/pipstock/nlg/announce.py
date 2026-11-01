"""Plain-language summaries of DSE company announcements, in English and Bangla.

Rules only, no guessing: every number in a summary is copied from the notice itself. A notice
that does not match a known pattern gets no summary (the page then shows the original text).
summarise(title, body) -> {"kind": ..., "en": ..., "bn": ...} or None."""

import re
from datetime import datetime

BN_MONTH = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"]
BN_DIGIT = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
_DATE_FMTS = ("%d.%m.%Y", "%d-%m-%Y", "%d/%m/%Y", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%d-%b-%Y", "%B %d %Y")
_DATE_RX = r"(\d{1,2}[./-]\d{1,2}[./-]\d{4}|[A-Z][a-z]{2,8}\.? \d{1,2},? \d{4}|\d{1,2} [A-Z][a-z]{2,8},? \d{4}|\d{1,2}-[A-Z][a-z]{2}-\d{4})"
_NUM = r"\(?-?[\d,]*\.?\d+\)?"


def _date(s):
    t = re.sub(r"\s+", " ", (s or "").strip().rstrip(".,")).replace("Sept ", "Sep ")
    for f in _DATE_FMTS:
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            pass
    return None


def _d_en(d):
    return f"{d.day} {d.strftime('%b')} {d.year}" if d else "?"


def _d_bn(d):
    return f"{str(d.day).translate(BN_DIGIT)} {BN_MONTH[d.month - 1]} {str(d.year).translate(BN_DIGIT)}" if d else "?"


def _n(s):
    """'(0.36)' -> -0.36, '1,234.5' -> 1234.5"""
    if s is None:
        return None
    t = s.strip()
    neg = t.startswith("(") and t.endswith(")")
    try:
        v = float(t.strip("()").replace(",", ""))
    except ValueError:
        return None
    return -v if neg or t.startswith("-") else v


def _tk(v):
    return ("−" if v < 0 else "") + f"Tk {abs(v):,.2f}"


def _bn(s):
    return s.translate(BN_DIGIT)


def _tk_bn(v):
    return ("−" if v < 0 else "") + "৳" + _bn(f"{abs(v):,.2f}")


def _change(cur, prev):
    """English and Bangla phrase for the change from prev to cur."""
    if prev is None or cur is None:
        return "", ""
    if prev == cur:
        return "unchanged", "অপরিবর্তিত"
    if prev > 0 and cur > 0:
        p = (cur / prev - 1) * 100
        return (f"up {p:.0f}%", f"{_bn(f'{p:.0f}')}% বেশি") if p > 0 else (f"down {-p:.0f}%", f"{_bn(f'{-p:.0f}')}% কম")
    if prev < 0 <= cur:
        return "back to profit", "লোকসান থেকে মুনাফায়"
    if prev >= 0 > cur:
        return "now a loss", "এখন লোকসান"
    return ("smaller loss", "লোকসান কমেছে") if cur > prev else ("bigger loss", "লোকসান বেড়েছে")


def _period_bn(p):
    out = p
    for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]):
        out = out.replace(m, BN_MONTH[i])
    return _bn(out)


# ------------------------------------------------------------------ handlers
def _financials(title, body):
    q = re.search(r"\b(Q[1-3])\b", title or "")
    pairs = re.findall(rf"EPS was Tk\.?\s*({_NUM})(?:\s*\([a-z ]+\))? for ([A-Za-z0-9 ,\-]+?) as against Tk\.?\s*({_NUM})(?:\s*\([a-z ]+\))? for ([A-Za-z0-9 ,\-]+?)(?:[;.]|$)", body or "")
    if not q or not pairs:
        return None
    cur, per, prev, _ = pairs[-1]   # the cumulative period when both are given
    c, p = _n(cur), _n(prev)
    if c is None or p is None:
        return None
    ch_en, ch_bn = _change(c, p)
    per = re.sub(r",\s*", " ", per).strip()
    loss_en, loss_bn = (" (a loss)", " (লোকসান)") if c < 0 else ("", "")
    en = f"{q.group(1)} results: earnings per share (EPS) {_tk(c)}{loss_en} for {per}, against {_tk(p)} a year earlier ({ch_en})."
    bn = f"{q.group(1)} ফল: {_period_bn(per)} সময়ে শেয়ারপ্রতি আয় (EPS) {_tk_bn(c)}{loss_bn}, আগের বছরের একই সময়ে {_tk_bn(p)} ({ch_bn})।"
    m = re.search(rf"NOCFPS was Tk\.?\s*({_NUM}) for", body or "")
    if m and _n(m.group(1)) is not None:
        v = _n(m.group(1))
        en += f" Operating cash flow per share {_tk(v)}."
        bn += f" শেয়ারপ্রতি পরিচালন নগদ প্রবাহ {_tk_bn(v)}।"
    return {"kind": "results", "en": en, "bn": bn}


def _dividend(title, body):
    b = body or ""
    year = re.search(r"for the (?:year|period) ended (?:on )?" + _DATE_RX, b)
    yd = _date(year.group(1)) if year else None
    cash = re.search(r"(\d+(?:\.\d+)?)%\s*(?:final\s+|interim\s+)?cash", b, re.I)
    stock = re.search(r"(\d+(?:\.\d+)?)%\s*(?:final\s+|interim\s+)?(?:stock|bonus)", b, re.I)
    none = re.search(r"recommended no dividend", b, re.I)
    if not (cash or stock or none):
        return None
    if none:
        en, bn = "No dividend", "কোনো ডিভিডেন্ড নেই"
    else:
        parts_en, parts_bn = [], []
        if cash:
            parts_en.append(f"{cash.group(1)}% cash (of face value)")
            parts_bn.append(f"{_bn(cash.group(1))}% নগদ (অভিহিত মূল্যের ওপর)")
        if stock:
            parts_en.append(f"{stock.group(1)}% stock")
            parts_bn.append(f"{_bn(stock.group(1))}% বোনাস শেয়ার")
        en, bn = "Dividend: " + " and ".join(parts_en), "ডিভিডেন্ড: " + " ও ".join(parts_bn)
    if yd:
        en += f" for the year to {_d_en(yd)}"
        bn += f", {_d_bn(yd)} সমাপ্ত বছরের জন্য"
    en += "."
    bn += "।"
    rd = re.search(r"Record Date:?\s*" + _DATE_RX, b, re.I)
    agm = re.search(r"Date of AGM:?\s*" + _DATE_RX, b, re.I)
    if rd and _date(rd.group(1)):
        if none:
            en += f" Record date {_d_en(_date(rd.group(1)))}."
            bn += f" রেকর্ড ডেট {_d_bn(_date(rd.group(1)))}।"
        else:
            en += f" Record date {_d_en(_date(rd.group(1)))}: hold the shares on that date to get it."
            bn += f" রেকর্ড ডেট {_d_bn(_date(rd.group(1)))}: ডিভিডেন্ড পেতে সেদিন শেয়ার হাতে থাকতে হবে।"
    if agm and _date(agm.group(1)):
        en += f" AGM {_d_en(_date(agm.group(1)))}."
        bn += f" বার্ষিক সাধারণ সভা {_d_bn(_date(agm.group(1)))}।"
    eps = re.search(rf"EPS of Tk\.?\s*({_NUM})", b)
    if eps and _n(eps.group(1)) is not None:
        v = _n(eps.group(1))
        en += f" EPS {_tk(v)}."
        bn += f" শেয়ারপ্রতি আয় (EPS) {_tk_bn(v)}{' (লোকসান)' if v < 0 else ''}।"
    return {"kind": "dividend", "en": en, "bn": bn}


def _board(title, body):
    m = re.search(r"will be held on " + _DATE_RX + r"(?:\s*at\s*([0-9:.]+\s*[APap]\.?[Mm]\.?))?", body or "")
    d = _date(m.group(1)) if m else None
    if not d:
        return None
    b = (body or "").lower()
    what_en, what_bn = "", ""
    for key, en, bn in (("first quarter", "first-quarter (Q1) results", "প্রথম প্রান্তিকের (Q1) ফল"), ("second quarter", "half-year (Q2) results", "দ্বিতীয় প্রান্তিকের (Q2) ফল"),
                        ("third quarter", "third-quarter (Q3) results", "তৃতীয় প্রান্তিকের (Q3) ফল"), ("half year", "half-year results", "অর্ধবার্ষিক ফল"),
                        ("audited financial statements", "annual results and dividend", "বার্ষিক ফল ও ডিভিডেন্ড")):
        if key in b:
            what_en, what_bn = en, bn
            break
    t = m.group(2) or ""
    t = re.sub(r"\s*([APap])\.?\s*[Mm]\.?$", lambda x: " " + x.group(1).upper() + "M", t.strip()) if t else ""
    en = f"Board meeting on {_d_en(d)}{' at ' + t if t else ''}" + (f" to approve the {what_en}." if what_en else ".")
    bn = f"পরিচালনা পর্ষদের সভা {_d_bn(d)}{' ' + _bn(t) if t else ''}" + (f"; আলোচ্য: {what_bn}।" if what_bn else "।")
    if "reschedule" in (title or "").lower():
        en, bn = "Rescheduled: " + en, "সময় বদলেছে: " + bn
    return {"kind": "board", "en": en, "bn": bn}


def _record(title, body):
    b = re.sub(r"(\d{1,2}\.\d{1,2}\.)\s+(\d{4})", r"\1\2", body or "")
    m = re.search(r"(?:record date,?\s*(?:i\.e\.,?)?|resume on)\s*" + _DATE_RX, b, re.I)
    d = _date(m.group(1)) if m else None
    if not d:
        return None
    if "resum" in (title or "").lower():
        return {"kind": "trading", "en": f"Trading resumes on {_d_en(d)} after the record date.", "bn": f"রেকর্ড ডেটের পর {_d_bn(d)} থেকে লেনদেন আবার চালু।"}
    return {"kind": "trading", "en": f"Record date {_d_en(d)}: no trading in the shares that day.", "bn": f"রেকর্ড ডেট {_d_bn(d)}: সেদিন এই শেয়ারের লেনদেন বন্ধ।"}


def _rating(title, body):
    b = body or ""
    m = re.search(r"as\s*[\"'“‘]?([A-Za-z0-9+\-]{1,6})[\"'”’]?\s*(?:in|for) (?:the )?long[- ]term(?: and\s*[\"'“‘]?(ST[ -]?\d|[A-Za-z0-9+\-]{1,6})[\"'”’]?\s*(?:in|for) (?:the )?short[- ]term)?", b)
    if not m:
        return None
    acr = re.findall(r"\(([A-Z]{3,8})\)", b[:m.start()])
    full = re.search(r"^([A-Z][A-Za-z&.()\- ]{3,70}?) has ", b)
    agency = acr[-1] if acr else (full.group(1).strip() if full else "the rating agency")
    o = re.search(r"([A-Z][a-z]+) outlook", b[m.end():m.end() + 80])
    out = o.group(1) if o else None
    lt, st = m.group(1), (m.group(2) or "").replace(" ", "-")
    en = f"Credit rating by {agency}: {lt} long term" + (f", {st} short term" if st else "") + (f", {out.lower()} outlook." if out else ".")
    bn = f"{agency}-এর ক্রেডিট রেটিং: দীর্ঘমেয়াদে {lt}" + (f", স্বল্পমেয়াদে {st}" if st else "") + (f", দৃষ্টিভঙ্গি {({'stable': 'স্থিতিশীল', 'positive': 'ইতিবাচক', 'negative': 'নেতিবাচক', 'developing': 'অনিশ্চিত'}).get(out.lower(), out)}।" if out else "।")
    return {"kind": "rating", "en": en, "bn": bn}


def _category(title, body):
    m = re.search(r"placed in [\'‘]?([A-Z])[\'’]? category from (?:the )?(?:existing )?[\'‘]?([A-Z])[\'’]? category with effect from (?:today,?\s*)?(?:i\.e\.,?\s*)?" + _DATE_RX, body or "")
    d = _date(m.group(3)) if m else None
    if not m or not d:
        return None
    to, fr = m.group(1), m.group(2)
    why_en, why_bn = "", ""
    if re.search(r"failed to declare any dividend", body or "", re.I):
        why_en, why_bn = " because it paid no dividend", " কারণ ডিভিডেন্ড দেয়নি"
    elif re.search(r"failed to hold (?:its )?AGM", body or "", re.I):
        why_en, why_bn = " because it did not hold its AGM", " কারণ বার্ষিক সাধারণ সভা করেনি"
    elif re.search(r"not in (?:production|operation)", body or "", re.I):
        why_en, why_bn = " because it has not been operating", " কারণ উৎপাদন বা কার্যক্রম বন্ধ"
    warn_en = " Z means higher risk; margin loans are not allowed." if to == "Z" else ""
    warn_bn = " Z মানে বেশি ঝুঁকি; মার্জিন ঋণ মেলে না।" if to == "Z" else ""
    return {"kind": "category", "warn": True if to == "Z" else None, "en": f"Moved from {fr} to {to} category from {_d_en(d)}{why_en}.{warn_en}", "bn": f"{_d_bn(d)} থেকে {fr} থেকে {to} ক্যাটাগরিতে{why_bn}।{warn_bn}"}


def _auditor(title, body):
    t = (title or "").lower()
    if "qualified opinion" in t and "emphasis" in t:
        k_en, k_bn = "a qualified opinion and an emphasis of matter", "শর্তযুক্ত মতামত ও বিশেষ গুরুত্বের বিষয়"
    elif "qualified opinion" in t:
        k_en, k_bn = "a qualified opinion", "শর্তযুক্ত মতামত"
    elif "emphasis of matter" in t:
        k_en, k_bn = "an emphasis of matter", "বিশেষ গুরুত্বের বিষয় (Emphasis of Matter)"
    else:
        return None
    gc = re.search(r"going concern", body or "", re.I)
    en = f"The auditor gave {k_en} in the annual report" + (", including a doubt about whether the company can keep operating (going concern)." if gc else ": read it, it can point to a problem in the accounts.")
    bn = f"নিরীক্ষক বার্ষিক প্রতিবেদনে {k_bn} দিয়েছেন" + (", যার মধ্যে কোম্পানি চালু থাকতে পারবে কিনা (গোয়িং কনসার্ন) তা নিয়ে সন্দেহও আছে।" if gc else ": পড়ে দেখুন, হিসাবে কোনো সমস্যার ইঙ্গিত থাকতে পারে।")
    return {"kind": "auditor", "en": en, "bn": bn, "warn": True if gc else None}


def _query(title, body):
    if not re.search(r"no undisclosed|not have any undisclosed", body or "", re.I):
        return None
    return {"kind": "query", "en": "DSE asked about an unusual price or volume move; the company says it has no undisclosed price-sensitive news.",
            "bn": "অস্বাভাবিক দাম বা লেনদেনের কারণ জানতে চাইলে কোম্পানি জানিয়েছে, অপ্রকাশিত কোনো মূল্য-সংবেদনশীল তথ্য নেই।"}


def _price_limit(title, body):
    m = re.search(r"today \((\d{2}\.\d{2}\.\d{4})\)", body or "")
    d = _date(m.group(1)) if m else None
    return {"kind": "trading", "en": f"No daily price limit on {_d_en(d)}, after the company's dividend or other declaration.",
            "bn": f"{_d_bn(d)} তারিখে দামের দৈনিক সীমা নেই, কোম্পানির ডিভিডেন্ড বা অন্য ঘোষণার পর।"} if d else None


def _margin(title, body):
    return {"kind": "margin", "en": "Brokers may no longer give margin loans to buy this share.", "bn": "এই শেয়ার কিনতে ব্রোকাররা আর মার্জিন ঋণ দিতে পারবে না।"}


HANDLERS = [(r"\bQ[1-3]\b.*Financials", _financials), (r"Dividend Declaration", _dividend), (r"Board Meeting", _board),
            (r"(Suspension|Resumption) (for|after) Record", _record), (r"Credit Rating", _rating), (r"Category Change", _category),
            (r"Qualified Opinion|Emphasis of Matter", _auditor), (r"Query Response", _query), (r"Price Limit Open", _price_limit),
            (r"Prohibition on providing loan", _margin)]


def summarise(title, body):
    title = re.sub(r"^[A-Z0-9&.\-]+:\s*", "", str(title or ""))
    for rx, fn in HANDLERS:
        if re.search(rx, title, re.I):
            try:
                return fn(title, body if isinstance(body, str) else "")
            except (ValueError, TypeError, IndexError, AttributeError):
                return None
    return None
