from __future__ import annotations

import os
import warnings
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

import wrislib
from wrislib.config import WrisConfig
from wrislib.core import cache as cache_module
from wrislib.core.cache import ChunkCache
from wrislib.exceptions import DataNotAvailableError
from wrislib.reservoir.adapter import ReservoirAdapter
from wrislib.reservoir.engine import _read_cwc_per_dam_cached


def _set_clock(monkeypatch: pytest.MonkeyPatch, get_now: Any) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            current = get_now()
            if tz is None:
                return current.replace(tzinfo=None)
            return current.astimezone(tz)

    monkeypatch.setattr(cache_module, "datetime", Clock)


def _parquet_bytes(df: pd.DataFrame) -> bytes:
    buf = BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue()


class _FakeHttpResponse:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code
        self.headers: dict[str, str] = {"ETag": '"etag-v1"'}


class _FakeWrisClient:
    def __init__(
        self,
        *,
        dataset_handler: Any = None,
        raw_json_handler: Any = None,
        master_handler: Any = None,
    ) -> None:
        self.dataset_calls: list[tuple[str, dict[str, Any]]] = []
        self.raw_calls: list[tuple[str, dict[str, Any] | None]] = []
        self.master_calls: list[tuple[str, dict[str, Any]]] = []
        self._dataset_handler = dataset_handler
        self._raw_json_handler = raw_json_handler
        self._master_handler = master_handler
        self._sleep = lambda _: None
        self._config = WrisConfig(max_retries=2)

    def post_dataset(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        self.dataset_calls.append((path, dict(params)))
        if self._dataset_handler is None:
            return []
        return self._dataset_handler(path, params)

    def post_raw_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        empty_on_500_markers: tuple[str, ...] = (),
    ) -> Any:
        self.raw_calls.append((path, json_body))
        if self._raw_json_handler is None:
            return []
        return self._raw_json_handler(path, json_body)

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        self.master_calls.append((path, dict(json_body)))
        if self._master_handler is None:
            return []
        return self._master_handler(path, json_body)

    def close(self) -> None:
        return None


class _FakeFfsClient:
    def __init__(self, handler: Any = None) -> None:
        self.calls: list[tuple[str, pd.Timestamp, pd.Timestamp]] = []
        self._handler = handler
        self._sleep = lambda _: None

    def fetch_station_entries(
        self,
        station_code_raw: str,
        start_dt: pd.Timestamp,
        end_dt_exclusive: pd.Timestamp,
        *,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        self.calls.append((station_code_raw, pd.Timestamp(start_dt), pd.Timestamp(end_dt_exclusive)))
        if self._handler is None:
            return []
        return self._handler(station_code_raw, pd.Timestamp(start_dt), pd.Timestamp(end_dt_exclusive))

    def close(self) -> None:
        return None


def _gw_row(
    day: str,
    value: float,
    *,
    station: str = "W1",
    district: str = "Nagpur",
    state: str = "Maharashtra",
    agency: str = "CGWB",
) -> dict[str, Any]:
    return {
        "stationCode": station,
        "stationName": f"Well {station}",
        "dataTime": f"{day}T08:00:00",
        "dataValue": value,
        "unit": "m",
        "dataAcquisitionMode": "Manual",
        "datatypeCode": "HGZ",
        "description": "MANUAL-Water Level",
        "agencyName": agency,
        "state": state,
        "district": district,
        "latitude": 21.15,
        "longitude": 79.09,
        "wellType": "Dug Well",
        "wellDepth": 30.0,
        "wellAquiferType": "Unconfined",
        "stationStatus": "Active",
    }


def _res_row(
    day: str,
    storage: float,
    *,
    level: float = 800.0,
    reservoir_name: str = "Tehri Reservoir",
    agency: str = "CWC",
    state: str = "Uttarakhand",
    district: str = "Tehri Garhwal",
) -> dict[str, Any]:
    return {
        "Reservoir Name": reservoir_name,
        "Agency Name": agency,
        "Parent": state,
        "Child": district,
        "basinName": "Ganga Basin",
        "subBasinName": "Above Ramganga Confluence",
        "Date": day,
        "FRL": 830.0,
        "Live Cap FRL": 2.615,
        "Level": level,
        "Current Live Storage": storage,
        "latitude": 30.3778,
        "longitude": 78.4806,
    }


def _ffs_row(
    data_time: str,
    value: float,
    *,
    station_code: str = "062-HGDDDN",
    datatype_code: str = "HHS",
) -> dict[str, Any]:
    return {
        "@class": "com.eptisa.dto.SimpleNewEntryDataDto",
        "id": {
            "dataTime": data_time,
            "datatypeCode": datatype_code,
            "stationCode": station_code,
        },
        "dataValidatedValue": value,
        "dataValue": value,
        "datatypeCode": datatype_code,
        "stationCode": station_code,
    }


def _filter_gw(rows: list[dict[str, Any]], params: dict[str, Any]) -> list[dict[str, Any]]:
    s = params["startdate"]
    e = params["enddate"]
    return [r for r in rows if s <= r["dataTime"][:10] <= e]


def _filter_res(rows: list[dict[str, Any]], json_body: dict[str, Any] | None) -> list[dict[str, Any]]:
    stn = (json_body or {}).get("stnVal", {})
    s = stn.get("Startdate", "")
    e = stn.get("Enddate", "")
    return [r for r in rows if s <= r["Date"] <= e]


def _filter_ffs(
    rows: list[dict[str, Any]], start_dt: pd.Timestamp, end_dt_exclusive: pd.Timestamp
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for row in rows:
        ts = pd.Timestamp(row["id"]["dataTime"])
        if start_dt <= ts < end_dt_exclusive:
            matched.append(row)
    return matched


def test_groundwater_annual_rollover_freeze_and_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 6, 20, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    upstream = [_gw_row("2024-06-20", 5.0)]
    client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream, params))
    cache_dir = tmp_path / "gw_rollover"
    common = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )

    df_mid = wrislib.groundwater(start=2024, end="2024-06-20", **common)
    assert df_mid["depth_m"].tolist() == [5.0]
    assert len(client.dataset_calls) == 1

    now = datetime(2025, 1, 2, 12, 0, tzinfo=timezone.utc)
    upstream[:] = [_gw_row("2024-06-20", 5.0), _gw_row("2024-12-29", 7.0)]
    client.dataset_calls.clear()
    df_jan = wrislib.groundwater(start=2024, end=2024, **common)
    assert df_jan["depth_m"].tolist() == [5.0, 7.0]
    assert len(client.dataset_calls) == 1
    assert df_jan.attrs["chunks_fetched"] == 1

    upstream.append(_gw_row("2024-10-10", 8.0))
    for later in (
        datetime(2025, 2, 15, 12, 0, tzinfo=timezone.utc),
        datetime(2025, 6, 15, 12, 0, tzinfo=timezone.utc),
    ):
        now = later
        client.dataset_calls.clear()
        df_frozen = wrislib.groundwater(start=2024, end=2024, **common)
        assert df_frozen["depth_m"].tolist() == [5.0, 7.0]
        assert client.dataset_calls == []
        assert df_frozen.attrs["chunks_cached"] == 1
        assert df_frozen.attrs["chunks_fetched"] == 0

    client.dataset_calls.clear()
    df_refreshed = wrislib.groundwater(start=2024, end=2024, refresh=True, **common)
    assert df_refreshed["depth_m"].tolist() == [5.0, 8.0, 7.0]
    assert len(client.dataset_calls) == 1

    client.dataset_calls.clear()
    df_offline = wrislib.groundwater(start=2024, end=2024, offline=True, **common)
    assert df_offline["depth_m"].tolist() == [5.0, 8.0, 7.0]
    assert client.dataset_calls == []


def test_monthly_rollover_freeze_all_three_datasets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    gw_rows = [_gw_row("2024-12-10", 5.0)]
    res_rows = [_res_row("2024-12-05", 1.2)]
    ffs_rows = [_ffs_row("2024-12-10T06:00:00", 801.0)]

    gw_client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(gw_rows, params))
    res_client = _FakeWrisClient(raw_json_handler=lambda _p, body: _filter_res(res_rows, body))
    ffs_client = _FakeFfsClient(handler=lambda _s, s, e: _filter_ffs(ffs_rows, s, e))
    cache_dir = tmp_path / "monthly_rollover"

    gw_1 = wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start="2024-12-01",
        end="2024-12-15",
        cache_dir=cache_dir,
        client=gw_client,
        progress=False,
    )
    res_1 = wrislib.reservoir(
        "Tehri",
        start="2024-12-01",
        end="2024-12-15",
        freq="weekly",
        source="wris",
        cache_dir=cache_dir,
        client=res_client,
        progress=False,
    )
    ffs_1 = wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-15",
        cache_dir=cache_dir,
        client=ffs_client,
        progress=False,
    )
    assert gw_1["depth_m"].tolist() == [5.0]
    assert res_1["storage_bcm"].tolist() == [1.2]
    assert ffs_1["level_m"].tolist() == [801.0]
    assert len(gw_client.dataset_calls) == 1
    assert len(res_client.raw_calls) == 1
    assert len(ffs_client.calls) == 1

    now = datetime(2025, 1, 5, 12, 0, tzinfo=timezone.utc)
    gw_rows.append(_gw_row("2024-12-28", 6.5))
    res_rows.append(_res_row("2024-12-26", 1.4))
    ffs_rows.append(_ffs_row("2024-12-28T06:00:00", 802.5))
    gw_client.dataset_calls.clear()
    res_client.raw_calls.clear()
    ffs_client.calls.clear()

    gw_2 = wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start="2024-12-01",
        end="2024-12-31",
        cache_dir=cache_dir,
        client=gw_client,
        progress=False,
    )
    res_2 = wrislib.reservoir(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        freq="weekly",
        source="wris",
        cache_dir=cache_dir,
        client=res_client,
        progress=False,
    )
    ffs_2 = wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        cache_dir=cache_dir,
        client=ffs_client,
        progress=False,
    )
    assert gw_2["depth_m"].tolist() == [5.0, 6.5]
    assert res_2["storage_bcm"].tolist() == [1.2, 1.4]
    assert ffs_2["level_m"].tolist() == [801.0, 802.5]
    assert len(gw_client.dataset_calls) == 1
    assert len(res_client.raw_calls) == 1
    assert len(ffs_client.calls) == 1

    now = datetime(2025, 3, 1, 12, 0, tzinfo=timezone.utc)
    gw_client.dataset_calls.clear()
    res_client.raw_calls.clear()
    ffs_client.calls.clear()

    gw_3 = wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start="2024-12-01",
        end="2024-12-31",
        cache_dir=cache_dir,
        client=gw_client,
        progress=False,
    )
    res_3 = wrislib.reservoir(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        freq="weekly",
        source="wris",
        cache_dir=cache_dir,
        client=res_client,
        progress=False,
    )
    ffs_3 = wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        cache_dir=cache_dir,
        client=ffs_client,
        progress=False,
    )
    assert gw_3["depth_m"].tolist() == [5.0, 6.5]
    assert res_3["storage_bcm"].tolist() == [1.2, 1.4]
    assert ffs_3["level_m"].tolist() == [801.0, 802.5]
    assert gw_client.dataset_calls == []
    assert res_client.raw_calls == []
    assert ffs_client.calls == []


def test_offline_incomplete_period_warns_all_three_datasets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / "offline_warn"
    gw_client = _FakeWrisClient(dataset_handler=lambda _p, params: [_gw_row("2024-12-10", 5.0)])
    res_client = _FakeWrisClient(raw_json_handler=lambda _p, body: [_res_row("2024-12-05", 1.2)])
    ffs_client = _FakeFfsClient(handler=lambda _s, s, e: [_ffs_row("2024-12-10T06:00:00", 801.0)])

    wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start="2024-12-01",
        end="2024-12-15",
        cache_dir=cache_dir,
        client=gw_client,
        progress=False,
    )
    wrislib.reservoir(
        "Tehri",
        start="2024-12-01",
        end="2024-12-15",
        freq="weekly",
        source="wris",
        cache_dir=cache_dir,
        client=res_client,
        progress=False,
    )
    wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-15",
        cache_dir=cache_dir,
        client=ffs_client,
        progress=False,
    )

    now = datetime(2025, 1, 5, 12, 0, tzinfo=timezone.utc)
    gw_client.dataset_calls.clear()
    res_client.raw_calls.clear()
    ffs_client.calls.clear()

    with pytest.warns(UserWarning, match="before the period ended"):
        gw_off = wrislib.groundwater(
            district="Nagpur",
            state="Maharashtra",
            agency="CGWB",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )
    with pytest.warns(UserWarning, match="before the period ended"):
        res_off = wrislib.reservoir(
            "Tehri",
            start="2024-12-01",
            end="2024-12-31",
            freq="weekly",
            source="wris",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )
    with pytest.warns(UserWarning, match="before the period ended"):
        ffs_off = wrislib.reservoir_operations(
            "Tehri",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )
    assert gw_off["depth_m"].tolist() == [5.0]
    assert res_off["storage_bcm"].tolist() == [1.2]
    assert ffs_off["level_m"].tolist() == [801.0]
    assert gw_client.dataset_calls == []
    assert res_client.raw_calls == []
    assert ffs_client.calls == []


def test_groundwater_annual_monthly_overlap_both_orders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 10, 8, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")

    upstream_a = [_gw_row("2024-07-01", 5.0)]
    client_a = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream_a, params))
    dir_a = tmp_path / "order_a"
    cache_a = ChunkCache(dir_a)
    common_a = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=dir_a,
        client=client_a,
        progress=False,
    )

    wrislib.groundwater(start=2024, end="2024-12-10", **common_a)
    now = datetime(2024, 12, 10, 10, 0, tzinfo=timezone.utc)
    upstream_a[:] = [_gw_row("2024-07-01", 6.0), _gw_row("2024-07-20", 7.0)]
    wrislib.groundwater(start="2024-07-01", end="2024-07-31", refresh=True, **common_a)
    assert cache_a.chunk_path("groundwater", parts, 2024).is_file()
    assert cache_a.chunk_path("groundwater", parts, "2024-07").is_file()

    now = datetime(2024, 12, 10, 12, 0, tzinfo=timezone.utc)
    client_a.dataset_calls.clear()
    for span_start, span_end in ((2024, "2024-12-10"), ("2024-07-01", "2024-07-31")):
        online = wrislib.groundwater(start=span_start, end=span_end, **common_a)
        offline = wrislib.groundwater(start=span_start, end=span_end, offline=True, **common_a)
        assert online["depth_m"].tolist() == [6.0, 7.0]
        assert offline["depth_m"].tolist() == [6.0, 7.0]
    assert client_a.dataset_calls == []

    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    with pytest.warns(UserWarning, match="before the period ended"):
        post_off = wrislib.groundwater(start=2024, end=2024, offline=True, **common_a)
    assert post_off["depth_m"].tolist() == [6.0, 7.0]

    client_a.dataset_calls.clear()
    post_on = wrislib.groundwater(start=2024, end=2024, **common_a)
    assert post_on["depth_m"].tolist() == [6.0, 7.0]
    assert len(client_a.dataset_calls) == 1
    assert cache_a.chunk_path("groundwater", parts, 2024).is_file()
    assert not cache_a.chunk_path("groundwater", parts, "2024-07").exists()

    now = datetime(2024, 12, 10, 8, 0, tzinfo=timezone.utc)
    upstream_b = [_gw_row("2024-07-01", 5.0)]
    client_b = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream_b, params))
    dir_b = tmp_path / "order_b"
    cache_b = ChunkCache(dir_b)
    common_b = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=dir_b,
        client=client_b,
        progress=False,
    )

    wrislib.groundwater(start="2024-07-01", end="2024-07-31", **common_b)
    assert cache_b.chunk_path("groundwater", parts, "2024-07").is_file()

    now = datetime(2024, 12, 12, 8, 0, tzinfo=timezone.utc)
    upstream_b[:] = [_gw_row("2024-07-01", 6.0), _gw_row("2024-07-20", 7.0)]
    wrislib.groundwater(start=2024, end="2024-12-10", **common_b)
    assert cache_b.chunk_path("groundwater", parts, 2024).is_file()
    assert not cache_b.chunk_path("groundwater", parts, "2024-07").exists()

    now = datetime(2024, 12, 15, 8, 0, tzinfo=timezone.utc)
    client_b.dataset_calls.clear()
    jul_on = wrislib.groundwater(start="2024-07-01", end="2024-07-31", **common_b)
    jul_off = wrislib.groundwater(start="2024-07-01", end="2024-07-31", offline=True, **common_b)
    assert jul_on["depth_m"].tolist() == [6.0, 7.0]
    assert jul_off["depth_m"].tolist() == [6.0, 7.0]
    assert client_b.dataset_calls == []


def test_reservoir_cwc_overlap_and_scope_timestamp_preference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2025, 12, 15, 8, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / "res_cwc_overlap"
    cache = ChunkCache(cache_dir)
    adapter = ReservoirAdapter()
    dam_parts = ("wris_cwc", "D00742")
    all_parts = ("wris_cwc", "all")

    def _cwc_df(rows: list[dict[str, Any]]) -> pd.DataFrame:
        return adapter.normalize_wris_records(rows, agency="CWC")

    cache.write(
        "reservoir",
        dam_parts,
        2025,
        _cwc_df([_res_row("2025-06-05", 1.1), _res_row("2025-12-05", 1.3)]),
    )
    now = datetime(2025, 12, 15, 10, 0, tzinfo=timezone.utc)
    cache.write(
        "reservoir",
        dam_parts,
        "2025-12",
        _cwc_df([_res_row("2025-12-05", 1.9), _res_row("2025-12-20", 2.1)]),
    )
    now = datetime(2025, 12, 15, 12, 0, tzinfo=timezone.utc)

    for offline in (False, True):
        df_reconciled, _ = _read_cwc_per_dam_cached(
            cache,
            reservoir_id="D00742",
            dam_parts=dam_parts,
            all_parts=all_parts,
            period=2025,
            req_start=pd.Timestamp("2025-01-01"),
            req_end=pd.Timestamp("2025-12-31"),
            offline=offline,
            adapter=adapter,
        )
        assert df_reconciled is not None
        assert sorted(df_reconciled["storage_bcm"].tolist()) == [1.1, 1.9, 2.1]

    now = datetime(2024, 2, 1, 8, 0, tzinfo=timezone.utc)
    cache.write("reservoir", dam_parts, 2023, _cwc_df([_res_row("2023-06-01", 1.1)]))
    now = datetime(2024, 2, 1, 10, 0, tzinfo=timezone.utc)
    cache.write("reservoir", all_parts, 2023, _cwc_df([_res_row("2023-06-01", 1.8)]))
    now = datetime(2024, 2, 2, 12, 0, tzinfo=timezone.utc)

    client = _FakeWrisClient()
    on_all_wins = wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )
    off_all_wins = wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
    )
    assert on_all_wins["storage_bcm"].tolist() == [1.8]
    assert off_all_wins["storage_bcm"].tolist() == [1.8]
    assert client.raw_calls == []

    now = datetime(2024, 2, 3, 12, 0, tzinfo=timezone.utc)
    cache.write("reservoir", dam_parts, 2023, _cwc_df([_res_row("2023-06-01", 2.2)]))
    on_dam_wins = wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )
    off_dam_wins = wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
    )
    assert on_dam_wins["storage_bcm"].tolist() == [2.2]
    assert off_dam_wins["storage_bcm"].tolist() == [2.2]
    assert client.raw_calls == []

    now = datetime(2025, 6, 15, 8, 0, tzinfo=timezone.utc)
    cwc_e2e_dir = tmp_path / "res_cwc_2025_e2e"
    cwc_e2e_cache = ChunkCache(cwc_e2e_dir)
    cwc_e2e_cache.write("reservoir", dam_parts, 2025, _cwc_df([_res_row("2025-06-05", 1.1)]))
    now = datetime(2025, 6, 15, 10, 0, tzinfo=timezone.utc)
    cwc_e2e_cache.write(
        "reservoir",
        dam_parts,
        "2025-06",
        _cwc_df([_res_row("2025-06-05", 1.5), _res_row("2025-06-12", 1.7)]),
    )
    now = datetime(2025, 6, 15, 12, 0, tzinfo=timezone.utc)
    for off_flag in (False, True):
        res_2025 = wrislib.reservoir(
            "Tehri",
            start="2025-06-01",
            end="2025-07-10",
            freq="daily",
            source="wris",
            cache_dir=cwc_e2e_dir,
            client=client,
            offline=off_flag,
            progress=False,
        )
        assert res_2025["storage_bcm"].tolist() == [1.5, 1.7]
    assert client.raw_calls == []


def test_empty_refresh_refused_and_preserves_cache_all_three_datasets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / "empty_refusal"
    gw_rows = [_gw_row("2024-12-10", 5.0)]
    res_rows = [_res_row("2024-12-05", 1.2)]
    ffs_rows = [_ffs_row("2024-12-10T06:00:00", 801.0)]

    gw_client = _FakeWrisClient(dataset_handler=lambda _p, params: list(gw_rows))
    res_client = _FakeWrisClient(raw_json_handler=lambda _p, body: list(res_rows))
    ffs_client = _FakeFfsClient(handler=lambda _s, s, e: list(ffs_rows))

    wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start="2024-12-01",
        end="2024-12-15",
        cache_dir=cache_dir,
        client=gw_client,
        progress=False,
    )
    wrislib.reservoir(
        "Tehri",
        start="2024-12-01",
        end="2024-12-15",
        freq="weekly",
        source="wris",
        cache_dir=cache_dir,
        client=res_client,
        progress=False,
    )
    wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-15",
        cache_dir=cache_dir,
        client=ffs_client,
        progress=False,
    )

    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    gw_rows.clear()
    res_rows.clear()
    ffs_rows.clear()

    for refresh_flag in (False, True):
        with pytest.raises(DataNotAvailableError, match="original cache is unchanged"):
            wrislib.groundwater(
                district="Nagpur",
                state="Maharashtra",
                agency="CGWB",
                start="2024-12-01",
                end="2024-12-31",
                cache_dir=cache_dir,
                client=gw_client,
                refresh=refresh_flag,
                progress=False,
            )
        with pytest.raises(DataNotAvailableError, match="original cache is unchanged"):
            wrislib.reservoir(
                "Tehri",
                start="2024-12-01",
                end="2024-12-31",
                freq="weekly",
                source="wris",
                cache_dir=cache_dir,
                client=res_client,
                refresh=refresh_flag,
                progress=False,
            )
        with pytest.raises(DataNotAvailableError, match="original cache is unchanged"):
            wrislib.reservoir_operations(
                "Tehri",
                start="2024-12-01",
                end="2024-12-31",
                cache_dir=cache_dir,
                client=ffs_client,
                refresh=refresh_flag,
                progress=False,
            )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        assert wrislib.groundwater(
            district="Nagpur",
            state="Maharashtra",
            agency="CGWB",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )["depth_m"].tolist() == [5.0]
        assert wrislib.reservoir(
            "Tehri",
            start="2024-12-01",
            end="2024-12-31",
            freq="weekly",
            source="wris",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )["storage_bcm"].tolist() == [1.2]
        assert wrislib.reservoir_operations(
            "Tehri",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )["level_m"].tolist() == [801.0]


@pytest.mark.parametrize("dataset", ["groundwater", "reservoir", "reservoir_operations"])
def test_transient_key_loss_self_heals_on_retry(
    dataset: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / f"transient_{dataset}"
    attempt = {"n": 0}

    if dataset == "groundwater":
        responses = [
            [_gw_row("2024-12-05", 5.0), _gw_row("2024-12-10", 6.0)],
            [_gw_row("2024-12-05", 5.0)],
            [_gw_row("2024-12-05", 5.0), _gw_row("2024-12-10", 6.0), _gw_row("2024-12-20", 7.0)],
        ]

        def gw_handler(_p: str, _params: dict[str, Any]) -> list[dict[str, Any]]:
            idx = min(attempt["n"], len(responses) - 1)
            attempt["n"] += 1
            return list(responses[idx])

        client = _FakeWrisClient(dataset_handler=gw_handler)
        wrislib.groundwater(
            district="Nagpur",
            state="Maharashtra",
            agency="CGWB",
            start="2024-12-01",
            end="2024-12-15",
            cache_dir=cache_dir,
            client=client,
            progress=False,
        )
        now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
        client.dataset_calls.clear()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            df = wrislib.groundwater(
                district="Nagpur",
                state="Maharashtra",
                agency="CGWB",
                start="2024-12-01",
                end="2024-12-31",
                cache_dir=cache_dir,
                client=client,
                progress=False,
            )
        assert not [w for w in caught if issubclass(w.category, UserWarning)]
        assert len(client.dataset_calls) == 2
        assert df["depth_m"].tolist() == [5.0, 6.0, 7.0]
        assert wrislib.groundwater(
            district="Nagpur",
            state="Maharashtra",
            agency="CGWB",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )["depth_m"].tolist() == [5.0, 6.0, 7.0]

    elif dataset == "reservoir":
        responses = [
            [_res_row("2024-12-05", 1.1), _res_row("2024-12-12", 1.2)],
            [_res_row("2024-12-05", 1.1)],
            [_res_row("2024-12-05", 1.1), _res_row("2024-12-12", 1.2), _res_row("2024-12-19", 1.3)],
        ]

        def res_handler(_p: str, _body: dict[str, Any] | None) -> list[dict[str, Any]]:
            idx = min(attempt["n"], len(responses) - 1)
            attempt["n"] += 1
            return list(responses[idx])

        client = _FakeWrisClient(raw_json_handler=res_handler)
        wrislib.reservoir(
            "Tehri",
            start="2024-12-01",
            end="2024-12-15",
            freq="weekly",
            source="wris",
            cache_dir=cache_dir,
            client=client,
            progress=False,
        )
        now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
        client.raw_calls.clear()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            df = wrislib.reservoir(
                "Tehri",
                start="2024-12-01",
                end="2024-12-31",
                freq="weekly",
                source="wris",
                cache_dir=cache_dir,
                client=client,
                progress=False,
            )
        assert not [w for w in caught if issubclass(w.category, UserWarning)]
        assert len(client.raw_calls) == 2
        assert df["storage_bcm"].tolist() == [1.1, 1.2, 1.3]
        assert wrislib.reservoir(
            "Tehri",
            start="2024-12-01",
            end="2024-12-31",
            freq="weekly",
            source="wris",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )["storage_bcm"].tolist() == [1.1, 1.2, 1.3]

    else:
        responses = [
            [_ffs_row("2024-12-05T06:00:00", 801.0), _ffs_row("2024-12-10T06:00:00", 802.0)],
            [_ffs_row("2024-12-05T06:00:00", 801.0)],
            [
                _ffs_row("2024-12-05T06:00:00", 801.0),
                _ffs_row("2024-12-10T06:00:00", 802.0),
                _ffs_row("2024-12-20T06:00:00", 803.0),
            ],
        ]

        def ffs_handler(_s: str, _start: pd.Timestamp, _end: pd.Timestamp) -> list[dict[str, Any]]:
            idx = min(attempt["n"], len(responses) - 1)
            attempt["n"] += 1
            return list(responses[idx])

        client = _FakeFfsClient(handler=ffs_handler)
        wrislib.reservoir_operations(
            "Tehri",
            start="2024-12-01",
            end="2024-12-15",
            cache_dir=cache_dir,
            client=client,
            progress=False,
        )
        now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
        client.calls.clear()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            df = wrislib.reservoir_operations(
                "Tehri",
                start="2024-12-01",
                end="2024-12-31",
                cache_dir=cache_dir,
                client=client,
                progress=False,
            )
        assert not [w for w in caught if issubclass(w.category, UserWarning)]
        assert len(client.calls) == 2
        assert df["level_m"].tolist() == [801.0, 802.0, 803.0]
        assert wrislib.reservoir_operations(
            "Tehri",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )["level_m"].tolist() == [801.0, 802.0, 803.0]


@pytest.mark.parametrize("dataset", ["groundwater", "reservoir", "reservoir_operations"])
def test_persistent_key_loss_auto_preserves_and_explicit_replaces(
    dataset: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / f"persistent_{dataset}"

    if dataset == "groundwater":
        payload = [_gw_row("2024-12-05", 5.0), _gw_row("2024-12-10", 6.0)]
        client = _FakeWrisClient(dataset_handler=lambda _p, _params: list(payload))
        query = lambda **kw: wrislib.groundwater(
            district="Nagpur",
            state="Maharashtra",
            agency="CGWB",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            client=client,
            progress=False,
            **kw,
        )
        col = "depth_m"
        expected_old = [5.0, 6.0]
        expected_new = [5.0, 7.0]
        call_log = client.dataset_calls
        next_payload = [_gw_row("2024-12-05", 5.0), _gw_row("2024-12-20", 7.0)]
    elif dataset == "reservoir":
        payload = [_res_row("2024-12-05", 1.1), _res_row("2024-12-12", 1.2)]
        client = _FakeWrisClient(raw_json_handler=lambda _p, _body: list(payload))
        query = lambda **kw: wrislib.reservoir(
            "Tehri",
            start="2024-12-01",
            end="2024-12-31",
            freq="weekly",
            source="wris",
            cache_dir=cache_dir,
            client=client,
            progress=False,
            **kw,
        )
        col = "storage_bcm"
        expected_old = [1.1, 1.2]
        expected_new = [1.1, 1.5]
        call_log = client.raw_calls
        next_payload = [_res_row("2024-12-05", 1.1), _res_row("2024-12-19", 1.5)]
    else:
        payload = [
            _ffs_row("2024-12-05T06:00:00", 801.0),
            _ffs_row("2024-12-10T06:00:00", 802.0),
        ]
        client = _FakeFfsClient(handler=lambda _s, _st, _en: list(payload))
        query = lambda **kw: wrislib.reservoir_operations(
            "Tehri",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            client=client,
            progress=False,
            **kw,
        )
        col = "level_m"
        expected_old = [801.0, 802.0]
        expected_new = [801.0, 805.0]
        call_log = client.calls
        next_payload = [
            _ffs_row("2024-12-05T06:00:00", 801.0),
            _ffs_row("2024-12-20T06:00:00", 805.0),
        ]

    assert query()[col].tolist() == expected_old
    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    payload[:] = next_payload
    call_log.clear()

    with pytest.warns(UserWarning, match=r"omitted 1 .*1 new.*refresh=True"):
        auto_df = query()
    assert len(call_log) == 2
    assert auto_df[col].tolist() == expected_old
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        assert query(offline=True)[col].tolist() == expected_old

    call_log.clear()
    with pytest.warns(UserWarning, match=r"1 previously cached.*1 new"):
        explicit_df = query(refresh=True)
    assert len(call_log) == 2
    assert explicit_df[col].tolist() == expected_new
    assert query(offline=True)[col].tolist() == expected_new


def test_overlap_loss_checked_before_pruning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 10, 8, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")
    cache_dir = tmp_path / "overlap_loss"
    cache = ChunkCache(cache_dir)
    upstream = [_gw_row("2024-03-01", 5.0)]
    client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream, params))
    common = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )

    wrislib.groundwater(start=2024, end="2024-12-10", **common)
    now = datetime(2024, 12, 10, 10, 0, tzinfo=timezone.utc)
    upstream[:] = [_gw_row("2024-07-01", 6.0), _gw_row("2024-07-20", 7.0)]
    wrislib.groundwater(start="2024-07-01", end="2024-07-31", refresh=True, **common)

    annual_path = cache.chunk_path("groundwater", parts, 2024)
    monthly_path = cache.chunk_path("groundwater", parts, "2024-07")
    assert annual_path.is_file()
    assert monthly_path.is_file()

    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    upstream[:] = [_gw_row("2024-03-01", 5.0), _gw_row("2024-07-01", 6.0)]
    client.dataset_calls.clear()

    with pytest.warns(UserWarning, match=r"omitted 1 .*refresh=True"):
        auto_df = wrislib.groundwater(start=2024, end=2024, **common)
    assert len(client.dataset_calls) == 2
    assert auto_df["depth_m"].tolist() == [5.0, 6.0, 7.0]
    assert annual_path.is_file()
    assert monthly_path.is_file()

    client.dataset_calls.clear()
    with pytest.warns(UserWarning, match=r"1 previously cached"):
        explicit_df = wrislib.groundwater(start=2024, end=2024, refresh=True, **common)
    assert len(client.dataset_calls) == 2
    assert explicit_df["depth_m"].tolist() == [5.0, 6.0]
    assert annual_path.is_file()
    assert not monthly_path.exists()
    assert wrislib.groundwater(start=2024, end=2024, offline=True, **common)["depth_m"].tolist() == [
        5.0,
        6.0,
    ]


def test_parquet_footer_written_at_beats_forward_mtime_without_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")
    cache_dir = tmp_path / "footer_mtime"
    cache = ChunkCache(cache_dir)
    upstream = [_gw_row("2024-06-15", 5.0)]
    client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream, params))
    common = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )

    wrislib.groundwater(start=2024, end="2024-06-15", **common)
    parquet_path = cache.chunk_path("groundwater", parts, 2024)
    (cache_dir / "manifest.json").unlink()
    future_ts = datetime(2025, 6, 1, 0, 0, tzinfo=timezone.utc).timestamp()
    os.utime(parquet_path, (future_ts, future_ts))

    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    assert cache.is_incomplete_period("groundwater", parts, 2024)
    with pytest.warns(UserWarning, match="before the period ended"):
        wrislib.groundwater(start=2024, end=2024, offline=True, **common)

    upstream.append(_gw_row("2024-12-20", 7.5))
    client.dataset_calls.clear()
    refreshed = wrislib.groundwater(start=2024, end=2024, **common)
    assert len(client.dataset_calls) == 1
    assert refreshed["depth_m"].tolist() == [5.0, 7.5]


def test_ist_midnight_boundary_no_refetch_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / "ist_midnight"
    cache = ChunkCache(cache_dir)
    upstream = [_gw_row("2024-06-15", 5.0)]
    client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream, params))
    common = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )

    wrislib.groundwater(start=2024, end="2024-06-15", **common)

    now = datetime(2024, 12, 31, 20, 0, 0, tzinfo=timezone.utc)
    assert not cache._is_current_period("2024")
    assert not cache._is_current_period(2024)

    upstream.append(_gw_row("2024-12-28", 6.5))
    client.dataset_calls.clear()
    df_first = wrislib.groundwater(start=2024, end=2024, **common)
    assert len(client.dataset_calls) == 1
    assert df_first["depth_m"].tolist() == [5.0, 6.5]

    client.dataset_calls.clear()
    df_second = wrislib.groundwater(start=2024, end=2024, **common)
    assert client.dataset_calls == []
    assert df_second["depth_m"].tolist() == [5.0, 6.5]
    assert df_second.attrs["chunks_cached"] == 1
    assert df_second.attrs["chunks_fetched"] == 0

    now = now + timedelta(hours=1)
    df_third = wrislib.groundwater(start=2024, end=2024, **common)
    assert client.dataset_calls == []
    assert df_third["depth_m"].tolist() == [5.0, 6.5]


def test_cache_false_and_refresh_true_across_all_five_public_apis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2025, 6, 1, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    gw_rows = [_gw_row("2024-06-10", 5.0)]
    res_rows = [_res_row("2023-06-01", 1.1)]
    ffs_rows = [_ffs_row("2024-12-10T06:00:00", 801.0)]
    cat_v1 = pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "W1",
                "station_name": "Well 1",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
            }
        ]
    )
    cat_v2 = pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "W2",
                "station_name": "Well 2",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
            }
        ]
    )
    bul_v1 = pd.DataFrame(
        [
            {
                "reservoir_id": "D00742",
                "reservoir_name": "Tehri",
                "date": "2025-05-29",
                "level_m": 800.0,
                "storage_bcm": 1.4,
                "source": "rsms_bulletin",
            }
        ]
    )
    bul_v2 = pd.DataFrame(
        [
            {
                "reservoir_id": "D00742",
                "reservoir_name": "Tehri",
                "date": "2025-05-29",
                "level_m": 805.0,
                "storage_bcm": 1.9,
                "source": "rsms_bulletin",
            }
        ]
    )

    http_payloads = {
        "cat": _parquet_bytes(cat_v1),
        "bul": _parquet_bytes(bul_v1),
    }

    def fake_get(url: str, **kwargs: Any) -> _FakeHttpResponse:
        if "cat.parquet" in url:
            return _FakeHttpResponse(http_payloads["cat"])
        if "bul.parquet" in url:
            return _FakeHttpResponse(http_payloads["bul"])
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(requests, "get", fake_get)

    gw_client = _FakeWrisClient(dataset_handler=lambda _p, _params: list(gw_rows))
    res_client = _FakeWrisClient(raw_json_handler=lambda _p, _body: list(res_rows))
    ffs_client = _FakeFfsClient(handler=lambda _s, _st, _en: list(ffs_rows))

    no_disk = tmp_path / "no_disk"
    assert wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        cache=False,
        cache_dir=no_disk,
        client=gw_client,
        progress=False,
    )["depth_m"].tolist() == [5.0]
    assert wrislib.fetch(
        "groundwater",
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        cache=False,
        cache_dir=no_disk,
        client=gw_client,
        progress=False,
    )["depth_m"].tolist() == [5.0]
    assert wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        cache=False,
        cache_dir=no_disk,
        client=res_client,
        progress=False,
    )["storage_bcm"].tolist() == [1.1]
    assert wrislib.reservoir(
        "Tehri",
        cache=False,
        cache_dir=no_disk,
        bulletin_url="https://example.test/bul.parquet",
        progress=False,
    )["storage_bcm"].tolist() == [1.4]
    assert wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        cache=False,
        cache_dir=no_disk,
        client=ffs_client,
        progress=False,
    )["level_m"].tolist() == [801.0]
    assert wrislib.stations(
        "groundwater",
        district="Nagpur",
        cache=False,
        cache_dir=no_disk,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W1"]
    assert not no_disk.exists() or list(no_disk.rglob("*")) == []

    seeded = tmp_path / "seeded"
    wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        cache_dir=seeded,
        client=gw_client,
        progress=False,
    )
    wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        cache_dir=seeded,
        client=res_client,
        progress=False,
    )
    wrislib.reservoir(
        "Tehri",
        cache_dir=seeded,
        bulletin_url="https://example.test/bul.parquet",
        progress=False,
    )
    wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        cache_dir=seeded,
        client=ffs_client,
        progress=False,
    )
    wrislib.stations(
        "groundwater",
        district="Nagpur",
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )

    gw_rows[:] = [_gw_row("2024-06-10", 5.0), _gw_row("2024-09-10", 9.0)]
    res_rows[:] = [_res_row("2023-06-01", 1.1), _res_row("2023-07-01", 1.7)]
    ffs_rows[:] = [
        _ffs_row("2024-12-10T06:00:00", 801.0),
        _ffs_row("2024-12-12T06:00:00", 809.0),
    ]
    http_payloads["cat"] = _parquet_bytes(cat_v2)
    http_payloads["bul"] = _parquet_bytes(bul_v2)

    assert wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        cache=False,
        cache_dir=seeded,
        client=gw_client,
        progress=False,
    )["depth_m"].tolist() == [5.0, 9.0]
    assert wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        offline=True,
        cache_dir=seeded,
        progress=False,
    )["depth_m"].tolist() == [5.0]
    assert wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        cache=False,
        cache_dir=seeded,
        client=res_client,
        progress=False,
    )["storage_bcm"].tolist() == [1.1, 1.7]
    assert wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        offline=True,
        cache_dir=seeded,
        progress=False,
    )["storage_bcm"].tolist() == [1.1]
    assert wrislib.reservoir(
        "Tehri",
        cache=False,
        cache_dir=seeded,
        bulletin_url="https://example.test/bul.parquet",
        progress=False,
    )["storage_bcm"].tolist() == [1.9]
    assert wrislib.reservoir(
        "Tehri",
        offline=True,
        cache_dir=seeded,
        bulletin_url="https://example.test/bul.parquet",
        progress=False,
    )["storage_bcm"].tolist() == [1.4]
    assert wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        cache=False,
        cache_dir=seeded,
        client=ffs_client,
        progress=False,
    )["level_m"].tolist() == [801.0, 809.0]
    assert wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        offline=True,
        cache_dir=seeded,
        progress=False,
    )["level_m"].tolist() == [801.0]
    assert wrislib.stations(
        "groundwater",
        district="Nagpur",
        cache=False,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W2"]
    assert wrislib.stations(
        "groundwater",
        district="Nagpur",
        offline=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W1"]

    assert wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        refresh=True,
        cache_dir=seeded,
        client=gw_client,
        progress=False,
    )["depth_m"].tolist() == [5.0, 9.0]
    assert wrislib.groundwater(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        offline=True,
        cache_dir=seeded,
        progress=False,
    )["depth_m"].tolist() == [5.0, 9.0]

    gw_rows.append(_gw_row("2024-11-10", 11.0))
    assert wrislib.fetch(
        "groundwater",
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        refresh=True,
        cache_dir=seeded,
        client=gw_client,
        progress=False,
    )["depth_m"].tolist() == [5.0, 9.0, 11.0]
    assert wrislib.fetch(
        "groundwater",
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        start=2024,
        end=2024,
        offline=True,
        cache_dir=seeded,
        progress=False,
    )["depth_m"].tolist() == [5.0, 9.0, 11.0]

    assert wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        refresh=True,
        cache_dir=seeded,
        client=res_client,
        progress=False,
    )["storage_bcm"].tolist() == [1.1, 1.7]
    assert wrislib.reservoir(
        "Tehri",
        start=2023,
        end=2023,
        freq="daily",
        source="wris",
        offline=True,
        cache_dir=seeded,
        progress=False,
    )["storage_bcm"].tolist() == [1.1, 1.7]

    assert wrislib.reservoir(
        "Tehri",
        refresh=True,
        cache_dir=seeded,
        bulletin_url="https://example.test/bul.parquet",
        progress=False,
    )["storage_bcm"].tolist() == [1.9]
    assert wrislib.reservoir(
        "Tehri",
        offline=True,
        cache_dir=seeded,
        bulletin_url="https://example.test/bul.parquet",
        progress=False,
    )["storage_bcm"].tolist() == [1.9]

    assert wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        refresh=True,
        cache_dir=seeded,
        client=ffs_client,
        progress=False,
    )["level_m"].tolist() == [801.0, 809.0]
    assert wrislib.reservoir_operations(
        "Tehri",
        start="2024-12-01",
        end="2024-12-31",
        offline=True,
        cache_dir=seeded,
        progress=False,
    )["level_m"].tolist() == [801.0, 809.0]

    assert wrislib.stations(
        "groundwater",
        district="Nagpur",
        refresh=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W2"]
    assert wrislib.stations(
        "groundwater",
        district="Nagpur",
        offline=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W2"]


def test_partial_monthly_cache_fallback_preserves_other_months_and_deduplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2025, 1, 2, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")
    cache_dir = tmp_path / "partial_fallback"
    cache = ChunkCache(cache_dir)
    upstream = [
        _gw_row("2024-07-01", 5.0),
        _gw_row("2024-07-20", 7.0),
        _gw_row("2024-08-01", 8.0),
    ]
    client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream, params))
    common = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )

    jul = wrislib.groundwater(start="2024-07-01", end="2024-07-31", **common)
    assert jul["depth_m"].tolist() == [5.0, 7.0]
    assert cache.chunk_path("groundwater", parts, "2024-07").is_file()
    assert not cache.chunk_path("groundwater", parts, 2024).exists()

    now = datetime(2025, 1, 3, 12, 0, tzinfo=timezone.utc)
    upstream[:] = [
        _gw_row("2024-07-01", 6.0),
        _gw_row("2024-08-01", 8.0),
        _gw_row("2024-11-01", 9.0),
    ]
    client.dataset_calls.clear()

    with pytest.warns(UserWarning, match=r"2024-07.*refresh=True"):
        fall = wrislib.groundwater(start="2024-08-01", end="2024-12-31", **common)
    assert len(client.dataset_calls) == 2
    assert fall["depth_m"].tolist() == [8.0, 9.0]
    assert cache.chunk_path("groundwater", parts, "2024-07").is_file()
    assert cache.chunk_path("groundwater", parts, "2024-08").is_file()
    assert cache.chunk_path("groundwater", parts, "2024-11").is_file()
    assert cache.groundwater_admin_current(parts, "2024-08")
    assert cache.groundwater_admin_current(parts, "2024-11")
    assert not cache.chunk_path("groundwater", parts, 2024).exists()

    client.dataset_calls.clear()
    for offline_flag in (False, True):
        aug = wrislib.groundwater(
            start="2024-08-01", end="2024-08-31", offline=offline_flag, **common
        )
        assert aug["depth_m"].tolist() == [8.0]
    assert client.dataset_calls == []

    client.dataset_calls.clear()
    with pytest.warns(UserWarning, match=r"2024-07.*refresh=True"):
        full = wrislib.groundwater(start=2024, end=2024, **common)
    assert len(client.dataset_calls) == 2
    assert full["depth_m"].tolist() == [5.0, 7.0, 8.0, 9.0]
    assert full["datetime"].nunique() == 4
    assert cache.chunk_path("groundwater", parts, "2024-07").is_file()
    assert not cache.chunk_path("groundwater", parts, 2024).exists()

    assert wrislib.groundwater(
        start="2024-07-01", end="2024-07-31", offline=True, **common
    )["depth_m"].tolist() == [5.0, 7.0]


def test_midyear_incomplete_annual_conflict_persists_changed_months_and_skips_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")
    cache_dir = tmp_path / "midyear_conflict"
    cache = ChunkCache(cache_dir)
    upstream = [
        _gw_row("2024-01-05", 1.0),
        _gw_row("2024-01-10", 2.0),
        _gw_row("2024-02-05", 5.0),
        _gw_row("2024-03-05", 3.0),
    ]
    client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream, params))
    common = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )

    seeded = wrislib.groundwater(start=2024, end="2024-06-15", **common)
    assert seeded["depth_m"].tolist() == [1.0, 2.0, 5.0, 3.0]
    annual_path = cache.chunk_path("groundwater", parts, 2024)
    assert annual_path.is_file()
    annual_bytes = annual_path.read_bytes()

    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    upstream[:] = [
        _gw_row("2024-01-05", 1.0),
        _gw_row("2024-02-05", 9.0),
        _gw_row("2024-03-05", 3.0),
        _gw_row("2024-11-05", 11.0),
        _gw_row("2024-12-05", 12.0),
    ]
    client.dataset_calls.clear()

    with pytest.warns(UserWarning, match=r"omitted 1 .*2024-01.*refresh=True"):
        late = wrislib.groundwater(start="2024-09-01", end="2024-12-31", **common)
    assert len(client.dataset_calls) == 2
    assert late["depth_m"].tolist() == [11.0, 12.0]
    assert annual_path.read_bytes() == annual_bytes
    assert not cache.chunk_path("groundwater", parts, "2024-01").exists()
    assert not cache.chunk_path("groundwater", parts, "2024-03").exists()
    feb_path = cache.chunk_path("groundwater", parts, "2024-02")
    assert feb_path.is_file()
    assert cache.chunk_path("groundwater", parts, "2024-11").is_file()
    assert cache.chunk_path("groundwater", parts, "2024-12").is_file()
    assert cache.groundwater_admin_current(parts, "2024-02")
    feb_bytes = feb_path.read_bytes()

    client.dataset_calls.clear()
    for offline_flag in (False, True):
        feb_df = wrislib.groundwater(
            start="2024-02-01", end="2024-02-29", offline=offline_flag, **common
        )
        assert feb_df["depth_m"].tolist() == [9.0]
        mar_df = wrislib.groundwater(
            start="2024-03-01", end="2024-03-31", offline=offline_flag, **common
        )
        assert mar_df["depth_m"].tolist() == [3.0]
    assert client.dataset_calls == []

    for _ in range(2):
        client.dataset_calls.clear()
        with pytest.warns(UserWarning, match=r"omitted 1 .*2024-01.*refresh=True"):
            full = wrislib.groundwater(start=2024, end=2024, **common)
        assert len(client.dataset_calls) == 2
        assert full["depth_m"].tolist() == [1.0, 2.0, 9.0, 3.0, 11.0, 12.0]
        assert annual_path.read_bytes() == annual_bytes
        assert feb_path.read_bytes() == feb_bytes
        assert not cache.chunk_path("groundwater", parts, "2024-03").exists()


def test_precached_monthly_only_conflict_persists_updated_and_new_months(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2025, 1, 5, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")
    cache_dir = tmp_path / "monthly_only_conflict"
    cache = ChunkCache(cache_dir)
    upstream = [
        _gw_row("2024-01-05", 1.0),
        _gw_row("2024-01-10", 2.0),
        _gw_row("2024-02-05", 5.0),
    ]
    client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream, params))
    common = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )

    assert wrislib.groundwater(start="2024-01-01", end="2024-01-31", **common)["depth_m"].tolist() == [1.0, 2.0]
    assert wrislib.groundwater(start="2024-02-01", end="2024-02-29", **common)["depth_m"].tolist() == [5.0]
    jan_path = cache.chunk_path("groundwater", parts, "2024-01")
    feb_path = cache.chunk_path("groundwater", parts, "2024-02")
    assert jan_path.is_file()
    assert feb_path.is_file()
    assert not cache.chunk_path("groundwater", parts, 2024).exists()
    jan_bytes = jan_path.read_bytes()

    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    upstream[:] = [
        _gw_row("2024-01-05", 1.0),
        _gw_row("2024-02-05", 9.0),
        _gw_row("2024-11-05", 11.0),
        _gw_row("2024-12-05", 12.0),
    ]

    for _ in range(2):
        client.dataset_calls.clear()
        with pytest.warns(UserWarning, match=r"omitted 1 .*2024-01.*refresh=True"):
            full = wrislib.groundwater(start=2024, end=2024, **common)
        assert len(client.dataset_calls) == 2
        assert full["depth_m"].tolist() == [1.0, 2.0, 9.0, 11.0, 12.0]
        assert jan_path.read_bytes() == jan_bytes
        assert not cache.chunk_path("groundwater", parts, 2024).exists()
        assert cache.chunk_path("groundwater", parts, "2024-11").is_file()
        assert cache.chunk_path("groundwater", parts, "2024-12").is_file()
        assert cache.groundwater_admin_current(parts, "2024-02")

    client.dataset_calls.clear()
    for offline_flag in (False, True):
        assert wrislib.groundwater(
            start="2024-02-01", end="2024-02-29", offline=offline_flag, **common
        )["depth_m"].tolist() == [9.0]
        assert wrislib.groundwater(
            start="2024-01-01", end="2024-01-31", offline=offline_flag, **common
        )["depth_m"].tolist() == [1.0, 2.0]
    assert client.dataset_calls == []


def test_subyear_month_rollover_refreshes_within_24h_and_offline_warning_is_window_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 7, 31, 14, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")
    cache_dir = tmp_path / "jul_rollover"
    cache = ChunkCache(cache_dir)
    upstream = [_gw_row("2024-07-01", 5.0)]
    client = _FakeWrisClient(dataset_handler=lambda _p, params: _filter_gw(upstream, params))
    common = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=cache_dir,
        client=client,
        progress=False,
    )

    df_jul31 = wrislib.groundwater(start=2024, end="2024-07-31", **common)
    assert df_jul31["depth_m"].tolist() == [5.0]
    assert cache.chunk_path("groundwater", parts, 2024).is_file()

    now = datetime(2024, 8, 1, 5, 0, tzinfo=timezone.utc)
    upstream.append(_gw_row("2024-07-31", 6.5))

    client.dataset_calls.clear()
    with pytest.warns(UserWarning, match="before the period ended"):
        off_jul = wrislib.groundwater(
            start="2024-07-01", end="2024-07-31", offline=True, **common
        )
    assert off_jul["depth_m"].tolist() == [5.0]
    assert client.dataset_calls == []

    client.dataset_calls.clear()
    on_jul = wrislib.groundwater(start="2024-07-01", end="2024-07-31", **common)
    assert on_jul["depth_m"].tolist() == [5.0, 6.5]
    assert len(client.dataset_calls) == 1

    now = datetime(2024, 12, 10, 12, 0, tzinfo=timezone.utc)
    dir_dec = tmp_path / "dec_complete_jul"
    client_dec = _FakeWrisClient(
        dataset_handler=lambda _p, params: _filter_gw([_gw_row("2024-07-01", 5.0)], params)
    )
    common_dec = dict(
        district="Nagpur",
        state="Maharashtra",
        agency="CGWB",
        cache_dir=dir_dec,
        client=client_dec,
        progress=False,
    )
    wrislib.groundwater(start=2024, end="2024-12-10", **common_dec)

    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    client_dec.dataset_calls.clear()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        jul_jan_off = wrislib.groundwater(
            start="2024-07-01", end="2024-07-31", offline=True, **common_dec
        )
    assert jul_jan_off["depth_m"].tolist() == [5.0]
    assert client_dec.dataset_calls == []
    assert not [w for w in caught if issubclass(w.category, UserWarning)]


def test_offline_station_discovery_requires_start_for_non_groundwater(
    tmp_path: Path,
) -> None:
    client = _FakeWrisClient()
    for dataset in ("rainfall", "river_level"):
        client.master_calls.clear()
        with pytest.raises(DataNotAvailableError, match="start="):
            wrislib.stations(
                dataset,
                district="Nagpur",
                offline=True,
                client=client,
                cache_dir=tmp_path / dataset,
            )
        assert client.master_calls == []
