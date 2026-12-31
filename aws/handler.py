"""Lambda entry point: the same collecting run, writing to S3."""
import json
import os

from sector_signals.collect import collect, plain_words
from sector_signals.sources import ALL_SERIES
from sector_signals.store import Store


def handler(event, context):
    store = Store(os.environ["STORE"])
    summary = collect(store)
    answer = plain_words(summary)
    if summary["sources"]:
        answer["data_file"] = f"{store.root}/{store.export(ALL_SERIES)}"
    print(json.dumps(answer, indent=1))
    # A run you start by hand shows this answer on the page. A weekly run has nobody reading, so a failed
    # source ends it as an error, which is what sets off the optional e-mail. The good sources are saved.
    if (summary["failed"] or summary["missing"]) and isinstance(event, dict) and event.get("weekly"):
        raise RuntimeError(json.dumps(answer["sources"]))
    return answer
