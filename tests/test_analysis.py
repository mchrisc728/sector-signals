"""The arithmetic, and the promise that nothing from the future leaks in."""
import numpy as np
import pandas as pd
import pytest

from sector_signals import analysis, report
from sector_signals.analysis import Plan
from sector_signals.features import Dataset, from_store
from sector_signals.sources import SECTORS
from sector_signals.store import Store

MONTHS = pd.date_range("1950-01-31", "2016-12-31", freq="ME")


def made_up(link=0.0, seed=1, sectors=SECTORS):
    """Random returns. With `link`, indicator `real` moves the first sector's next month."""
    rng = np.random.default_rng(seed)
    noise = lambda: pd.Series(rng.standard_normal(len(MONTHS)), MONTHS)
    slow = lambda: noise().ewm(halflife=12).mean() * 4
    indicators = pd.DataFrame({"rate_change": slow(), "curve": slow(), "credit": slow()})
    market = 0.008 + 0.04 * noise()
    returns = pd.DataFrame({s: market + 0.03 * noise() for s in sectors})
    returns[sectors[0]] += link * indicators["curve"].shift(1).fillna(0)
    return Dataset(returns, market, indicators, "made up")


def test_target_is_the_compounded_gap_after_the_month():
    day = pd.date_range("2020-01-31", periods=5, freq="ME")
    data = Dataset(pd.DataFrame({"a": [9, .1, .2, 0, .5]}, day), pd.Series([9, 0, .1, .1, .5], day), None, "")
    out = analysis.target(data, 3)["a"]
    assert out.iloc[0] == pytest.approx(1.1 * 1.2 * 1.0 - 1.0 * 1.1 * 1.1)
    assert out.iloc[1] == pytest.approx(1.2 * 1.0 * 1.5 - 1.1 * 1.1 * 1.5)
    assert out.iloc[2:].isna().all()


def test_slope_matches_statsmodels():
    sm = pytest.importorskip("statsmodels.api")
    rng = np.random.default_rng(3)
    x, y = rng.standard_normal(300).cumsum(), rng.standard_normal(300)
    slope, t, p = analysis.slope_test(x, y, 4)
    fit = sm.OLS(y, sm.add_constant((x - x.mean()) / x.std())).fit(
        cov_type="HAC", cov_kwds={"maxlags": 4, "use_correction": False})
    assert [slope, t, p] == pytest.approx([fit.params[1], fit.tvalues[1], fit.pvalues[1]])


def test_false_discovery_matches_statsmodels():
    multi = pytest.importorskip("statsmodels.stats.multitest")
    p = pd.Series(np.random.default_rng(4).uniform(size=50) ** 3)
    assert analysis.false_discovery(p).values == pytest.approx(multi.multipletests(p, method="fdr_bh")[1])


def test_a_real_link_is_found_and_it_is_the_only_one():
    found = analysis.pair_tests(made_up(link=0.01), Plan())
    kept = found[found["confirmed"]]
    assert list(zip(kept["indicator"], kept["sector"])) == [("curve", SECTORS[0])]
    assert kept["slope"].iloc[0] > 0


def test_pure_noise_is_rarely_confirmed():
    hits = sum(analysis.pair_tests(made_up(seed=s), Plan())["confirmed"].any() for s in range(20))
    assert hits <= 3


def test_held_out_years_cannot_change_what_was_carried():
    data, plan = made_up(link=0.01), Plan()
    changed = Dataset(data.sectors.copy(), data.market.copy(), data.indicators.copy(), "")
    changed.sectors.loc[plan.holdout:] = 0.5
    changed.indicators.loc[plan.holdout:] = 7 * changed.indicators.loc[plan.holdout:]
    a, b = analysis.pair_tests(data, plan), analysis.pair_tests(changed, plan)
    pd.testing.assert_frame_equal(a[["slope", "t", "q", "carried"]], b[["slope", "t", "q", "carried"]])


def test_forecasts_ignore_everything_after_their_month():
    data, plan = made_up(link=0.01), Plan(holdout="2014-01")
    now = pd.Timestamp("2015-06-30")
    changed = Dataset(data.sectors.copy(), data.market.copy(), data.indicators.copy(), "")
    changed.sectors.loc[changed.sectors.index > now] = 0.9
    changed.market.loc[changed.market.index > now] = -0.9
    changed.indicators.loc[changed.indicators.index > now] = 99
    for a, b in zip(analysis.forecasts(data, plan), analysis.forecasts(changed, plan)):
        pd.testing.assert_frame_equal(a.loc[:now], b.loc[:now])
        assert not a.loc["2016-01":"2016-06"].equals(b.loc["2016-01":"2016-06"])


def test_trading_test_by_hand():
    day = pd.date_range("2000-01-31", periods=4, freq="ME")
    data = Dataset(pd.DataFrame({"a": [0, .10, 0, .10], "b": [0, 0, .20, 0]}, day),
                   pd.Series([0, .01, .02, .03], day), None, "")
    model = pd.DataFrame({"a": [1, 0, 1, 0], "b": [0, 1, 0, 0]}, day, dtype=float)
    test, stats = analysis.trading_test(data, Plan(horizon=1, top=1, cost=0.01), model)
    # Buy a (fee 1%), then sell a and buy b (2%), then back to a (2%).
    assert list(test["indicator_pick"]) == pytest.approx([.10 - .01, .20 - .02, .10 - .02])
    assert stats["market"]["yearly_return"] == pytest.approx((1.01 * 1.02 * 1.03) ** 4 - 1)


def filled_store(tmp_path):
    store, rng = Store(tmp_path), np.random.default_rng(5)
    months = pd.date_range("1950-01-31", "2026-10-31", freq="ME")
    add = lambda name, values, index=months: store.add(name, pd.Series(values, index), "2026-12-01")
    for s in SECTORS:
        add(f"sector_{s}", 0.01 + 0.05 * rng.standard_normal(len(months)))
    add("market_excess", 0.006 + 0.04 * rng.standard_normal(len(months)))
    add("bill_return", np.full(len(months), 0.003))
    days = pd.bdate_range("1962-01-02", "2026-11-30")
    walk = lambda n: 5 + 0.02 * rng.standard_normal(n).cumsum()
    add("yield_1y", walk(len(days)), days)
    add("yield_10y", walk(len(days)), days)
    for name, start in [("credit_spread", "1973-01-31"), ("oil_wti", "1986-01-31"), ("cpi", "1950-01-31"),
                        ("unemployment", "1950-01-31"), ("dollar_new", "2006-01-31")]:
        index = pd.date_range(start, "2026-11-30", freq="ME")
        add(name, 50 + rng.standard_normal(len(index)).cumsum() * .2, index)
    old = pd.date_range("1973-01-31", "2019-12-31", freq="ME")
    add("dollar_old", 80 + rng.standard_normal(len(old)).cumsum() * .2, old)
    return store


def test_collected_data_uses_a_price_index_only_after_it_came_out(tmp_path):
    store = filled_store(tmp_path)
    before = from_store(store).indicators.loc["2020-04-30"]
    april = pd.Series([999.0], pd.DatetimeIndex(["2020-04-30"]))
    march = pd.Series([999.0], pd.DatetimeIndex(["2020-03-31"]))
    store.add("cpi", april, "2026-12-02")
    assert from_store(store).indicators.loc["2020-04-30"].equals(before)
    store.add("cpi", march, "2026-12-03")
    assert from_store(store).indicators.at["2020-04-30", "inflation"] != before["inflation"]
    assert from_store(store, "2026-12-01").indicators.loc["2020-04-30"].equals(before)


def test_collected_data_runs_to_a_page_with_all_eight_indicators(tmp_path):
    result = analysis.run(from_store(filled_store(tmp_path)), Plan(holdout="2017-04"), luck_draws=2)
    assert result["pairs"] == 96
    assert "It has nothing on" not in report.page(result)


def test_packaged_history_is_the_real_thing():
    pytest.importorskip("linearmodels"), pytest.importorskip("arch")
    from sector_signals.features import from_packages
    data = from_packages()
    assert data.market.loc["1987-10-31"] < -0.2                   # the 1987 crash
    assert data.market.loc["2008"].add(1).prod() - 1 == pytest.approx(-0.37, abs=0.02)
    assert data.sectors.loc["2008", "Money"].add(1).prod() < data.market.loc["2008"].add(1).prod()
    assert not data.sectors.isna().any().any()


def test_the_unemployment_link_rests_on_the_2009_rebound():
    """The README and the results page say this, so it has to stay true."""
    pytest.importorskip("linearmodels"), pytest.importorskip("arch")
    from sector_signals.features import from_packages
    data = from_packages()
    pair = pd.concat([data.indicators["jobs"], analysis.target(data, 12)["Durbl"]], axis=1).dropna().loc["2000":]
    t = lambda rows: analysis.slope_test(rows.values[:, 0], rows.values[:, 1], 13)[1]
    assert t(pair) == pytest.approx(2.9, abs=0.05)
    assert t(pair.loc[:"2008-09"]) == pytest.approx(0.3, abs=0.05)


def test_a_short_window_uses_only_its_own_months():
    data = made_up(link=0.01)
    plan = analysis.recent_plan(data, 36, 1)
    now = pd.Timestamp("2014-06-30")
    changed = Dataset(data.sectors.copy(), data.market.copy(), data.indicators.copy(), "")
    # In June 2014 the 36 newest finished rows are June 2011 (paid off in July 2011) to May 2014.
    changed.sectors.loc[:"2011-06-30"] = 0.4
    changed.indicators.loc[:"2011-05-31"] += 50
    a, b = analysis.forecasts(data, plan)[0], analysis.forecasts(changed, plan)[0]
    pd.testing.assert_series_equal(a.loc[now], b.loc[now])
    assert not a.loc["2014-05-31"].equals(b.loc["2014-05-31"])


def test_the_recent_test_starts_after_one_full_window():
    plan = analysis.recent_plan(None, 36, 1)
    assert (plan.fit_start, plan.holdout) == ("2008-01", "2011-01")   # Jan 2008 to Dec 2010 is 36 months
    assert analysis.recent_plan(None, 24, 3).holdout == "2010-03"


def test_mean_test_matches_statsmodels():
    sm = pytest.importorskip("statsmodels.api")
    x = np.random.default_rng(6).standard_normal(80).cumsum() * .1 + .2
    fit = sm.OLS(x, np.ones(80)).fit(cov_type="HAC", cov_kwds={"maxlags": 2, "use_correction": False})
    assert analysis.mean_test(x, 2)[1:] == pytest.approx((fit.tvalues[0], fit.pvalues[0]))


def test_short_windows_find_a_very_strong_link():
    """Weaker links are often missed: tools/short_window_power.py measures how often."""
    data = made_up(link=0.05)
    found = analysis.rolling_pairs(data, analysis.recent_plan(data, 36, 1))
    kept = found[found["held_up"]]
    assert ("curve", SECTORS[0]) in list(zip(kept["indicator"], kept["sector"]))


def test_recent_data_fills_the_two_gaps_and_nothing_else():
    pytest.importorskip("linearmodels"), pytest.importorskip("arch")
    from sector_signals.features import from_packages, from_packages_recent
    old, new = from_packages(), from_packages_recent()
    same = [c for c in old.indicators if c != "jobs"]
    pd.testing.assert_frame_equal(old.indicators[same], new.indicators[same])
    assert new.indicators.loc["2008":"2017-03"].notna().all().all()
    # The packaged quarterly rate and the official monthly one should tell the same story.
    both = pd.concat([old.indicators["jobs"], new.indicators["jobs"]], axis=1).dropna()
    assert both.corr().iloc[0, 1] > 0.95


def test_the_first_live_run_can_be_analyzed_without_oil(tmp_path, monkeypatch):
    """Oil never came in, and October 2025 prices and unemployment were never published."""
    store = filled_store(tmp_path / "full")
    part = Store(tmp_path / "part")
    for folder in (tmp_path / "full/observations").iterdir():
        name = folder.name.split("=")[1]
        if name != "oil_wti":
            s = store.as_of(name)
            part.add(name, s.drop(pd.Timestamp("2025-10-31")) if name in ("cpi", "unemployment") else s)
    data = from_store(part)
    assert "oil" not in data.indicators and len(data.indicators.columns) == 7
    assert analysis.run(data, Plan(holdout="2017-04"), luck_draws=2)["pairs"] == 84
    plan = analysis.recent_plan(data, 36, 1)
    pairs = analysis.rolling_pairs(data, plan)
    assert len(pairs) == 84
    months = pairs.groupby("indicator")["months"].first()
    assert months["inflation"] == months["jobs"] == months["curve"] - 1   # only the month with no reading is lost


def test_the_page_shows_both_tests_and_the_saved_page_is_current():
    import json
    from pathlib import Path
    out = Path(__file__).parents[1] / "results"
    saved = [json.loads((out / f"{name}.json").read_text()) for name in ("results", "recent", "power", "long_window_power")]
    html = report.page(*saved)
    assert "2008 forward, on short windows" in html and "The long test" in html and "waiting for data" in html
    assert html == (out / "index.html").read_text()


def test_collected_data_runs_through_the_short_window_test(tmp_path):
    result = analysis.recent_run(from_store(filled_store(tmp_path)))
    main = next(s for s in result["settings"] if s["main"])
    assert (main["pairs"], main["months_scored"]) == (96, 189)     # January 2011 to September 2026
