"""Reading each source's file, and adding to the store without duplicates."""
import importlib.util
import io
import json
import re
import sys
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
OIL_PAGE = b"""<table><tr><th>Year</th><th>Jan</th></tr>
<tr><td class='B4'>&nbsp;&nbsp;1986</td><td class='B3'>22.93</td><td class='B3'>15.46</td><td></td></tr>
<tr><td>Release Date: 10/21/2026</td></tr></table>"""
OLD_DOLLAR = b"   Nominal Broad Dollar Index\n   ----\n\nJAN 1973    33.9689\nFEB 1973    32.5799\n"
NEW_DOLLAR = b"<table><tr><th>JAN 2006</th><td>100.0000</td></tr><tr><th>FEB 2006</th><td>&nbsp;100.5</td></tr></table>"
EBP_FILE = b"date,gz_spread,ebp,est_prob\n1973-01-01,0.99,0.1,0.2\n1973-02-01,1.05,0.1,0.2\n"


def bls_reply(body):
    years = range(int(body["startyear"]), int(body["endyear"]) + 1)
    def rows(base):
        out = [{"year": str(y), "period": "M01", "value": str(base + y - 1948)} for y in years]
        out.append({"year": str(years[0]), "period": "M13", "value": "1.0"})
        out.append({"year": str(years[0]), "period": "M10", "value": "-"})
        return out
    return json.dumps({"status": "REQUEST_SUCCEEDED", "message": [], "Results": {"series": [
        {"seriesID": "CUUR0000SA0", "data": rows(24)}, {"seriesID": "LNU04000000", "data": rows(4)}]}}).encode()


FILES = {src.FRENCH + "12_Industry_Portfolios_CSV.zip": french_zip(SECTOR_ROWS),
         src.FRENCH + "F-F_Research_Data_Factors_CSV.zip": FACTOR_ZIP,
         src.H15: H15_FILE, src.EBP: EBP_FILE, src.DOLLAR_OLD: OLD_DOLLAR,
         src.DOLLAR_NEW: NEW_DOLLAR, src.OIL: OIL_PAGE}


def web(url, body=None):
    return bls_reply(body) if url == src.BLS else FILES[url]


def test_every_source_is_read(tmp_path):
    store = Store(tmp_path)
    summary = collect(store, get=web)
    assert summary["failed"] == {}
    assert len(summary["series"]) == 22
    assert store.as_of("sector_Durbl")["2026-09-30"] == pytest.approx(0.015)
    assert store.as_of("market_excess")["2026-10-31"] == pytest.approx(-0.01)
    assert list(store.as_of("yield_1y")) == [3.22, 3.24]           # ND is a holiday
    assert list(store.as_of("yield_10y")) == [4.06, 4.03, 3.99]
    assert store.as_of("credit_spread")["1973-02-28"] == 1.05
    assert store.as_of("dollar_old")["1973-01-31"] == 33.9689
    assert store.as_of("dollar_new")["2006-02-28"] == 100.5
    assert list(store.as_of("oil_wti").items()) == [(pd.Timestamp("1986-01-31"), 22.93), (pd.Timestamp("1986-02-28"), 15.46)]
    assert store.as_of("cpi").index[0] == pd.Timestamp("1948-01-31")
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
    assert len(asked) == 1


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
    assert len(summary["series"]) == 21


@pytest.mark.parametrize("url", [src.H15, src.OIL, src.DOLLAR_NEW, src.FRENCH + "12_Industry_Portfolios_CSV.zip"])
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
        assert answer["result"] == "8 of 8 sources came in"
        assert answer["sources"]["french_sectors"].startswith("OK, through 2026-09 and 2026-10, 23 new values")
        raw = s3.get_object(Bucket="test-bucket", Key="store/export/sector-signals-data.zip")["Body"].read()
        assert len(Store(tmp_path / "home").load_export(raw)) == 22

        broken.add(src.OIL)
        again = job.handler({"key1": "value1"}, None)           # the Test button's own sample event
        assert again["result"] == "7 of 8 sources came in"
        assert again["sources"]["eia_oil"] == "FAILED: TimeoutError: no answer"
        with pytest.raises(RuntimeError, match="eia_oil"):
            job.handler({"weekly": True}, None)


def test_the_series_lists_match_what_is_collected(tmp_path):
    names = set(collect(Store(tmp_path), get=web)["series"])
    listed = re.search(r'series\.values: "([^"]+)"', BUILT.read_text()).group(1).split(",")
    assert set(listed) == names == set(built_job(tmp_path).SERIES)


def test_the_aws_file_is_valid():
    pytest.importorskip("cfnlint")
    from cfnlint.api import lint_all
    assert [str(m) for m in lint_all(BUILT.read_text()) if m.rule.id[0] in "EW"] == []
