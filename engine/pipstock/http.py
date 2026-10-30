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


class FetchError(Exception):
    pass


def offline():
    return os.environ.get("PIPSTOCK_OFFLINE") == "1"


def _cache_file(url):
    h = hashlib.sha1(url.encode()).hexdigest()
    d = path(_cfg["cache_dir"])
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, h)


def _allowed(url):
    if not _cfg.get("respect_robots", True):
        return True
    parts = urllib.parse.urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    rp = _robots.get(base)
    if rp is None:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(base + "/robots.txt")
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": _cfg["user_agent"]})
            with urllib.request.urlopen(req, timeout=_cfg["timeout_s"]) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except Exception:
            rp.allow_all = True  # no robots.txt reachable: treat as allowed
        _robots[base] = rp
    return rp.can_fetch(_cfg["user_agent"], url)


def _throttle(url, min_interval=None):
    host = urllib.parse.urlsplit(url).netloc
    gap = min_interval or _cfg["min_interval_per_host_s"]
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
    cf = _cache_file(url)
    if ttl and os.path.exists(cf) and time.time() - os.path.getmtime(cf) < ttl:
        with open(cf, encoding="utf-8") as f:
            return f.read()
    if not _allowed(url):
        raise FetchError(f"robots.txt disallows {url}")
    last = None
    for attempt in range(_cfg["retries"]):
        _throttle(url, min_interval)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _cfg["user_agent"], "Accept": "*/*", **(headers or {})})
            with urllib.request.urlopen(req, timeout=_cfg["timeout_s"]) as r:
                body = r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
            with open(cf, "w", encoding="utf-8") as f:
                f.write(body)
            return body
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404):
                break  # retrying will not help
        except Exception as e:  # timeouts, resets
            last = e
        time.sleep(_cfg["backoff_s"] * (2 ** attempt))
    if os.path.exists(cf):  # stale cache beats nothing; caller marks it stale
        with open(cf, encoding="utf-8") as f:
            return f.read()
    raise FetchError(f"{url}: {last}")


def fetch_json(url, **kw):
    text = fetch(url, **kw)
    try:
        return json.loads(text)
    except ValueError:
        # an HTML block page, rate-limit notice or cut-off body: treat as a failed fetch
        raise FetchError(f"{url}: response was not JSON ({text[:80].strip()!r})")
