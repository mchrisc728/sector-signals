"""How often the one- and two-quarter AI test is fooled by luck, and how often it would catch a real effect.

    PYTHONPATH=. python tools/long_window_power.py

Made-up markets with the 20 real launch dates. An effect is spread evenly over the first quarter after each launch.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from sector_signals import ai_news
from sector_signals.sources import PAYROLL_CODES

DAYS = pd.bdate_range("2021-06-01", "2026-11-30")
SHARE = pd.Series(np.linspace(0.05, 0.60, len(PAYROLL_CODES)), list(PAYROLL_CODES))
DATES = ai_news.load_events()["date"]
HEAVY = SHARE.sort_values().index[-9:]


def once(rng, effect):
    """Industries share a market and a slow-moving payroll factor, so their gap wanders as real ones do."""
    market = pd.Series(0.0004 + 0.01 * rng.standard_normal(len(DAYS)), DAYS)
    factor = 0.004 * rng.standard_normal(len(DAYS))
    tilt = (SHARE - SHARE.mean()) / SHARE.std()
    returns = pd.DataFrame({i: market + tilt[i] * factor + 0.01 * rng.standard_normal(len(DAYS)) for i in SHARE.index})
    if effect:
        for p in ai_news.positions(market, DATES):
            returns.iloc[p + 1:p + 64, [returns.columns.get_loc(i) for i in HEAVY]] += effect / 63
    return {q: ai_news.longer(returns, market, DATES, SHARE, w)["p"] for q, w in ai_news.QUARTERS.items()}


if __name__ == "__main__":
    runs, out = int(sys.argv[1]) if len(sys.argv) > 1 else 300, {"runs": 0, "found": {}}
    out["runs"] = runs
    for effect in (0.0, 0.03, 0.06, 0.10):
        rng = np.random.default_rng(11)
        hits = pd.DataFrame([once(rng, effect) for _ in range(runs)]) < 0.05
        out["found"][f"{effect:.0%}"] = hits.mean().round(3).to_dict()
        print(effect, out["found"][f"{effect:.0%}"], flush=True)
    Path("results/long_window_power.json").write_text(json.dumps(out, indent=1))
