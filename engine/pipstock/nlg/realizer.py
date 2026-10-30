"""Sentence building blocks for the report writer.

Wording varies from day to day and instrument to instrument, but the choice
is deterministic: the same inputs always give the same text (seeded by date
and subject), so reports can be reproduced and audited."""

import hashlib


class Voice:
    def __init__(self, *seed_parts):
        self.seed = "|".join(str(p) for p in seed_parts)
        self.n = 0

    def pick(self, options):
        """Choose one option; each call in a report moves to a fresh choice."""
        self.n += 1
        h = int(hashlib.md5(f"{self.seed}#{self.n}".encode()).hexdigest(), 16)
        return options[h % len(options)]


def num(x, dec=2):
    if x is None:
        return "—"
    return f"{x:,.{dec}f}"


def signed(x, dec=2, unit="%"):
    if x is None:
        return "—"
    return f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):,.{dec}f}{unit}"


def bp(x):
    """Change in a yield, in basis points."""
    return f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x * 100):.0f} bp"


def join_en(items):
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def join_bn(items):
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " ও " + items[-1]


def cap(s):
    return s[:1].upper() + s[1:] if s else s


def hedge_en(conf):
    return "is likely to" if conf >= 0.7 else "could" if conf >= 0.5 else "may"


def hedge_bn(conf):
    return "সম্ভবত" if conf >= 0.7 else "হয়তো" if conf >= 0.5 else "কিছুটা সম্ভাবনা আছে যে"


def zone_txt(z, dec):
    if z is None:
        return "—"
    lo, hi = z["lo"], z["hi"]
    return num((lo + hi) / 2, dec) if abs(hi - lo) < 10 ** -dec * 2 else f"{num(lo, dec)}–{num(hi, dec)}"


def art(word):
    """English indefinite article."""
    return ("an " if word[:1].lower() in "aeiou" else "a ") + word


def times(n):
    return {1: "once", 2: "twice"}.get(n, f"{n} times")


def ordinal(n):
    n = int(round(n))
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"
