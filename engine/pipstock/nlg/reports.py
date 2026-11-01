"""Report writer: turns analysis results into readable English and Bangla.

How it works (no AI model involved):
  1. Content selection: each fact gets a salience score (size of move,
     distance to a level, strength of a rule) and only the strongest are kept.
  2. Sentence planning: facts are ordered as headline -> structure ->
     momentum -> drivers -> news -> plan -> risks, and related facts are merged.
  3. Realisation: phrase banks with several wordings per idea; the choice is
     seeded by date + subject, so text varies but is reproducible."""

from datetime import datetime, timezone

from .realizer import Voice, num, signed, bp, join_en, join_bn, cap, zone_txt, art, times, ordinal

REG_BN = {"uptrend": "ঊর্ধ্বমুখী প্রবণতা", "downtrend": "নিম্নমুখী প্রবণতা", "weak uptrend": "দুর্বল ঊর্ধ্বমুখী প্রবণতা",
          "weak downtrend": "দুর্বল নিম্নমুখী প্রবণতা", "range": "নির্দিষ্ট সীমার মধ্যে ওঠানামা (রেঞ্জ)"}
MOM_BN = {"overbought": "ওভারবট অবস্থা", "oversold": "ওভারসোল্ড অবস্থা", "positive": "ইতিবাচক",
          "negative": "নেতিবাচক", "neutral": "নিরপেক্ষ"}
PAT_BN = {"bullish engulfing": "বুলিশ এনগালফিং", "bearish engulfing": "বেয়ারিশ এনগালফিং", "hammer": "হ্যামার", "hanging man": "হ্যাংগিং ম্যান",
          "shooting star": "শুটিং স্টার", "inverted hammer": "ইনভার্টেড হ্যামার", "doji": "দোজি", "inside bar": "ইনসাইড বার"}
SETUP = {"pullback": ("a pullback in the direction of the trend", "প্রবণতার দিকে পুলব্যাক"),
         "retest": ("a retest of a level that just broke", "সদ্য ভাঙা লেভেলের রিটেস্ট"),
         "fade": ("a fade from the edge of the range", "রেঞ্জের প্রান্ত থেকে উল্টো দিকে ট্রেড")}
TF_EN = {"15m": "15-minute", "1H": "1-hour", "4H": "4-hour", "1D": "daily"}
TF_BN = {"15m": "১৫ মিনিটের", "1H": "১ ঘণ্টার", "4H": "৪ ঘণ্টার", "1D": "দৈনিক"}


def _lbl(label):
    return "sideways range" if label == "range" else label


def reason_bn(r):
    m = {"price above the 20 and 50 averages": "দাম ২০ ও ৫০ গড়ের ওপরে", "price below the 20 and 50 averages": "দাম ২০ ও ৫০ গড়ের নিচে",
         "higher highs and higher lows": "উঁচু হাই ও উঁচু লো তৈরি হচ্ছে", "lower highs and lower lows": "নিচু হাই ও নিচু লো তৈরি হচ্ছে",
         "Bollinger Bands are unusually narrow, so a breakout may be near": "বলিঞ্জার ব্যান্ড অস্বাভাবিক সরু, তাই বড় মুভ আসতে পারে"}
    if r in m:
        return m[r]
    if r.startswith("ADX") and "direction keeps changing" in r:
        return f"ADX {r.split()[1]} বেশি, কিন্তু দিক বারবার বদলাচ্ছে"
    if r.startswith("ADX"):
        v = r.split()[1]
        return f"ADX {v}, " + ("জোরালো প্রবণতা" if "strong trend" in r and "no" not in r else "প্রবণতা জোরালো নয়" if "no strong" in r else "প্রবণতা আছে")
    return r


def bias_of(ctx):
    h, l = ctx["htf_regime"]["label"], ctx["regime"]["label"]
    if "down" in h and "up" not in l:
        return "bearish"
    if "up" in h and "down" not in l:
        return "bullish"
    return "sideways"


BIAS_BN = {"bearish": "বেয়ারিশ", "bullish": "বুলিশ", "sideways": "সাইডওয়েজ"}


# ---------------------------------------------------------------- instrument
def instrument_report(key, meta, price, chg_pct, ctx, plan, drivers, news, events, now_ts, extreme=None):
    v = Voice(datetime.fromtimestamp(now_ts, timezone.utc).date(), key)
    d, name, nbn = meta["dec"], meta["name"], meta["name_bn"]
    a = abs(chg_pct or 0)
    if chg_pct is None or a < 0.1:
        verb = v.pick(["was little changed", "held steady", "barely moved"])
        bnv = "প্রায় অপরিবর্তিত"
    elif chg_pct < 0:
        verb = v.pick(["fell", "dropped", "slid", "sank"]) if a >= 1 else v.pick(["eased", "slipped", "edged lower"])
        bnv = v.pick(["কমেছে", "নেমেছে"]) if a >= 1 else v.pick(["সামান্য কমেছে", "কিছুটা নেমেছে"])
    else:
        verb = v.pick(["jumped", "climbed", "rallied"]) if a >= 1 else v.pick(["edged higher", "firmed", "rose"])
        bnv = v.pick(["বেড়েছে", "উঠেছে"]) if a >= 1 else v.pick(["সামান্য বেড়েছে", "কিছুটা উঠেছে"])
    ext_en = ext_bn = ""
    if extreme and extreme["bars"] >= 5:
        span_en = "more than a year" if extreme["bars"] >= 250 else f"{extreme['bars']} sessions"
        span_bn = "এক বছরেরও বেশি সময়ের" if extreme["bars"] >= 250 else f"গত {extreme['bars']} সেশনের"
        ext_en = f", its {'lowest' if extreme['kind'] == 'low' else 'highest'} close in {span_en}"
        ext_bn = f"; {span_bn} মধ্যে এটি {'সর্বনিম্ন' if extreme['kind'] == 'low' else 'সর্বোচ্চ'} ক্লোজ"
    if chg_pct is None or a < 0.1:
        head_en = f"{name} {verb} at {num(price, d)}{ext_en}."
        head_bn = f"{nbn} {bnv}, দাম {num(price, d)}{ext_bn}।"
    else:
        head_en = f"{name} {verb} {signed(chg_pct, 2).lstrip('+−')} to {num(price, d)}{ext_en}."
        head_bn = f"{nbn} {a:.2f}% {bnv}, দাম এখন {num(price, d)}{ext_bn}।"

    reg, htf, mom = ctx["regime"], ctx["htf_regime"], ctx["momentum"]
    en, bn = [], []
    # structure
    lead = v.pick(["The bigger picture", "On the higher timeframe, the picture", "Structurally, the market"])
    en.append(f"{lead} is {art(_lbl(htf['label']))}" + (f" ({join_en(htf['reasons'][:2])})" if htf["reasons"] else "") +
              (f", and the {TF_EN.get(plan['tf'] if plan else '1H', 'shorter')} chart agrees." if reg["label"] == htf["label"] else f", while the shorter chart shows {art(_lbl(reg['label']))}."))
    bn.append(f"বড় টাইমফ্রেমে বাজার {REG_BN.get(htf['label'], htf['label'])}-তে" + (f" ({join_bn([reason_bn(r) for r in htf['reasons'][:2]])})" if htf["reasons"] else "") +
              ("; ছোট চার্টও একই কথা বলছে।" if reg["label"] == htf["label"] else f"; ছোট চার্টে অবশ্য {REG_BN.get(reg['label'], reg['label'])}।"))
    # levels
    zs = ctx["zones"]
    r1, s1 = (zs["resistance"] or [None])[0], (zs["support"] or [None])[0]
    if r1 and s1:
        en.append(v.pick([f"Sellers have defended {zone_txt(r1, d)} {times(r1['touches'])}, while buyers have stepped in near {zone_txt(s1, d)}.",
                          f"The nearest resistance is {zone_txt(r1, d)} ({times(r1['touches'])} tested) and the first support is {zone_txt(s1, d)}.",
                          f"Price sits between resistance at {zone_txt(r1, d)} and support at {zone_txt(s1, d)}."]))
        bn.append(f"ওপরে রেজিস্ট্যান্স {zone_txt(r1, d)} (এখানে {r1['touches']} বার দাম থেমেছে), নিচে প্রথম সাপোর্ট {zone_txt(s1, d)}।")
    elif r1 or s1:
        z, kind = (r1, "resistance") if r1 else (s1, "support")
        en.append(f"The nearest {kind} is {zone_txt(z, d)}; there is no clear level on the other side within recent history.")
        bn.append(f"নিকটতম {'রেজিস্ট্যান্স' if r1 else 'সাপোর্ট'} {zone_txt(z, d)}; অন্য দিকে সাম্প্রতিক কোনো স্পষ্ট লেভেল নেই।")
    if ctx.get("no_trade_zone"):
        z = ctx["no_trade_zone"]
        en.append(f"The {num(z[0], d)}–{num(z[1], d)} area in between is too narrow to trade with a sensible stop.")
        bn.append(f"মাঝের {num(z[0], d)}–{num(z[1], d)} এলাকা এত সরু যে যুক্তিসংগত স্টপসহ ট্রেড করা যায় না।")
    # momentum + patterns
    m_en = [f"RSI is {mom['rsi']:.0f} ({mom['state']})" if mom["rsi"] is not None else None, mom.get("macd_turn"), mom.get("divergence")]
    m_bn = [f"RSI {mom['rsi']:.0f} ({MOM_BN.get(mom['state'])})" if mom["rsi"] is not None else None,
            ("MACD সিগন্যাল লাইনের ওপরে উঠেছে" if mom.get("macd_turn") and "above" in mom["macd_turn"] else "MACD সিগন্যাল লাইনের নিচে নেমেছে" if mom.get("macd_turn") else None),
            ("বেয়ারিশ ডাইভারজেন্স: দাম নতুন হাই করলেও RSI করেনি" if mom.get("divergence", "") and "bearish" in mom["divergence"] else
             "বুলিশ ডাইভারজেন্স: দাম নতুন লো করলেও RSI করেনি" if mom.get("divergence") else None)]
    pats = [p for p in ctx["patterns"] if p["bars_ago"] <= 1 and p["name"] != "inside bar"]
    if pats:
        m_en.append(f"the last candle formed a {pats[-1]['name']}")
        m_bn.append(f"শেষ ক্যান্ডেলে {PAT_BN.get(pats[-1]['name'], pats[-1]['name'])} তৈরি হয়েছে")
    if any(m_en):
        en.append(cap(join_en(m_en)) + ".")
        bn.append(cap(join_bn(m_bn)) + "।")
    if reg.get("squeeze"):
        en.append("Volatility is compressed, so the next move may be fast.")
        bn.append("ভোলাটিলিটি অনেক কমে আছে, তাই পরের মুভ দ্রুত হতে পারে।")
    # drivers
    for dr in sorted(drivers, key=lambda x: -x.get("salience", 0))[:3]:
        en.append(dr["en"]); bn.append(dr["bn"])
    # news
    for s in news[:2]:
        eff = s["impact"].get(key)
        rule = s["rules"][0]["why"] if s["rules"] else None
        if eff is None:
            continue
        official = s.get("source_id") in ("fed", "ecb", "dse-news")
        en.append(f"In the news: {s['source']} {'published' if official else v.pick(['reports', 'writes', 'says'])} “{s['title']}”." + (f" {rule}" if rule else ""))
        bn.append(f"খবরে: {s['source']} জানিয়েছে “{s['title']}”। এর প্রভাব {nbn}-এর জন্য {'ইতিবাচক' if eff > 0 else 'নেতিবাচক'}।")
    # plan
    p_en, p_bn = plan_text(plan, meta, ctx)
    en.append(p_en); bn.append(p_bn)
    # risks
    risk_en, risk_bn = [], []
    for e in events[:2]:
        when = datetime.fromtimestamp(e["ts"], timezone.utc)
        risk_en.append(f"{e['country']} {e['title']} ({_dhaka(when)})")
        risk_bn.append(f"{e['country']} {e['title']} ({_dhaka(when)})")
    if meta.get("intervention_zone") and meta["intervention_zone"][0] - 1 <= price <= meta["intervention_zone"][1] + 1:
        risk_en.append("possible Japanese intervention near " + "–".join(num(x, 0) for x in meta["intervention_zone"]))
        risk_bn.append("জাপানের হস্তক্ষেপের ঝুঁকি " + "–".join(num(x, 0) for x in meta["intervention_zone"]) + " এলাকায়")
    if risk_en:
        en.append("Watch: " + join_en(risk_en) + ".")
        bn.append("নজর রাখুন: " + join_bn(risk_bn) + "।")
    bias = bias_of(ctx)
    summary_en = f"{cap(bias)} bias. " + (f"Plan: {plan['direction'].lower()} {num(plan['entry'][0], d)}–{num(plan['entry'][1], d)}." if plan else "No trade plan right now.")
    summary_bn = f"বায়াস {BIAS_BN[bias]}। " + (f"প্ল্যান: {num(plan['entry'][0], d)}–{num(plan['entry'][1], d)} জোনে {'বিক্রি' if plan['direction'] == 'SELL' else 'কেনা'}।" if plan else "এই মুহূর্তে কোনো ট্রেড প্ল্যান নেই।")
    return {"headline": {"en": head_en, "bn": head_bn}, "body": {"en": en, "bn": bn}, "bias": bias,
            "summary": {"en": summary_en, "bn": summary_bn}}


def _dhaka(dt):
    from ..timeutil import fmt_dhaka
    return fmt_dhaka(dt) + " Dhaka"


def plan_text(plan, meta, ctx):
    d = meta["dec"]
    if not plan:
        why_en = "no setup passes all checks"
        why_bn = "কোনো সেটআপ সব যাচাই পার হয়নি"
        if ctx.get("no_trade_zone"):
            why_en, why_bn = "price is stuck in the no-trade zone", "দাম নো-ট্রেড জোনের ভেতরে"
        elif ctx.get("events_in_window"):
            why_en, why_bn = "a high-impact event is due", "বড় প্রভাবের ইভেন্ট সামনে"
        return (f"No trade plan right now: {why_en}. Waiting is a position too.",
                f"এই মুহূর্তে কোনো ট্রেড প্ল্যান নেই: {why_bn}। অপেক্ষা করাও একটি সিদ্ধান্ত।")
    mid = sum(plan["entry"]) / 2
    sd = abs(mid - plan["sl"]) / ctx["atr"]
    side_en = "Sell" if plan["direction"] == "SELL" else "Buy"
    side_bn = "বিক্রি" if plan["direction"] == "SELL" else "কেনা"
    tps = [num(t, d) for t in plan["tps"]]
    rr = [abs(t - mid) / abs(mid - plan["sl"]) for t in plan["tps"]]
    en = (f"Plan ({SETUP[plan['setup']][0]}, conviction {plan['conviction']}): {side_en.lower()} {num(plan['entry'][0], d)}–{num(plan['entry'][1], d)} "
          f"after a {TF_EN.get(plan['tf'], '')} rejection candle, stop {num(plan['sl'], d)} ({sd:.1f}× ATR), targets {join_en(tps)} "
          f"(R:R {' / '.join(f'1:{x:.1f}' for x in rr)}). Cancel on a {plan['invalidation']}.")
    bn = (f"প্ল্যান ({SETUP[plan['setup']][1]}, কনভিকশন {plan['conviction']}): {TF_BN.get(plan['tf'], '')} চার্টে রিজেকশন ক্যান্ডেল দেখার পর "
          f"{num(plan['entry'][0], d)}–{num(plan['entry'][1], d)} জোনে {side_bn}, স্টপ লস {num(plan['sl'], d)} ({sd:.1f}× ATR), "
          f"টার্গেট {join_bn(tps)} (R:R {' / '.join(f'1:{x:.1f}' for x in rr)})। "
          f"{TF_BN.get(plan['tf'], '')} ক্যান্ডেল {num(plan['sl'], d)}-এর {'ওপরে' if plan['direction'] == 'SELL' else 'নিচে'} ক্লোজ করলে প্ল্যান বাতিল।")
    return en, bn


# ---------------------------------------------------------------- drivers
def drivers_for(key, macro, cot, fng):
    out = []
    g = lambda s: macro.get(s) or {}
    ry, dx, gvz, us2, us10, vix = g("DFII10"), g("DTWEXBGS"), g("GVZCLS"), g("DGS2"), g("DGS10"), g("VIXCLS")
    if key == "xauusd" and ry.get("chg_1w") is not None:
        ch = ry["chg_1w"]
        if abs(ch) >= 0.05:
            out.append({"salience": abs(ch) * 10,
                        "en": f"US real yields {'rose' if ch > 0 else 'fell'} {bp(ch).lstrip('+−')} this week to {ry['value']:.2f}%, a {'headwind' if ch > 0 else 'tailwind'} for gold.",
                        "bn": f"এই সপ্তাহে আমেরিকার রিয়েল ইল্ড {abs(ch) * 100:.0f} bp {'বেড়ে' if ch > 0 else 'কমে'} {ry['value']:.2f}% হয়েছে, যা গোল্ডের জন্য {'নেতিবাচক' if ch > 0 else 'ইতিবাচক'}।"})
    if key in ("xauusd", "eurusd", "gbpusd", "usdjpy") and dx.get("chg_1w") is not None and dx.get("value"):
        pc = 100 * dx["chg_1w"] / (dx["value"] - dx["chg_1w"])
        if abs(pc) >= 0.2:
            good = (pc < 0) if key in ("xauusd", "eurusd", "gbpusd") else (pc > 0)
            out.append({"salience": abs(pc) * 3,
                        "en": f"The broad dollar index is {signed(pc, 1)} on the week, which {'supports' if good else 'weighs on'} {key.upper() if key != 'xauusd' else 'gold'}.",
                        "bn": f"সপ্তাহে ডলার সূচক {signed(pc, 1)}, যা {'সহায়ক' if good else 'চাপ তৈরি করছে'}।"})
    if key == "xauusd" and gvz.get("value"):
        hist = gvz.get("hist") or []
        rank = 100 * sum(1 for x in hist if x <= gvz["value"]) / len(hist) if hist else 50
        if rank >= 80 or rank <= 20:
            out.append({"salience": 1.2,
                        "en": f"Gold's own volatility gauge (GVZ {gvz['value']:.1f}) is {'high' if rank >= 80 else 'low'} for the last three months, so {'expect wider swings and size down' if rank >= 80 else 'moves may stay contained'}.",
                        "bn": f"গোল্ডের ভোলাটিলিটি সূচক GVZ {gvz['value']:.1f}, গত তিন মাসের তুলনায় {'বেশি; বড় ওঠানামার জন্য পজিশন ছোট রাখুন' if rank >= 80 else 'কম; মুভ সীমিত থাকতে পারে'}।"})
    if key == "usdjpy" and us10.get("chg_1w") is not None and abs(us10["chg_1w"]) >= 0.05:
        ch = us10["chg_1w"]
        out.append({"salience": abs(ch) * 8, "en": f"US 10-year yields are {bp(ch)} on the week, the main driver for USD/JPY.",
                    "bn": f"সপ্তাহে আমেরিকার ১০ বছরের ইল্ড {bp(ch)}, যা USD/JPY-এর প্রধান চালক।"})
    if key in ("eurusd", "gbpusd") and us2.get("chg_1w") is not None and abs(us2["chg_1w"]) >= 0.05:
        ch = us2["chg_1w"]
        out.append({"salience": abs(ch) * 8, "en": f"US 2-year yields moved {bp(ch)} this week, shifting the rate gap {'in favour of the dollar' if ch > 0 else 'against the dollar'}.",
                    "bn": f"এই সপ্তাহে আমেরিকার ২ বছরের ইল্ড {bp(ch)}, সুদের ব্যবধান {'ডলারের পক্ষে' if ch > 0 else 'ডলারের বিপক্ষে'} গেছে।"})
    if key in ("btcusd", "ethusd") and fng:
        lab = fng["label"].lower()
        shift = f" from {fng['week_ago']} a week ago" if fng.get("week_ago") is not None else ""
        out.append({"salience": 1.5 if fng["value"] <= 25 or fng["value"] >= 75 else 0.8,
                    "en": f"Crypto sentiment reads {fng['value']} ({lab}){shift}." + (" Extreme fear has often come near short-term lows, but it is not a signal on its own." if fng["value"] <= 25 else ""),
                    "bn": f"ক্রিপ্টো সেন্টিমেন্ট সূচক {fng['value']} ({lab})" + (f", এক সপ্তাহ আগে ছিল {fng['week_ago']}" if fng.get("week_ago") is not None else "") + "।"})
    if key in ("btcusd", "ethusd") and vix.get("value") and vix.get("chg_1w") is not None and abs(vix["chg_1w"]) >= 2:
        out.append({"salience": 1.0, "en": f"Equity volatility (VIX) is {signed(vix['chg_1w'], 1, '')} points on the week at {vix['value']:.1f}; bitcoin has tended to trade with risk appetite.",
                    "bn": f"শেয়ারবাজারের ভোলাটিলিটি VIX সপ্তাহে {signed(vix['chg_1w'], 1, '')} পয়েন্ট, এখন {vix['value']:.1f}।"})
    if cot:
        p = cot["pctile"]
        if p >= 80 or p <= 20:
            crowd = "long" if p >= 80 else "short"
            out.append({"salience": 1.3,
                        "en": f"Large speculators are heavily {crowd} (net {cot['net']:,} contracts, {ordinal(p)} percentile of three years), which leaves room for a squeeze the other way.",
                        "bn": f"বড় স্পেকুলেটররা অনেক বেশি {'লং' if crowd == 'long' else 'শর্ট'} (নেট {cot['net']:,} কন্ট্রাক্ট, তিন বছরের {p:.0f} পার্সেন্টাইল); উল্টো দিকে হঠাৎ মুভের ঝুঁকি আছে।"})
        elif abs(cot["chg"]) > 0.1 * abs(cot["net"] or 1):
            out.append({"salience": 0.7, "en": f"Speculators {'added to longs' if cot['chg'] > 0 else 'cut longs or added shorts'} last week (net change {cot['chg']:+,}).",
                        "bn": f"গত সপ্তাহে স্পেকুলেটররা {'লং বাড়িয়েছে' if cot['chg'] > 0 else 'লং কমিয়েছে বা শর্ট বাড়িয়েছে'} (নেট পরিবর্তন {cot['chg']:+,})।"})
    return out


# ---------------------------------------------------------------- news card
OTHER_LABELS = {"usd": ("the US dollar", "মার্কিন ডলার"), "us_stocks": ("US stocks", "মার্কিন শেয়ারবাজার"),
                "dse": ("DSE shares", "DSE-র শেয়ার"), "bd_macro": ("the taka", "টাকা")}
# How an instrument is named inside a sentence ("negative for gold", not "negative for Gold").
SHORT_LABELS = {"xauusd": "gold", "btcusd": "bitcoin", "ethusd": "ether",
                "eurusd": "EUR/USD", "gbpusd": "GBP/USD", "usdjpy": "USD/JPY"}


def _inline_label(asset, metas):
    if asset in SHORT_LABELS:
        return SHORT_LABELS[asset]
    if asset in metas:
        return metas[asset]["name"]
    return OTHER_LABELS.get(asset, (asset, asset))[0]


def news_card(s, contexts, metas):
    """🔔 News / 📊 Impact / ⚠️ What to watch, in both languages."""
    v = Voice(s["title"])
    news_en = f"{s['source']}: {s['title']}" + (f" (also reported by {s['outlets'] - 1} other outlet{'s' if s['outlets'] > 2 else ''})" if s["outlets"] > 1 else "")
    news_bn = f"{s['source']}: {s['title']}" + (f" (আরও {s['outlets'] - 1}টি সংবাদমাধ্যমে প্রকাশিত)" if s["outlets"] > 1 else "")
    imp_en, imp_bn, watch_en, watch_bn = [], [], [], []
    direct = [a for a in s["impact"] if a in s["assets"] or a in s["companies"]]
    order = direct + [a for a in s["impact"] if a not in direct]
    for asset in order[:4]:
        dirn = s["impact"][asset]
        label = _inline_label(asset, metas)
        lbn = metas[asset]["name_bn"] if asset in metas else OTHER_LABELS.get(asset, (asset, asset))[1]
        word = "positive" if dirn > 0 else "negative"
        imp_en.append(f"{word} for {label}")
        imp_bn.append(f"{lbn}-এর জন্য {'ইতিবাচক' if dirn > 0 else 'নেতিবাচক'}")
        ctx = contexts.get(asset)
        if ctx:
            dec = metas[asset]["dec"]
            z = (ctx["zones"]["support"] if dirn < 0 else ctx["zones"]["resistance"]) or []
            if z:
                watch_en.append(f"{'support' if dirn < 0 else 'resistance'} on {label} at {zone_txt(z[0], dec)}")
                watch_bn.append(f"{lbn}-এর {'সাপোর্ট' if dirn < 0 else 'রেজিস্ট্যান্স'} {zone_txt(z[0], dec)}")
    why = s["rules"][0]["why"] if s["rules"] else None
    if not imp_en:
        tone = s["tone"]
        imp_en.append("mostly neutral" if abs(tone) < 0.2 else ("leans positive" if tone > 0 else "leans negative") + " in tone")
        imp_bn.append("মোটামুটি নিরপেক্ষ" if abs(tone) < 0.2 else ("সুর ইতিবাচক" if tone > 0 else "সুর নেতিবাচক"))
    if "dividend" in s["topics"]:
        watch_en.append("the record date: you must hold the shares on that day to receive the dividend")
        watch_bn.append("রেকর্ড ডেট: ডিভিডেন্ড পেতে ওই দিন শেয়ার হাতে থাকতে হবে")
    if "earnings" in s["topics"] and s["companies"]:
        watch_en.append("operating cash flow per share against EPS in the full report")
        watch_bn.append("পূর্ণ প্রতিবেদনে শেয়ারপ্রতি অপারেটিং ক্যাশ ফ্লো বনাম EPS")
    watch_en, watch_bn = watch_en[:2], watch_bn[:2]
    if not watch_en:
        watch_en.append(v.pick(["whether other outlets confirm the story", "the market's reaction in the next session", "follow-up statements from officials"]))
        watch_bn.append("পরের সেশনে বাজারের প্রতিক্রিয়া")
    conf = min(1.0, s["importance"] + 0.1 * (s["outlets"] - 1))
    return {"en": {"news": news_en, "impact": cap(join_en(imp_en)) + "." + (f" {why}" if why else ""), "watch": cap(join_en(watch_en)) + "."},
            "bn": {"news": news_bn, "impact": cap(join_bn(imp_bn)) + "।", "watch": cap(join_bn(watch_bn)) + "।"},
            "confidence": round(conf, 2)}


# ---------------------------------------------------------------- daily brief
def daily_brief(now_ts, macro, events, inst, dse_market, perf_yday):
    v = Voice(datetime.fromtimestamp(now_ts, timezone.utc).date(), "brief")
    g = lambda s: macro.get(s) or {}
    lines_en, lines_bn = [], []
    us10, ry, dx, oil, vix = g("DGS10"), g("DFII10"), g("DTWEXBGS"), g("DCOILBRENTEU"), g("VIXCLS")
    if us10.get("value") is not None:
        lines_en.append(f"US 10-year yield {us10['value']:.2f}% ({bp(us10.get('chg_1w') or 0)} on the week); real yield {ry.get('value', 0):.2f}%.")
        lines_bn.append(f"আমেরিকার ১০ বছরের ইল্ড {us10['value']:.2f}% (সপ্তাহে {bp(us10.get('chg_1w') or 0)}); রিয়েল ইল্ড {ry.get('value', 0):.2f}%।")
    if dx.get("value") is not None and dx.get("chg_1w") is not None:
        pc = 100 * dx["chg_1w"] / (dx["value"] - dx["chg_1w"])
        lines_en.append(f"The dollar is {'firmer' if pc > 0.15 else 'softer' if pc < -0.15 else 'flat'} on the week ({signed(pc, 1)}).")
        lines_bn.append(f"সপ্তাহে ডলার {'শক্ত হয়েছে' if pc > 0.15 else 'দুর্বল হয়েছে' if pc < -0.15 else 'প্রায় স্থির'} ({signed(pc, 1)})।")
    if oil.get("value") is not None:
        lines_en.append(f"Brent crude at ${oil['value']:.1f}" + (f", {signed(oil['chg_1w'], 1, '')} dollars on the week." if oil.get("chg_1w") is not None else "."))
        lines_bn.append(f"ব্রেন্ট ক্রুড ${oil['value']:.1f}।")
    if vix.get("value") is not None:
        mood = "calm" if vix["value"] < 15 else "nervous" if vix["value"] > 22 else "steady"
        lines_en.append(f"Risk mood: {mood} (VIX {vix['value']:.1f}).")
        lines_bn.append(f"ঝুঁকির মনোভাব: {'শান্ত' if mood == 'calm' else 'উদ্বিগ্ন' if mood == 'nervous' else 'স্থিতিশীল'} (VIX {vix['value']:.1f})।")
    hi = [e for e in events if e["impact"] >= 3 and now_ts <= e["ts"] <= now_ts + 36 * 3600]
    if hi:
        lines_en.append("Next big events: " + join_en([f"{e['country']} {e['title']} {_dhaka(datetime.fromtimestamp(e['ts'], timezone.utc))}" for e in hi[:3]]) + ".")
        lines_bn.append("সামনের বড় ইভেন্ট: " + join_bn([f"{e['country']} {e['title']} {_dhaka(datetime.fromtimestamp(e['ts'], timezone.utc))}" for e in hi[:3]]) + "।")
    else:
        lines_en.append("No high-impact releases in the next 36 hours.")
        lines_bn.append("আগামী ৩৬ ঘণ্টায় বড় প্রভাবের কোনো ডাটা নেই।")
    bear = sum(1 for x in inst.values() if x["bias"] == "bearish")
    bull = sum(1 for x in inst.values() if x["bias"] == "bullish")
    if bear > bull:
        title_en = v.pick(["Dollar firm, metals and crypto on the back foot", "Pressure stays on risk and metals", "Sellers in control across markets"])
        title_bn = "ডলার শক্ত, ঝুঁকিপূর্ণ সম্পদে চাপ"
    elif bull > bear:
        title_en = v.pick(["Buyers return across markets", "Risk appetite improves", "A firmer tone for risk and metals"])
        title_bn = "বাজারে ক্রেতারা ফিরছে"
    else:
        title_en = v.pick(["Mixed signals, patience pays", "Markets wait for direction", "No clear trend across markets"])
        title_bn = "মিশ্র সংকেত, ধৈর্য ধরুন"
    table = [{"key": k, "label": x["label"], "price": x["price"], "bias": x["bias"], "plan": x["summary"]} for k, x in inst.items()]
    dse_en = dse_bn = None
    if dse_market and dse_market.get("dsex"):
        dm = dse_market
        above = (dm.get("turnover_cr") or 0) > (dm.get("turnover_avg_cr") or 0)
        sec = dm.get("sectors") or []
        top = (dm.get("most_traded") or [None])[0]
        dse_en = (f"DSEX {num(dm['dsex'], 2)} ({signed(dm.get('chg_pct'), 2)}"
                  + (f"; {signed(dm.get('dsex_1m_pct'), 1)} over a month" if dm.get("dsex_1m_pct") is not None else "") + "). "
                  + (f"Turnover ৳{num(dm.get('turnover_cr'), 0)} crore, {'above' if above else 'below'} its 20-day average of ৳{num(dm.get('turnover_avg_cr'), 0)} crore. " if dm.get("turnover_cr") else "")
                  + f"{dm.get('advancers', 0)} {'share' if dm.get('advancers') == 1 else 'shares'} rose, {dm.get('decliners', 0)} fell and {dm.get('unchanged', 0)} {'was' if dm.get('unchanged') == 1 else 'were'} unchanged."
                  + (f" Strongest sector: {sec[0]['sector']} ({signed(sec[0]['chg_pct'], 2)}); weakest: {sec[-1]['sector']} ({signed(sec[-1]['chg_pct'], 2)})." if len(sec) > 1 else "")
                  + (f" Most traded: {top['code']} (৳{num(top['value_mn'], 1)} mn)." if top else ""))
        dse_bn = (f"DSEX {num(dm['dsex'], 2)} ({signed(dm.get('chg_pct'), 2)}"
                  + (f"; এক মাসে {signed(dm.get('dsex_1m_pct'), 1)}" if dm.get("dsex_1m_pct") is not None else "") + ")। "
                  + (f"লেনদেন ৳{num(dm.get('turnover_cr'), 0)} কোটি, ২০ দিনের গড় ৳{num(dm.get('turnover_avg_cr'), 0)} কোটির {'ওপরে' if above else 'নিচে'}। " if dm.get("turnover_cr") else "")
                  + f"{dm.get('advancers', 0)}টি শেয়ারের দাম বেড়েছে, {dm.get('decliners', 0)}টির কমেছে, {dm.get('unchanged', 0)}টি অপরিবর্তিত।"
                  + (f" সবচেয়ে ভালো খাত: {sec[0]['sector']} ({signed(sec[0]['chg_pct'], 2)}); সবচেয়ে দুর্বল: {sec[-1]['sector']} ({signed(sec[-1]['chg_pct'], 2)})।" if len(sec) > 1 else "")
                  + (f" সবচেয়ে বেশি লেনদেন: {top['code']} (৳{num(top['value_mn'], 1)} মিলিয়ন)।" if top else ""))
    res_en = [f"{x['id']} {x['label']} {x['direction'].lower()}: {x['state'].replace('_', ' ').title()} ({'+' if (x.get('r') or 0) > 0 else ''}{x['r']}R)" for x in perf_yday if x.get("r") is not None]
    return {"title": {"en": title_en, "bn": title_bn}, "macro": {"en": lines_en[:5], "bn": lines_bn[:5]}, "markets": table,
            "dse": {"en": dse_en, "bn": dse_bn}, "results": res_en}


# ---------------------------------------------------------------- company
def company_note(code, name, a, news):
    m, en, bn = a["metrics"], [], []
    name = name if name and name != code else code
    if a["price"] is not None:
        en.append(f"{name}{f' ({code})' if name != code else ''} closed at ৳{num(a['price'], 2)}" + (f", {m['range_pos']}% of the way up its 52-week range." if m.get("range_pos") is not None else "."))
        bn.append(f"{name}{f' ({code})' if name != code else ''} ৳{num(a['price'], 2)}-এ ক্লোজ করেছে" + (f"; ৫২ সপ্তাহের রেঞ্জের {m['range_pos']}% উচ্চতায়।" if m.get("range_pos") is not None else "।"))
    en += a["notes"]
    if m.get("dividend_taka"):
        y, streak = m.get("yield_after_tax"), m.get("cash_dividend_streak") or 0
        en.append(f"The last cash dividend works out to ৳{m['dividend_taka']:.2f} a share" + (f", a {y:.1f}% yield after tax" if y is not None else "")
                  + (f", paid {streak} years in a row." if streak > 1 else "."))
        bn.append(f"শেষ নগদ ডিভিডেন্ড শেয়ারপ্রতি ৳{m['dividend_taka']:.2f}" + (f", কর বাদে ইল্ড {y:.1f}%" if y is not None else "")
                  + (f"; টানা {streak} বছর ডিভিডেন্ড দিয়েছে।" if streak > 1 else "।"))
    FLAG_BN = {"cash_below_eps": "অপারেটিং ক্যাশ ফ্লো EPS-এর চেয়ে অনেক কম", "low_float": "ফ্রি ফ্লোট কম, অল্প লেনদেনেই দাম নড়তে পারে",
               "sponsor_below_30": "উদ্যোক্তা-পরিচালকদের শেয়ার ৩০%-এর নিচে", "z_category": "জেড ক্যাটাগরি: উচ্চ ঝুঁকি",
               "thin": "লেনদেন কম, পুরো শেয়ার বিক্রিতে সময় লাগতে পারে"}
    for f_ in a["flags"]:
        en.append(f_["text"] + ".")
        bn.append(FLAG_BN.get(f_["id"], f_["text"]) + "।")
    for s in [s for s in news if isinstance(s, dict) and s.get("title")][:2]:
        src = f" ({s['source']})" if s.get("source") else ""
        en.append(f"Latest: {s['title']}{src}.")
        bn.append(f"সর্বশেষ: {s['title']}{src}।")
    if a["score"] is not None:
        en.append(f"Quality score {a['score']}/100 from valuation, earnings quality, income and liquidity.")
        bn.append(f"মূল্যায়ন, আয়ের মান, ডিভিডেন্ড ও তারল্য মিলিয়ে কোয়ালিটি স্কোর {a['score']}/100।")
    return {"en": en, "bn": bn}


def portfolio_text(r):
    if r.get("empty"):
        return {"en": ["Add holdings to see a review."], "bn": ["রিভিউ দেখতে শেয়ার যোগ করুন।"]}
    top = max(r["sectors"].items(), key=lambda x: x[1])
    en = [f"Your portfolio is worth ৳{r['value']:,} with a {'gain' if r['pl_after_fees'] >= 0 else 'loss'} of ৳{abs(r['pl_after_fees']):,} after selling fees ({r['pl_pct']:+.1f}%).",
          f"{top[0]} is the largest sector at {top[1]:.0f}%." + (f" Expected dividends: about ৳{r['income_year']:,} a year after tax." if r["income_year"] else " Dividend estimates appear once dividend history is loaded."),
          f"Health score {r['score']}/100." + (f" {len(r['points'])} points to review." if r["points"] else " Nothing breaks your limits.")]
    bn = [f"আপনার পোর্টফোলিওর মূল্য ৳{r['value']:,}; বিক্রির খরচ বাদে {'লাভ' if r['pl_after_fees'] >= 0 else 'লোকসান'} ৳{abs(r['pl_after_fees']):,} ({r['pl_pct']:+.1f}%)।",
          f"সবচেয়ে বড় খাত {top[0]}, {top[1]:.0f}%।" + (f" বছরে আনুমানিক ডিভিডেন্ড ৳{r['income_year']:,}।" if r["income_year"] else ""),
          f"হেলথ স্কোর {r['score']}/100।" + (f" {len(r['points'])}টি বিষয় পর্যালোচনা করুন।" if r["points"] else " কোনো সীমা ভাঙেনি।")]
    return {"en": en, "bn": bn}


def performance_text(s):
    if not s["closed"]:
        return {"en": "No closed signals yet.", "bn": "এখনো কোনো সিগন্যাল শেষ হয়নি।"}
    en = (f"{s['closed']} closed signals: win rate {100 * s['win_rate']:.0f}%, expectancy {s['expectancy_r']:+.2f}R per trade, "
          f"maximum drawdown {s['max_drawdown_r']:.1f}R." + ("" if s["enough_for_claims"] else " Too few signals to judge the method yet."))
    bn = (f"{s['closed']}টি সিগন্যাল শেষ হয়েছে: জয়ের হার {100 * s['win_rate']:.0f}%, প্রতি ট্রেডে গড় {s['expectancy_r']:+.2f}R, "
          f"সর্বোচ্চ ড্রডাউন {s['max_drawdown_r']:.1f}R।" + ("" if s["enough_for_claims"] else " পদ্ধতি বিচার করার মতো যথেষ্ট সিগন্যাল এখনো হয়নি।"))
    return {"en": en, "bn": bn}


REG_EN_SHORT = {"uptrend": "in an uptrend", "downtrend": "in a downtrend", "weak uptrend": "edging higher", "weak downtrend": "drifting lower", "range": "moving sideways"}


def us_note(sym, name, a, news):
    """Company note for a US stock, English and Bangla."""
    v = Voice(sym, a.get("fiscal_year_end"))
    en, bn = [], []
    if a.get("chg_1d") is not None:
        mv = "rose" if a["chg_1d"] > 0.1 else "fell" if a["chg_1d"] < -0.1 else "was flat"
        en.append(f"{name} ({sym}) {mv}{' at' if mv == 'was flat' else ' ' + format(abs(a['chg_1d']), '.2f') + '% to'} ${num(a['price'], 2)}"
                  + (f", {a['range_pos']}% of the way up its 52-week range." if a.get("range_pos") is not None else "."))
        bn.append(f"{name} ({sym}) ${num(a['price'], 2)}; দিনের পরিবর্তন {signed(a['chg_1d'], 2)}" + (f", ৫২ সপ্তাহের রেঞ্জের {a['range_pos']}% উচ্চতায়।" if a.get("range_pos") is not None else "।"))
    if a.get("regime"):
        lab = a["regime"]["label"]
        tail = f" and is {abs(a['vs_200d']):.1f}% {'above' if a['vs_200d'] >= 0 else 'below'} its 200-day average" if a.get("vs_200d") is not None else ""
        en.append(f"The share is {REG_EN_SHORT.get(lab, lab)}{tail}.")
        bn.append(f"শেয়ারটি {REG_BN.get(lab, lab)}-তে" + (f"; ২০০ দিনের গড়ের {abs(a['vs_200d']):.1f}% {'ওপরে' if a['vs_200d'] >= 0 else 'নিচে'}।" if a.get("vs_200d") is not None else "।"))
    val = []
    if a.get("pe"):
        val.append(f"a P/E of {a['pe']:.1f}")
    if a.get("eps_growth") is not None:
        val.append(f"earnings per share {'up' if a['eps_growth'] >= 0 else 'down'} {abs(a['eps_growth']):.0f}% in the last fiscal year")
    if a.get("margin") is not None:
        val.append(f"a {a['margin']:.0f}% net margin")
    if val:
        en.append(v.pick(["It trades on ", "Fundamentals: ", "On the numbers, "]) + join_en(val) + ".")
        bn.append("P/E " + (f"{a['pe']:.1f}" if a.get("pe") else "—") + (f"; শেষ অর্থবছরে শেয়ারপ্রতি আয় {abs(a['eps_growth']):.0f}% {'বেড়েছে' if a['eps_growth'] >= 0 else 'কমেছে'}" if a.get("eps_growth") is not None else "") + "।")
    if a.get("dividend_yield") and a["dividend_yield"] < 0.25:
        en.append(f"It pays only a token dividend ({a['dividend_yield']:.2f}% yield); returns depend on the share price.")
        bn.append(f"নামমাত্র ডিভিডেন্ড দেয় ({a['dividend_yield']:.2f}%); রিটার্ন নির্ভর করে শেয়ারের দামের ওপর।")
    elif a.get("dividend_yield"):
        en.append(f"The dividend yields {a['dividend_yield']:.2f}%" + (f", {a['payout_ratio']:.0f}% of earnings." if a.get("payout_ratio") else ".")
                  + " Foreign investors usually have 30% withheld unless a tax treaty applies.")
        bn.append(f"ডিভিডেন্ড ইল্ড {a['dividend_yield']:.2f}%; বিদেশি বিনিয়োগকারীর ডিভিডেন্ড থেকে সাধারণত ৩০% কর কেটে রাখা হয়।")
    else:
        en.append("It pays no regular dividend, so returns depend on the share price.")
        bn.append("নিয়মিত ডিভিডেন্ড দেয় না; রিটার্ন নির্ভর করে শেয়ারের দামের ওপর।")
    for f_ in a.get("flags", []):
        en.append(f_["text"] + ".")
    for s in news[:2]:
        en.append(f"In the news: {s['title']} ({s['source']}).")
        bn.append(f"খবরে: {s['title']} ({s['source']})।")
    if a.get("score") is not None:
        en.append(f"Quality score {a['score']}/100 from valuation, growth, profitability and trend.")
        bn.append(f"মূল্যায়ন, প্রবৃদ্ধি, মুনাফা ও প্রবণতা মিলিয়ে কোয়ালিটি স্কোর {a['score']}/100।")
    return {"en": en, "bn": bn}
