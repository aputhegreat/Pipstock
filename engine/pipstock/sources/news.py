"""News collector: RSS/Atom feeds plus the DSE disclosure page.
Keeps only headline, link, time, source and the feed's own short summary
(stripped of HTML and cut to 300 characters). Article text is never copied."""

import html
import json
import xml.parsers.expat
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

from .. import load_config
from ..http import fetch, FetchError

CFG = load_config("sources")["news"]
TAG = re.compile(r"<[^>]+>")
WS = re.compile(r"\s+")


CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean(s, n=300):
    """Plain text only: decode entities first, then strip tags (twice, for double-encoded
    input), drop control characters, and neutralise any remaining angle brackets."""
    s = html.unescape(s or "")
    s = TAG.sub(" ", s)
    s = TAG.sub(" ", html.unescape(s))
    s = CTRL.sub("", s).replace("<", "‹").replace(">", "›")
    s = WS.sub(" ", s).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def _when(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return int(d.timestamp())


def safe_link(u):
    """Only plain web links; anything else (javascript:, data:, file:) is dropped."""
    u = (u or "").strip()
    return u if re.match(r"^https?://[^\s<>\"']+$", u) else ""


class _DTD(Exception):
    pass


def _has_dtd(xml_text):
    """Ask the XML parser itself (so any encoding and position is covered) whether the
    document declares a DOCTYPE or entities."""
    p = xml.parsers.expat.ParserCreate()

    def stop(*_a):
        raise _DTD()
    p.StartDoctypeDeclHandler = stop
    p.EntityDeclHandler = stop
    try:
        p.Parse(xml_text.encode("utf-8") if isinstance(xml_text, str) else (xml_text or b""), True)
    except _DTD:
        return True
    except xml.parsers.expat.ExpatError:
        return False  # malformed: ElementTree will reject it too
    return False


def parse_feed(xml_text, feed):
    items = []
    if _has_dtd(xml_text):
        return items  # no feed needs a DTD; refusing it blocks entity-expansion attacks
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return items
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for it in root.iter("item"):
        items.append({"title": clean(it.findtext("title"), 220), "link": (it.findtext("link") or "").strip(),
                      "ts": _when(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")),
                      "summary": clean(it.findtext("description"))})
    for it in root.iter("{http://www.w3.org/2005/Atom}entry"):
        link = it.find("a:link", ns)
        items.append({"title": clean(it.findtext("a:title", namespaces=ns), 220),
                      "link": link.get("href") if link is not None else "",
                      "ts": _when(it.findtext("a:updated", namespaces=ns) or it.findtext("a:published", namespaces=ns)),
                      "summary": clean(it.findtext("a:summary", namespaces=ns))})
    for x in items:
        x["link"] = safe_link(x["link"])
    for x in items:
        x.update({"source": feed["name"], "source_id": feed["id"], "weight": feed["weight"], "lang": feed["lang"], "markets": feed["markets"]})
    return [x for x in items if x["title"] and x["link"]]


class _DseNews(HTMLParser):
    """DSE news archive: table rows of Trading Code / News Title / News / Post Date."""

    def __init__(self):
        super().__init__()
        self.cells, self.cur, self.rows, self.in_td = [], "", [], False

    def handle_starttag(self, tag, a):
        if tag in ("td", "th"):
            self.in_td, self.cur = True, ""

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.in_td:
            self.cells.append(WS.sub(" ", self.cur).strip())
            self.in_td = False
        if tag == "tr" and self.cells:
            self.rows.append(self.cells)
            self.cells = []

    def handle_data(self, d):
        if self.in_td:
            self.cur += d


def parse_dse_news(text, feed):
    p = _DseNews()
    p.feed(text)
    out, rec = [], {}
    for r in p.rows:
        if len(r) < 2:
            continue
        k, v = r[0].rstrip(":").lower(), r[1]
        if k.startswith("trading code"):
            if rec.get("title"):
                out.append(rec)
            rec = {"code": v.upper()}
        elif k.startswith("news title"):
            rec["title"] = clean(v, 220)
        elif k == "news":
            rec["summary"] = clean(v)
        elif k.startswith("post date"):
            try:
                rec["ts"] = int(datetime.strptime(v[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
            except ValueError:
                rec["ts"] = None
    if rec.get("title"):
        out.append(rec)
    for x in out:
        x.update({"link": feed["url"], "source": feed["name"], "source_id": feed["id"], "weight": feed["weight"],
                  "lang": "en", "markets": ["dse"], "disclosure": True})
    return out


def _iso_ts(v):
    v = str(v or "")[:25]
    for fmt, n in (("%Y-%m-%dT%H:%M:%S", 19), ("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d", 10)):
        try:
            # DSE times are Dhaka local time (UTC+6) unless they say otherwise
            dt = datetime.strptime(v[:n], fmt)
            tz = timezone.utc if v[n:n + 1] == "Z" else timezone(timedelta(hours=6))
            return int(dt.replace(tzinfo=tz).timestamp())
        except ValueError:
            continue
    return None


def parse_dse_news_json(text, feed):
    """DSE news feed on dse.com.bd: {"rows": [{"code", "summary", "body", "filedAt", "type"}, ...]}."""
    try:
        d = json.loads(text)
    except ValueError:
        raise FetchError(f"{feed['url']}: response was not JSON")
    rows = d.get("rows") if isinstance(d, dict) else None
    if not isinstance(rows, list):
        raise FetchError(f"{feed['url']}: unexpected shape")
    out = []
    for r in rows[:300]:
        if not isinstance(r, dict) or not r.get("summary"):
            continue
        code = clean(str(r.get("code") or ""), 20).upper()
        rec = {"code": code, "title": clean(str(r["summary"]), 220), "summary": clean(str(r.get("body") or "")),
               "ts": _iso_ts(r.get("filedAt")), "link": "https://dse.com.bd/company/" + quote(code) if code else "https://dse.com.bd/",
               "source": feed["name"], "source_id": feed["id"], "weight": feed["weight"], "lang": "en", "markets": ["dse"], "disclosure": True}
        if r.get("type"):
            rec["dse_type"] = clean(str(r["type"]), 40)
        out.append(rec)
    return out


def collect():
    """Fetch every enabled feed. Returns (items, per-feed status)."""
    items, status = [], {}
    for feed in CFG["feeds"]:
        if feed.get("enabled") is False:
            status[feed["id"]] = {"ok": False, "error": "disabled: " + feed.get("note", "")}
            continue
        try:
            kind = feed.get("type")
            fixture = {"html_dse_news": "dse_news.html", "json_dse_news": "dse_news.json"}.get(kind, f"news_{feed['id']}.xml")
            text = fetch(feed["url"], ttl=600, fixture=fixture)
            got = (parse_dse_news(text, feed) if kind == "html_dse_news" else
                   parse_dse_news_json(text, feed) if kind == "json_dse_news" else parse_feed(text, feed))
            items.extend(got)
            status[feed["id"]] = {"ok": True, "items": len(got)}
            stamps = [x["ts"] for x in got if x.get("ts")]
            if stamps:
                status[feed["id"]]["newest"] = datetime.fromtimestamp(max(stamps), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        except (FetchError, FileNotFoundError) as e:
            status[feed["id"]] = {"ok": False, "error": str(e)[:160]}
    return items, status
