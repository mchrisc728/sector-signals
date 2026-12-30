"""How often would the 2008-forward test catch a real link? Uses made-up returns with a known answer.

    python tools/short_window_power.py        # about a minute on four cores, writes results/power.json

One indicator truly moves one sector's next month by `link` for each usual-sized move in the indicator.
The other 95 pairs are noise. "Months" runs from 2008 to March 2017 (what we have) or November 2026.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from sector_signals import analysis  # noqa: E402
from sector_signals.features import Dataset  # noqa: E402

RUNS = 60


def one(job):
    seed, link, end = job
    months = pd.date_range("2006-01-31", end, freq="ME")
    rng = np.random.default_rng(seed)
    noise = lambda: pd.Series(rng.standard_normal(len(months)), months)
    indicators = pd.DataFrame({f"i{k}": noise().ewm(halflife=12).mean() for k in range(8)})
    indicators /= indicators.std()
    market = 0.008 + 0.04 * noise()
    sectors = pd.DataFrame({f"s{k}": market + 0.03 * noise() for k in range(12)})
    sectors["s0"] += link * indicators["i0"].shift(1).fillna(0)
    data = Dataset(sectors, market, indicators, "made up")
    found = analysis.rolling_pairs(data, analysis.recent_plan(data, *analysis.RECENT_MAIN))
    kept = found[found["held_up"]]
    caught = bool(((kept["indicator"] == "i0") & (kept["sector"] == "s0")).any())
    return caught, len(kept) > caught, int(found["months"].max())


if __name__ == "__main__":
    out = {"runs": RUNS, "cases": []}
    with ProcessPoolExecutor() as pool:
        for link, end in [(0.0, "2017-03-31"), (0.01, "2017-03-31"), (0.01, "2026-11-30")]:
            got = list(pool.map(one, [(seed, link, end) for seed in range(RUNS)]))
            out["cases"].append({"link": link, "months_scored": got[0][2],
                                 "caught": float(np.mean([g[0] for g in got])),
                                 "false_find": float(np.mean([g[1] for g in got]))})
    (ROOT / "results" / "power.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out["cases"], indent=1))
