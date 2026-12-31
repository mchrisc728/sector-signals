"""One collecting run: ask every source, add what is new, and say what happened."""
from __future__ import annotations

import pandas as pd

from .sources import SOURCES, download
from .store import Store

# These sources can be asked for recent years only, once this series is in the store.
FIRST_SERIES = {"bls_prices_jobs": "cpi", "bls_layoffs_payrolls": "jobs_all"}


def collect(store: Store, sources=SOURCES, get=download, now=None) -> dict:
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now("UTC").tz_localize(None)
    summary = {"started": now.isoformat(timespec="seconds"), "sources": {}, "series": {}, "missing": {}, "kept": {}, "why": {}, "failed": {}}
    for source in sources:
        try:
            since = None
            if source.name in FIRST_SERIES:
                known = store.as_of(FIRST_SERIES[source.name])
                since = known.index[-1].date() if len(known) else None
            if source.slow:
                held = {i: store.as_of(i) for i in source.series}
                since = {i: s.index[-1].date() for i, s in held.items() if len(s)}
            fetched = source.fetch(since, get)
            for series_id, values in fetched.items():
                summary["series"][series_id] = {
                    **store.add(series_id, values, now), "through": f"{values.index[-1]:%Y-%m-%d}"}
            summary["sources"][source.name] = list(fetched)
            fresh = [i for i in getattr(fetched, "fresh", ()) if i not in fetched]
            if fresh:
                summary["kept"][source.name] = fresh
            missing = [i for i in source.series if i not in fetched and i not in fresh]
            if getattr(fetched, "why", "") and missing:
                summary["why"][source.name] = fetched.why
            if missing:
                summary["missing"][source.name] = missing
        except Exception as error:  # one broken source must not stop the others
            summary["failed"][source.name] = f"{type(error).__name__}: {error}"
    store.log_run(summary)
    return summary


def plain_words(summary: dict) -> dict:
    """The run as someone reads it on the AWS page: each source, and up to which month it goes."""
    lines = {}
    for name, ids in summary["sources"].items():
        if not ids:
            lines[name] = "OK, already up to date"
            continue
        rows = [summary["series"][i] for i in ids]
        through = sorted({row["through"][:7] for row in rows})
        lines[name] = (f"OK, through {' and '.join(through)}, {sum(r['new'] for r in rows):,} new values, "
                       f"{sum(r['revised'] for r in rows):,} changed")
        if name in summary["missing"]:
            lines[name] = f"PARTLY, missing {', '.join(summary['missing'][name])}. The rest: {lines[name]}"
        if name in summary["why"]:
            lines[name] += f". Last problem: {summary['why'][name]}"
    for name, error in summary["failed"].items():
        lines[name] = f"FAILED: {error}"
    total = len(summary["sources"]) + len(summary["failed"])
    return {"result": f"{len(summary['sources'])} of {total} sources came in", "sources": lines}
