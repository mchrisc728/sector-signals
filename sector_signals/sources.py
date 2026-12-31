"""Where each series comes from, and how to read the file it arrives in.

Every source here is an official publisher that needs no key. FRED is left out on
purpose: its terms bar storing its content, and this project is a store.
See docs/data-sources.md.
"""
from __future__ import annotations

import csv
import html
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable

import pandas as pd

FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
H15 = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15"
       "&series=bf17364827e38702b42a58cf8eaa3f78&lastobs=&from=&to="
       "&filetype=csv&label=include&layout=seriescolumn")
EBP = "https://www.federalreserve.gov/econres/notes/feds-notes/ebp_csv.csv"
DOLLAR_OLD = "https://www.federalreserve.gov/releases/H10/Summary/indexb_m.txt"
DOLLAR_NEW = "https://www.federalreserve.gov/releases/h10/summary/jrxwtfb_nm.htm"
OIL = "https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=pet&s=rwtc&f=m"
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"

SECTORS = ["NoDur", "Durbl", "Manuf", "Enrgy", "Chems", "BusEq",
           "Telcm", "Utils", "Shops", "Hlth", "Money", "Other"]
SECTOR_NAMES = {
    "NoDur": "Consumer staples", "Durbl": "Cars and durables", "Manuf": "Manufacturing",
    "Enrgy": "Energy", "Chems": "Chemicals", "BusEq": "Technology", "Telcm": "Telecom",
    "Utils": "Utilities", "Shops": "Retail", "Hlth": "Health care",
    "Money": "Finance", "Other": "Other",
}
INDUSTRIES = """Agric Food Soda Beer Smoke Toys Fun Books Hshld Clths Hlth MedEq Drugs Chems Rubbr Txtls BldMt Cnstr
Steel FabPr Mach ElcEq Autos Aero Ships Guns Gold Mines Coal Oil Util Telcm PerSv BusSv Hardw Softw Chips LabEq Paper
Boxes Trans Whlsl Rtail Meals Banks Insur RlEst Fin Other""".split()
DAILY_START = pd.Timestamp("2015-01-01")  # enough for a quiet year before every AI date we test
CENSUS = "https://www.census.gov/econ/bfs/csv/bfs_monthly.csv"
PAYROLL = "https://www2.census.gov/programs-surveys/susb/tables/2022/us_state_naics_detailedsizes_2022.txt"
# French industry -> the Census industries closest to it. French groups go by older codes, so this is approximate.
# The 2022 file still uses the 2017 codes, where publishers are 5111 and software is 5112.
# Industries with no fair match (gold, coal, guns and so on) are left out.
PAYROLL_CODES = {
    "Food": ["311"], "Books": ["5111"], "Clths": ["315"], "Hlth": ["62"], "MedEq": ["3391"], "Drugs": ["3254"],
    "Cnstr": ["23"], "Steel": ["331"], "Mach": ["333"], "Autos": ["3361", "3362", "3363"], "Aero": ["3364"],
    "Oil": ["211", "324"], "Util": ["22"], "Telcm": ["517"], "PerSv": ["61", "81"], "BusSv": ["5411", "5412", "5416", "5418", "561"],
    "Hardw": ["3341"], "Softw": ["5112", "5415"], "Chips": ["3344"], "Paper": ["322"], "Trans": ["48-49"], "Whlsl": ["42"],
    "Rtail": ["44-45"], "Meals": ["72"], "Banks": ["522"], "Insur": ["524"], "Fin": ["523"],
}
BLS_MAIN = {"CUUR0000SA0": "cpi", "LNU04000000": "unemployment"}
# Unadjusted figures. Thousands of layoffs and discharges, then thousands of people on payrolls.
BLS_JOBS = {
    "JTU000000000000000LDL": "layoffs_all", "JTU510000000000000LDL": "layoffs_information",
    "JTU520000000000000LDL": "layoffs_finance", "JTU540099000000000LDL": "layoffs_business_services",
    "CEU0000000001": "jobs_all", "CEU5000000001": "jobs_information", "CEU5552000001": "jobs_finance",
    "CEU6000000001": "jobs_business_services", "CEU6054150001": "jobs_computer_services",
}
ATTENTION_START = date(2022, 1, 1)  # ten months before ChatGPT, to learn what a usual day looks like
WIKI = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
# Some pages were renamed and views are counted per name, so every name we know of is listed and they are added up.
WIKI_PAGES = {
    "ai_reads_topic": ["Artificial_intelligence", "Large_language_model", "Artificial_general_intelligence"],
    "ai_reads_products": ["ChatGPT", "Claude_(language_model)", "Claude_AI", "Gemini_(chatbot)", "Google_Gemini",
                          "Gemini_(language_model)", "Bard_(chatbot)", "DeepSeek", "DeepSeek_(chatbot)"],
    "ai_reads_companies": ["OpenAI", "Anthropic"],
    "ai_reads_fear": ["AI_takeover", "AI_safety", "Technological_unemployment",
                      "Existential_risk_from_artificial_intelligence",
                      "Existential_risk_from_artificial_general_intelligence"],
}
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc?"
AI_WORDS = '("artificial intelligence" OR chatgpt OR openai OR anthropic)'
# US stories in English that mention AI, and those that also use words of one theme.
NEWS_THEMES = {
    "ai_news_stories": "",
    "ai_news_fear": '(layoffs OR "job losses" OR "job cuts" OR "replace workers" OR extinction OR "existential threat")',
    "ai_news_market": '(stocks OR nasdaq OR selloff OR "wall street" OR "share price")',
    "ai_news_launch": '(unveils OR unveiled OR launches OR launched OR "new model")',
}
NEWS_PAUSE, NEWS_LIMIT = 7, 420  # seconds. GDELT asks for at most one request every five.
# Wikipedia allows 10 requests a minute from a reader that names no contact and 200 from one that does.
WIKI_PAUSE, WIKI_PAUSE_KNOWN, WIKI_LIMIT = 7, 0.5, 240
ASKS_WHO = (WIKI, "https://www.eia.gov/")  # may refuse an automated reader that names no contact. Only these are sent it.
RECENT = timedelta(days=5)  # a slow series this fresh isn't asked for again, so a second press fills the gaps
MONTHS = {m: i for i, m in enumerate(
    "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


def contact() -> str:
    return os.environ.get("CONTACT", "").strip()


class Answer(dict):
    """What a slow source gave, why the rest is missing, and what was fresh enough to leave alone."""
    why = ""
    fresh: tuple = ()


def download(url: str, body: dict | None = None) -> bytes:
    data = json.dumps(body).encode() if body is not None else None
    agent = "sector-signals/1.0"
    if contact() and url.startswith(ASKS_WHO):
        agent += f" ({'+' if contact().startswith('http') else ''}{contact()})"  # the usual way to write a web address
    headers = {"User-Agent": agent, **({"Content-Type": "application/json"} if body is not None else {})}
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def _series(rows: dict) -> pd.Series:
    s = pd.Series(rows, dtype=float).sort_index()
    s.index = pd.DatetimeIndex(s.index)
    return s


def month_end(year: int, month: int) -> pd.Timestamp:
    return pd.Timestamp(year, month, 1) + pd.offsets.MonthEnd(0)


# ---------- readers: bytes in, {series_id: Series} out ----------

def read_french(raw: bytes, columns: dict[str, str], section: str | None = None,
                daily: bool = False) -> dict[str, pd.Series]:
    """One table of a Ken French zip. `section` is the title above it. Daily rows start at DAILY_START."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        lines = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    start = 0
    if section:
        start = next(i for i, line in enumerate(lines) if section in line) + 1
    header, rows = None, {name: {} for name in columns.values()}
    for line in lines[start:]:
        cells = [c.strip() for c in line.split(",")]
        if header is None:
            if len(cells) > 1 and cells[0] == "" and cells[1] in columns:
                header = cells
            continue
        if not re.fullmatch(r"\d{8}" if daily else r"\d{6}", cells[0]):
            break  # the first line that isn't a date ends the table
        when = pd.Timestamp(cells[0]) if daily else month_end(int(cells[0][:4]), int(cells[0][4:]))
        if daily and when < DAILY_START:
            continue
        for column, name in columns.items():
            value = float(cells[header.index(column)])
            if value > -99:  # -99.99 and -999 mean missing
                rows[name][when] = value / 100
    if header is None:
        raise ValueError("French file: header row not found")
    return {name: _series(r) for name, r in rows.items()}


def read_h15(raw: bytes) -> dict[str, pd.Series]:
    wanted = {"RIFLGFCY01_N.B": "yield_1y", "RIFLGFCY10_N.B": "yield_10y"}
    header, rows = None, {name: {} for name in wanted.values()}
    for cells in csv.reader(io.StringIO(raw.decode("utf-8-sig"))):
        if not cells:
            continue
        if cells[0] == "Time Period":
            header = cells
        elif header and re.fullmatch(r"\d{4}-\d\d-\d\d", cells[0]):
            for column, name in wanted.items():
                try:
                    rows[name][pd.Timestamp(cells[0])] = float(cells[header.index(column)])
                except ValueError:
                    pass  # blank or ND: a holiday
    if header is None:
        raise ValueError("H.15 file: header row not found")
    return {name: _series(r) for name, r in rows.items()}


def read_ebp(raw: bytes) -> dict[str, pd.Series]:
    frame = pd.read_csv(io.BytesIO(raw))
    frame.columns = [c.strip().lower() for c in frame.columns]
    when = pd.to_datetime(frame["date"]) + pd.offsets.MonthEnd(0)
    return {"credit_spread": pd.Series(frame["gz_spread"].astype(float).values, index=when).dropna()}


def read_dollar(raw: bytes, name: str) -> dict[str, pd.Series]:
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw.decode("latin-1")))
    found = re.findall(r"\b([A-Z]{3})\s+(\d{4})\s+(\d+\.\d+)", text)
    return {name: _series({month_end(int(y), MONTHS[m]): float(v)
                           for m, y, v in found if m in MONTHS})}


def read_oil(raw: bytes) -> dict[str, pd.Series]:
    rows = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", raw.decode("latin-1"), flags=re.S | re.I):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", td)).replace("\xa0", " ").strip()
                 for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S | re.I)]
        if cells and re.fullmatch(r"(19|20)\d\d", cells[0]):
            for month, cell in enumerate(cells[1:13], 1):
                if re.fullmatch(r"-?\d+(\.\d+)?", cell):
                    rows[month_end(int(cells[0]), month)] = float(cell)
    return {"oil_wti": _series(rows)}


def read_bls(raw: bytes, names: dict[str, str]) -> dict[str, pd.Series]:
    payload = json.loads(raw)
    if payload.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError(f"BLS refused the request: {payload.get('message')}")
    out = {}
    for block in payload["Results"]["series"]:
        rows = {}
        for item in block["data"]:
            month = int(item["period"][1:])
            if month <= 12 and re.fullmatch(r"-?\d+(\.\d+)?", item["value"]):
                rows[month_end(int(item["year"]), month)] = float(item["value"])
        out[names[block["seriesID"]]] = _series(rows)
    return out


def read_census(raw: bytes) -> dict[str, pd.Series]:
    """New business applications for the whole US, not seasonally adjusted."""
    wanted = {"BA_BA": "new_business_all", "BA_HBA": "new_business_likely_to_hire"}
    rows = {name: {} for name in wanted.values()}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        if (row["naics_sector"], row["geo"], row["sa"]) != ("TOTAL", "US", "U") or row["series"] not in wanted:
            continue
        for name, month in MONTHS.items():
            if re.fullmatch(r"\d+(\.\d+)?", row[name.lower()]):
                rows[wanted[row["series"]]][month_end(int(row["year"]), month)] = float(row[name.lower()])
    if not any(rows.values()):
        raise ValueError("Census file: no US totals found")
    return {name: _series(r) for name, r in rows.items() if r}


def read_payroll(raw: bytes) -> dict[str, pd.Series]:
    """Pay as a share of sales in 2022, the last full year before ChatGPT, for each industry above."""
    pay, sales = {}, {}
    for row in csv.DictReader(io.StringIO(raw.decode("latin-1"))):
        if row["STATE"] != "00":
            break  # the national rows come first
        if row["ENTRSIZE"] == "01" and row["PAYR"].isdigit() and row["RCPT"].isdigit() and int(row["RCPT"]):
            pay[row["NAICS"]], sales[row["NAICS"]] = int(row["PAYR"]), int(row["RCPT"])
    out = {}
    for industry, codes in PAYROLL_CODES.items():
        if all(c in pay for c in codes):
            share = sum(pay[c] for c in codes) / sum(sales[c] for c in codes)
            out[f"payroll_share_{industry}"] = _series({pd.Timestamp("2022-12-31"): share})
    if not out:
        raise ValueError("Census payroll file: no national rows found")
    return out


def read_views(raw: bytes) -> pd.Series:
    return _series({pd.Timestamp(i["timestamp"][:8]): i["views"] for i in json.loads(raw)["items"]})


def read_news(raw: bytes) -> tuple[pd.Series, pd.Series]:
    """Matching stories a day, and all stories watched that day."""
    try:
        rows = json.loads(raw)["timeline"][0]["data"]
    except (ValueError, KeyError, IndexError):  # it answers a refused query with a sentence
        raise ValueError(f"GDELT sent no timeline: {raw[:120].decode('utf-8', 'replace').strip()}") from None
    days = [pd.Timestamp(r["date"][:8]) for r in rows]
    return _series(dict(zip(days, (r["value"] for r in rows)))), _series(dict(zip(days, (r["norm"] for r in rows))))


# ---------- fetchers ----------

def in_order(names, known: dict | None) -> tuple[list[str], tuple]:
    """The series to ask for, never-collected ones first, and the ones that are fresh already."""
    known = known or {}
    fresh = tuple(n for n in names if n in known and known[n] >= date.today() - RECENT)
    return sorted((n for n in names if n not in fresh), key=lambda n: known.get(n, date.min)), fresh


def fetch_views(get=download, known=None, wait=time.sleep, clock=time.monotonic) -> Answer:
    """Daily views by people, for each group of Wikipedia pages. Days before a page existed count as none.

    A group is kept only when every page in it answered, so a total never quietly leaves one out."""
    span = f"/daily/{ATTENTION_START:%Y%m%d}/{date.today() - timedelta(days=2):%Y%m%d}"
    out, stop = Answer(), clock() + WIKI_LIMIT
    names, out.fresh = in_order(WIKI_PAGES, known)
    for name in names:
        found, waiting = [], list(WIKI_PAGES[name])
        while waiting and clock() < stop:
            try:
                found.append(read_views(get(WIKI + urllib.parse.quote(waiting[0], safe="") + span)))
            except urllib.error.HTTPError as error:
                if error.code in (429, 503):
                    out.why = str(error)
                    asked = (error.headers or {}).get("Retry-After", "")
                    wait(min(max(int(asked) if asked.isdigit() else 20, 5), 65))
                    continue
                if error.code != 404:  # 404 means no views under that name
                    out.why = str(error)
                    break
            waiting.pop(0)
            wait(WIKI_PAUSE_KNOWN if contact() else WIKI_PAUSE)
        if not waiting and found:
            out[name] = pd.concat(found, axis=1).sum(axis=1)
    return finished(out, names)


def fetch_news(get=download, known=None, wait=time.sleep, clock=time.monotonic) -> Answer:
    """Daily story counts. The archive often says it is busy, so each question is asked again, more slowly each time.

    What is still unanswered after NEWS_LIMIT seconds is left for the next run and reported as missing."""
    span = {"mode": "timelinevolraw", "format": "json", "STARTDATETIME": f"{ATTENTION_START:%Y%m%d}000000",
            "ENDDATETIME": f"{date.today() - timedelta(days=1):%Y%m%d}235959"}
    out, refused, stop = Answer(), 0, clock() + NEWS_LIMIT
    names, out.fresh = in_order(NEWS_THEMES, known)
    share = NEWS_LIMIT / max(len(names), 1)
    for turn, name in enumerate(names, 1):
        query = " ".join(x for x in (AI_WORDS, NEWS_THEMES[name], "sourcecountry:US") if x)
        until = stop - share * (len(names) - turn)      # one stuck question can't use up the others' time
        while name not in out and clock() < until:
            try:
                out[name], watched = read_news(get(GDELT + urllib.parse.urlencode({"query": query, **span})))
                out.setdefault("news_all", watched)
                wait(NEWS_PAUSE)
            except (OSError, ValueError) as error:      # OSError covers refusals and time-outs
                refused += 1
                out.why = f"{name}: {type(error).__name__}: {error}"
                wait(NEWS_PAUSE * min(refused + 1, 5))
    if "news_all" not in out and len(out.fresh):
        out.fresh += ("news_all",)
    return finished(out, names)


def finished(out: Answer, names: list[str]) -> Answer:
    if names and not out:
        raise ValueError(f"nothing came in. Last answer: {out.why or 'none'}")
    if all(n in out for n in names):
        out.why = ""
    return out


def fetch_bls(names: dict[str, str], first_year: int, since: date | None, get=download) -> dict[str, pd.Series]:
    """BLS gives ten years a request without a key, and 25 requests a day."""
    first, last = (since.year - 1 if since else first_year), date.today().year
    parts: dict[str, list] = {n: [] for n in names.values()}
    for start in range(first, last + 1, 10):
        body = {"seriesid": list(names), "startyear": str(start), "endyear": str(min(start + 9, last))}
        for name, s in read_bls(get(BLS, body), names).items():
            if len(s):
                parts[name].append(s)
    return {n: pd.concat(p).sort_index() for n, p in parts.items() if p}


@dataclass(frozen=True)
class Source:
    name: str
    series: tuple[str, ...]  # what it should give; anything missing is reported
    fetch: Callable  # (since, get) -> {series_id: Series}
    slow: bool = False  # asked only for what is missing or old; `since` is then the last day of each series held


def french(name: str, file: str, columns: dict[str, str], section: str | None = None, daily: bool = False) -> Source:
    return Source(name, tuple(columns.values()),
                  lambda since, get: read_french(get(FRENCH + file), columns, section, daily))


SOURCES = [
    french("french_sectors", "12_Industry_Portfolios_CSV.zip", {s: f"sector_{s}" for s in SECTORS},
           "Average Value Weighted Returns -- Monthly"),
    french("french_market", "F-F_Research_Data_Factors_CSV.zip", {"Mkt-RF": "market_excess", "RF": "bill_return"}),
    french("french_sectors_daily", "12_Industry_Portfolios_daily_CSV.zip", {s: f"daily12_{s}" for s in SECTORS},
           "Average Value Weighted Returns -- Daily", daily=True),
    french("french_industries_daily", "49_Industry_Portfolios_daily_CSV.zip", {i: f"daily49_{i}" for i in INDUSTRIES},
           "Average Value Weighted Returns -- Daily", daily=True),
    french("french_market_daily", "F-F_Research_Data_Factors_daily_CSV.zip",
           {"Mkt-RF": "daily_market_excess", "RF": "daily_bill_return"}, daily=True),
    Source("fed_yields", ("yield_1y", "yield_10y"), lambda since, get: read_h15(get(H15))),
    Source("fed_credit_spread", ("credit_spread",), lambda since, get: read_ebp(get(EBP))),
    Source("fed_dollar_old", ("dollar_old",), lambda since, get: read_dollar(get(DOLLAR_OLD), "dollar_old")),
    Source("fed_dollar_new", ("dollar_new",), lambda since, get: read_dollar(get(DOLLAR_NEW), "dollar_new")),
    Source("eia_oil", ("oil_wti",), lambda since, get: read_oil(get(OIL))),
    Source("bls_prices_jobs", tuple(BLS_MAIN.values()), lambda since, get: fetch_bls(BLS_MAIN, 1948, since, get)),
    Source("bls_layoffs_payrolls", tuple(BLS_JOBS.values()), lambda since, get: fetch_bls(BLS_JOBS, 2000, since, get)),
    Source("census_new_businesses", ("new_business_all", "new_business_likely_to_hire"),
           lambda since, get: read_census(get(CENSUS))),
    Source("census_payroll_2022", tuple(f"payroll_share_{i}" for i in PAYROLL_CODES),
           lambda since, get: read_payroll(get(PAYROLL))),
    Source("wikipedia_ai_views", tuple(WIKI_PAGES), lambda since, get: fetch_views(get, since), slow=True),
    Source("gdelt_ai_news", ("ai_news_stories", "news_all", *list(NEWS_THEMES)[1:]), lambda since, get: fetch_news(get, since), slow=True),  # slowest, so last
]
ALL_SERIES = [name for source in SOURCES for name in source.series]
