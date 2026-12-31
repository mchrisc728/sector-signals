"""Lambda entry point: the same collecting run, writing to S3."""
import json
import os

from sector_signals.collect import collect, plain_words
from sector_signals.sources import SECTORS
from sector_signals.store import Store

SERIES = [f"sector_{s}" for s in SECTORS] + [
    "market_excess", "bill_return", "yield_1y", "yield_10y", "credit_spread",
    "dollar_old", "dollar_new", "oil_wti", "cpi", "unemployment"]


def handler(event, context):
    store = Store(os.environ["STORE"])
    summary = collect(store)
    answer = plain_words(summary)
    if summary["sources"]:
        answer["data_file"] = f"{store.root}/{store.export(SERIES)}"
    print(json.dumps(answer, indent=1))
    # A run you start by hand shows this answer on the page. A weekly run has nobody reading, so a failed
    # source ends it as an error, which is what sets off the optional e-mail. The good sources are saved.
    if summary["failed"] and isinstance(event, dict) and event.get("weekly"):
        raise RuntimeError(json.dumps(answer["sources"]))
    return answer
