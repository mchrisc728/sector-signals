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
import re
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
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
MONTHS = {m: i for i, m in enumerate(
    "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


def download(url: str, body: dict | None = None) -> bytes:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={
        "User-Agent": "sector-signals/1.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def _series(rows: dict) -> pd.Series:
    s = pd.Series(rows, dtype=float).sort_index()
    s.index = pd.DatetimeIndex(s.index)
    return s


def month_end(year: int, month: int) -> pd.Timestamp:
    return pd.Timestamp(year, month, 1) + pd.offsets.MonthEnd(0)


# ---------- readers: bytes in, {series_id: Series} out ----------

def read_french(raw: bytes, columns: dict[str, str], section: str | None = None) -> dict[str, pd.Series]:
    """Monthly rows of a Ken French zip. `section` is the title above the wanted table."""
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
        if not re.fullmatch(r"\d{6}", cells[0]):
            break  # the first non-monthly line ends the table
        when = month_end(int(cells[0][:4]), int(cells[0][4:]))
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


# ---------- fetchers ----------

def fetch_bls(since: date | None, get=download) -> dict[str, pd.Series]:
    """BLS gives ten years a request without a key, so the first run takes eight requests."""
    names = {"CUUR0000SA0": "cpi", "LNU04000000": "unemployment"}
    first, last = (since.year - 1 if since else 1948), date.today().year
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
    url: str
    fetch: Callable  # (since, get) -> {series_id: Series}


SOURCES = [
    Source("french_sectors", FRENCH + "12_Industry_Portfolios_CSV.zip", lambda since, get: read_french(
        get(FRENCH + "12_Industry_Portfolios_CSV.zip"),
        {s: f"sector_{s}" for s in SECTORS}, "Average Value Weighted Returns -- Monthly")),
    Source("french_market", FRENCH + "F-F_Research_Data_Factors_CSV.zip", lambda since, get: read_french(
        get(FRENCH + "F-F_Research_Data_Factors_CSV.zip"),
        {"Mkt-RF": "market_excess", "RF": "bill_return"})),
    Source("fed_yields", H15, lambda since, get: read_h15(get(H15))),
    Source("fed_credit_spread", EBP, lambda since, get: read_ebp(get(EBP))),
    Source("fed_dollar_old", DOLLAR_OLD, lambda since, get: read_dollar(get(DOLLAR_OLD), "dollar_old")),
    Source("fed_dollar_new", DOLLAR_NEW, lambda since, get: read_dollar(get(DOLLAR_NEW), "dollar_new")),
    Source("eia_oil", OIL, lambda since, get: read_oil(get(OIL))),
    Source("bls_prices_jobs", BLS, fetch_bls),
]
