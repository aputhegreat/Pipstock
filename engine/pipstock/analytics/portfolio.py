"""Portfolio review: the same checks the website shows, run server-side so
alerts can be sent. Output is points to review, never buy/sell orders."""

from .. import load_config

RL = load_config("rules")["dse"]
PROFILES = {
    "careful": {"stock": 15, "sector": 30, "fits": "banks, pharma and high-dividend A-category companies"},
    "balanced": {"stock": 20, "sector": 35, "fits": "a mix of dividend payers and growth companies"},
    "aggressive": {"stock": 30, "sector": 45, "fits": "growth and smaller companies, with wider swings"},
}


def review(holdings, companies, profile="balanced", limits=None, fee_pct=0.4):
    lim = {**PROFILES[profile], **(limits or {})}
    rows, value, cost, sectors = [], 0.0, 0.0, {}
    for h in holdings:
        c = companies.get(h["code"], {})
        px = c.get("close") or h["cost"]
        v, k = h["qty"] * px, h["qty"] * h["cost"]
        value += v; cost += k
        sec = c.get("sector", "Unknown")
        sectors[sec] = sectors.get(sec, 0) + v
        rows.append({**h, "price": px, "value": v, "cost_total": k, "sector": sec, "category": c.get("category"),
                     "yield": c.get("yield_after_tax") or 0, "avg_volume_20": c.get("avg_volume_20")})
    if not value:
        return {"empty": True}
    points, score = [], 100
    for r in rows:
        r["weight"] = 100 * r["value"] / value
        if r["weight"] > lim["stock"]:
            score -= 15
            points.append({"level": "bad", "code": r["code"], "text": f"{r['code']} is {r['weight']:.0f}% of your portfolio, above your {lim['stock']}% limit."})
        if (r.get("category") or "").upper().startswith("Z"):
            score -= 12
            points.append({"level": "bad", "code": r["code"], "text": f"{r['code']} is in Z category. Review whether it still belongs in the portfolio."})
        if r.get("avg_volume_20"):
            days = r["qty"] / (RL["participation_rate"] * r["avg_volume_20"])
            if days > RL["thin_trading_days"]:
                score -= 8
                points.append({"level": "warn", "code": r["code"], "text": f"{r['code']} trades thinly: selling all {r['qty']:,} shares could take about {days:.0f} days."})
    for s, v in sectors.items():
        w = 100 * v / value
        if w > lim["sector"]:
            score -= 10
            points.append({"level": "warn", "text": f"{s} is {w:.0f}% of your portfolio, above your {lim['sector']}% sector limit."})
    if len(rows) < 5:
        score -= 5
        points.append({"level": "warn", "text": "Fewer than five holdings: one company can move the whole portfolio."})
    net = value * (1 - fee_pct / 100)
    income = sum(r["value"] * r["yield"] / 100 for r in rows)
    return {"value": round(value), "cost": round(cost), "pl_after_fees": round(net - cost), "pl_pct": round(100 * (net - cost) / cost, 2),
            "income_year": round(income), "score": max(0, min(100, score)), "points": points,
            "sectors": {s: round(100 * v / value, 1) for s, v in sorted(sectors.items(), key=lambda x: -x[1])},
            "profile": profile, "fits": lim["fits"], "rows": rows}
