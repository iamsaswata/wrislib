import pytest
import requests

import wrislib as wris
from wrislib.config import WrisConfig
from wrislib.core.client import WrisClient
from wrislib.exceptions import ApiError, GeoBlockError


@pytest.mark.parametrize("progress", [False, True])
@pytest.mark.parametrize("error,proxy,expected,pages", [
    (requests.ConnectionError, None, ApiError, 1),
    (requests.ConnectTimeout, None, GeoBlockError, 1),
    (requests.ConnectTimeout, "http://localhost:8000", ApiError, 1),
    (requests.exceptions.ProxyError, "http://localhost:8000", ApiError, 1),
    (requests.ReadTimeout, None, ApiError, 3),
])
def test_exhausted_transport(monkeypatch, capsys, error, proxy, expected, pages, progress):
    sizes = []

    def fail(*args, params, **kwargs):
        sizes.append(params["size"])
        raise error("simulated failure")

    client = WrisClient(config=WrisConfig(rate_limit=1000), proxy=proxy, sleep_fn=lambda _: None)
    monkeypatch.setattr(client._session, "post", fail)
    with pytest.raises(expected) as caught:
        wris.groundwater(district="Nagpur", start=2010, end=2024, client=client, progress=progress, cache=False)
    assert isinstance(caught.value.__cause__, error)
    assert sizes == [size for size in ["50000", "10000", "1000"][:pages] for _ in range(4)]
    log = capsys.readouterr().err
    if progress:
        assert log.count("Attempt ") == 3 * pages
        assert log.count("Retrying with") == pages - 1
        assert "Done" not in log
    else:
        assert not log


def test_query_years_across_stations(capsys, sample_loader, monkeypatch):
    sample = sample_loader("gw_cgwb_json_2024_sample.json")["data"][0]

    def rows(self, path, params):
        year = int(params["startdate"][:4])
        return [dict(sample, stationCode=f"site_{year % 2}", dataTime=f"{year}-02-01T00:00:00")]

    monkeypatch.setattr(WrisClient, "post_dataset", rows)
    result = wris.groundwater(district="Nagpur", start=2010, end=2024, cache=False)
    assert result.station_code.nunique() == 2
    log = capsys.readouterr().err
    assert log.splitlines()[-2:] == [
        f"Done | 15 observations | 2 stations | {result.qc_flag.notna().sum()} flagged",
        "Coverage | 15/15 years",
    ]


def test_depth_coverage_keeps_zero_and_separates_missing_rows(capsys, sample_loader, monkeypatch):
    sample = sample_loader("gw_cgwb_json_2024_sample.json")["data"][0]

    def rows(self, path, params):
        year = int(params["startdate"][:4])
        if year == 2006:
            return []
        value = {2007: -99.9, 2008: 0.0}.get(year, -3.0)
        return [
            dict(sample, stationCode="well", dataTime=f"{year}-02-01T00:00:00",
                 datatypeCode="GGZ", dataValue=value, dataAcquisitionMode="Telemetric")
        ]

    monkeypatch.setattr(WrisClient, "post_dataset", rows)
    with pytest.warns(UserWarning, match="incomplete"):
        data = wris.groundwater(district="Nagpur", start=2005, end=2024, cache=False)
    assert len(data) == 19
    assert data.depth_m.count() == 18
    assert data.depth_m.eq(0).sum() == 1
    log = capsys.readouterr().err
    assert "Coverage | 18/20 years" in log
    assert "No readings in 2006" in log
    assert "Only missing depths in 2007" in log
    assert "No single station" not in log


def test_no_depths_in_any_year(capsys, sample_loader, monkeypatch):
    sample = sample_loader("gw_cgwb_json_2024_sample.json")["data"][0]

    def rows(self, path, params):
        return [dict(sample, dataTime=params["startdate"] + "T00:00:00", dataValue=-99.9)]

    monkeypatch.setattr(WrisClient, "post_dataset", rows)
    data = wris.groundwater(district="Nagpur", start=2021, end=2023, cache=False)
    assert data.depth_m.isna().all()
    log = capsys.readouterr().err
    assert "Coverage | 0/3 years" in log
    assert "Only missing depths in 2021-2023" in log
    assert "Observed" not in log
