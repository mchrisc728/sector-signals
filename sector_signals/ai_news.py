"""How industries moved after big AI launches, and whether payroll-heavy ones gained.

The launch dates sit in ai_events.csv. Attention spikes come from ai_attention.py. Both rules, and everything here,
were fixed before any daily return was looked at (see docs/ai-events.md).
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
LAGS = 10
QUARTERS = {"one quarterly report": 63, "two quarterly reports": 126}   # trading days
MOVED_FIRST = 2      # a spike is set apart if the market had just moved over twice its usual three-day amount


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
          draws: int = 1000, seed: int = 7, skip: int = 0) -> dict:
    """Average move over the dates, compared with the same number of ordinary dates drawn at random.

    With skip=1 counting starts the day after and ends on the same day as before."""
    spots, window = [p + skip for p in positions(market, dates)], window - skip
    spots = sorted({p for p in spots if p + window < len(market)})
    moves = pd.DataFrame([surprise(returns, market, p, window) for p in spots])
    if len(moves) < MIN_EVENTS:
        raise ValueError(f"only {len(moves)} dates fall inside the data; {MIN_EVENTS} are needed")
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


def market_moved_first(market: pd.Series, dates) -> list[bool]:
    """Whether the whole market made a big move in the three trading days before each date."""
    three = np.log1p(market).rolling(3).sum()
    usual = three.rolling(QUIET).std()
    return [bool(abs(three.iloc[p - 1]) > MOVED_FIRST * usual.iloc[p - 1]) for p in positions(market, dates)]


def longer(returns: pd.DataFrame, market: pd.Series, dates, share: pd.Series, window: int) -> dict:
    """Payroll-heavy industries minus payroll-light ones over one or two quarters after each date.

    These windows overlap, so they are not separate pieces of evidence and are never averaged as if they were. Each
    trading day is used once instead: did payroll-heavy industries gain more on days that sat inside more windows?"""
    ranked = share.dropna().sort_values()
    third = len(ranked) // 3
    gap = returns[ranked.index[-third:]].mean(axis=1) - returns[ranked.index[:third]].mean(axis=1)
    spots = [p for p in sorted(set(positions(market, dates))) if p < len(market)]
    out = {"dates": len(spots), "window": window, "p": None}
    if len(spots) < MIN_EVENTS:
        return out
    live = np.zeros(len(market))
    for p in spots:
        live[p:p + window + 1] += 1
    days = slice(max(spots[0] - QUIET, 0), None)       # a year before the first date, then everything since
    x = np.column_stack([np.ones(len(market)), market.values, live])[days]
    y = gap.values[days]
    inverse = np.linalg.inv(x.T @ x)
    beta = inverse @ x.T @ y
    scores = x * (y - x @ beta)[:, None]
    middle = scores.T @ scores
    for lag in range(1, LAGS + 1):                     # Newey-West: neighboring days may move together
        cross = scores[lag:].T @ scores[:-lag]
        middle += (1 - lag / (LAGS + 1)) * (cross + cross.T)
    error = math.sqrt((inverse @ middle @ inverse)[2, 2])
    width = window + 1
    return {**out, "extra_gap_per_window": float(beta[2] * width),
            "likely_range": [float((beta[2] - 1.96 * error) * width), float((beta[2] + 1.96 * error) * width)],
            "p": math.erfc(abs(beta[2] / error) / math.sqrt(2)),
            "most_windows_open_at_once": int(live.max()), "separate_windows": round((len(market) - spots[0]) / width, 1)}


def spike_study(store: Store, returns: pd.DataFrame, market: pd.Series, share: pd.Series) -> dict:
    """The main test: how industries moved around jumps in attention, with stock-driven ones set apart."""
    from .ai_attention import study_dates
    found = study_dates(store)
    spikes = found["spikes"]
    spikes = spikes[spikes["date"] <= market.index[-1]].reset_index(drop=True)
    spikes["market_first"] = market_moved_first(market, spikes["date"])
    spikes["counted"] = ~spikes["market_first"] & (spikes["kind"] != "market story")
    out = {**found, "spikes": spikes.assign(date=spikes["date"].dt.strftime("%Y-%m-%d")).to_dict("records")}
    counted = spikes[spikes["counted"]]
    groups = {"all": counted, "launch": counted[counted["kind"] == "launch"],
              "scary": counted[counted["kind"] == "scary story"], "set_apart": spikes[~spikes["counted"]]}
    for name, rows in groups.items():
        block = {"dates": len(rows)}
        try:
            block["from_the_day"] = study(returns, market, rows["date"], share)
            block["from_the_day_after"] = study(returns, market, rows["date"], share, skip=1)
        except ValueError as few:  # too few to test
            block["no_test"] = str(few)
        block["longer"] = {q: longer(returns, market, rows["date"], share, w) for q, w in QUARTERS.items()}
        out[name] = block
    return out


def run(store: Store) -> dict:
    returns, market = daily(store)
    share = pd.Series({i: store.as_of(f"payroll_share_{i}").iloc[-1] for i in PAYROLL_CODES
                       if len(store.as_of(f"payroll_share_{i}"))})
    events = load_events()
    try:
        spikes = spike_study(store, returns, market, share)
    except ValueError as reason:       # the attention sources haven't come in yet
        spikes = {"not_run": str(reason)}
    return {"through": str(market.index[-1].date()), "spikes": spikes, "payroll_share": share.sort_values(ascending=False).to_dict(),
            "main": study(returns, market, events["date"], share),
            "short": study(returns, market, events["date"], share, SHORT_WINDOW),
            "longer": {q: longer(returns, market, events["date"], share, w) for q, w in QUARTERS.items()},
            "long_run": long_run(returns, market, share)}
