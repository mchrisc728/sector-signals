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

Open `results/index.html` for the full page. Its numbers are in `results/results.json`.

## Run it

```
python -m pip install -r requirements.txt
python -m sector_signals analyze                 # uses real history that ships inside three Python packages
python -m sector_signals collect --store data    # downloads the free sources; run it again to add what is new
python -m sector_signals analyze --store data    # the same test on what you collected
```

`analyze` takes about a minute. Tests: `python -m pip install -r requirements-dev.txt`, then `python -m pytest`.

## What has and hasn't been checked

- The first result uses packaged data that **stops in March 2017** and has no dollar index.
- The downloads have **not yet run against the live sites**. The computer this was built on blocks them. Each reader is
  tested on a small file in the source's layout; the Fed yields sample copies the live file's first rows, and the
  others follow the published layout as I understand it. If one is wrong, that source is reported as failed and
  the rest are still saved.
- Nothing is on AWS yet. See `aws/README.md`: about 12 cents a month, deployed only when you choose.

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

No source data is in this repository, and none may be added: the sector returns may not be redistributed. The
results page shows test statistics only. `data/` is ignored by git.

## Layout

| | |
|---|---|
| `sector_signals/sources.py` | where each series comes from and how to read it |
| `sector_signals/store.py` | append-only store, on a folder or S3 |
| `sector_signals/features.py` | turns series into indicators with publication delays |
| `sector_signals/analysis.py` | regressions, corrections, forecasts, trading test |
| `aws/` | the AWS setup as code |
