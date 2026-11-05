"""Treasury bill and bond auctions, from Bangladesh Bank's own page.

https://www.bb.org.bd/en/index.php/monetaryactivity/treasury lists the latest primary auction of
each Treasury bill (14, 91, 182, 364 days) and bond (2 to 20 years, including re-issues and
floating-rate bonds) with the cut-off yield, and a second table of the cut-off and standard-tenor
yields of the bonds. Both are read as they are; a row that does not look right (date, yield range,
amount) is dropped rather than guessed. Fewer than three good rows means the page changed and the
job fails, so the last good file stays."""

import html
import re
from datetime import date, timedelta

from ..http import FetchError, fetch

URL = "https://www.bb.org.bd/en/index.php/monetaryactivity/treasury"
_TAG = re.compile(r"<[^>]+>")
_DATE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_TENOR = re.compile(r"^(\d{1,3})\s*(days?|yrs?|years?)\b", re.I)


def _cells(row):
    return [re.sub(r"\s+", " ", html.unescape(_TAG.sub("", c))).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, flags=re.S | re.I)]


def _num(s):
    try:
        return float(str(s).replace(",", "").strip())
    except ValueError:
        return None


def _tables(page):
    page = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S | re.I)
    return re.findall(r"<table.*?</table>", page, flags=re.S | re.I)


def _kind(name):
    n = name.lower()
    return "frt" if "frt" in n else "bill" if "bill" in n else "bond" if "bond" in n else None


def parse(page, today=None):
    """{"auctions": [...], "curve": [...], "curve_date": "YYYY-MM-DD"|None} from the page HTML."""
    today = today or date.today()
    tables = _tables(page)
    auctions, curve, curve_date = [], [], None
    for t in tables:
        rows = [_cells(r) for r in re.findall(r"<tr.*?</tr>", t, flags=re.S | re.I)]
        head = " ".join(" ".join(r) for r in rows[:2]).lower()
        if "cut off yield" in head and "tenor and name" in head:
            for c in rows[2:]:
                if len(c) < 13:
                    continue
                m = _DATE.match(c[0])
                if not m:
                    continue
                try:
                    d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                except ValueError:
                    continue
                if not (today - timedelta(days=730) <= d <= today + timedelta(days=31)):   # timedelta: safe on 29 February
                    continue
                name = c[3]
                kind = _kind(name)
                tm = _TENOR.match(c[2])
                cut, accepted, wap = _num(c[12]), _num(c[8]), _num(c[11])
                if not kind or not tm or cut is None or not 0.5 <= cut <= 30 or accepted is None or accepted < 0:
                    continue
                n, unit = int(tm.group(1)), tm.group(2).lower()
                days = n if unit.startswith("day") else n * 365
                isin = re.match(r"(BD[0-9A-Z]{10})", c[1])
                std = _num(c[13]) if len(c) > 13 and c[13] else None
                auctions.append({"d": d.isoformat(), "isin": isin.group(1) if isin else None, "name": name[:40], "kind": kind,
                                 "left": c[2][:20], "days": days, "cutoff": round(cut, 4), "accepted_cr": round(accepted, 2),
                                 "price": round(wap, 4) if wap and 50 < wap < 200 else None,
                                 "standard": round(std, 4) if std is not None and 0.5 <= std <= 30 else None})
        elif "standard tenor" in head and "cut off yield" in head:
            for c in rows[2:]:
                v = [_num(x) for x in c[:4]]
                if len(v) == 4 and all(x is not None for x in v) and 0 < v[0] <= 40 and 0.5 <= v[1] <= 30 and 0 < v[2] <= 40 and 0.5 <= v[3] <= 30:
                    curve.append({"years": v[0], "cutoff": v[1], "tenor": int(v[2]), "yield": v[3]})
    # the bond curve's date is printed just above its table, e.g. "Cut-off and Standard Tenor Yield of T-Bonds 4 Nov, 2026"
    m = re.search(r"Standard Tenor Yield of T-Bonds\s*(?:<[^>]+>\s*)*(\d{1,2}) ([A-Z][a-z]{2}),? (\d{4})", page)
    if m:
        try:
            from datetime import datetime
            curve_date = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%d %b %Y").date().isoformat()
        except ValueError:
            curve_date = None
    if len(auctions) < 3:
        raise FetchError(f"Bangladesh Bank treasury page: only {len(auctions)} auction rows could be read; the page may have changed")
    auctions.sort(key=lambda a: (a["kind"] != "bill", a["days"]))
    return {"auctions": auctions, "curve": curve, "curve_date": curve_date}


def latest(today=None):
    return parse(fetch(URL, ttl=6 * 3600, fixture="bb_treasury.html", min_interval=2), today=today)
