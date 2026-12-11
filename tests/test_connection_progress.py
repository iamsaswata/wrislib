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
    assert "Query coverage (years with observations) 15/15" in log
    assert "Observed 2010-02-01 to 2024-02-01" in log
