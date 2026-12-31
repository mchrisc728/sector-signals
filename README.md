# Sector signals

Collects free market and economic history, keeps adding to it, and tests whether broad indicators (rates,
inflation, jobs, credit, oil, the dollar) came before US stock sectors beat or trailed the market.

Research only. It gives no advice, connects to no brokerage and places no trades.

## First result

**No link held up.** Of 84 indicator and sector pairs, 6 passed in 1950 to 1999. None held up in 2000 to
March 2017 after allowing for luck. Picking sectors with the indicators returned 5.2% a year, against 5.3% for
holding the whole market.

The nearest miss: after unemployment rose, cars and durables tended to beat the market in both periods, but
the later one fell short of the bar. Looking 12 months ahead instead of 3, that same link did pass (t 2.9). It
rests on the 2009 rebound, though: leave out readings from October 2008 on and it vanishes (t 0.3).

## Second result: 2008 forward, short windows

**No link held up here either.** This run uses nothing before 2008, fits on only the last 36 months, looks 1
month ahead and slides forward. None of 96 pairs held up. The picks returned 7.4% a year against 12.6% for the market, and
trailed it in all six window settings tried.

It is thin evidence: 111 months in all, 74 of them scored, and about two separate 36-month windows. Sector
returns stop in March 2017. Adding April 2017 to today would give roughly two and a half times as many scored months.

It could also miss something real. On made-up data with one strong link planted, this test caught it 13% of the time
with 74 scored months, and 32% with the 190 that data to November 2026 would give (`tools/short_window_power.py`). Short
windows need strong links or a lot of months.

The 36-month window is a middle choice: 24 months leaves very few points for each line, and 60 leaves only 50 months to
score. One month ahead keeps outcomes from overlapping. That setting was fixed before the run; the other five are in
`results/recent.json`.

## AI news and payroll: written, waiting for data

Two questions: how did industries move when AI got the most attention, and did industries that spend more on pay gain?

- **Main test:** days when AI was read about (Wikipedia views) and reported on (share of news stories) far more than usual.
  A fixed rule finds them and labels each one: launch, scary story, market story or something else.
- **Second check:** 20 big model launches, listed first and left as they were.
- **Windows:** five trading days, the same from the day after, and about one and two quarterly reports.

Stories about stock moves are set apart, because a fall makes news too. The rules (`docs/ai-events.md`) and the code were fixed
before any daily return was seen. What others have already published is on the results page, with links.

Open `results/index.html` for the full page. The numbers are in `results/results.json` and `results/recent.json`.

## Run it

```
python -m pip install -r requirements.txt
python -m sector_signals analyze                 # uses real history that ships inside three Python packages
python -m sector_signals recent                  # the 2008-forward test on short windows
python -m sector_signals collect --store data    # downloads the free sources; run it again to add what is new
python -m sector_signals ai --store data         # AI attention, launches and payroll, on what you collected
python -m sector_signals analyze --store data    # the same test on what you collected
```

`analyze` takes about a minute. Tests: `python -m pip install -r requirements-dev.txt`, then `python -m pytest`.

## What has and hasn't been checked

- The first result uses packaged data that **stops in March 2017** and has no dollar index.
- The **first live run** was on December 30, 2026. Ten sources came in complete. Two came in partly: pay shares lacked publishing
  and software (wrong industry codes here, since fixed), and the news archive answered one question of four. Oil was refused and
  Wikipedia said too many requests. The changes for all four are tested on made-up answers, not yet on the live sites.
- October 2025 consumer prices and unemployment are missing for good: the US government shutdown stopped their collection.
- The AWS setup is one file, `dist/sector-signals.yaml`. See `aws/README.md`: about 2 to 7 cents a month, up to 17 with a failure e-mail.

## How the test stays honest

- **What "more profitable" means:** a sector's return with dividends, minus the whole market's, over the next three
  months. Returns are monthly and go back decades. Earnings are quarterly, get restated, and need paid data for long
  history (see `docs/data-sources.md`).
- **Only what was known:** each value waits until after it was published. A test changes the future and checks that
  no earlier forecast moves.
- **Later years kept apart:** links are chosen on 1950 to 1999 only.
- **Many tries:** Benjamini-Hochberg correction in both periods, plus the whole search repeated on indicators slid to
  the wrong dates, to see what luck finds.
- **Overlap:** three-month returns measured monthly overlap, so errors are Newey-West.
- **Baseline:** simply holding the whole market.

The years 2000 to March 2017 have now been looked at, so collected data is scored on **April 2017 onward**, which
this project has never seen. Changing the plan after seeing that score would use it up too.

Known weak spots: the packaged unemployment and core price figures are later-revised ones, the credit spread that
the collector uses is re-estimated by the Fed each month, and sectors are industry groups, not ETFs you could buy.

## Data rules

The sector returns may not be redistributed, so none are in this repository and none may be added. The one data file
here, `sector_signals/official_2006_2017.csv`, holds public domain figures from the Federal Reserve (dollar index)
and the Bureau of Labor Statistics (unemployment). The
results page shows test statistics only. `data/` is ignored by git.

## Layout

| | |
|---|---|
| `sector_signals/sources.py` | where each series comes from and how to read it |
| `sector_signals/store.py` | append-only store, on a folder or S3 |
| `sector_signals/features.py` | turns series into indicators with publication delays |
| `sector_signals/analysis.py` | regressions, corrections, forecasts, trading test |
| `sector_signals/ai_news.py` | the AI launch and payroll study |
| `aws/`, `dist/` | the AWS setup, and the one file built from it |
