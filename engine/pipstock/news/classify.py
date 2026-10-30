"""Tag each story with the assets and companies it concerns, its topics,
its tone, and the direction it pushes each asset, with the rule that fired.

Tone uses a finance word list with negation and intensity handling.
Direction comes from explicit macro rules (for example: a hawkish Fed tends
to lift the dollar and weigh on gold), so every call can be explained."""

import math
import re
import time

from .. import load_config

UNI = load_config("universe")
RL = load_config("rules")["news"]

ASSET_TERMS = {
    "xauusd": ["gold", "bullion", "xau", "precious metal", "সোনা", "স্বর্ণ"],
    "btcusd": ["bitcoin", "btc", "crypto", "cryptocurrency", "spot etf", "stablecoin", "binance", "coinbase"],
    "ethusd": ["ether", "ethereum", " eth ", "eth/usd", "crypto", "cryptocurrency", "stablecoin"],
    "us_stocks": ["wall street", "s&p 500", "nasdaq", "dow jones", "us stocks", "u.s. stocks", "earnings season", " sec ", "u.s. securities and exchange commission"],
    "eurusd": ["euro", "eur/usd", "eurusd", "ecb", "lagarde", "eurozone", "euro area"],
    "gbpusd": ["pound", "sterling", "gbp", "bank of england", "boe", "bailey", "uk inflation", "uk economy"],
    "usdjpy": ["yen", "jpy", "usd/jpy", "boj", "bank of japan", "ueda", "japan's ministry of finance", "intervention"],
    "usd": ["fed", "fomc", "powell", "federal reserve", "treasury yields", "dollar", "nonfarm", "payrolls", "jobless claims", "us cpi", "pce", "us gdp"],
    "dse": ["dsex", "dse", "dhaka stock", "bsec", "securities and exchange commission", "stock market", "share market", "পুঁজিবাজার", "শেয়ারবাজার", "ডিএসই"],
    "bd_macro": ["bangladesh bank", "remittance", "taka", "policy rate", "reserves", "imf", "inflation in bangladesh", "রেমিট্যান্স", "টাকা", "রিজার্ভ"],
}

TOPICS = {
    "central_bank": ["rate decision", "policy rate", "fomc", "monetary policy", "rate hike", "rate cut", "hawkish", "dovish", "minutes", "governor", "chair"],
    "inflation": ["inflation", "cpi", "pce", "prices rose", "price pressure"],
    "jobs": ["payrolls", "jobs", "unemployment", "jobless", "employment"],
    "growth": ["gdp", "pmi", "retail sales", "recession", "growth"],
    "geopolitics": ["war", "attack", "sanction", "tension", "conflict", "missile", "strike on", "iran", "israel", "ukraine", "russia"],
    "energy": ["oil", "brent", "crude", "opec"],
    "earnings": ["profit", "earnings", "eps", "revenue", "results", "quarter", "net income"],
    "dividend": ["dividend", "cash dividend", "stock dividend", "record date", "bonus share"],
    "regulation": ["bsec", "regulator", "ban", "fine", "penalty", "probe", "lawsuit", "sec ", "approval", "approves"],
    "security": ["hack", "exploit", "breach", "stolen", "drained"],
    "flows": ["inflows", "outflows", "etf", "fund flows", "foreign investors"],
    "ipo": ["ipo", "listing", "subscription", "lottery"],
    "rating": ["rating", "downgrade", "upgrade", "outlook"],
}

POS = {"rise": 1, "rises": 1, "rose": 1, "gain": 1, "gains": 1, "jump": 1.5, "jumps": 1.5, "surge": 2, "surges": 2, "rally": 1.5, "rallies": 1.5,
       "record": 1, "beat": 1.2, "beats": 1.2, "strong": 1, "stronger": 1, "upgrade": 1.5, "approve": 1, "approves": 1, "approval": 1,
       "inflows": 1.2, "profit": 0.8, "growth": 0.6, "recover": 1, "recovers": 1, "rebound": 1.2, "rebounds": 1.2, "higher": 0.6,
       "boost": 1, "boosts": 1, "climbs": 1, "climbed": 1, "advances": 0.8, "soars": 2, "soared": 2, "increase": 0.7, "increased": 0.7, "up": 0.4, "bullish": 1.5, "optimism": 1, "dividend": 0.6,
       "বেড়েছে": 1, "বৃদ্ধি": 0.8, "মুনাফা": 0.8, "উত্থান": 1.2}
NEG = {"fall": 1, "falls": 1, "fell": 1, "drop": 1, "drops": 1, "slump": 1.8, "plunge": 2, "plunges": 2, "tumble": 1.8, "tumbles": 1.8,
       "loss": 1, "losses": 1, "miss": 1.2, "misses": 1.2, "weak": 1, "weaker": 1, "downgrade": 1.5, "ban": 1.5, "fine": 1, "penalty": 1.2,
       "hack": 2, "exploit": 2, "outflows": 1.2, "decline": 1, "declines": 1, "lower": 0.6, "fear": 1, "fears": 1, "concern": 0.8,
       "concerns": 0.8, "slides": 1, "slide": 1, "slid": 1, "retreat": 0.8, "retreats": 0.8, "sinks": 1.2, "sank": 1.2, "crisis": 1.8, "default": 2, "down": 0.4, "bearish": 1.5, "probe": 1, "lawsuit": 1, "warning": 0.8,
       "কমেছে": 1, "পতন": 1.5, "লোকসান": 1.2, "দরপতন": 1.5}
NEGATORS = {"not", "no", "never", "without", "fails", "failed", "despite", "না", "নয়"}
INTENS = {"sharply": 1.5, "sharp": 1.5, "biggest": 1.4, "record": 1.3, "steep": 1.4, "slightly": 0.6, "modest": 0.7, "marginally": 0.5}
WORD = re.compile(r"[a-zঀ-৿']+")

# Macro direction rules: (rule name, phrases, {asset: +1/-1}, why)
RULES = [
    ("hawkish_fed", ["rate hike", "hawkish", "higher for longer", "hike rates", "tightening"], {"usd": 1, "xauusd": -1, "btcusd": -1, "ethusd": -1, "us_stocks": -1, "eurusd": -1, "gbpusd": -1, "usdjpy": 1},
     "Higher US rate expectations usually lift the dollar and weigh on gold and bitcoin, which pay no interest."),
    ("dovish_fed", ["rate cut", "dovish", "easing", "cut rates", "pause"], {"usd": -1, "xauusd": 1, "btcusd": 1, "ethusd": 1, "us_stocks": 1, "eurusd": 1, "gbpusd": 1, "usdjpy": -1},
     "Lower US rate expectations usually weaken the dollar and support gold and bitcoin."),
    ("hot_inflation", ["inflation rose", "hotter", "inflation accelerat", "prices rose more", "above expectations"], {"usd": 1, "xauusd": -1, "eurusd": -1, "usdjpy": 1},
     "Higher-than-expected inflation raises the chance of tighter policy, which tends to support the dollar."),
    ("strong_us_data", ["strong jobs", "payrolls beat", "jobless claims fell", "gdp beat", "strong data", "economy grew"], {"usd": 1, "xauusd": -1, "eurusd": -1, "usdjpy": 1},
     "Strong US data supports the dollar through higher rate expectations."),
    ("weak_us_data", ["jobless claims rose", "payrolls miss", "contraction", "weak data", "slowdown"], {"usd": -1, "xauusd": 1, "eurusd": 1, "usdjpy": -1},
     "Weak US data tends to pull rate expectations and the dollar lower."),
    ("risk_off", ["war", "attack", "missile", "escalat", "tension", "conflict", "sanction"], {"xauusd": 1, "usdjpy": -1, "btcusd": -1, "ethusd": -1, "us_stocks": -1},
     "Geopolitical stress tends to send money to safe havens such as gold and the yen."),
    ("ecb_hawk", ["ecb hike", "ecb signals hike", "ecb hawkish", "lagarde hawkish", "hawkish remarks lift the euro"], {"eurusd": 1}, "A more hawkish ECB tends to support the euro."),
    ("boj_hawk", ["boj hike", "boj raises", "bank of japan raises", "boj hawkish"], {"usdjpy": -1}, "A tighter Bank of Japan tends to strengthen the yen."),
    ("intervention", ["intervention", "intervene", "currency warning"], {"usdjpy": -1}, "Japanese intervention warnings tend to cap USD/JPY."),
    ("crypto_hack", ["hack", "exploit", "breach", "stolen", "drained"], {"btcusd": -1, "ethusd": -1}, "Security incidents tend to hurt crypto sentiment."),
    ("etf_inflows", ["etf inflows", "record inflows", "inflows into"], {"btcusd": 1, "ethusd": 1, "xauusd": 1}, "Fund inflows add direct buying demand."),
    ("etf_outflows", ["etf outflows", "outflows from"], {"btcusd": -1, "ethusd": -1, "xauusd": -1}, "Fund outflows remove buying demand."),
    ("bd_rate_hike", ["policy rate raised", "bangladesh bank raises", "repo rate hike"], {"dse": -1}, "Higher local rates make bank deposits and bonds more attractive than shares."),
    ("bd_remittance_up", ["remittance rose", "remittance up", "record remittance", "remittance inflow"], {"dse": 1}, "Strong remittance supports the taka and local spending."),
    ("bsec_support", ["bsec approves", "market support fund", "cut tax", "tax cut"], {"dse": 1}, "Regulatory support measures tend to lift local shares."),
    ("bsec_penalty", ["bsec fines", "bsec penalises", "probe", "manipulation"], {"dse": -1}, "Enforcement news can hurt sentiment around the companies involved."),
    ("company_dividend", ["dividend", "cash dividend"], {"company": 1}, "A dividend declaration usually draws income buyers before the record date."),
    ("company_profit_up", ["profit rose", "profit up", "eps rose", "higher profit", "revenue rose", "earnings rose"], {"company": 1}, "Higher earnings support the share price."),
    ("company_profit_down", ["profit fell", "profit down", "loss", "eps fell", "revenue fell", "earnings fell"], {"company": -1}, "Lower earnings weigh on the share price."),
]


# A rule only fires when the story is about the right economy.
NEEDS = {"hawkish_fed": ["usd"], "dovish_fed": ["usd"], "hot_inflation": ["usd"], "strong_us_data": ["usd"], "weak_us_data": ["usd"],
         "ecb_hawk": ["eurusd"], "boj_hawk": ["usdjpy"], "intervention": ["usdjpy"], "crypto_hack": ["btcusd", "ethusd"],
         "bd_rate_hike": ["bd_macro", "dse"], "bd_remittance_up": ["bd_macro", "dse"], "bsec_support": ["dse"], "bsec_penalty": ["dse"]}


def _has(text, phrase):
    return phrase in text


def tone(title, summary=""):
    words = WORD.findall((title + " " + title + " " + summary).lower())  # title counted twice
    score, hits = 0.0, []
    for i, w in enumerate(words):
        val = POS.get(w, 0) - NEG.get(w, 0)
        if not val:
            continue
        window = words[max(0, i - 3):i]
        if any(n in NEGATORS for n in window):
            val = -val * 0.8
        for x in window:
            val *= INTENS.get(x, 1)
        score += val
        hits.append(w)
    return round(math.tanh(score / 4), 3), hits[:6]


def companies_in(text):
    """DSE codes match in any case; US tickers only in capitals (so "KO" is not "ko"), names in any case."""
    found = []
    low = text.lower()
    for sym, meta in UNI.get("us_stocks", {}).items():
        if re.search(rf"\b{sym}\b", text) or any(n in low for n in [meta["name"].lower()] + meta["aliases"]):
            found.append(sym)
    for code, names in UNI["dse_aliases"].items():
        if re.search(rf"\b{code.lower()}\b", low) or any(n in low for n in names):
            found.append(code)
    return found


def classify(story, now=None):
    now = now or time.time()
    raw = story["title"] + " " + story.get("summary", "")
    text = " " + raw.lower() + " "
    assets = [a for a, terms in ASSET_TERMS.items() if any(_has(text, t) for t in terms)]
    for m in story.get("markets", []):
        if m == "gold" and "xauusd" not in assets and "gold" in text:
            assets.append("xauusd")
    cos = [story["code"]] if story.get("code") else companies_in(raw)
    topics = [t for t, terms in TOPICS.items() if any(_has(text, x) for x in terms)]
    tn, hits = tone(story["title"], story.get("summary", ""))
    impact, fired = {}, []
    for name, phrases, effects, why in RULES:
        need = NEEDS.get(name)
        if need and not any(x in assets for x in need):
            continue
        if any(p in text for p in phrases):
            fired.append({"rule": name, "why": why})
            for a, d in effects.items():
                if a == "company":
                    for c in cos:
                        impact[c] = impact.get(c, 0) + d
                elif a in assets or (a in ("xauusd", "btcusd", "ethusd", "eurusd", "gbpusd", "usdjpy", "us_stocks") and "usd" in assets) or (a == "dse" and "bd_macro" in assets):
                    impact[a] = impact.get(a, 0) + d
    for c in cos:  # company tone when no rule decided
        if c not in impact and abs(tn) > 0.25:
            impact[c] = 1 if tn > 0 else -1
    impact = {k: (1 if v > 0 else -1) for k, v in impact.items() if v}
    age_h = max(0, (now - (story.get("ts") or now)) / 3600)
    recency = math.exp(-age_h / 18)
    importance = story.get("weight", 0.7) * (0.35 + 0.15 * min(len(assets) + len(cos), 3) + 0.12 * min(len(fired), 2)
                                              + 0.1 * min(story.get("outlets", 1) - 1, 3) + 0.15 * abs(tn)) * (0.4 + 0.6 * recency)
    if story.get("disclosure"):
        importance += 0.25
    return {**story, "assets": assets, "companies": cos, "topics": topics, "tone": tn, "tone_words": hits,
            "impact": impact, "rules": fired, "importance": round(min(importance, 1.0), 3)}


def rank(stories, now=None):
    out = [classify(s, now) for s in stories]
    out = [s for s in out if s["importance"] >= RL["min_importance"] and (s["assets"] or s["companies"])]
    return sorted(out, key=lambda s: -s["importance"])
