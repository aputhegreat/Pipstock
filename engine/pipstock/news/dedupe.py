"""Group near-duplicate headlines from different outlets into one story.
Word-bigram shingles + Jaccard similarity; the story keeps every source,
and the number of outlets counts as corroboration."""

import re

STOP = set("a an the of to in on for and or as at by with from is are was were be been its it this that after over amid into new says say said".split())
WORD = re.compile(r"[a-z0-9ঀ-৿%$.]+")


def tokens(title):
    return [w for w in WORD.findall(title.lower()) if w not in STOP]


def shingles(title):
    t = tokens(title)
    return set(zip(t, t[1:])) | set(t)


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def cluster(items, threshold=0.55):
    stories = []
    for it in sorted(items, key=lambda x: -(x.get("weight") or 0)):
        sh = shingles(it["title"])
        for s in stories:
            if jaccard(sh, s["_sh"]) >= threshold:
                s["also"].append({"source": it["source"], "link": it["link"]})
                s["ts"] = min(filter(None, [s.get("ts"), it.get("ts")]), default=s.get("ts"))
                break
        else:
            stories.append({**it, "also": [], "_sh": sh})
    for s in stories:
        s.pop("_sh", None)
        s["outlets"] = 1 + len({a["source"] for a in s["also"]} - {s["source"]})
    return stories
