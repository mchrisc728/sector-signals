"""How industries moved after big AI launches, and whether payroll-heavy ones gained.

The dates sit in ai_events.csv, fixed before any return was looked at (see docs/ai-events.md).
Everything here was also written before the daily returns arrived.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .analysis import false_discovery
from .sources import INDUSTRIES, PAYROLL_CODES
from .store import Store

EVENTS = Path(__file__).with_name("ai_events.csv")
QUIET = 250          # trading days before a launch used to learn how an industry usually moves with the market
MAIN_WINDOW = 5      # the launch day and the five trading days after it
SHORT_WINDOW = 1
MIN_EVENTS = 10


def load_events(group: str = "model") -> pd.DataFrame:
    events = pd.read_csv(EVENTS, parse_dates=["date"])
    return events[events["group"] == group].reset_index(drop=True)


def daily(store: Store) -> tuple[pd.DataFrame, pd.Series]:
    industries = pd.DataFrame({i: store.as_of(f"daily49_{i}") for i in INDUSTRIES})
    market = store.as_of("daily_market_excess") + store.as_of("daily_bill_return")
    both = industries.index.intersection(market.dropna().index)
    return industries.loc[both], market.loc[both]


def surprise(returns: pd.DataFrame, market: pd.Series, start: int, window: int) -> pd.Series | None:
    """Each industry's return over the window beyond its usual link with the market."""
    if start < QUIET or start + window >= len(market):
        return None
    before, after = slice(start - QUIET, start), slice(start, start + window + 1)
    m = market.values[before]
    r = returns.values[before]
    slope = ((m - m.mean()) @ (r - r.mean(axis=0))) / ((m - m.mean()) @ (m - m.mean()))
    extra = returns.values[after] - slope * market.values[after][:, None]
    return pd.Series(extra.sum(axis=0), returns.columns)


def positions(market: pd.Series, dates) -> list[int]:
    """The first trading day on or after each date."""
    return [int(market.index.searchsorted(d)) for d in dates]


def rank_link(share: pd.Series, move: pd.Series) -> float:
    """Rank correlation: above zero when payroll-heavy industries did better."""
    both = pd.concat([share, move], axis=1).dropna().rank()
    return float(both.corr().iloc[0, 1])


def study(returns: pd.DataFrame, market: pd.Series, dates, share: pd.Series, window: int = MAIN_WINDOW,
          draws: int = 1000, seed: int = 7) -> dict:
    """Average move over the launches, compared with the same number of ordinary dates drawn at random."""
    spots = [p for p in positions(market, dates) if p + window < len(market)]
    moves = pd.DataFrame([surprise(returns, market, p, window) for p in spots])
    if len(moves) < MIN_EVENTS:
        raise ValueError(f"only {len(moves)} launches fall inside the data; {MIN_EVENTS} are needed")
    rng = np.random.default_rng(seed)
    near = {q for p in spots for q in range(p - window, p + window + 1)}
    calm = [q for q in range(max(QUIET, min(spots) - 60), len(market) - window) if q not in near]
    pool = pd.DataFrame([surprise(returns, market, q, window) for q in calm])
    links = pd.Series([rank_link(share, row) for _, row in pool.iterrows()])
    picks = rng.integers(0, len(calm), (draws, len(moves)))
    luck = pool.values[picks].mean(axis=1)
    average = moves.mean()
    beyond = (np.abs(luck - pool.values.mean(axis=0)) >= np.abs(average.values - pool.values.mean(axis=0))).mean(axis=0)
    p = pd.Series((beyond * draws + 1) / (draws + 1), returns.columns)
    q = false_discovery(p)
    link = float(np.mean([rank_link(share, row) for _, row in moves.iterrows()]))
    link_luck = links.values[picks].mean(axis=1)
    return {
        "launches": len(moves), "window": window,
        "industries": [{"industry": i, "average": float(average[i]), "times_up": int((moves[i] > 0).sum()),
                        "p": float(p[i]), "q": float(q[i])} for i in average.sort_values(ascending=False).index],
        "payroll_link": link,
        "payroll_link_luck_range": [float(np.quantile(link_luck, .025)), float(np.quantile(link_luck, .975))],
        "payroll_link_p": float((np.sum(np.abs(link_luck - link_luck.mean()) >= abs(link - link_luck.mean())) + 1) / (draws + 1)),
    }


def long_run(returns: pd.DataFrame, market: pd.Series, share: pd.Series, start="2022-12-01") -> dict:
    """The third of industries with the most payroll against the third with the least, since ChatGPT."""
    ranked = share.dropna().sort_values()
    third = len(ranked) // 3
    low, high = list(ranked.index[:third]), list(ranked.index[-third:])
    month = lambda x: (1 + x.loc[start:]).groupby(pd.Grouper(freq="ME")).prod() - 1
    gap = month(returns[high]).mean(axis=1) - month(returns[low]).mean(axis=1)
    m = month(market)
    centred = m - m.mean()
    slope = (centred @ gap) / (centred @ centred)
    extra = gap - slope * m
    t = extra.mean() / (extra.std(ddof=2) / math.sqrt(len(extra)))
    return {"months": len(gap), "high_payroll": high, "low_payroll": low, "yearly_gap": float(gap.mean() * 12),
            "yearly_gap_beyond_market": float(extra.mean() * 12), "t": float(t)}


def run(store: Store) -> dict:
    returns, market = daily(store)
    share = pd.Series({i: store.as_of(f"payroll_share_{i}").iloc[-1] for i in PAYROLL_CODES
                       if len(store.as_of(f"payroll_share_{i}"))})
    events = load_events()
    return {"through": str(market.index[-1].date()), "payroll_share": share.sort_values(ascending=False).to_dict(),
            "main": study(returns, market, events["date"], share),
            "short": study(returns, market, events["date"], share, SHORT_WINDOW),
            "long_run": long_run(returns, market, share)}
