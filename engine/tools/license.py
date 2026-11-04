"""Premium activation codes, signed so the site can check them without a server.

A code is  PS1.<payload>.<signature>  (base64url). The payload says which plan and until when:
{"p": "year", "iat": 1793750400, "exp": 1825372800, "id": "3f9c1a2b"}. The signature is ECDSA P-256
with SHA-256, in the raw r||s form that the browser's WebCrypto checks. The site holds only the
public key (LIC.pub in prototype/index.html), so nobody can make a code without the private key.

The private key lives only in the GitHub secret PIPSTOCK_LICENSE_KEY (one line: base64 of the
PKCS#8 DER key). The "Premium code" workflow runs this script after the owner has checked a payment.

  python3 engine/tools/license.py issue --plan year [--days 30]     prints a code
  python3 engine/tools/license.py check CODE --pub BASE64_SPKI        prints the payload or fails
"""

import argparse
import base64
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time

DAYS = {"month": 31, "year": 366, "student": 366}
MAX_DAYS = 800


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _der_len(b, i):
    n = b[i]
    if n < 0x80:
        return n, i + 1
    k = n & 0x7F
    return int.from_bytes(b[i + 1:i + 1 + k], "big"), i + 1 + k


def der_to_raw(sig):
    """ECDSA signature: DER SEQUENCE{INTEGER r, INTEGER s} -> 64 bytes r||s."""
    if sig[0] != 0x30:
        raise ValueError("not a DER signature")
    _, i = _der_len(sig, 1)
    out = b""
    for _ in range(2):
        if sig[i] != 0x02:
            raise ValueError("not a DER integer")
        n, i = _der_len(sig, i + 1)
        v = sig[i:i + n].lstrip(b"\x00")
        if len(v) > 32:
            raise ValueError("integer too long for P-256")
        out += v.rjust(32, b"\x00")
        i += n
    return out


def raw_to_der(raw):
    def integer(v):
        v = v.lstrip(b"\x00") or b"\x00"
        if v[0] & 0x80:
            v = b"\x00" + v
        return b"\x02" + bytes([len(v)]) + v
    body = integer(raw[:32]) + integer(raw[32:])
    return b"\x30" + bytes([len(body)]) + body


def _key_file(b64_der, tmp, private):
    """Write the base64 DER key as PEM for openssl; private keys only to a 0600 file."""
    der = base64.b64decode("".join(b64_der.split()))
    kind = "PRIVATE KEY" if private else "PUBLIC KEY"   # PKCS#8 private key, SubjectPublicKeyInfo public key
    path = os.path.join(tmp, "k.pem")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(f"-----BEGIN {kind}-----\n" + base64.encodebytes(der).decode() + f"-----END {kind}-----\n")
    return path


def issue(plan, days=None, key=None, now=None):
    key = key if key is not None else os.environ.get("PIPSTOCK_LICENSE_KEY", "")
    if not key.strip():
        raise SystemExit("The secret PIPSTOCK_LICENSE_KEY is not set. Add it under Settings > Secrets and variables > Actions.")
    if plan not in DAYS:
        raise SystemExit(f"plan must be one of {', '.join(DAYS)}")
    d = DAYS[plan] if not days else int(days)
    if not 1 <= d <= MAX_DAYS:
        raise SystemExit(f"days must be between 1 and {MAX_DAYS}")
    now = int(now if now is not None else time.time())
    payload = json.dumps({"p": plan, "iat": now, "exp": now + d * 86400, "id": secrets.token_hex(4)}, separators=(",", ":")).encode()
    body = b64u(payload)
    with tempfile.TemporaryDirectory() as tmp:
        kf = _key_file(key, tmp, private=True)
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", kf], input=("PS1." + body).encode(),
                             capture_output=True, check=True).stdout
    return "PS1." + body + "." + b64u(der_to_raw(sig))


def check(code, pub, now=None):
    parts = code.strip().split(".")
    if len(parts) != 3 or parts[0] != "PS1":
        raise ValueError("not a Pipstock code")
    raw = unb64u(parts[2])
    if len(raw) != 64:
        raise ValueError("bad signature length")
    with tempfile.TemporaryDirectory() as tmp:
        kf = _key_file(pub, tmp, private=False)
        sf = os.path.join(tmp, "s.der")
        with open(sf, "wb") as f:
            f.write(raw_to_der(raw))
        r = subprocess.run(["openssl", "dgst", "-sha256", "-verify", kf, "-signature", sf],
                           input=(parts[0] + "." + parts[1]).encode(), capture_output=True)
    if r.returncode != 0:
        raise ValueError("signature does not match")
    p = json.loads(unb64u(parts[1]))
    if p.get("exp", 0) <= (now if now is not None else time.time()):
        raise ValueError("expired")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("issue")
    a.add_argument("--plan", required=True, choices=sorted(DAYS))
    a.add_argument("--days", type=int, default=None)
    c = sub.add_parser("check")
    c.add_argument("code")
    c.add_argument("--pub", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "issue":
        print(issue(args.plan, args.days))
    else:
        try:
            print(json.dumps(check(args.code, args.pub)))
        except ValueError as e:
            print("invalid:", e, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
