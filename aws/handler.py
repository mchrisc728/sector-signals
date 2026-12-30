"""Lambda entry point: the same collecting run, writing to S3."""
import json
import os

from sector_signals.collect import collect
from sector_signals.store import Store


def handler(event, context):
    summary = collect(Store(os.environ["STORE"]))
    print(json.dumps(summary))
    if summary["failed"]:  # the good sources are already saved; this makes the alarm fire
        raise RuntimeError(f"sources failed: {summary['failed']}")
    return summary
