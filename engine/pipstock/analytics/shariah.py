"""A transparent Shariah screen from public DSE data (rules in config/shariah.json).

1. Business activity: conventional banks, insurers, finance/leasing companies and mutual
   funds earn or hold interest and are excluded, as are listed tobacco makers. Islamic banks,
   Takaful insurers and Islamic funds pass this step.
2. Debt: short- plus long-term loans from the DSE company page against market value must stay
   under 33% (AAOIFI and S&P Shariah indices use the same limit). Islamic financial
   institutions skip this test because deposits are not borrowing.

The interest-income and cash/receivables tests used by commercial screens need full
financial statements, which DSE pages do not give; the result says what was checked.
Result: {"s": "pass" | "fail" | "unknown", "r": [reason codes], "d": debt % or None,
"b": "avg" | "now" (which market value the debt was measured against)}."""

from .. import load_config, schema

RULES = load_config("shariah")


def is_islamic(code, name):
    n = (name or "").lower()
    return code in RULES["islamic_codes"] or any(w in n for w in RULES["islamic_name_words"])


def screen(code, name, sector, capital, market_cap, rules=RULES, avg_market_cap=None):
    """avg_market_cap (about a year of closes times today's shares) is used when given, as S&P
    uses an average; otherwise today's market value."""
    code = str(code or "").upper()
    if code in rules.get("suspended_codes", {}):
        return {"s": "unknown", "r": [rules["suspended_codes"][code]], "d": None}
    if code in rules["exclude_codes"]:
        return {"s": "fail", "r": [rules["exclude_codes"][code]], "d": None}
    islamic = code in rules["islamic_codes"] or any(w in (name or "").lower() for w in rules["islamic_name_words"])
    if sector in rules["exclude_sectors"]:
        if not islamic:
            return {"s": "fail", "r": [rules["exclude_sectors"][sector]], "d": None}
        return {"s": "pass", "r": ["islamic_fin"], "d": None}
    if code in rules.get("review_codes", {}):
        return {"s": "unknown", "r": [rules["review_codes"][code]], "d": None}
    cap = schema.as_dict(capital)
    loans = [schema.num(cap.get("loan_short_mn")), schema.num(cap.get("loan_long_mn"))]
    avg = schema.pos(avg_market_cap)
    mcap = avg or schema.pos(market_cap)
    if all(v is None for v in loans) or not mcap:
        return {"s": "unknown", "r": ["business_ok", "debt_unknown"], "d": None}
    debt = sum(max(v or 0.0, 0.0) for v in loans) * 1e6
    pct = round(100 * debt / mcap, 1)
    ok = pct <= rules["debt_max_pct"]
    return {"s": "pass" if ok else "fail", "r": ["business_ok", "debt_ok" if ok else "debt_high"], "d": pct, "b": "avg" if avg else "now"}
