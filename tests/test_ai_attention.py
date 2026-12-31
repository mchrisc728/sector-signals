"""Finding jumps in attention and naming them, on made-up counts where the answer is known."""
import numpy as np
import pandas as pd
import pytest

from sector_signals import ai_attention as att, ai_news
from sector_signals.sources import INDUSTRIES
from sector_signals.store import Store
from test_ai_news import SHARE, market_with

DAYS = pd.date_range("2022-01-01", "2026-10-30")
LAUNCH, SCARY, CRASH, QUIET_LAUNCH = map(pd.Timestamp, ("2024-05-13", "2025-05-28", "2025-09-10", "2024-03-04"))


def counts(seed=1, noise=0.05):
    """Weekly rhythm, slow growth and noise; then one launch, one warning and one stock story."""
    rng = np.random.default_rng(seed)
    base = pd.Series(np.exp(np.linspace(0, 1.5, len(DAYS))) * np.where(DAYS.dayofweek < 5, 1.0, 0.7), DAYS)
    wobble = lambda: np.exp(noise * rng.standard_normal(len(DAYS)))
    data = {n: 10000 * base * wobble() for n in [*att.READS, "ai_reads_fear"]}
    data["news_all"] = pd.Series(9000.0, DAYS)
    data["ai_news_stories"] = 200 * base * wobble()
    for theme in ("fear", "market", "launch"):
        data[f"ai_news_{theme}"] = 0.1 * data["ai_news_stories"] * wobble()
    for day, theme in ((LAUNCH, "launch"), (SCARY, "fear"), (CRASH, "market")):
        for ahead, lift in enumerate((2.0, 1.8, 1.4)):
            for name in data:
                if name != "news_all":
                    data[name][day + pd.Timedelta(days=ahead)] *= lift
            data[f"ai_news_{theme}"][day + pd.Timedelta(days=ahead)] *= 2
    return data


def stored(folder, data, returns=None, market=None):
    store = Store(folder)
    for name, s in data.items():
        store.add(name, s)
    if returns is not None:
        for i in INDUSTRIES:
            store.add(f"daily49_{i}", returns[i])
        store.add("daily_market_excess", market)
        store.add("daily_bill_return", market * 0)
        for i, s in SHARE.items():
            store.add(f"payroll_share_{i}", pd.Series([s], pd.DatetimeIndex(["2022-12-31"])))
    return store


def test_the_planted_spikes_are_found_and_named():
    data = counts()
    found = att.label(data, att.find_spikes(att.attention(data)))
    assert found["date"].tolist() == [LAUNCH, SCARY, CRASH]
    assert found["kind"].tolist() == ["launch", "scary story", "market story"]
    assert "GPT-4o" in found["nearby"][0] and "entry-level" in found["nearby"][1]


def test_ordinary_noise_rarely_makes_a_spike():
    for seed in range(5):
        data = counts(seed + 10, noise=0.08)
        extra = set(att.find_spikes(att.attention(data))) - {LAUNCH, SCARY, CRASH}
        assert len(extra) <= 2


def test_later_data_never_moves_an_earlier_spike():
    data = counts()
    whole = att.find_spikes(att.attention(data))
    for cut in ("2024-05-13", "2025-06-30"):
        part = att.find_spikes(att.attention({n: s[:cut] for n, s in data.items()}))
        assert part.tolist() == whole[whole <= cut].tolist()


def test_reading_alone_is_not_enough_when_the_news_did_not_follow():
    data = counts()
    data["ai_news_stories"][LAUNCH] /= 2.5
    data["ai_news_stories"][LAUNCH + pd.Timedelta(days=1)] /= 2.5
    data["ai_news_stories"][LAUNCH + pd.Timedelta(days=2)] /= 2.5
    assert LAUNCH not in att.find_spikes(att.attention(data))


def test_a_day_when_the_news_archive_was_down_gets_no_score():
    data = counts()
    data["news_all"][SCARY] = 100.0
    assert np.isnan(att.attention(data)["both"][SCARY]) and not np.isnan(att.attention(data)["both"][LAUNCH])


def test_without_the_news_archive_it_says_stock_stories_cannot_be_told_apart(tmp_path):
    data = {n: s for n, s in counts().items() if n.startswith("ai_reads")}
    found = att.study_dates(stored(tmp_path, data))
    assert not found["uses_news"] and not found["can_spot_market_stories"]
    assert LAUNCH in set(found["spikes"]["date"])
    with pytest.raises(ValueError, match="ai_reads_topic"):
        att.attention({"ai_reads_products": data["ai_reads_products"], "ai_reads_companies": data["ai_reads_companies"]})


def test_launches_that_drew_little_attention_are_listed(tmp_path):
    found = att.study_dates(stored(tmp_path, counts()))
    assert found["launches_with_a_spike"] == ["GPT-4o"]
    quiet = {row["name"]: row["times_usual"] for row in found["launches_without"]}
    assert len(quiet) == 19 and quiet["Claude 3"] < att.JUMP


def test_a_market_that_moved_first_sets_the_spike_apart(tmp_path):
    returns, market = market_with()
    before = market.index.searchsorted(LAUNCH) - 1
    market = market.copy()
    market.iloc[before] = -0.09
    out = ai_news.run(stored(tmp_path, counts(), returns, market))["spikes"]
    rows = {r["date"]: r for r in out["spikes"]}
    assert rows["2024-05-13"]["market_first"] and not rows["2024-05-13"]["counted"]
    assert not rows["2025-09-10"]["counted"] and rows["2025-05-28"]["counted"]
    assert out["all"]["dates"] == 1 and "10 are needed" in out["all"]["no_test"] and out["set_apart"]["dates"] == 2


def test_the_day_itself_can_be_left_out():
    returns, market = market_with()
    dates = ai_news.load_events()["date"]
    returns = returns.copy()
    for p in ai_news.positions(market, dates):
        returns.iloc[p, returns.columns.get_loc("Softw")] -= 0.05
    pick = lambda out: next(r["average"] for r in out["industries"] if r["industry"] == "Softw")
    assert pick(ai_news.study(returns, market, dates, SHARE)) == pytest.approx(-0.05, abs=0.02)
    assert pick(ai_news.study(returns, market, dates, SHARE, skip=1)) == pytest.approx(0, abs=0.02)


def test_longer_windows_find_a_drift_after_the_news_but_not_a_steady_one():
    dates = ai_news.load_events()["date"]
    returns, market = market_with(seed=3)
    plain = ai_news.longer(returns, market, dates, SHARE, 63)
    assert plain["dates"] == 20 and plain["p"] > 0.05 and 10 < plain["separate_windows"] < 20
    assert plain["most_windows_open_at_once"] >= 3               # they do overlap
    heavy = SHARE.sort_values().index[-9:]
    steady = returns.copy()
    steady[heavy] += 0.001                                       # ahead every day, news or not
    assert ai_news.longer(steady, market, dates, SHARE, 63)["p"] == pytest.approx(plain["p"])
    after = returns.copy()
    for p in ai_news.positions(market, dates):
        after.iloc[p + 1:p + 64, [after.columns.get_loc(i) for i in heavy]] += 0.10 / 63
    found = ai_news.longer(after, market, dates, SHARE, 63)
    assert found["p"] < 0.01 and found["extra_gap_per_window"] == pytest.approx(0.10, abs=0.04)
    assert ai_news.longer(returns, market, dates[:4], SHARE, 63)["p"] is None


def test_the_stories_list_only_names_spikes():
    stories = pd.read_csv(att.STORIES, parse_dates=["date"])
    assert set(stories["kind"]) == {"scary", "advance"} and len(stories) == 14
    assert not set(stories["date"]) & set(ai_news.load_events()["date"])
