"""Run every browser test and fail if any reports a problem.

Each test prints lines such as "1440 ... errors []" and "overflow false". This runner
fails the build when a test exits non-zero, prints a non-empty error list, reports
page overflow, or prints nothing that looks like a result.

    python3 tests/run_all.py            (after build_live.py has written live/index.html)
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = ["sweep2", "sweep3", "calc", "mkt", "theme", "wl", "news", "caltest", "learn", "bnfont", "live", "company", "voice", "voicemic", "tools", "compare", "ipo", "heatmap", "money", "funds", "bdt", "ann", "holders", "a11y", "backup", "sync", "greet", "loan", "zakat", "networth", "dps", "dividends", "rentbuy", "backtest", "pay", "license", "treasury", "serverhard", "csp", "audit2", "livegold", "international", "country", "push", "livedata", "plans", "cron", "security", "legal", "health", "perf", "values", "pwa", "fuzz"]
IGNORED = ("Failed to load resource",)  # tests block outside requests on purpose (fonts, CDNs)


def problems(out):
    found = []
    for m in re.finditer(r"errors (\[[^\]]*\])", out):
        items = [x for x in re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1)) if not any(i in x for i in IGNORED)]
        if items:
            found.append("errors: " + "; ".join(items)[:300])
    if re.search(r"overflow true", out):
        found.append("page wider than the screen")
    for m in re.finditer(r"overflow (\[[^\]]+\])", out):
        found.append("overflow on " + m.group(1))
    for m in re.finditer(r'"over":(\[[^\]]+\])', out):
        found.append("overflow on " + m.group(1))
    return found


def main():
    failed = 0
    for name in TESTS:
        path = os.path.join(HERE, name + ".js")
        if not os.path.exists(path):
            continue
        r = subprocess.run(["node", path], capture_output=True, text=True, timeout=900, cwd=os.environ.get("TEST_OUT", HERE))
        out = r.stdout + r.stderr
        bad = problems(out)
        if r.returncode != 0 and not bad:
            tail = " / ".join(l.strip() for l in out.strip().splitlines()[-4:])[:400] if out.strip() else ""
            bad.append(f"exit code {r.returncode}: {tail}")
        elif not re.search(r"errors \[|nFallbacks|unsupported:", out):
            bad.append("no result printed")
        print(("FAIL " if bad else "ok   ") + name + ("" if not bad else ": " + " | ".join(bad)))
        if bad and os.environ.get("GITHUB_ACTIONS"):
            msg = " | ".join(bad).replace("%", "%25").replace("\n", " ")[:900]
            print(f"::error title=browser test {name}::{msg}")
        failed += bool(bad)
    print(f"{len(TESTS) - failed}/{len(TESTS)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
