"""Reading each source's file, and adding to the store without duplicates."""
import importlib.util
import io
import json
import re
import sys
import urllib.error
import urllib.parse
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from sector_signals import sources as src
from sector_signals.collect import collect
from sector_signals.store import Store

SECTOR_HEADER = "," + ",".join(s.ljust(5) for s in src.SECTORS)


def french_zip(rows, title="  Average Value Weighted Returns -- Monthly", header=SECTOR_HEADER):
    text = "Made from CRSP\n\n" + (title + "\n" if title else "") + header + "\n" + "\n".join(rows)
    text += "\n\n  Average Equal Weighted Returns -- Monthly\n" + header + "\n192607, " + ", ".join(["99.00"] * 12)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("data.CSV", text)
    return buffer.getvalue()


SECTOR_ROWS = ["202609, " + ", ".join(f"{i}.50" for i in range(12)),
               "202610, " + ", ".join(["-99.99"] + ["1.00"] * 11)]
FACTOR_ZIP = french_zip(["202609,  2.00, 0.1, 0.2, 0.30", "202610, -1.00, 0.1, 0.2, 0.30"],
                        title="", header=",Mkt-RF,SMB,HML,RF")
# Header and first rows as served by the Fed on 30 Dec 2026, shortened to four columns.
H15_FILE = b'''"Series Description","1-month","1-year","10-year"
"Unit:","Percent:_Per_Year","Percent:_Per_Year","Percent:_Per_Year"
"Time Period","RIFLGFCM01_N.B","RIFLGFCY01_N.B","RIFLGFCY10_N.B"
1962-01-02,,3.22,4.06
1962-01-03,,3.24,4.03
1962-01-04,,ND,3.99
'''
CENSUS_FILE = b"""sa,naics_sector,series,geo,year,jan,feb,mar,apr,may,jun,jul,aug,sep,oct,nov,dec
U,TOTAL,BA_BA,US,2026,548819,506166,535628,650032,499268,497361,635310,478271,582422,427667,402855,
U,TOTAL,BA_HBA,US,2026,150000,S,,,,,,,,,,
U,NAICS11,BA_BA,US,2026,5299,5670,5254,5522,3756,3541,4209,3123,3872,2859,2748,
A,TOTAL,BA_BA,US,2026,527347,499008,496350,508968,527266,532353,575501,530216,532413,500859,513508,
U,TOTAL,BA_BA,PA,2026,1,1,1,1,1,1,1,1,1,1,1,
"""
def payroll_file():
    """Header and layout as served by Census on 30 Dec 2026, with made-up amounts."""
    lines = ["STATE,NAICS,ENTRSIZE,FIRM,ESTB,EMPL,EMPLFL_N,PAYR,PAYRFL_N,RCPT,RCPTFL_N,STATEDSCR,NAICSDSCR,ENTRSIZEDSCR",
             "00,--,01,6395635,8298562,135748407,G,8965035263,G,50848996830,G,United States,Total,01: Total"]
    for code in sorted({c for codes in src.PAYROLL_CODES.values() for c in codes}):
        lines.append(f"00,{code},01,1,1,1,G,20,G,100,G,United States,\"Name, with a comma\",01: Total")
        lines.append(f"00,{code},02,1,1,1,G,90,G,100,G,United States,Small firms only,02: <5")
    lines.append("01,523,01,1,1,1,G,99,G,100,G,Alabama,Finance,01: Total")
    return "\n".join(lines).encode()


OIL_PAGE = b"""<table><tr><th>Year</th><th>Jan</th></tr>
<tr><td class='B4'>&nbsp;&nbsp;1986</td><td class='B3'>22.93</td><td class='B3'>15.46</td><td></td></tr>
<tr><td>Release Date: 10/21/2026</td></tr></table>"""
OLD_DOLLAR = b"   Nominal Broad Dollar Index\n   ----\n\nJAN 1973    33.9689\nFEB 1973    32.5799\n"
NEW_DOLLAR = b"<table><tr><th>JAN 2006</th><td>100.0000</td></tr><tr><th>FEB 2006</th><td>&nbsp;100.5</td></tr></table>"
EBP_FILE = b"date,gz_spread,ebp,est_prob\n1973-01-01,0.99,0.1,0.2\n1973-02-01,1.05,0.1,0.2\n"


def bls_reply(body):
    years = range(int(body["startyear"]), int(body["endyear"]) + 1)
    def rows(series_id):
        begins = {"C": 1948, "L": 1948, "J": 2001}[series_id[0]]
        out = [{"year": str(y), "period": "M01", "value": str(24 + y - 1948)} for y in years if y >= begins]
        if out:
            out.append({"year": out[0]["year"], "period": "M13", "value": "1.0"})
            out.append({"year": out[0]["year"], "period": "M10", "value": "-"})
        return out
    return json.dumps({"status": "REQUEST_SUCCEEDED", "message": [], "Results": {"series": [
        {"seriesID": i, "data": rows(i)} for i in body["seriesid"]]}}).encode()


def daily_zip(names, title="  Average Value Weighted Returns -- Daily"):
    row = lambda day, value: f"{day}, " + ", ".join([value] * len(names))
    return french_zip([row("20141231", "9.00"), row("20150102", "1.00"), row("20221130", "-0.50")],
                      title=title, header="," + ",".join(n.ljust(5) for n in names))


FILES = {src.FRENCH + "12_Industry_Portfolios_CSV.zip": french_zip(SECTOR_ROWS),
         src.FRENCH + "F-F_Research_Data_Factors_CSV.zip": FACTOR_ZIP,
         src.FRENCH + "12_Industry_Portfolios_daily_CSV.zip": daily_zip(src.SECTORS),
         src.FRENCH + "49_Industry_Portfolios_daily_CSV.zip": daily_zip(src.INDUSTRIES),
         src.FRENCH + "F-F_Research_Data_Factors_daily_CSV.zip": daily_zip(["Mkt-RF", "SMB", "HML", "RF"], title=""),
         src.CENSUS: CENSUS_FILE, src.PAYROLL: payroll_file(), src.H15: H15_FILE, src.EBP: EBP_FILE, src.DOLLAR_OLD: OLD_DOLLAR,
         src.DOLLAR_NEW: NEW_DOLLAR, src.OIL: OIL_PAGE}


def attention_reply(url):
    """The two answers' layouts as their documentation and other open-source readers show them, with made-up counts."""
    if url.startswith(src.WIKI):
        page = url[len(src.WIKI):].split("/")[0]
        if page == "Bard_%28chatbot%29":                          # a name with no views under it
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return json.dumps({"items": [{"project": "en.wikipedia", "article": page, "granularity": "daily", "access": "all-access",
                                      "agent": "user", "timestamp": f"{d}00", "views": 10} for d in ("20221130", "20221201")]}).encode()
    themed = "layoffs" in url or "nasdaq" in url or "unveils" in url
    return json.dumps({"query_details": {}, "timeline": [{"series": "Article Count", "data": [
        {"date": f"{d}T000000Z", "value": 5 if themed else 50, "norm": 9000} for d in ("20221130", "20221201")]}]}).encode()


def web(url, body=None):
    if url.startswith((src.WIKI, src.GDELT)):
        return attention_reply(url)
    return bls_reply(body) if url == src.BLS else FILES[url]


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """The news archive is asked slowly on purpose. Tests skip the waits."""
    monkeypatch.setattr(src, "NEWS_PAUSE", 0)
    monkeypatch.setattr(src, "WIKI_PAUSE", 0)


def test_every_source_is_read(tmp_path):
    store = Store(tmp_path)
    summary = collect(store, get=web)
    assert summary["failed"] == summary["missing"] == {}
    assert list(summary["series"]) == src.ALL_SERIES
    assert store.as_of("sector_Durbl")["2026-09-30"] == pytest.approx(0.015)
    assert store.as_of("market_excess")["2026-10-31"] == pytest.approx(-0.01)
    assert list(store.as_of("yield_1y")) == [3.22, 3.24]           # ND is a holiday
    assert list(store.as_of("yield_10y")) == [4.06, 4.03, 3.99]
    assert store.as_of("credit_spread")["1973-02-28"] == 1.05
    assert store.as_of("dollar_old")["1973-01-31"] == 33.9689
    assert store.as_of("dollar_new")["2006-02-28"] == 100.5
    assert list(store.as_of("oil_wti").items()) == [(pd.Timestamp("1986-01-31"), 22.93), (pd.Timestamp("1986-02-28"), 15.46)]
    assert store.as_of("cpi").index[0] == pd.Timestamp("1948-01-31")
    assert list(store.as_of("daily49_Chips").items()) == [
        (pd.Timestamp("2015-01-02"), 0.01), (pd.Timestamp("2022-11-30"), -0.005)]   # 2014 is left out
    assert store.as_of("new_business_all")["2026-11-30"] == 402855 and len(store.as_of("new_business_all")) == 11
    assert len(store.as_of("new_business_likely_to_hire")) == 1    # S means withheld
    assert store.as_of("payroll_share_Fin").tolist() == [0.2] == store.as_of("payroll_share_Autos").tolist()
    assert store.as_of("layoffs_finance").index[0] == pd.Timestamp("2001-01-31")
    assert store.as_of("ai_reads_topic").tolist() == [30, 30] and store.as_of("ai_reads_products").tolist() == [80, 80]
    assert store.as_of("ai_news_stories")["2022-11-30"] == 50 and store.as_of("ai_news_fear")["2022-11-30"] == 5
    assert store.as_of("news_all").tolist() == [9000, 9000]
    assert (store.as_of("cpi").index.month == 1).all()             # M13 averages and "-" are skipped


def test_missing_french_values_and_the_next_table_are_left_out(tmp_path):
    out = src.read_french(french_zip(SECTOR_ROWS), {"NoDur": "a"}, "Average Value Weighted Returns -- Monthly")
    assert list(out["a"].index) == [pd.Timestamp("2026-09-30")]


def test_second_run_adds_nothing(tmp_path):
    store = Store(tmp_path)
    collect(store, get=web, now="2026-12-01")
    before = store.read_bytes("observations/series=cpi/data.parquet")
    again = collect(store, get=web, now="2026-12-08")
    assert all((n["new"], n["revised"]) == (0, 0) for n in again["series"].values())
    assert store.read_bytes("observations/series=cpi/data.parquet") == before
    assert len(list(Path(tmp_path, "runs").iterdir())) == 2


def test_later_bls_runs_ask_only_for_recent_years(tmp_path):
    store, asked = Store(tmp_path), []
    collect(store, get=web)
    collect(store, get=lambda url, body=None: (asked.append(body) if body else None) or web(url, body))
    assert [len(b["seriesid"]) for b in asked] == [2, 9]


def test_a_revision_keeps_the_old_value(tmp_path):
    store, day = Store(tmp_path), pd.DatetimeIndex(["2026-01-31", "2026-02-28"])
    store.add("x", pd.Series([1.0, 2.0], day), "2026-03-01")
    assert store.add("x", pd.Series([1.0, 2.5], day), "2026-04-01") == {"new": 0, "revised": 1}
    assert list(store.as_of("x")) == [1.0, 2.5]
    assert list(store.as_of("x", "2026-03-15")) == [1.0, 2.0]
    assert store.as_of("x", "2026-02-01").empty
    assert len(store.history("x")) == 3


def test_a_shorter_download_deletes_nothing(tmp_path):
    store, day = Store(tmp_path), pd.date_range("2020-01-31", periods=5, freq="ME")
    store.add("x", pd.Series(range(5), day, dtype=float))
    store.add("x", pd.Series([4.0], day[-1:]))
    assert len(store.as_of("x")) == 5


def test_one_broken_source_does_not_stop_the_rest(tmp_path):
    def flaky(url, body=None):
        if url == src.OIL:
            raise TimeoutError("no answer")
        return web(url, body)
    summary = collect(Store(tmp_path), get=flaky)
    assert list(summary["failed"]) == ["eia_oil"]
    assert len(summary["series"]) == len(src.ALL_SERIES) - 1


@pytest.mark.parametrize("url", [src.H15, src.OIL, src.DOLLAR_NEW, src.CENSUS, src.FRENCH + "12_Industry_Portfolios_CSV.zip",
                                 src.FRENCH + "49_Industry_Portfolios_daily_CSV.zip"])
def test_an_error_page_is_a_failure_and_never_stored(tmp_path, url):
    get = lambda u, body=None: b"<html>Sorry, down for maintenance</html>" if u == url else web(u, body)
    summary = collect(Store(tmp_path), get=get)
    assert len(summary["failed"]) == 1


def test_the_same_code_works_on_s3():
    boto3, moto = pytest.importorskip("boto3"), pytest.importorskip("moto")
    with moto.mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
        s3.create_bucket(Bucket="test-bucket")
        store = Store("s3://test-bucket/store", s3)
        assert collect(store, get=web, now="2026-12-01")["failed"] == {}
        assert collect(store, get=web, now="2026-12-08")["series"]["cpi"]["new"] == 0
        keys = [o["Key"] for o in s3.list_objects_v2(Bucket="test-bucket")["Contents"]]
        assert "store/observations/series=yield_10y/data.parquet" in keys


class Clock:
    """Time that only moves when something waits, and ten seconds for each question."""
    def __init__(self):
        self.now, self.waits = 0.0, []

    def wait(self, seconds):
        self.waits.append(seconds)
        self.now += max(seconds, 10)

    def __call__(self):
        return self.now


BUSY = b"Please limit requests to one every 5 seconds."


def test_one_stuck_question_does_not_use_up_the_time_of_the_others():
    clock, asked = Clock(), []

    def busy(url):
        asked.append(url)
        if len(asked) == 1:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", None, None)
        return BUSY if "nasdaq" in url else attention_reply(url)
    out = src.fetch_news(busy, None, clock.wait, clock)
    assert set(out) == {"ai_news_stories", "news_all", "ai_news_fear", "ai_news_launch"}
    assert out.why.startswith("ai_news_market: ValueError") and "Please limit requests" in out.why
    assert clock.now <= src.NEWS_LIMIT + 60
    clock = Clock()
    with pytest.raises(ValueError, match="nothing came in. .* Please limit requests"):
        src.fetch_news(lambda url: BUSY, None, clock.wait, clock)
    assert clock.now <= src.NEWS_LIMIT + 60


def test_wikipedia_is_asked_at_the_pace_it_allows(monkeypatch):
    monkeypatch.setattr(src, "WIKI_PAUSE", 7)
    clock, times = Clock(), []

    def limited(url):
        times.append(clock.now)
        if len(times) == 3:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "40"}, None)
        return attention_reply(url)
    out = src.fetch_views(limited, None, clock.wait, clock)
    assert set(out) == set(src.WIKI_PAGES) and out.why == "" and 40 in clock.waits
    assert out["ai_reads_topic"].tolist() == [30, 30]              # the refused page was asked again, not skipped
    monkeypatch.setenv("CONTACT", "https://example.com")
    clock = Clock()
    src.fetch_views(attention_reply, None, clock.wait, clock)
    assert set(clock.waits) == {src.WIKI_PAUSE_KNOWN}


def test_a_page_group_is_never_kept_half_full():
    clock = Clock()

    def stuck(url):
        if "Anthropic" in url:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
        return attention_reply(url)
    out = src.fetch_views(stuck, None, clock.wait, clock)
    assert set(out) == {"ai_reads_topic", "ai_reads_products"} and "429" in out.why


def test_a_second_press_fills_only_the_gaps(tmp_path, monkeypatch):
    """The first live run's own pattern: Wikipedia and oil refused, and one news question of four answered."""
    today = pd.Timestamp.now("UTC").tz_localize(None).normalize()
    asked, first = [], [True]

    def site(url, body=None):
        if url.startswith((src.WIKI, src.GDELT)):
            asked.append(url)
            if first[0] and (url.startswith(src.WIKI) or "OR+layoffs" in url or "%28" in url.split("query=")[-1][3:].split("sourcecountry")[0][3:]):
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
            return attention_reply(url).replace(b"20221201", f"{today - pd.Timedelta(days=2):%Y%m%d}".encode())
        if url == src.OIL and first[0]:
            raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
        return web(url, body)
    monkeypatch.setattr(src, "WIKI_LIMIT", 0.05)
    monkeypatch.setattr(src, "NEWS_LIMIT", 0.4)
    monkeypatch.setattr(src.time, "sleep", lambda s: None)
    store = Store(tmp_path)
    from sector_signals.collect import plain_words
    one = plain_words(collect(store, get=site))["sources"]
    assert one["eia_oil"] == "FAILED: HTTPError: HTTP Error 403: Forbidden" and one["wikipedia_ai_views"].startswith("FAILED: ValueError: nothing came in")
    assert one["gdelt_ai_news"].startswith("PARTLY, missing ai_news_fear") and "429" in one["gdelt_ai_news"]
    monkeypatch.setattr(src, "WIKI_LIMIT", 60)
    monkeypatch.setattr(src, "NEWS_LIMIT", 60)
    first[0] = False
    asked.clear()
    two = collect(store, get=site)
    assert two["failed"] == two["missing"] == {} and two["kept"] == {"gdelt_ai_news": ["ai_news_stories"]}
    assert sum(u.startswith(src.GDELT) for u in asked) == 3        # not the one already held
    asked.clear()
    three = collect(store, get=site)
    assert not asked and three["missing"] == {}
    assert plain_words(three)["sources"]["wikipedia_ai_views"] == "OK, already up to date"


def test_the_contact_goes_only_to_the_two_sites_that_ask(monkeypatch):
    sent = {}

    def urlopen(request, timeout):
        sent[request.full_url] = (request.get_header("User-agent"), request.get_header("Content-type"))
        return io.BytesIO(b"")
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    urls = [src.WIKI + "ChatGPT", src.OIL, src.H15, src.EBP, src.CENSUS, src.PAYROLL, src.FRENCH + "x.zip", src.GDELT]
    for given, shown in (("someone@example.com", "(someone@example.com)"), ("https://example.com", "(+https://example.com)")):
        monkeypatch.setenv("CONTACT", given)
        for url in urls:
            src.download(url)
        src.download(src.BLS, {})
        assert [u for u in sent if "example" in sent[u][0]] == urls[:2]
        assert shown in sent[src.OIL][0] and sent[src.OIL][1] is None and sent[src.BLS][1] == "application/json"


def test_the_2022_payroll_file_uses_the_older_industry_codes():
    codes = {c for group in src.PAYROLL_CODES.values() for c in group}
    assert {"5111", "5112"} <= codes and not {"5131", "5132"} & codes


ROOT = Path(__file__).parents[1]
BUILT = ROOT / "dist/sector-signals.yaml"


def test_the_exported_file_carries_everything_and_loads_twice_safely(tmp_path):
    day = pd.DatetimeIndex(["2026-01-31", "2026-02-28"])
    here, there = Store(tmp_path / "a"), Store(tmp_path / "b")
    here.add("x", pd.Series([0.1 + 0.2, 2.0], day), "2026-03-01")
    here.add("x", pd.Series([0.1 + 0.2, 2.5], day), "2026-04-01 10:30:00.123456")
    here.add("y", pd.Series([7.0], day[:1]), "2026-04-01")
    raw = here.read_bytes(here.export(["x", "y", "never_collected"]))
    for _ in range(2):
        assert there.load_export(raw) == {"x": 3, "y": 1}
        assert list(there.as_of("x")) == [0.1 + 0.2, 2.5]
        assert list(there.as_of("x", "2026-03-15")) == [0.1 + 0.2, 2.0]
        assert len(there.history("x")) == 3


def built_job(folder):
    """The code exactly as it sits inside the one CloudFormation file, cut out the way AWS reads it."""
    lines = BUILT.read_text().split("        ZipFile: |\n")[1].splitlines()
    body = []
    for line in lines:
        if line.strip() and not line.startswith(" " * 10):
            break
        body.append(line[10:])
    folder.joinpath("index.py").write_text("\n".join(body))
    spec = importlib.util.spec_from_file_location("index", folder / "index.py")
    module = sys.modules["index"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.NEWS_PAUSE = module.WIKI_PAUSE = 0
    return module


def test_the_built_file_is_current():
    import runpy
    assert runpy.run_path(str(ROOT / "aws/build.py"))["template"]() == BUILT.read_text()


def test_the_built_job_runs_from_first_start_to_data_file(monkeypatch, tmp_path):
    boto3, moto = pytest.importorskip("boto3"), pytest.importorskip("moto")
    broken = set()

    class Reply(io.BytesIO):
        pass

    def urlopen(request, timeout):
        if request.full_url in broken:
            raise TimeoutError("no answer")
        return Reply(web(request.full_url, json.loads(request.data) if request.data else None))

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    for name, value in {"AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x", "AWS_DEFAULT_REGION": "us-east-2",
                        "STORE": "s3://test-bucket/store"}.items():
        monkeypatch.setenv(name, value)
    with moto.mock_aws():
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket="test-bucket", CreateBucketConfiguration={"LocationConstraint": "us-east-2"})
        job = built_job(tmp_path)
        answer = job.handler({}, None)
        json.dumps(answer)
        assert answer["result"] == "16 of 16 sources came in"
        assert answer["sources"]["french_sectors"].startswith("OK, through 2026-09 and 2026-10, 23 new values")
        raw = s3.get_object(Bucket="test-bucket", Key="store/export/sector-signals-data.zip")["Body"].read()
        assert len(Store(tmp_path / "home").load_export(raw)) == len(src.ALL_SERIES)

        broken.add(src.OIL)
        again = job.handler({"key1": "value1"}, None)           # the Test button's own sample event
        assert again["result"] == "15 of 16 sources came in"
        assert again["sources"]["eia_oil"] == "FAILED: TimeoutError: no answer"
        with pytest.raises(RuntimeError, match="eia_oil"):
            job.handler({"weekly": True}, None)


def test_a_series_the_source_no_longer_gives_is_named(tmp_path):
    def without_finance(url, body=None):
        reply = web(url, body)
        if url == src.BLS:
            reply = reply.replace(b"JTU520000000000000LDL", b"JTU000000000000000LDL")
        return reply
    from sector_signals.collect import plain_words
    lines = plain_words(collect(Store(tmp_path), get=without_finance))["sources"]
    assert lines["bls_layoffs_payrolls"].startswith("PARTLY, missing layoffs_finance.")


def test_the_sql_table_lists_every_series():
    listed = re.search(r'series\.values: "([^"]+)"', BUILT.read_text()).group(1).split(",")
    assert listed == src.ALL_SERIES


def test_the_aws_file_is_valid():
    pytest.importorskip("cfnlint")
    from cfnlint.api import lint_all
    assert [str(m) for m in lint_all(BUILT.read_text()) if m.rule.id[0] in "EW"] == []
