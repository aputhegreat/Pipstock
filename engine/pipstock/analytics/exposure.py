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
    if usd > 0:
        summary = f"Net long USD across {len(plans)} plans: they all gain if the dollar strengthens."
    elif usd < 0:
        summary = f"Net short USD across {len(plans)} plans: they all gain if the dollar weakens."
    else:
        summary = "Dollar exposure cancels out across the plans: some gain if the dollar rises, others if it falls."
    return {"legs": legs, "usd": usd, "summary": summary, "same_direction_cluster": abs(usd) >= 2}
