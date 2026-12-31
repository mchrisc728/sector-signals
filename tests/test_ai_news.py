"""The AI launch study, on made-up markets where the answer is known."""
import numpy as np
import pandas as pd
import pytest

from sector_signals import ai_news
from sector_signals.sources import INDUSTRIES, PAYROLL_CODES
from sector_signals.store import Store

DAYS = pd.bdate_range("2021-06-01", "2026-10-30")
SHARE = pd.Series(np.linspace(0.05, 0.60, len(PAYROLL_CODES)), list(PAYROLL_CODES))
DATES = ai_news.load_events()["date"]


def market_with(chips=0.0, payroll=0.0, seed=1):
    """`chips` and `payroll` are jumps on the day after each launch."""
    rng = np.random.default_rng(seed)
    market = pd.Series(0.0004 + 0.01 * rng.standard_normal(len(DAYS)), DAYS)
    returns = pd.DataFrame({i: 1.2 * market + 0.01 * rng.standard_normal(len(DAYS)) for i in INDUSTRIES})
    for p in ai_news.positions(market, DATES):
        returns.iloc[p + 1, returns.columns.get_loc("Chips")] += chips
        for i, s in SHARE.items():
            returns.iloc[p + 1, returns.columns.get_loc(i)] += payroll * (s - SHARE.mean())
    return returns, market


def test_the_date_list_is_the_one_that_was_fixed():
    events = ai_news.load_events()
    assert len(events) == 20 and events["date"].is_monotonic_increasing and events["date"].is_unique
    assert len(ai_news.load_events("known_for_market")) == 2


def test_a_date_with_no_trading_moves_to_the_next_day():
    market = pd.Series(0.0, DAYS.drop("2025-01-20"))               # a US holiday
    assert market.index[ai_news.positions(market, [pd.Timestamp("2025-01-20")])[0]] == pd.Timestamp("2025-01-21")


def test_an_industry_that_only_follows_the_market_shows_no_surprise():
    rng = np.random.default_rng(2)
    market = pd.Series(0.01 * rng.standard_normal(400), DAYS[:400])
    returns = pd.DataFrame({"a": 1.7 * market, "b": 1.7 * market})
    returns.iloc[302, 1] += 0.05
    out = ai_news.surprise(returns, market, 300, 5)
    assert out["a"] == pytest.approx(0) and out["b"] == pytest.approx(0.05)
    assert ai_news.surprise(returns, market, 100, 5) is None and ai_news.surprise(returns, market, 395, 5) is None


def test_a_real_jump_in_one_industry_stands_out():
    returns, market = market_with(chips=0.04)
    rows = {r["industry"]: r for r in ai_news.study(returns, market, DATES, SHARE)["industries"]}
    assert rows["Chips"]["q"] < 0.10 and rows["Chips"]["average"] == pytest.approx(0.04, abs=0.015)
    assert min(rows.values(), key=lambda r: r["p"])["industry"] == "Chips"
    assert sum(r["q"] < 0.10 for r in rows.values()) <= 3        # the bar allows about one false find in ten


def test_a_payroll_gain_is_found_and_noise_is_not():
    returns, market = market_with(payroll=0.10)
    found = ai_news.study(returns, market, DATES, SHARE)
    assert found["payroll_link"] > 0 and found["payroll_link_p"] < 0.05
    returns, market = market_with(payroll=-0.10)
    assert ai_news.study(returns, market, DATES, SHARE)["payroll_link"] < found["payroll_link_luck_range"][0]
    returns, market = market_with()
    assert ai_news.study(returns, market, DATES, SHARE)["payroll_link_p"] > 0.05


def test_too_few_launches_is_an_error_and_not_a_result():
    returns, market = market_with()
    with pytest.raises(ValueError, match="only 5 launches"):
        ai_news.study(returns, market, DATES[:5], SHARE)


def test_it_runs_from_the_store(tmp_path):
    returns, market = market_with()
    store = Store(tmp_path)
    for i in INDUSTRIES:
        store.add(f"daily49_{i}", returns[i])
    store.add("daily_market_excess", market)
    store.add("daily_bill_return", market * 0)
    for i, s in SHARE.items():
        store.add(f"payroll_share_{i}", pd.Series([s], pd.DatetimeIndex(["2022-12-31"])))
    result = ai_news.run(store)
    assert result["main"]["launches"] == 20 and result["long_run"]["months"] == 47
    assert len(result["long_run"]["high_payroll"]) == len(result["long_run"]["low_payroll"]) == 9
