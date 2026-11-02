"""Web push: encryption against the RFC 8291 test vector, the VAPID signature, and the sender
(fires once, forgets browsers that unsubscribed, never prints endpoints)."""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
os.environ["PIPSTOCK_OFFLINE"] = "1"

try:
    import cryptography  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from pipstock import webpush as w  # noqa: E402

# RFC 8291 Appendix A
RFC = {"plain": b"When I grow up, I want to be a watermelon",
       "as_priv": "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw",
       "ua_pub": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
       "ua_priv": "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
       "auth": "BTBZMqHH6r4Tts7J_aSIgg", "salt": "DGv6ra1nlYgDCS1FRnbzlw",
       "body": "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"}


def decrypt(body, ua_priv, auth):
    """The browser's side of RFC 8291, to check messages made with a random key and salt."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, idlen = body[:16], body[20]
    as_pub = body[21:21 + idlen]
    ua_pub = w._raw_pub(ua_priv.public_key())
    shared = ua_priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
    ikm = w._hmac(w._hmac(auth, shared), b"WebPush: info\x00" + ua_pub + as_pub + b"\x01")
    prk = w._hmac(salt, ikm)
    out = AESGCM(w._hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]).decrypt(w._hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12], body[21 + idlen:], None)
    assert out.endswith(b"\x02")
    return out[:-1]


def key(d):
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.derive_private_key(int.from_bytes(w.b64u_dec(d), "big"), ec.SECP256R1())


@unittest.skipUnless(HAVE, "cryptography is not installed")
class Crypto(unittest.TestCase):
    def test_rfc8291_vector(self):
        body = w.encrypt(RFC["plain"], RFC["ua_pub"], RFC["auth"], _sender_key=key(RFC["as_priv"]), _salt=w.b64u_dec(RFC["salt"]))
        self.assertEqual(w.b64u(body), RFC["body"])

    def test_round_trip_and_limits(self):
        msg = json.dumps({"title": "Pipstock অ্যালার্ট", "body": "GP ৳251"}, ensure_ascii=False).encode()
        body = w.encrypt(msg, RFC["ua_pub"], RFC["auth"])
        self.assertEqual(decrypt(body, key(RFC["ua_priv"]), w.b64u_dec(RFC["auth"])), msg)
        self.assertNotEqual(w.encrypt(msg, RFC["ua_pub"], RFC["auth"]), body)  # fresh key and salt every time
        with self.assertRaises(ValueError):
            w.encrypt(b"x" * 4000, RFC["ua_pub"], RFC["auth"])
        with self.assertRaises(ValueError):
            w.encrypt(b"x", "AAAA", RFC["auth"])

    def test_vapid_signature(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        k = ec.generate_private_key(ec.SECP256R1())
        d = w.b64u(k.private_numbers().private_value.to_bytes(32, "big"))
        pub = w.b64u(w._raw_pub(k.public_key()))
        h = w.vapid_header("https://fcm.googleapis.com/fcm/send/abc", w.vapid_private(d), pub, now=1000)
        t = h.split("t=")[1].split(",")[0]
        head, claims, sig = t.split(".")
        self.assertEqual(json.loads(w.b64u_dec(claims)), {"aud": "https://fcm.googleapis.com", "exp": 1000 + 12 * 3600, "sub": w.SUBJECT})
        raw = w.b64u_dec(sig)
        k.public_key().verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                              f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
        self.assertTrue(h.endswith("k=" + pub))

    def test_notification(self):
        n = w.notification([f"m{i}" for i in range(8)], "bn")
        self.assertEqual(n["title"], "Pipstock অ্যালার্ট (8)")
        self.assertIn("+2 আরও", n["body"])
        self.assertEqual(n["url"], "#alerts")


class FakeKV:
    def __init__(self, data):
        self.d = dict(data)

    def keys(self, prefix):
        return [k for k in self.d if k.startswith(prefix)]

    def get(self, k):
        return self.d.get(k)

    def put(self, k, v, ttl=None):
        self.d[k] = v

    def delete(self, k):
        self.d.pop(k, None)


@unittest.skipUnless(HAVE, "cryptography is not installed")
class Sender(unittest.TestCase):
    def test_run(self):
        import push_send
        sub = lambda n: {"endpoint": f"https://fcm.googleapis.com/fcm/send/{n}", "keys": {"p256dh": RFC["ua_pub"], "auth": RFC["auth"]}}
        kv = FakeKV({"push:vapid": json.dumps({"pub": "x", "d": RFC["as_priv"]}),
                     "push:s:a": json.dumps({"sub": sub("a"), "rules": [{"sym": "GP", "above": 250}], "lang": "bn"}),
                     "push:s:b": json.dumps({"sub": sub("b"), "rules": [{"sym": "GP", "below": 100}]}),
                     "push:s:c": json.dumps({"sub": sub("gone"), "rules": [{"sym": "GP", "move": 5}]}),
                     "push:s:d": "not json"})
        sent = []

        def send(s, msg, k, pub):
            sent.append((s["endpoint"], msg))
            return 410 if s["endpoint"].endswith("gone") else 201
        data = {"dse": {"companies": {"GP": {"price": 251.0, "change_pct": 6.2}}}, "analysis": {}, "us": {}, "stories": [], "track": []}
        now = datetime(2026, 11, 2, 6, tzinfo=timezone.utc)
        out = io.StringIO()
        with redirect_stdout(out):
            st = push_send.run(kv, send=send, now=now, data=data)
        self.assertEqual((st["subscriptions"], st["sent"], st["gone"], st["fired"]), (4, 1, 1, 2))
        self.assertEqual(sent[0][1]["title"], "Pipstock অ্যালার্ট")
        self.assertIn("GP is at Tk 251.00", sent[0][1]["body"])
        self.assertNotIn("push:s:c", kv.d)        # unsubscribed browser removed
        self.assertIn("push:seen:a", kv.d)
        sent.clear()
        st2 = push_send.run(kv, send=send, now=now, data=data)
        self.assertEqual((st2["sent"], sent), (0, []))  # not sent twice on the same day
        self.assertNotIn("fcm.googleapis.com", out.getvalue() + json.dumps(st) + json.dumps(st2))

    def test_no_key_yet(self):
        import push_send
        self.assertIn("note", push_send.run(FakeKV({"push:s:a": "{}"})))


if __name__ == "__main__":
    unittest.main()
