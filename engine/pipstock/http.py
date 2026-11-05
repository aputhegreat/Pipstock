"""Polite HTTP client: identifies itself, honours robots.txt, rate-limits per
host, retries with backoff, and caches responses on disk with a TTL.

In offline mode (PIPSTOCK_OFFLINE=1) every request is answered from
fixtures/<fixture-name>, so the whole pipeline can be tested without network."""

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

from . import load_config, path

_cfg = load_config("sources")["http"]
_last_hit = {}
_robots = {}
_fails = {}          # host -> consecutive failures in this run
MAX_BYTES = 40 * 1024 * 1024  # largest response we accept (SEC company facts are the biggest, a few MB)
DEAD_AFTER = 2       # after this many, skip the host for the rest of the run


SECRET = __import__("re").compile(r"((?:api_?key|apikey|token|key)=)[^&\s'\"]+", __import__("re").I)


def redact(text):
    """Hide API keys in anything that may end up in logs or published files."""
    return SECRET.sub(r"\1***", str(text))


class FetchError(Exception):
    def __init__(self, msg):
        super().__init__(redact(msg))


def offline():
    return os.environ.get("PIPSTOCK_OFFLINE") == "1"


def _cache_file(url):
    h = hashlib.sha1(url.encode()).hexdigest()
    d = path(_cfg["cache_dir"])
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, h)


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to https, and never carry key headers to another host."""
    KEY_HEADERS = {"x-cg-demo-api-key", "x-api-key", "authorization", "apikey"}

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise FetchError(f"{req.full_url}: redirect to non-HTTPS address refused")
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            for store in (new.headers, new.unredirected_hdrs):
                for h in [k for k in store if k.lower() in self.KEY_HEADERS]:
                    del store[h]
        return new


_OPENER = urllib.request.build_opener(_SafeRedirect)


def _allowed(url):
    """robots.txt governs crawling web pages; documented APIs we hold keys for are exempt."""
    if not _cfg.get("respect_robots", True):
        return True
    parts = urllib.parse.urlsplit(url)
    if parts.netloc in _cfg.get("api_hosts", []):
        return True
    base = f"{parts.scheme}://{parts.netloc}"
    rp = _robots.get(base)
    if rp is None:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(base + "/robots.txt")
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": _cfg["user_agent"]})
            if not base.startswith("https://"):
                raise FetchError("robots.txt over plain HTTP refused")
            with _OPENER.open(req, timeout=8) as r:
                rp.parse(r.read(512 * 1024).decode("utf-8", "replace").splitlines())
        except Exception:
            rp.allow_all = True  # no robots.txt reachable: treat as allowed
        _robots[base] = rp
    return rp.can_fetch(_cfg["user_agent"], url)


def _throttle(url, min_interval=None):
    host = urllib.parse.urlsplit(url).netloc
    gap = max(min_interval or 0, _cfg.get("host_min_interval_s", {}).get(host, 0)) or _cfg["min_interval_per_host_s"]
    wait = _last_hit.get(host, 0) + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.time()


def fetch(url, *, ttl=0, fixture=None, headers=None, min_interval=None):
    """Return response text. ttl>0 serves a cached copy younger than ttl seconds."""
    if offline():
        if not fixture:
            raise FetchError(f"offline and no fixture for {url}")
        try:
            with open(path("fixtures", fixture), encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            raise FetchError(f"offline fixture missing: {fixture}")
    if not url.startswith("https://"):
        raise FetchError(f"refusing non-HTTPS URL {url}")
    cf = _cache_file(url)
    if ttl and os.path.exists(cf) and time.time() - os.path.getmtime(cf) < ttl:
        with open(cf, encoding="utf-8") as f:
            return f.read()
    host = urllib.parse.urlsplit(url).netloc
    if _fails.get(host, 0) >= DEAD_AFTER:
        return _stale_or_fail(cf, f"{host} skipped: failed {DEAD_AFTER} times in a row this run", _stale_limit(ttl))
    if not _allowed(url):
        raise FetchError(f"robots.txt disallows {url}")
    last = None
    for attempt in range(_cfg["retries"]):
        _throttle(url, min_interval)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _ua(url), "Accept": "*/*", **(headers or {})})
            with _OPENER.open(req, timeout=_cfg["timeout_s"]) as r:
                if not r.geturl().startswith("https://"):
                    raise FetchError(f"{url} redirected to a non-HTTPS address")
                raw = r.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    raise FetchError(f"{url}: response larger than {MAX_BYTES // 2**20} MB")
                body = raw.decode(r.headers.get_content_charset() or "utf-8", "replace")
            if not _api_error(body):   # an error sent with HTTP 200 (rate limit, bad key) is never cached as data
                with open(cf, "w", encoding="utf-8") as f:
                    f.write(body)
            _fails[host] = 0
            return body
        except FetchError:
            raise
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404):
                break  # retrying will not help
        except Exception as e:  # timeouts, resets
            last = e
        time.sleep(_cfg["backoff_s"] * (2 ** attempt))
    _fails[host] = _fails.get(host, 0) + 1
    return _stale_or_fail(cf, f"{url}: {last}", _stale_limit(ttl))


def _ua(url):
    """Only SEC asks for a contact email in the User-Agent; every other site gets the site address."""
    host = urllib.parse.urlsplit(url).netloc.lower()
    return _cfg.get("user_agent_sec") or _cfg["user_agent"] if host.endswith("sec.gov") else _cfg["user_agent"]


def _api_error(body):
    """True for the JSON error replies that Twelve Data, Alpha Vantage and CoinGecko send with HTTP 200."""
    head = body.lstrip()[:1]
    if head != "{":
        return False
    try:
        js = json.loads(body)
    except ValueError:
        return False
    return isinstance(js, dict) and (js.get("status") == "error" or any(k in js for k in ("Note", "Information", "Error Message")) or
                                     (isinstance(js.get("status"), dict) and js["status"].get("error_code") not in (None, 0)))


def _stale_limit(ttl):
    """How old a cached copy may be when the source is down: twice its normal life, at least 3 hours.
    Anything older fails, so an old page is never published as today's."""
    return max(2 * (ttl or 0), 3 * 3600)


def _stale_or_fail(cf, msg, max_age=3 * 3600):
    if os.path.exists(cf) and time.time() - os.path.getmtime(cf) <= max_age:  # a recent copy beats nothing
        with open(cf, encoding="utf-8") as f:
            return f.read()
    raise FetchError(msg)


def fetch_json(url, **kw):
    text = fetch(url, **kw)
    try:
        return json.loads(text)
    except ValueError:
        # an HTML block page, rate-limit notice or cut-off body: treat as a failed fetch
        raise FetchError(f"{url}: response was not JSON ({text[:80].strip()!r})")
