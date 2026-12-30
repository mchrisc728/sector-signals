"""One collecting run: ask every source, add what is new, and say what happened."""
from __future__ import annotations

import pandas as pd

from .sources import SOURCES, download
from .store import Store

FIRST_SERIES = {"bls_prices_jobs": "cpi"}


def collect(store: Store, sources=SOURCES, get=download, now=None) -> dict:
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now("UTC").tz_localize(None)
    summary = {"started": now.isoformat(timespec="seconds"), "series": {}, "failed": {}}
    for source in sources:
        try:
            since = None
            if source.name in FIRST_SERIES:
                known = store.as_of(FIRST_SERIES[source.name])
                since = known.index[-1].date() if len(known) else None
            for series_id, values in source.fetch(since, get).items():
                summary["series"][series_id] = store.add(series_id, values, now)
        except Exception as error:  # one broken source must not stop the others
            summary["failed"][source.name] = f"{type(error).__name__}: {error}"
    store.log_run(summary)
    return summary
