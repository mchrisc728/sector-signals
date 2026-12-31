# Data sources: free against paid

Checked on December 30 and 31, 2026. Prices and terms change, so check the linked page before you rely on one.

## In the loader now (all free, no key)

| Series | Publisher | Starts | Old values change? | May it be stored? | May it be republished? |
|---|---|---|---|---|---|
| 12 sector returns, whole market, 1-month bill | [Ken French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) | 1926 | Yes, rebuilt monthly | Nothing against a private copy. It is offered "for our academic colleagues", and others may use it as academics would | **No**, not "in any form, including in software that is distributed". Summary statistics, charts and figures are allowed |
| 1-year and 10-year Treasury yields | [Federal Reserve H.15](https://www.federalreserve.gov/releases/h15/) | 1962 | Rarely | Yes, [public domain](https://www.federalreserve.gov/disclaimer.htm) | Yes, cite the Board |
| Corporate credit spread (GZ) | [Federal Reserve staff](https://www.federalreserve.gov/econres/notes/feds-notes/updating-the-recession-risk-and-the-excess-bond-premium-20161006.html) | 1973 | **Yes, the whole history may** | Yes | Yes, cite the note |
| Dollar index | [Federal Reserve H.10](https://www.federalreserve.gov/releases/h10/summary/jrxwtfb_nm.htm) | 1973, on a new basis from 2006 | Yes, when trade weights update | Yes | Yes |
| Oil price (WTI) | [EIA](https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=pet&s=rwtc&f=m) | 1986 | Rarely | Yes, [public domain](https://www.eia.gov/about/copyrights_reuse.php) | Yes, with a dated credit |
| Consumer prices, not seasonally adjusted | [BLS](https://www.bls.gov/developers/api_faqs.htm) | 1948 as loaded | No, by design | Yes, [public domain](https://www.bls.gov/opub/copyright-information.htm) | Yes, cite BLS |
| Unemployment rate, not seasonally adjusted | BLS | 1948 | Rarely | Yes | Yes |
| Daily returns for the 12 sectors, 49 finer industries and the market, from 2015 | Ken French Data Library | 1926 | Yes | As above | **No** |
| Layoffs and payrolls: all, information, finance, business services, computer services | BLS | 2000 as loaded | Yes, yearly | Yes | Yes |
| New business applications | [Census](https://www.census.gov/data/tables/time-series/econ/bfs/business-formation-statistics.html) | 2004 | Yes | Yes, a federal agency | Yes |
| Pay as a share of sales, 2022, by industry | [Census](https://www.census.gov/data/datasets/2022/econ/susb/2022-susb.html) | 2022 only | No | Yes | Yes |
| Daily views of AI pages on Wikipedia | [Wikimedia](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html) | 2015, 2022 as loaded | No | Yes, [CC0](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html) | Yes |
| Daily share of US news stories about AI | [GDELT Project](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) | 2017, 2022 as loaded | Rarely | Yes, ["unlimited and unrestricted use"](https://gdeltproject.org/about) | Yes, cite the GDELT Project and link to it |

**Coming change:** the Fed says it will retire the ready-made download that the yields come from on March 31, 2027, and
the whole [Data Download Program](https://www.federalreserve.gov/releases/h15) on July 1, 2027. The loader will need a new
source for yields before then, most likely the Treasury's own yearly files.

**Three weak spots, seen in the first live run.**

- **Wikipedia** [allows](https://enterprise.wikimedia.com/wikimedia-api-rate-limits/) 10 requests a minute from a reader that names no
  contact, shared with everyone on the same cloud address, and 200 from one that does. The loader needs 19, so it now goes slowly.
- **EIA** answered 403. Since about December 18, 2026 its data service [refuses](https://github.com/koala73/worldmonitor/issues/12706) a bare
  program name but accepts the same name with a web address. Oil came in once a contact was given.
- **GDELT** is often too busy (HTTP 429). The loader asks slowly for up to seven minutes and reports what is still missing.

The AWS setup has an optional **Contact** box, sent to the first two only.

Google Trends was left out: it has no open download without an application, and it rescales its numbers on every request.

BLS allows 25 requests a day and ten years a request without a key. The first run uses eleven, later runs two.

The two BLS series are the unadjusted ones on purpose. The seasonally adjusted versions are reworked every
year, so old values would hold facts nobody knew at the time.

"Rarely" and "when trade weights update" are my understanding, not a quoted policy. The store records every change
it sees, so this will show for itself.

## Free, and left out

| Source | Why |
|---|---|
| [FRED](https://fred.stlouisfed.org/legal) | Its terms say you may not "store, cache, or archive any portion", and bar use in training software or machine learning. Most of its series come from the agencies above, so the loader goes to them. |
| FRED's high-yield spread | [Cut to three years of history](https://fred.stlouisfed.org/data/BAMLH0A0HYM2) in April 2026, and ICE bars copying it. |
| [Alpha Vantage](https://alphavantage.co/terms_of_service) | Personal use only, 25 requests a day free, needs a key. |
| [Tiingo Starter](https://www.tiingo.com/blog/best-stock-price-api/) | The best free route to daily **ETF** prices: 30+ years, 1,000 requests a day. Needs an account. I could not find its full storage terms. |
| [ChartRow](https://chartrow.com/terms) and similar chart sites | They show monthly sector ETF returns, but the terms allow on-screen viewing only and bar storing or compiling them. |
| [SEC EDGAR](https://www.sec.gov/os/accessing-edgar-data) | Free company filings. Machine-readable accounts begin about 2009, and turning them into sector earnings is a project of its own. |
| [Philadelphia Fed real-time data](https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/first-second-third) | First-published values for jobs and prices. Worth adding if payrolls are wanted. Check its terms first. |

## Paid: what each would add

| Source | Price | What it adds | Worth it when |
|---|---|---|---|
| [Sharadar](https://sharadar.com/fundamentals) | $39 a month or $399 a year for full history | Company accounts since 1998 as first reported, with about 12,000 delisted companies. This is what sector **earnings** need. Personal use; an annual plan lets you keep the data | You want "more profitable" to mean earnings |
| [EODHD Historian](https://eodhd.com/pricing) | $19.99 a month or $199 a year | Daily ETF and stock prices, 30+ years. [Terms](https://eodhd.com/knowledgebase/terms-conditions) allow private storage | You want ETF prices with clear storage terms |
| [Tiingo Power](https://www.tiingo.com/blog/best-stock-price-api/) | $30 a month or $300 a year | Higher limits than the free plan | The free plan runs out |
| [Norgate Platinum](https://norgatedata.com/stockmarketpackages.php) | $630 a year | Prices since 1990 with delisted stocks and past index members | You test single stocks |
| CRSP and Compustat | By quote; free inside many universities | The research standard, and the source behind the French data | A university login is available |

**Suggested order:** pay for nothing yet. The free set covers every indicator tested here. If the fresh years show
something, Sharadar is the first one that answers a new question.

## Sites the collector reads

`mba.tuck.dartmouth.edu` (sector returns, the one that matters most), `www.federalreserve.gov`, `www.eia.gov`,
`api.bls.gov`, `www.census.gov`, `www2.census.gov`, `wikimedia.org` and `api.gdeltproject.org`.
