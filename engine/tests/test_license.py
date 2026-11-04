"""Premium activation codes: a code signed with the private key checks out with the public key; a
changed payload, a code from another key, an expired code and bad input are refused. Uses a
throwaway key made for the test, never the real one."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import license as lic  # noqa: E402


def keypair():
    with tempfile.TemporaryDirectory() as d:
        k = os.path.join(d, "k.pem")
        subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", k], check=True, capture_output=True)
        priv = subprocess.run(["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", k, "-outform", "DER"], check=True, capture_output=True).stdout
        pub = subprocess.run(["openssl", "ec", "-in", k, "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
    return base64.b64encode(priv).decode(), base64.b64encode(pub).decode()


class Codes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.priv, cls.pub = keypair()
        cls.priv2, cls.pub2 = keypair()

    def test_round_trip_and_lengths(self):
        now = 1793750400
        for plan, days in (("month", 31), ("year", 366), ("student", 366)):
            code = lic.issue(plan, key=self.priv, now=now)
            p = lic.check(code, self.pub, now=now + 60)
            self.assertEqual((p["p"], p["exp"] - p["iat"]), (plan, days * 86400))
            self.assertRegex(code, r"^PS1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{86}$")   # 64-byte raw signature
        self.assertEqual(lic.check(lic.issue("month", days=3, key=self.priv, now=now), self.pub, now=now)["exp"], now + 3 * 86400)

    def test_refused(self):
        now = 1793750400
        code = lic.issue("month", key=self.priv, now=now)
        head, body, sig = code.split(".")
        forged = json.loads(lic.unb64u(body))
        forged["exp"] += 365 * 86400
        bad = [head + "." + lic.b64u(json.dumps(forged, separators=(",", ":")).encode()) + "." + sig,   # longer, same signature
               lic.issue("month", key=self.priv2, now=now),                                             # another key
               "PS2." + body + "." + sig, "PS1." + body, "junk", "PS1." + body + "." + sig[:-4]]
        for c in bad:
            with self.assertRaises(ValueError, msg=c[:20]):
                lic.check(c, self.pub, now=now)
        with self.assertRaises(ValueError):
            lic.check(code, self.pub, now=now + 32 * 86400)   # expired

    def test_der_conversion(self):
        raw = bytes([0x80] + [1] * 31) + bytes([0] * 5 + [7] * 27)
        self.assertEqual(lic.der_to_raw(lic.raw_to_der(raw)), raw)

    def test_needs_the_secret_and_sane_input(self):
        with self.assertRaises(SystemExit):
            lic.issue("year", key="")
        with self.assertRaises(SystemExit):
            lic.issue("lifetime", key=self.priv)
        with self.assertRaises(SystemExit):
            lic.issue("year", days=5000, key=self.priv)


if __name__ == "__main__":
    unittest.main()
