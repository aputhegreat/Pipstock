"""DSE company analytics: valuation against sector peers, dividend maths in
taka, liquidity, red flags and a 0-100 quality score with its parts."""

import statistics

from .. import load_config

RL = load_config("rules")["dse"]
SET = load_config("universe")["dse_settings"]


def dividend_taka(pct_cash, face_value=None):
    """DSE quotes dividends as % of face value. 15% on ৳10 = ৳1.50 per share."""
    return round((face_value or SET["face_value"]) * pct_cash / 100, 2)


def after_tax_yield(div_taka, price, has_tin=True):
    if not price:
        return None
    tax = SET["dividend_tax_with_tin"] if has_tin else SET["dividend_tax_without_tin"]
    return round(100 * div_taka * (1 - tax) / price, 2)


def sector_medians(companies):
    by = {}
    for c in companies.values():
        if c.get("pe") and c.get("sector"):
            by.setdefault(c["sector"], []).append(c["pe"])
    return {s: statistics.median(v) for s, v in by.items() if v}


def analyse(code, c, medians, holding_qty=None):
    """c: merged dict of price + fundamentals for one company."""
    price = c.get("close") or c.get("ltp")
    flags, parts, notes = [], {}, []
    pe, med = c.get("pe"), medians.get(c.get("sector"))
    if pe and med:
        rel = pe / med
        parts["valuation"] = max(0, min(1, 1.3 - 0.5 * rel))
        if rel >= RL["pe_rich_vs_sector"]:
            notes.append(f"P/E {pe:.1f} is {rel:.1f}× the {c['sector'].lower()} median of {med:.1f}")
        elif rel <= RL["pe_cheap_vs_sector"]:
            notes.append(f"P/E {pe:.1f} is below the {c['sector'].lower()} median of {med:.1f}")
    eps, cf = c.get("eps"), c.get("nocfps")
    if eps and cf is not None:
        ratio = cf / eps if eps else None
        parts["earnings_quality"] = max(0, min(1, (ratio or 0) / 1.2))
        if ratio is not None and ratio < RL["nocfps_eps_flag"]:
            flags.append({"id": "cash_below_eps", "level": "warn", "text": f"Operating cash flow per share is {ratio:.0%} of EPS"})
    divs = c.get("dividends") or []
    if divs:
        last = divs[0]
        tk = dividend_taka(last.get("cash_pct", 0), c.get("face_value"))
        yld = after_tax_yield(tk, price)
        streak = 0
        for d in divs:
            if d.get("cash_pct", 0) > 0:
                streak += 1
            else:
                break
        parts["income"] = max(0, min(1, (yld or 0) / 8 * 0.7 + min(streak, 10) / 10 * 0.3))
        c["dividend_taka"], c["yield_after_tax"], c["cash_dividend_streak"] = tk, yld, streak
    ff = c.get("public", 0) + c.get("institute", 0) + c.get("foreign", 0) if c.get("public") is not None else None
    if ff is not None:
        c["free_float_pct"] = round(ff, 1)
        if ff <= RL["low_free_float_pct"]:
            flags.append({"id": "low_float", "level": "info", "text": f"Only {ff:.0f}% free float: small trades can move the price"})
    if c.get("sponsor") is not None and c["sponsor"] < 30:
        flags.append({"id": "sponsor_below_30", "level": "warn", "text": f"Sponsors and directors hold {c['sponsor']:.1f}%, below the 30% minimum"})
    if (c.get("category") or "").upper().startswith("Z"):
        flags.append({"id": "z_category", "level": "bad", "text": "Z category: no AGM, no dividend or production stopped"})
    vol = c.get("avg_volume_20")
    if vol and holding_qty:
        days = holding_qty / (RL["participation_rate"] * vol)
        c["days_to_exit"] = round(days, 1)
        if days > RL["thin_trading_days"]:
            flags.append({"id": "thin", "level": "warn", "text": f"Selling {holding_qty:,.0f} shares could take about {days:.0f} days"})
    if vol is not None:
        parts["liquidity"] = max(0, min(1, (c.get("avg_value_mn_20") or 0) / 50))
    if c.get("w52_low") and c.get("w52_high") and price:
        c["range_pos"] = round(100 * (price - c["w52_low"]) / ((c["w52_high"] - c["w52_low"]) or 1))
    weights = {"valuation": 0.3, "earnings_quality": 0.25, "income": 0.25, "liquidity": 0.2}
    got = {k: v for k, v in parts.items() if k in weights}
    total = sum(weights[k] for k in got)
    score = round(100 * sum(weights[k] * v for k, v in got.items()) / total) if total else None
    penalty = sum({"bad": 25, "warn": 8, "info": 0}[f["level"]] for f in flags)
    if score is not None:
        score = max(0, score - penalty)
    return {"code": code, "price": price, "score": score, "parts": {k: round(v, 2) for k, v in got.items()},
            "flags": flags, "notes": notes, "metrics": {k: c.get(k) for k in ("pe", "nav", "eps", "nocfps", "dividend_taka", "yield_after_tax",
                                                                               "cash_dividend_streak", "free_float_pct", "range_pos", "days_to_exit")}}
