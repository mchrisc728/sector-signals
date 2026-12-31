"""Did an indicator come before a sector beat, or trail, the market?

"More profitable" is measured as the sector's total return minus the whole market's,
over the months that follow. All choices below were fixed before any result was seen.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .features import LABELS, Dataset
from .sources import SECTOR_NAMES


@dataclass(frozen=True)
class Plan:
    horizon: int = 3            # months ahead
    fit_start: str = "1950-01"
    holdout: str = "2000-01"    # this month and later are never used to choose anything
    fdr: float = 0.10           # share of false finds tolerated among the picks from the fit years
    alpha: float = 0.05         # bar in the held-out years, after correcting for the number carried
    min_months: int = 120
    top: int = 3                # sectors held in the trading test
    cost: float = 0.001         # 0.10% of every dollar traded
    window: int | None = None   # fit on only this many recent months; None means all since fit_start


def ahead(returns: pd.DataFrame | pd.Series, horizon: int):
    """Compounded return over the `horizon` months after each date."""
    growth = 1 + returns
    out = growth.shift(-1)
    for step in range(2, horizon + 1):
        out = out * growth.shift(-step)
    return out - 1


def target(data: Dataset, horizon: int) -> pd.DataFrame:
    return ahead(data.sectors, horizon).sub(ahead(data.market, horizon), axis=0)


def slope_test(x: np.ndarray, y: np.ndarray, lags: int) -> tuple[float, float, float]:
    """Slope of y on standardised x, with a Newey-West t value and two-sided p value.

    Targets three months long overlap from month to month, which makes ordinary
    t values too large. Newey-West widens the error to allow for that.
    """
    spread = x.std()
    if len(x) < 10 or spread < 1e-12:
        return math.nan, math.nan, math.nan
    z = (x - x.mean()) / spread
    slope = (z @ y) / (z @ z)
    scores = z * (y - y.mean() - slope * z)
    total = scores @ scores
    for lag in range(1, lags + 1):
        total += 2 * (1 - lag / (lags + 1)) * (scores[lag:] @ scores[:-lag])
    t = slope / (math.sqrt(total) / (z @ z))
    return slope, t, math.erfc(abs(t) / math.sqrt(2))


def false_discovery(p: pd.Series) -> pd.Series:
    """Benjamini-Hochberg q values: p values corrected for how many tests were run."""
    ranked = p.dropna().sort_values()
    q = ranked * len(ranked) / np.arange(1, len(ranked) + 1)
    return q[::-1].cummin()[::-1].clip(upper=1).reindex(p.index)


def pair_tests(data: Dataset, plan: Plan) -> pd.DataFrame:
    """Every indicator against every sector, in the fit years and then the held-out years."""
    y_all = target(data, plan.horizon)
    split = pd.Period(plan.holdout, "M").to_timestamp(how="start")
    # A fit row must have finished before the held-out years begin.
    last_fit = split - pd.offsets.MonthEnd(1) - pd.offsets.MonthEnd(plan.horizon)
    lags = plan.horizon + 1
    rows = []
    for indicator in data.indicators:
        for sector in y_all:
            pair = pd.concat([data.indicators[indicator], y_all[sector]], axis=1).dropna().loc[plan.fit_start:]
            fit, held = pair.loc[:last_fit].values, pair.loc[split:].values
            if len(fit) < plan.min_months or len(held) < 60:
                continue
            b, t, p = slope_test(fit[:, 0], fit[:, 1], lags)
            hb, ht, hp = slope_test(held[:, 0], held[:, 1], lags)
            rows.append(dict(indicator=indicator, sector=sector, months=len(fit), slope=b, t=t, p=p,
                             held_months=len(held), held_slope=hb, held_t=ht, held_p=hp))
    out = pd.DataFrame(rows)
    out["q"] = false_discovery(out["p"])
    out["carried"] = out["q"] < plan.fdr
    same_way = np.sign(out["slope"]) == np.sign(out["held_slope"])
    # The direction was fixed in the fit years, so the held-out test is one-sided.
    one_sided = pd.Series(np.where(same_way, out["held_p"] / 2, 1 - out["held_p"] / 2), out.index)
    out["held_q"] = false_discovery(one_sided.where(out["carried"]))
    out["same_direction"] = same_way
    out["confirmed"] = out["carried"] & same_way & (out["held_q"] < plan.alpha)
    return out


def luck_check(data: Dataset, plan: Plan, draws: int = 200, seed: int = 7) -> dict:
    """Repeats the whole search with each indicator slid to the wrong dates.

    Sliding keeps an indicator's own slow swings but breaks any link to sectors, so
    this shows how many "finds" the same search makes from luck alone.
    """
    rng = np.random.default_rng(seed)
    carried, confirmed = [], []
    for _ in range(draws):
        slid = {}
        for name in data.indicators:
            s = data.indicators[name].dropna()
            slid[name] = pd.Series(np.roll(s.values, rng.integers(36, len(s) - 36)), s.index)
        fake = Dataset(data.sectors, data.market,
                       pd.DataFrame(slid).reindex(data.market.index), "slid")
        found = pair_tests(fake, plan)
        carried.append(int(found["carried"].sum()))
        confirmed.append(int(found["confirmed"].sum()))
    return {"draws": draws, "carried": carried, "confirmed": confirmed}


def forecasts(data: Dataset, plan: Plan) -> tuple[pd.DataFrame, pd.DataFrame]:
    """At each held-out month, forecasts from earlier finished months only.

    Returns (indicator forecast, plain past average). The indicator forecast is the mean of
    one-indicator regressions, which is steadier than one regression on all of them.
    """
    y = target(data, plan.horizon).loc[plan.fit_start:]
    x = data.indicators.loc[plan.fit_start:]
    months = y.loc[plan.holdout:].index
    model = pd.DataFrame(index=months, columns=y.columns, dtype=float)
    average = model.copy()
    for now in months:
        cutoff = now - pd.offsets.MonthEnd(plan.horizon)  # its target has just finished
        past_y, past_x = y.loc[:cutoff], x.loc[:cutoff]
        if plan.window:
            past_y, past_x = past_y.iloc[-plan.window:], past_x.iloc[-plan.window:]
        average.loc[now] = past_y.mean()
        guesses = []
        for name in x:
            today = x.at[now, name]
            rows = past_x[name].notna() & past_y.notna().all(axis=1)
            if pd.isna(today) or rows.sum() < plan.min_months:
                continue
            xs, ys = past_x.loc[rows, name].values, past_y.loc[rows].values
            centred = xs - xs.mean()
            slopes = centred @ ys / (centred @ centred)
            guesses.append(ys.mean(axis=0) + slopes * (today - xs.mean()))
        if guesses:
            model.loc[now] = np.mean(guesses, axis=0)
    return model, average


def forecast_score(data: Dataset, plan: Plan, model: pd.DataFrame, average: pd.DataFrame) -> pd.Series:
    """Share of error removed compared with guessing the past average. Below zero is worse."""
    y = target(data, plan.horizon).reindex(model.index)
    ok = y.notna() & model.notna()
    miss, base = ((y - model) ** 2).where(ok).sum(), ((y - average) ** 2).where(ok).sum()
    score = 1 - miss / base
    score["ALL"] = 1 - miss.sum() / base.sum()
    return score


def trading_test(data: Dataset, plan: Plan, model: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Holds the `top` best-ranked sectors equally, choosing again every `horizon` months."""
    returns = data.sectors.loc[plan.holdout:]
    dates = model.dropna().index[::plan.horizon]
    holding = pd.Series(0.0, returns.columns)
    monthly = []
    for now in dates:
        window = data.sectors.loc[now:].iloc[1:plan.horizon + 1]
        if len(window) < plan.horizon:
            break
        wanted = pd.Series(0.0, returns.columns)
        wanted[model.loc[now].nlargest(plan.top).index] = 1 / plan.top
        fee = (wanted - holding).abs().sum() * plan.cost
        value = wanted.copy()
        for step, (month, row) in enumerate(window.iterrows()):
            before = value.sum()
            value = value * (1 + row)
            monthly.append((month, value.sum() / before - 1 - (fee if step == 0 else 0), fee if step == 0 else 0))
        holding = value / value.sum()
    test = pd.DataFrame(monthly, columns=["month", "indicator_pick", "fee"]).set_index("month")
    test["market"] = data.market.reindex(test.index)
    test["all_sectors_equal"] = data.sectors.reindex(test.index).mean(axis=1)
    columns = ["indicator_pick", "market", "all_sectors_equal"]
    stats = {}
    for name in columns:
        r = test[name]
        growth = (1 + r).cumprod()
        peak = growth.cummax().clip(lower=1)
        stats[name] = {"yearly_return": growth.iloc[-1] ** (12 / len(r)) - 1,
                       "yearly_swing": r.std() * math.sqrt(12),
                       "worst_fall": (growth / peak - 1).min()}
    stats["months"] = len(test)
    stats["fees_total"] = test["fee"].sum()
    stats["gap_range"] = gap_range(test["indicator_pick"] - test["market"])
    return test, stats


def gap_range(gap: pd.Series, block: int = 12, draws: int = 5000, seed: int = 7) -> list[float]:
    """95% range for the yearly gap, redrawing whole years to keep nearby months together."""
    values, rng = gap.values, np.random.default_rng(seed)
    starts = rng.integers(0, len(values), (draws, math.ceil(len(values) / block)))
    picks = (starts[..., None] + np.arange(block)) % len(values)
    means = values[picks.reshape(draws, -1)[:, :len(values)]].mean(axis=1) * 12
    return [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))]


def run(data: Dataset, plan: Plan = Plan(), luck_draws: int = 200) -> dict:
    tests = pair_tests(data, plan)
    luck = luck_check(data, plan, luck_draws)
    model, average = forecasts(data, plan)
    score = forecast_score(data, plan, model, average)
    _, stats = trading_test(data, plan, model)
    others = {}
    for horizon in (1, 12):
        t = pair_tests(data, Plan(**{**asdict(plan), "horizon": horizon}))
        others[str(horizon)] = {"carried": int(t["carried"].sum()), "confirmed": int(t["confirmed"].sum()),
                                "same_direction": int((t["carried"] & t["same_direction"]).sum()),
                                "names": [[row.indicator, row.sector, round(float(row.held_t), 1)]
                                          for row in t[t["confirmed"]].itertuples()]}
    carried = int(tests["carried"].sum())
    return {
        "data": data.note,
        "first_month": str(tests_start(data, plan)), "last_month": str(data.market.last_valid_index().date()),
        "plan": asdict(plan),
        "indicators": {k: LABELS[k] for k in data.indicators if k in set(tests["indicator"])},
        "sectors": SECTOR_NAMES,
        "pairs": len(tests), "carried": carried, "confirmed": int(tests["confirmed"].sum()),
        "same_direction": int((tests["carried"] & tests["same_direction"]).sum()),
        "luck": {"draws": luck["draws"],
                 "carried_median": float(np.median(luck["carried"])),
                 "confirmed_median": float(np.median(luck["confirmed"])),
                 "share_carrying_as_many": float(np.mean(np.array(luck["carried"]) >= carried)),
                 "share_confirming_as_many": float(np.mean(np.array(luck["confirmed"]) >= int(tests["confirmed"].sum()))),
                 "share_with_any_confirmed": float(np.mean(np.array(luck["confirmed"]) > 0))},
        "forecast_score": {k: float(v) for k, v in score.items()},
        "trading": stats, "other_horizons": others,
        "tests": json_rows(tests),
    }


def tests_start(data: Dataset, plan: Plan):
    return data.sectors.loc[plan.fit_start:].index[0].date()


# ---------- the second test: 2008 forward, short windows ----------
# Added on December 30, 2026, after the first result. The main setting
# (fit on 36 months, look 1 month ahead) was fixed before this test was run.
RECENT_START = "2008-01"
RECENT_MAIN = (36, 1)
GAPS = 2   # months an indicator may lack inside a window. The US published no October 2025 prices or unemployment.
RECENT_GRID = [(24, 1), (36, 1), (60, 1), (24, 3), (36, 3), (60, 3)]


def recent_plan(data: Dataset, window: int, ahead_months: int) -> Plan:
    # The first forecast needs a full window of months whose outcomes are already known.
    first = pd.Timestamp(RECENT_START) + pd.offsets.MonthEnd(window + ahead_months)
    return Plan(horizon=ahead_months, fit_start=RECENT_START, holdout=str(first.to_period("M")),
                min_months=window - GAPS, window=window)


def rolling_pairs(data: Dataset, plan: Plan) -> pd.DataFrame:
    """Each indicator alone: did its rolling forecast point the right way in the month after?"""
    y = target(data, plan.horizon)
    rows = []
    for name in data.indicators:
        one = Dataset(data.sectors, data.market, data.indicators[[name]], "")
        model, average = forecasts(one, plan)
        for sector in y:
            lean = (model[sector] - average[sector]).astype(float)
            pair = pd.concat([lean, y[sector].reindex(lean.index) - average[sector]], axis=1).dropna()
            if len(pair) < 30:
                continue
            gain = (pair.iloc[:, 0] * pair.iloc[:, 1]).values  # above zero when the lean was right
            _, t, _ = mean_test(gain, plan.horizon - 1)
            rows.append(dict(indicator=name, sector=sector, months=len(pair), t=t,
                             p=0.5 * math.erfc(t / math.sqrt(2))))
    out = pd.DataFrame(rows)
    out["q"] = false_discovery(out["p"])
    out["held_up"] = out["q"] < plan.fdr
    return out


def mean_test(x: np.ndarray, lags: int) -> tuple[float, float, float]:
    """Is the average above zero? Newey-West error, for months that overlap."""
    d = x - x.mean()
    total = d @ d
    for lag in range(1, lags + 1):
        total += 2 * (1 - lag / (lags + 1)) * (d[lag:] @ d[:-lag])
    error = math.sqrt(total) / len(x)
    t = x.mean() / error
    return x.mean(), t, math.erfc(abs(t) / math.sqrt(2))


def recent_run(data: Dataset) -> dict:
    settings = []
    for window, months_ahead in RECENT_GRID:
        plan = recent_plan(data, window, months_ahead)
        pairs = rolling_pairs(data, plan)
        model, average = forecasts(data, plan)
        # Compared with guessing "same as the market", since a short-window average is itself noisy.
        score = forecast_score(data, plan, model, average * 0)
        test, stats = trading_test(data, plan, model)
        settings.append({
            "window": window, "ahead": months_ahead, "main": (window, months_ahead) == RECENT_MAIN,
            "first_forecast": plan.holdout, "months_scored": stats["months"],
            "windows_that_do_not_overlap": round(stats["months"] / window, 1),
            "pairs": len(pairs), "held_up": int(pairs["held_up"].sum()),
            "best": json_rows(pairs.sort_values("p").head(3)),
            "forecast_score": float(score["ALL"]),
            "picks": stats["indicator_pick"], "market": stats["market"],
            "gap_range": stats["gap_range"]})
    recent = data.indicators.loc[RECENT_START:]
    return {"start": RECENT_START, "end": str(data.market.last_valid_index().date()),
            "months": int(data.market.loc[RECENT_START:].notna().sum()),
            "indicators": [k for k in recent if recent[k].notna().sum() >= 60],
            "settings": settings}


def json_rows(frame: pd.DataFrame) -> list[dict]:
    return [{k: (None if isinstance(v, float) and math.isnan(v) else v.item() if hasattr(v, "item") else v)
             for k, v in row.items()} for row in frame.to_dict("records")]
