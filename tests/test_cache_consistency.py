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
from wrislib.groundwater.engine import _station_cache_key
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


def _gw_station_row(day: str, value: float, *, code: str = "HGZ") -> dict[str, Any]:
    return {
        "dataTime": f"{day}T08:00:00",
        "dataValue": value,
        "unitCode": "m",
        "datatypeCode": code,
        "datatypeDescription": "MANUAL-Water Level",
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


def _filter_gw_station(rows: list[dict[str, Any]], body: dict[str, Any]) -> list[dict[str, Any]]:
    s = body["starttime"]
    e = body["endtime"]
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


def _write_sample_gw_catalog(path: Path, code: str = "W1") -> Path:
    df = pd.DataFrame(
        [
            {
                "station_code": code,
                "station_name": f"Well {code}",
                "agency": "CGWB",
                "latitude": 21.15,
                "longitude": 79.09,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 30.0,
                "aquifer_type": "Unconfined",
            }
        ]
    )
    df.to_parquet(path, index=False)
    return path


def test_groundwater_station_annual_rollover_freeze_and_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 6, 20, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cat_path = _write_sample_gw_catalog(tmp_path / "gw_cat.parquet", "W1")
    upstream = [_gw_station_row("2024-06-20", 5.0)]
    client = _FakeWrisClient(master_handler=lambda _p, body: _filter_gw_station(upstream, body))
    cache_dir = tmp_path / "gw_rollover"
    common = dict(
        station="W1",
        cache_dir=cache_dir,
        catalog_url=cat_path,
        client=client,
        progress=False,
    )

    df_mid = wrislib.groundwater(start=2024, end="2024-06-20", **common)
    assert df_mid["depth_m"].tolist() == [5.0]
    assert len(client.master_calls) == 1

    now = datetime(2025, 1, 2, 12, 0, tzinfo=timezone.utc)
    upstream[:] = [_gw_station_row("2024-06-20", 5.0), _gw_station_row("2024-12-29", 7.0)]
    client.master_calls.clear()
    df_jan = wrislib.groundwater(start=2024, end=2024, **common)
    assert df_jan["depth_m"].tolist() == [5.0, 7.0]
    assert len(client.master_calls) == 1
    assert df_jan.attrs["stations_fetched"] == 1

    upstream.append(_gw_station_row("2024-10-10", 8.0))
    for later in (
        datetime(2025, 2, 15, 12, 0, tzinfo=timezone.utc),
        datetime(2025, 6, 15, 12, 0, tzinfo=timezone.utc),
    ):
        now = later
        client.master_calls.clear()
        df_frozen = wrislib.groundwater(start=2024, end=2024, **common)
        assert df_frozen["depth_m"].tolist() == [5.0, 7.0]
        assert client.master_calls == []
        assert df_frozen.attrs["stations_cached"] == 1
        assert df_frozen.attrs["stations_fetched"] == 0

    client.master_calls.clear()
    df_refreshed = wrislib.groundwater(start=2024, end=2024, refresh=True, **common)
    assert df_refreshed["depth_m"].tolist() == [5.0, 8.0, 7.0]
    assert len(client.master_calls) == 1

    client.master_calls.clear()
    df_offline = wrislib.groundwater(start=2024, end=2024, offline=True, **common)
    assert df_offline["depth_m"].tolist() == [5.0, 8.0, 7.0]
    assert client.master_calls == []


def test_monthly_rollover_freeze_reservoir_and_operations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    res_rows = [_res_row("2024-12-05", 1.2)]
    ffs_rows = [_ffs_row("2024-12-10T06:00:00", 801.0)]

    res_client = _FakeWrisClient(raw_json_handler=lambda _p, body: _filter_res(res_rows, body))
    ffs_client = _FakeFfsClient(handler=lambda _s, s, e: _filter_ffs(ffs_rows, s, e))
    cache_dir = tmp_path / "monthly_rollover"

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
    assert res_1["storage_bcm"].tolist() == [1.2]
    assert ffs_1["level_m"].tolist() == [801.0]
    assert len(res_client.raw_calls) == 1
    assert len(ffs_client.calls) == 1

    now = datetime(2025, 1, 5, 12, 0, tzinfo=timezone.utc)
    res_rows.append(_res_row("2024-12-26", 1.4))
    ffs_rows.append(_ffs_row("2024-12-28T06:00:00", 802.5))
    res_client.raw_calls.clear()
    ffs_client.calls.clear()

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
    assert res_2["storage_bcm"].tolist() == [1.2, 1.4]
    assert ffs_2["level_m"].tolist() == [801.0, 802.5]
    assert len(res_client.raw_calls) == 1
    assert len(ffs_client.calls) == 1

    now = datetime(2025, 3, 1, 12, 0, tzinfo=timezone.utc)
    res_client.raw_calls.clear()
    ffs_client.calls.clear()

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
    assert res_3["storage_bcm"].tolist() == [1.2, 1.4]
    assert ffs_3["level_m"].tolist() == [801.0, 802.5]
    assert res_client.raw_calls == []
    assert ffs_client.calls == []


def test_offline_incomplete_period_warns_reservoir_and_operations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / "offline_warn"
    res_client = _FakeWrisClient(raw_json_handler=lambda _p, body: [_res_row("2024-12-05", 1.2)])
    ffs_client = _FakeFfsClient(handler=lambda _s, s, e: [_ffs_row("2024-12-10T06:00:00", 801.0)])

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
    res_client.raw_calls.clear()
    ffs_client.calls.clear()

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
    assert res_off["storage_bcm"].tolist() == [1.2]
    assert ffs_off["level_m"].tolist() == [801.0]
    assert res_client.raw_calls == []
    assert ffs_client.calls == []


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
    cat_path = _write_sample_gw_catalog(tmp_path / "gw_empty_cat.parquet", "W1")
    gw_rows = [_gw_station_row("2024-12-10", 5.0)]
    res_rows = [_res_row("2024-12-05", 1.2)]
    ffs_rows = [_ffs_row("2024-12-10T06:00:00", 801.0)]

    gw_client = _FakeWrisClient(master_handler=lambda _p, _body: list(gw_rows))
    res_client = _FakeWrisClient(raw_json_handler=lambda _p, _body: list(res_rows))
    ffs_client = _FakeFfsClient(handler=lambda _s, _st, _en: list(ffs_rows))

    wrislib.groundwater(
        "W1",
        start="2024-12-01",
        end="2024-12-15",
        cache_dir=cache_dir,
        catalog_url=cat_path,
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
                "W1",
                start="2024-12-01",
                end="2024-12-31",
                cache_dir=cache_dir,
                catalog_url=cat_path,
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
            "W1",
            start="2024-12-01",
            end="2024-12-31",
            cache_dir=cache_dir,
            catalog_url=cat_path,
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


@pytest.mark.parametrize("dataset", ["reservoir", "reservoir_operations"])
def test_transient_key_loss_self_heals_on_retry(
    dataset: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / f"transient_{dataset}"
    attempt = {"n": 0}

    if dataset == "reservoir":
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


@pytest.mark.parametrize("dataset", ["reservoir", "reservoir_operations"])
def test_persistent_key_loss_auto_preserves_and_explicit_replaces(
    dataset: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / f"persistent_{dataset}"

    if dataset == "reservoir":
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


def test_parquet_footer_written_at_beats_forward_mtime_without_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    parts = ("station", _station_cache_key("W1"))
    cache_dir = tmp_path / "footer_mtime"
    cat_path = _write_sample_gw_catalog(tmp_path / "footer_cat.parquet", "W1")
    cache = ChunkCache(cache_dir)
    upstream = [_gw_station_row("2024-06-15", 5.0)]
    client = _FakeWrisClient(master_handler=lambda _p, body: _filter_gw_station(upstream, body))
    common = dict(
        station="W1",
        cache_dir=cache_dir,
        catalog_url=cat_path,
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

    upstream.append(_gw_station_row("2024-12-20", 7.5))
    client.master_calls.clear()
    refreshed = wrislib.groundwater(start=2024, end=2024, **common)
    assert len(client.master_calls) == 1
    assert refreshed["depth_m"].tolist() == [5.0, 7.5]


def test_ist_midnight_boundary_no_refetch_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache_dir = tmp_path / "ist_midnight"
    cat_path = _write_sample_gw_catalog(tmp_path / "midnight_cat.parquet", "W1")
    cache = ChunkCache(cache_dir)
    upstream = [_gw_station_row("2024-06-15", 5.0)]
    client = _FakeWrisClient(master_handler=lambda _p, body: _filter_gw_station(upstream, body))
    common = dict(
        station="W1",
        cache_dir=cache_dir,
        catalog_url=cat_path,
        client=client,
        progress=False,
    )

    wrislib.groundwater(start=2024, end="2024-06-15", **common)

    now = datetime(2024, 12, 31, 20, 0, 0, tzinfo=timezone.utc)
    assert not cache._is_current_period("2024")
    assert not cache._is_current_period(2024)

    upstream.append(_gw_station_row("2024-12-28", 6.5))
    client.master_calls.clear()
    df_first = wrislib.groundwater(start=2024, end=2024, **common)
    assert len(client.master_calls) == 1
    assert df_first["depth_m"].tolist() == [5.0, 6.5]

    client.master_calls.clear()
    df_second = wrislib.groundwater(start=2024, end=2024, **common)
    assert client.master_calls == []
    assert df_second["depth_m"].tolist() == [5.0, 6.5]
    assert df_second.attrs["stations_cached"] == 1
    assert df_second.attrs["stations_fetched"] == 0

    now = now + timedelta(hours=1)
    df_third = wrislib.groundwater(start=2024, end=2024, **common)
    assert client.master_calls == []
    assert df_third["depth_m"].tolist() == [5.0, 6.5]


def test_cache_false_and_refresh_true_across_public_apis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2025, 6, 1, 12, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    gw_rows = [_gw_station_row("2024-06-10", 5.0)]
    res_rows = [_res_row("2023-06-01", 1.1)]
    ffs_rows = [_ffs_row("2024-12-10T06:00:00", 801.0)]
    cat_v1 = pd.DataFrame(
        [
            {
                "station_code": "W1",
                "station_name": "Well 1",
                "agency": "CGWB",
                "latitude": 21.15,
                "longitude": 79.09,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 30.0,
                "aquifer_type": "Unconfined",
            }
        ]
    )
    cat_v2 = pd.DataFrame(
        [
            {
                "station_code": "W2",
                "station_name": "Well 2",
                "agency": "CGWB",
                "latitude": 21.15,
                "longitude": 79.09,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 30.0,
                "aquifer_type": "Unconfined",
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

    gw_client = _FakeWrisClient(master_handler=lambda _p, _body: list(gw_rows))
    res_client = _FakeWrisClient(raw_json_handler=lambda _p, _body: list(res_rows))
    ffs_client = _FakeFfsClient(handler=lambda _s, _st, _en: list(ffs_rows))

    no_disk = tmp_path / "no_disk"
    assert wrislib.groundwater(
        "W1",
        start=2024,
        end=2024,
        cache=False,
        cache_dir=no_disk,
        catalog_url="https://example.test/cat.parquet",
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
        cache=False,
        cache_dir=no_disk,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W1"]
    assert not no_disk.exists() or list(no_disk.rglob("*")) == []

    seeded = tmp_path / "seeded"
    wrislib.groundwater(
        "W1",
        start=2024,
        end=2024,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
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
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )

    gw_rows[:] = [_gw_station_row("2024-06-10", 5.0), _gw_station_row("2024-09-10", 9.0)]
    res_rows[:] = [_res_row("2023-06-01", 1.1), _res_row("2023-07-01", 1.7)]
    ffs_rows[:] = [
        _ffs_row("2024-12-10T06:00:00", 801.0),
        _ffs_row("2024-12-12T06:00:00", 809.0),
    ]
    http_payloads["cat"] = _parquet_bytes(cat_v2)
    http_payloads["bul"] = _parquet_bytes(bul_v2)

    assert wrislib.groundwater(
        "W1",
        start=2024,
        end=2024,
        cache=False,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
        client=gw_client,
        progress=False,
    )["depth_m"].tolist() == [5.0, 9.0]
    assert wrislib.groundwater(
        "W1",
        start=2024,
        end=2024,
        offline=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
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
        cache=False,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W2"]
    assert wrislib.stations(
        "groundwater",
        offline=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W1"]

    assert wrislib.groundwater(
        "W1",
        start=2024,
        end=2024,
        refresh=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
        client=gw_client,
        progress=False,
    )["depth_m"].tolist() == [5.0, 9.0]
    assert wrislib.groundwater(
        "W1",
        start=2024,
        end=2024,
        offline=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
        progress=False,
    )["depth_m"].tolist() == [5.0, 9.0]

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
        refresh=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W2"]
    assert wrislib.stations(
        "groundwater",
        offline=True,
        cache_dir=seeded,
        catalog_url="https://example.test/cat.parquet",
    )["station_code"].tolist() == ["W2"]
