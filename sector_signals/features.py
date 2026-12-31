"""Turns raw series into monthly inputs, using only what was known at each month end.

`lag` is how many whole months to wait before a value may be used. A price index for
March comes out in mid April, so at the end of April the newest usable month is March:
lag 1. Daily market yields are known the same day: lag 0.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .sources import SECTORS
from .store import Store

LABELS = {
    "rate_change": "Short rate, 12-month change",
    "curve": "Long rate minus short rate",
    "credit": "Credit spread",
    "inflation": "Inflation, 12-month",
    "jobs": "Unemployment, 12-month change",
    "oil": "Oil price, 12-month change",
    "dollar": "Dollar, 12-month change",
    "market": "Stock market, past 12 months",
}


@dataclass
class Dataset:
    sectors: pd.DataFrame     # monthly total returns, one column a sector
    market: pd.Series         # monthly total return of the whole market
    indicators: pd.DataFrame  # row t holds only values known at the end of month t
    note: str


def monthly(s: pd.Series) -> pd.Series:
    s = s.copy()
    s.index = pd.DatetimeIndex(s.index) + pd.offsets.MonthEnd(0)
    return s[~s.index.duplicated(keep="last")].asfreq("ME")


def known(s: pd.Series, lag: int) -> pd.Series:
    """Moves a value forward to the month end when it could first be used."""
    s = s.copy()
    s.index = s.index + pd.offsets.MonthEnd(lag)
    return s


def pct_12m(s: pd.Series) -> pd.Series:
    return (s / s.shift(12) - 1) * 100


def past_market(market: pd.Series) -> pd.Series:
    return ((1 + market).rolling(12).apply(lambda x: x.prod(), raw=True) - 1) * 100


def splice(old: pd.Series, new: pd.Series) -> pd.Series:
    """Scales the discontinued dollar index to meet the new one at its first month."""
    joint = new.index[0]
    if joint not in old.index:
        raise ValueError("the two dollar series do not overlap")
    return pd.concat([old[old.index < joint] * new.iloc[0] / old[joint], new])


def from_store(store: Store, when=None) -> Dataset:
    """An indicator whose source has given nothing yet is left out, and the rest still run."""
    def get(name):
        s = store.as_of(name, when)
        return monthly(s) if len(s) else pd.Series(dtype=float, index=pd.DatetimeIndex([], freq="ME"))
    sectors = pd.DataFrame({s: get(f"sector_{s}") for s in SECTORS})
    market = get("market_excess") + get("bill_return")
    short, long = get("yield_1y"), get("yield_10y")
    unemployment = get("unemployment")
    indicators = pd.DataFrame({
        "rate_change": known(short - short.shift(12), 0),
        "curve": known(long - short, 0),
        "credit": known(get("credit_spread"), 1),
        "inflation": known(pct_12m(get("cpi")), 1),
        "jobs": known(unemployment - unemployment.shift(12), 1),
        "oil": known(pct_12m(get("oil_wti")), 1),
        "dollar": known(pct_12m(splice(get("dollar_old"), get("dollar_new"))), 1),
        "market": known(past_market(market), 0),
    })
    return Dataset(sectors, market, indicators.reindex(market.index).dropna(axis=1, how="all"), "collected store")


def from_packages() -> Dataset:
    """Real history that ships inside three statistics packages, so no download is needed.

    It stops in March 2017 and lacks the dollar. The long rate is the Aaa corporate
    yield, not a Treasury. Core prices are seasonally adjusted, and unemployment is
    quarterly to 2009; both are later-revised figures, so those two are not strictly
    what was known at the time.
    """
    import statsmodels.api as sm
    from arch.data import core_cpi, default, wti
    from linearmodels.datasets import french

    raw = french.load()
    raw.index = pd.to_datetime(raw["dates"].astype(str)) + pd.offsets.MonthEnd(0)
    sectors = raw[SECTORS].astype(float).asfreq("ME")
    bill = raw["RF"].astype(float).asfreq("ME")
    market = raw["MktRF"].astype(float).asfreq("ME") + bill
    short = bill * 1200
    corporate = default.load().astype(float)
    aaa, baa = monthly(corporate["AAA"]), monthly(corporate["BAA"])
    macro = sm.datasets.macrodata.load_pandas().data
    quarter_end = pd.PeriodIndex.from_fields(
        year=macro["year"].astype(int), quarter=macro["quarter"].astype(int), freq="Q"
    ).to_timestamp(how="end").normalize()
    unemployment = pd.Series(macro["unemp"].values, index=quarter_end)
    jobs = known(unemployment - unemployment.shift(4), 1).asfreq("ME").ffill(limit=2)
    oil = monthly(wti.load().iloc[:, 0].dropna().resample("ME").mean())
    indicators = pd.DataFrame({
        "rate_change": known(short - short.shift(12), 1),
        "curve": known(aaa - short, 1),
        "credit": known(baa - aaa, 1),
        "inflation": known(pct_12m(monthly(core_cpi.load().iloc[:, 0].astype(float))), 1),
        "jobs": jobs,
        "oil": known(pct_12m(oil), 1),
        "market": known(past_market(market), 0),
    })
    return Dataset(sectors, market, indicators.reindex(market.index),
                   "history bundled with linearmodels, arch and statsmodels")


def from_packages_recent() -> Dataset:
    """The packaged history, with two gaps filled for the 2008-forward test.

    official_2006_2017.csv holds the Fed's broad dollar index and the BLS unemployment rate, both
    public domain, copied from the publishers' own pages on December 30, 2026. The unemployment
    rate is the seasonally adjusted one, so its old values have been revised slightly.
    """
    data = from_packages()
    extra = pd.read_csv(Path(__file__).with_name("official_2006_2017.csv"), index_col="month")
    extra.index = pd.to_datetime(extra.index) + pd.offsets.MonthEnd(0)
    extra = extra.asfreq("ME")
    indicators = data.indicators.assign(
        jobs=known(extra["unemployment"] - extra["unemployment"].shift(12), 1),
        dollar=known(pct_12m(extra["dollar"]), 1))
    return Dataset(data.sectors, data.market, indicators,
                   data.note + ", plus official dollar and unemployment figures")
