"""Days when AI was read about and reported on far more than usual, and what kind of story each one was.

The rule and the labels use attention data only and were fixed before any daily return was looked at
(see docs/ai-events.md). A day's label never uses what stocks did.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .ai_news import load_events
from .store import Store

STORIES = Path(__file__).with_name("ai_stories.csv")
FIRST = pd.Timestamp("2022-11-01")
WEEKS = 8            # a usual day is the middle one of the same weekday over the eight weeks before
JUMP = 1.25          # a spike is at least a quarter above usual
RECORD = 60          # and the biggest jump of the last 60 days
APART = 14           # days before another spike may count, so the five-day windows don't share days
THEME = 1.25         # a theme marks a spike when its share of AI stories is a quarter above usual
LAUNCH_DAYS = 3      # a launch explains a spike on its day or in the three days after
READS = ["ai_reads_topic", "ai_reads_products", "ai_reads_companies"]


def against_usual(series: pd.Series) -> pd.Series:
    """Log of each day's value over its usual level. Uses earlier days only."""
    daily = series.where(series > 0).asfreq("D")
    past = pd.concat([daily.shift(7 * w) for w in range(1, WEEKS + 1)], axis=1)
    usual = past.median(axis=1).where(past.notna().sum(axis=1) >= WEEKS // 2 + 1)
    return np.log(daily / usual)


def load(store: Store) -> dict[str, pd.Series]:
    names = [*READS, "ai_reads_fear", "ai_news_stories", "ai_news_fear", "ai_news_market", "ai_news_launch", "news_all"]
    return {n: s for n in names if len(s := store.as_of(n))}


def news_share(data: dict[str, pd.Series], count: str, of: str) -> pd.Series:
    """A share of stories, blank on days when the archive itself was mostly down."""
    watched = data["news_all"].asfreq("D")
    working = watched > watched.rolling(56, min_periods=20).median() / 3
    return (data[count] / data[of]).reindex(watched.index).where(working)


def attention(data: dict[str, pd.Series]) -> pd.DataFrame:
    """How far reading and reporting stood above usual each day, and the average of the two."""
    missing = [r for r in READS if r not in data]
    if missing:
        raise ValueError(f"no Wikipedia views for {', '.join(missing)}, so spikes can't be found")
    out = pd.DataFrame({"read": pd.concat([against_usual(data[r]) for r in READS], axis=1).mean(axis=1, skipna=False)})
    if "ai_news_stories" in data and "news_all" in data:
        out["reported"] = against_usual(news_share(data, "ai_news_stories", "news_all"))
    out["both"] = out.mean(axis=1, skipna=False)
    return out


def find_spikes(score: pd.DataFrame) -> pd.DatetimeIndex:
    """The first day of each jump. Every condition looks backward, so later data never moves an old spike."""
    both = score["both"]
    record = both >= both.rolling(RECORD, min_periods=1).max()
    ready = both.index[record & (both >= np.log(JUMP)) & (score.drop(columns="both") > 0).all(axis=1) & (both.index >= FIRST)]
    found: list[pd.Timestamp] = []
    for day in ready:
        if not found or (day - found[-1]).days >= APART:
            found.append(day)
    return pd.DatetimeIndex(found)


def label(data: dict[str, pd.Series], spikes: pd.DatetimeIndex) -> pd.DataFrame:
    launches = load_events()
    named = pd.concat([pd.read_csv(STORIES, parse_dates=["date"]),
                       *(load_events(g) for g in ("model", "known_for_market"))])
    rise = {}
    for theme in ("market", "launch", "fear"):
        if f"ai_news_{theme}" in data and "ai_news_stories" in data and "news_all" in data:
            share = news_share(data, f"ai_news_{theme}", "ai_news_stories").rolling(2, min_periods=1).mean()
            rise[theme] = np.exp(against_usual(share))
    if "fear" not in rise and "ai_reads_fear" in data:   # no news themes: compare the warning pages with the main ones
        rise["fear"] = np.exp(against_usual(data["ai_reads_fear"]) - against_usual(data["ai_reads_topic"]))
    rows = []
    for day in spikes:
        near = lambda dates: (day - dates).dt.days.between(0, LAUNCH_DAYS)
        up = {t: bool(r.get(day, np.nan) >= THEME) for t, r in rise.items()}
        launch, scary = bool(near(launches["date"]).any()) or up.get("launch", False), up.get("fear", False)
        kind = ("market story" if up.get("market") else "launch and scary" if launch and scary else
                "launch" if launch else "scary story" if scary else "something else")
        rows.append({"date": day, "kind": kind, "nearby": "; ".join(named.loc[near(named["date"]), "name"])})
    return pd.DataFrame(rows, columns=["date", "kind", "nearby"])


def study_dates(store: Store) -> dict:
    data = load(store)
    score = attention(data)
    spikes = label(data, find_spikes(score))
    launches = load_events()
    launches = launches[launches["date"] <= score["both"].last_valid_index()]
    gap = lambda day: (spikes["date"] - day).dt.days
    drew = [bool(gap(d).between(0, LAUNCH_DAYS).any()) for d in launches["date"]]
    return {
        "spikes": spikes, "uses_news": "reported" in score, "can_spot_market_stories": "ai_news_market" in data,
        "days_without_a_score": int(score.loc[FIRST:, "both"].isna().sum()),
        "launches_with_a_spike": launches.loc[drew, "name"].tolist(),
        "launches_without": [{"name": n, "times_usual": None if np.isnan(best := score["both"].reindex(
            pd.date_range(d, periods=LAUNCH_DAYS + 1)).max()) else float(np.exp(best))}
            for d, n in launches.loc[[not x for x in drew], ["date", "name"]].itertuples(index=False)],
    }
