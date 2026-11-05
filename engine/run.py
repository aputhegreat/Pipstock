#!/usr/bin/env python3
"""Pipstock engine command line.

  python run.py all                 run every job in order
  python run.py prices|candles|macro|calendar|news|analysis|track|dse|us|brief|backtest|alerts
  python run.py all --offline       use fixtures/ instead of the internet (for testing)

Scheduling suggestions are in deploy/crontab.txt and deploy/github-actions.yml."""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", choices=["all", "prices", "candles", "macro", "calendar", "news", "analysis", "track", "dse", "us", "brief", "backtest", "alerts", "bdt", "treasury"])
    ap.add_argument("--offline", action="store_true", help="read fixtures/ instead of the network")
    a = ap.parse_args()
    if a.offline:
        os.environ["PIPSTOCK_OFFLINE"] = "1"
    from pipstock import pipeline as p  # import after the offline flag is set
    t0 = time.time()
    jobs = {"all": p.run_all, "prices": p.job_prices, "candles": p.job_candles, "macro": p.job_macro, "calendar": p.job_calendar,
            "news": p.job_news, "analysis": p.job_analysis, "track": p.job_track, "dse": p.job_dse, "us": lambda: p.job_us(force=True), "brief": p.job_brief, "backtest": lambda: p.job_backtest(force=True), "alerts": p.job_alerts, "bdt": p.job_bdt, "treasury": p.job_treasury}
    if a.job == "all":
        jobs[a.job]()
    else:
        p.safe(a.job, jobs[a.job])
        p.save_status()
    print(f"{a.job} finished in {time.time() - t0:.1f}s")
    for k, v in sorted(p._status.items()):
        print(f"  {'OK ' if v['ok'] else 'ERR'} {k}: {', '.join(f'{x}={y}' for x, y in v.items() if x not in ('ok', 'at'))}")


if __name__ == "__main__":
    main()
