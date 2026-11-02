"""Web Push sender: the browser notifications behind the Alerts page's "Notify me on this device".

Messages are encrypted for the one browser that subscribed (RFC 8291, aes128gcm) and signed with
the site's VAPID key (RFC 8292), so the push service in between (Google, Mozilla, Apple,
Microsoft) can neither read nor forge them. Needs the `cryptography` package; the rest of the
engine does not, so it is imported only here.

The subscriptions and the VAPID private key live in Cloudflare KV (written by the Pages Function
functions/api/push); tools/push_send.py reads them through the Cloudflare API after each data
update and calls send() for each browser whose alerts fired."""

import base64
import json
import os
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request

SUBJECT = "https://pipstock.pages.dev"   # who to contact about these pushes (RFC 8292 "sub")
RECORD_SIZE = 4096
# the browser vendors' push services; the same list as the Pages Function that stores subscriptions
PUSH_HOST = re.compile(r"^(fcm\.googleapis\.com|android\.googleapis\.com|updates\.push\.services\.mozilla\.com|[a-z0-9-]+\.push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9.-]+\.notify\.windows\.com)$")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A push service never redirects; following one could send the message somewhere else."""

    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def endpoint_ok(endpoint):
    u = urllib.parse.urlsplit(str(endpoint))
    return u.scheme == "https" and not u.port and not u.username and bool(PUSH_HOST.match(u.hostname or ""))


def b64u_dec(s):
    s = str(s)
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _crypto():
    from cryptography.hazmat.primitives import hashes, hmac, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return hashes, hmac, serialization, ec, decode_dss_signature, AESGCM


def _hmac(key, data):
    hashes, hmac = _crypto()[:2]
    h = hmac.HMAC(key, hashes.SHA256())
    h.update(data)
    return h.finalize()


def _raw_pub(pub):
    serialization = _crypto()[2]
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def encrypt(payload, p256dh, auth, _sender_key=None, _salt=None):
    """aes128gcm body for one browser (RFC 8291 section 3 and RFC 8188). _sender_key/_salt are for tests."""
    ec, AESGCM = _crypto()[3], _crypto()[5]
    ua_pub = b64u_dec(p256dh)
    secret = b64u_dec(auth)
    if len(ua_pub) != 65 or ua_pub[0] != 4 or len(secret) != 16:
        raise ValueError("bad subscription keys")
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
    as_priv = _sender_key or ec.generate_private_key(ec.SECP256R1())
    as_pub = _raw_pub(as_priv.public_key())
    shared = as_priv.exchange(ec.ECDH(), ua_key)
    ikm = _hmac(_hmac(secret, shared), b"WebPush: info\x00" + ua_pub + as_pub + b"\x01")
    salt = _salt or os.urandom(16)
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    data = payload if isinstance(payload, bytes) else payload.encode("utf-8")
    if len(data) > RECORD_SIZE - 16 - 1 - 86:
        raise ValueError("message too long for one push")
    body = AESGCM(cek).encrypt(nonce, data + b"\x02", None)   # \x02: the last (and only) record, no padding
    return salt + struct.pack(">I", RECORD_SIZE) + bytes([len(as_pub)]) + as_pub + body


def vapid_private(d):
    """The private key from the 'd' of the JWK the Pages Function stored."""
    ec = _crypto()[3]
    return ec.derive_private_key(int.from_bytes(b64u_dec(d), "big"), ec.SECP256R1())


def vapid_header(endpoint, key, pub_b64u, now=None, ttl_s=12 * 3600):
    """Authorization header value: 'vapid t=<ES256 JWT>, k=<public key>'."""
    hashes, _, _, ec, decode_dss_signature, _ = _crypto()
    u = urllib.parse.urlsplit(endpoint)
    claims = {"aud": f"{u.scheme}://{u.netloc}", "exp": int((now or time.time()) + ttl_s), "sub": SUBJECT}
    signing = (b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode()) + "." +
               b64u(json.dumps(claims, separators=(",", ":")).encode()))
    r, s = decode_dss_signature(key.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={signing}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={pub_b64u}"


def send(sub, message, key, pub_b64u, ttl=86400, opener=None):
    """POST one encrypted message. Returns the HTTP status; 404 and 410 mean the browser unsubscribed.
    Errors never include the endpoint (it works like a password for that browser)."""
    endpoint = sub["endpoint"]
    if not endpoint_ok(endpoint):
        raise ValueError("bad endpoint")
    body = encrypt(json.dumps(message, ensure_ascii=False), sub["keys"]["p256dh"], sub["keys"]["auth"])
    req = urllib.request.Request(endpoint, data=body, method="POST", headers={
        "TTL": str(ttl), "Urgency": "normal", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
        "Authorization": vapid_header(endpoint, key, pub_b64u)})
    try:
        with (opener or _OPENER.open)(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:  # network trouble: say what kind, not where
        raise RuntimeError(f"push service unreachable ({type(e).__name__})") from None


def notification(msgs, lang="en"):
    """One notification for the alerts that fired in this run."""
    title = "Pipstock অ্যালার্ট" if lang == "bn" else "Pipstock alerts"
    if len(msgs) > 1:
        title += f" ({len(msgs)})"
    body = "\n".join("• " + m for m in msgs[:6])
    if len(msgs) > 6:
        body += f"\n+{len(msgs) - 6} " + ("আরও" if lang == "bn" else "more")
    return {"title": title, "body": body[:1200], "url": "#alerts", "tag": "pipstock-alerts", "lang": lang}
