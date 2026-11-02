"""Send web push alerts after a data update (run by the pipstock-site workflow, from engine/).

Reads the browser subscriptions and the VAPID key from Cloudflare KV through the Cloudflare API,
checks each subscription's alert rules against the fresh output with the same code as the
Telegram alerts, and sends one encrypted notification per browser whose alerts fired.

Environment: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, PUSH_KV_NS (the namespace id).
Prints only counts: no endpoint, key or rule is ever printed."""

import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipstock import alerts, schema, store, webpush  # noqa: E402
from pipstock.timeutil import to_dhaka, utcnow  # noqa: E402

KEEP_DAYS = 30
MAX_SUBS = 5000


class KV:
    """The few Workers KV calls this needs, through the Cloudflare REST API."""

    def __init__(self, token, account, ns, opener=None):
        self.base = f"https://api.cloudflare.com/client/v4/accounts/{account}/storage/kv/namespaces/{ns}"
        self.token, self.open = token, opener or urllib.request.urlopen

    def _call(self, method, path, data=None, raw=False):
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Authorization": "Bearer " + self.token, "Content-Type": "text/plain"})
        try:
            with self.open(req, timeout=30) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404 and raw:
                return None
            raise RuntimeError(f"Cloudflare KV {method} failed: HTTP {e.code}") from None
        return body if raw else json.loads(body)

    def keys(self, prefix):
        out, cursor = [], ""
        while True:
            d = self._call("GET", "/keys?" + urllib.parse.urlencode({"prefix": prefix, "limit": 1000, **({"cursor": cursor} if cursor else {})}))
            out += [k["name"] for k in d.get("result") or []]
            cursor = (d.get("result_info") or {}).get("cursor") or ""
            if not cursor:
                return out

    def get(self, key):
        b = self._call("GET", "/values/" + urllib.parse.quote(key, safe=""), raw=True)
        return None if b is None else b.decode("utf-8")

    def put(self, key, value, ttl=None):
        q = f"?expiration_ttl={int(ttl)}" if ttl else ""
        self._call("PUT", "/values/" + urllib.parse.quote(key, safe="") + q, data=value.encode("utf-8"))

    def delete(self, key):
        self._call("DELETE", "/values/" + urllib.parse.quote(key, safe=""), raw=True)


def _json(text):
    try:
        v = json.loads(text or "null")
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def run(kv, send=webpush.send, now=None, data=None):
    """Returns counts. `data` (dse, analysis, us, stories, track) is for tests; otherwise read from output/."""
    st = {"subscriptions": 0, "fired": 0, "sent": 0, "gone": 0, "failed": 0}
    vap = _json(kv.get("push:vapid"))
    if not vap or not vap.get("d") or not vap.get("pub"):
        st["note"] = "no VAPID key yet (made when the first browser asks for it)"
        return st
    key = webpush.vapid_private(vap["d"])
    names = kv.keys("push:s:")[:MAX_SUBS]   # a flood of fake subscriptions cannot stall the deploy
    st["subscriptions"] = len(names)
    if not names:
        return st
    if data is None:
        data = {"dse": store.read("dse", {}), "analysis": store.read("analysis", {}), "us": store.read("us", {}),
                "stories": schema.as_dict(store.read("news", {})).get("stories"),
                "track": schema.as_dict(store.read("track_record", {})).get("signals")}
    q = alerts.quotes(data["dse"], data["analysis"], data["us"])
    now = now or utcnow()
    today = to_dhaka(now).date().isoformat()
    oldest = alerts._days_ago(today, KEEP_DAYS)
    for name in names:
        rec = _json(kv.get(name))
        if not isinstance(rec, dict) or not isinstance(rec.get("sub"), dict):
            continue
        rules = alerts.clean_rules(rec.get("rules"))
        if not rules:
            continue
        sid = name[len("push:s:"):]
        seen = {k: v for k, v in (_json(kv.get("push:seen:" + sid)) or {}).items() if isinstance(v, str) and v >= oldest}
        msgs, keys = alerts.evaluate(rules, q, data["stories"], today, seen, now.timestamp(), signals=data["track"])
        if not msgs:
            continue
        st["fired"] += len(msgs)
        try:
            code = send(rec["sub"], webpush.notification(msgs, rec.get("lang") or "en"), key, vap["pub"])
        except Exception:
            st["failed"] += 1
            continue
        if code in (404, 410):   # the browser has unsubscribed or the subscription expired
            kv.delete(name)
            kv.delete("push:seen:" + sid)
            st["gone"] += 1
        elif 200 <= code < 300:
            st["sent"] += 1
            seen.update({k: today for k in keys})
            kv.put("push:seen:" + sid, json.dumps(seen), ttl=60 * 86400)
        else:
            st["failed"] += 1
    return st


def sub_id(endpoint):
    """Same id the Pages Function uses (sha256 of the endpoint)."""
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()


def main():
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    ns = os.environ.get("PUSH_KV_NS", "").strip()
    if not (token and account and ns):
        print("push: not set up (needs the Cloudflare token, account and KV namespace); nothing sent")
        return 0
    st = run(KV(token, account, ns))
    print("push: " + json.dumps(st))
    return 0


if __name__ == "__main__":
    sys.exit(main())

