"""Sanity checks on DSE's day-end price feed before anything is published or alerted.

DSE's circuit breaker stops a share moving more than about 10% from the previous close in a day
(the band is narrower for dearer shares), so a bigger move in the feed is either a data error or
a special case (first trading day, price adjustment after a corporate action). Such rows are
kept but flagged "unverified", and price alerts skip them. If a quarter of the market looks like
that at once, the feed itself is broken (or poisoned): the run stops so the last good prices stay."""

LIMIT = 0.105          # a little above the widest daily band (10%), so rounding never trips it
SUSPECT_SHARE = 0.25   # this share of companies outside the band at once means the feed is wrong
MIN_ROWS = 40          # too few rows to judge the market as a whole


class FeedSuspect(Exception):
    pass


def check(prices):
    """Flag rows outside the daily band; raise FeedSuspect when too many are. Returns a status dict."""
    judged, flagged = 0, []
    for code, r in prices.items():
        close, ycp = r.get("close"), r.get("ycp")
        if not close or not ycp or ycp <= 0 or r.get("date"):   # hand-entered rows (with a date) are trusted
            continue
        judged += 1
        move = close / ycp - 1
        if abs(move) > LIMIT:
            r["price_check"] = "outside_daily_limit"
            flagged.append(code)
    if judged >= MIN_ROWS and len(flagged) > SUSPECT_SHARE * judged:
        raise FeedSuspect(f"DSE feed looks wrong: {len(flagged)} of {judged} companies moved more than "
                          f"{LIMIT:.1%} in a day; keeping the last good prices")
    return {"judged": judged, "outside_daily_limit": len(flagged), "codes": sorted(flagged)[:20]}
