"""python -m sector_signals collect | load | analyze | recent | ai"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import ai_news, analysis, features, report
from .collect import collect
from .store import Store

# The packaged history was scored on 2000 to March 2017, so those years are no longer unseen.
# Collected data is therefore scored only on the months after that.
FRESH_HOLDOUT = "2017-04"


def write_page(out: Path) -> None:
    """One page from whatever results are saved: the long test, and the recent one if it was run."""
    saved = lambda name: json.loads((out / name).read_text()) if (out / name).exists() else None
    (out / "index.html").write_text(report.page(saved("results.json"), saved("recent.json"), saved("power.json"),
                                                    saved("long_window_power.json")))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sector_signals", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    c = commands.add_parser("collect", help="fetch every source and add what is new")
    c.add_argument("--store", default="data", help="a folder, or s3://bucket/prefix")
    a = commands.add_parser("analyze", help="run the tests and write the results page")
    a.add_argument("--store", help="use collected data; without this, use the history inside the packages")
    a.add_argument("--as-of", help="use only values first seen by this date")
    a.add_argument("--out", default="results")
    a.add_argument("--draws", type=int, default=200, help="repeats in the luck check")
    r = commands.add_parser("recent", help="the 2008-forward test on short windows; rewrites the page with both")
    r.add_argument("--out", default="results")
    r.add_argument("--store", help="use collected data; without this, use the history inside the packages")
    l = commands.add_parser("load", help="add the data file that the AWS job makes")
    l.add_argument("file")
    l.add_argument("--store", default="data")
    n = commands.add_parser("ai", help="how industries moved after big AI launches; needs collected data")
    n.add_argument("--store", default="data")
    n.add_argument("--out", default="results")
    args = parser.parse_args(argv)

    if args.command == "collect":
        summary = collect(Store(args.store))
        for name, count in summary["series"].items():
            print(f"{name:18} {count['new']:6} new {count['revised']:5} revised")
        for name, error in summary["failed"].items():
            print(f"FAILED {name}: {error}", file=sys.stderr)
        return 1 if summary["failed"] else 0

    if args.command == "load":
        store = Store(args.store)
        for name, count in store.load_export(Path(args.file).read_bytes()).items():
            print(f"{name:18} {count:6} rows, through {store.as_of(name).index[-1]:%Y-%m-%d}")
        return 0

    if args.command == "ai":
        result = ai_news.run(Store(args.store))
        Path(args.out, "ai.json").write_text(json.dumps(result, indent=1, default=float))
        for s in result["spikes"].get("spikes", []):
            print(s["date"], s["kind"], "" if s["counted"] else "(set apart)", s["nearby"])
        print(result["spikes"].get("not_run") or f"See {Path(args.out, 'ai.json')}")
        return 0

    if args.command == "recent":
        out = Path(args.out)
        data = features.from_store(Store(args.store)) if args.store else features.from_packages_recent()
        result = analysis.recent_run(data)
        (out / "recent.json").write_text(json.dumps(result, indent=1, default=float))
        write_page(out)
        main_setting = next(s for s in result["settings"] if s["main"])
        print(f"{main_setting['held_up']} of {main_setting['pairs']} links held up over "
              f"{main_setting['months_scored']} scored months. See {out / 'index.html'}")
        return 0

    if args.store:
        data = features.from_store(Store(args.store), args.as_of)
        plan = analysis.Plan(holdout=FRESH_HOLDOUT)
    else:
        data, plan = features.from_packages(), analysis.Plan()
    result = analysis.run(data, plan, args.draws)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(result, indent=1, default=float))
    write_page(out)
    print(f"{result['pairs']} pairs tried, {result['carried']} passed in the fit years, "
          f"{result['confirmed']} held up afterwards. See {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
