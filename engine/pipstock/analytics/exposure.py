"""Net currency exposure of the active plans: each plan is split into its
currency legs so readers see what they are really betting on."""

from .. import load_config

UNI = load_config("universe")["instruments"]


def net_legs(plans):
    legs = {}
    for p in plans:
        d = 1 if p["direction"] == "BUY" else -1
        for cur, sign in UNI[p["key"]]["legs"].items():
            legs[cur] = legs.get(cur, 0) + d * sign
    usd = legs.get("USD", 0)
    # how many plans gain from a stronger and from a weaker dollar, so the sentence is true plan by plan
    up = sum(1 for p in plans if (1 if p["direction"] == "BUY" else -1) * UNI[p["key"]]["legs"].get("USD", 0) > 0)
    down = sum(1 for p in plans if (1 if p["direction"] == "BUY" else -1) * UNI[p["key"]]["legs"].get("USD", 0) < 0)
    n = len(plans)
    word = "plan" if n == 1 else "plans"
    if usd and (up == 0 or down == 0):
        side = "strengthens" if usd > 0 else "weakens"
        summary = f"Net {'long' if usd > 0 else 'short'} USD across {n} {word}: {'it gains' if n == 1 else 'they all gain'} if the dollar {side}."
    elif usd:
        summary = (f"Net {'long' if usd > 0 else 'short'} USD across {n} {word}: {up} {'gains' if up == 1 else 'gain'} if the dollar "
                   f"strengthens, {down} if it weakens.")
    else:
        summary = "Dollar exposure cancels out across the plans: some gain if the dollar rises, others if it falls."
    return {"legs": legs, "usd": usd, "summary": summary, "same_direction_cluster": abs(usd) >= 2}
