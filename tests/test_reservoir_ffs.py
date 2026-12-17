from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import requests
from shapely.geometry import box

import wrislib
from wrislib.config import WrisConfig
from wrislib.core.cache import ist_today
from wrislib.core.client import RETRY_DELAYS
from wrislib.exceptions import ApiError, DataNotAvailableError, GeoBlockError
from wrislib.reservoir.operations import (
    FFS_BASE_URL,
    FFS_CATALOG_COLUMNS,
    FFS_ENTRIES_PATH,
    FFS_HYDROLOGY_MAP,
    RESERVOIR_OPERATIONS_COLUMNS,
    RESERVOIR_OPERATIONS_RAW_COLUMNS,
    FfsClient,
    FfsReservoirAdapter,
    FfsReservoirRegistry,
    FfsStationRecord,
    _compute_hydrology_qc_flag,
    _resolve_operations_bounds,
    fetch_reservoir_operations,
    get_ffs_registry,
)

FIXTURES_DIR: Path = Path(__file__).resolve().parent / "fixtures"
FFS_TEHRI_SAMPLE_PATH: Path = FIXTURES_DIR / "ffs_tehri_sample.json"
FFS_ALMATTI_SAMPLE_PATH: Path = FIXTURES_DIR / "ffs_almatti_sample.json"
_FFS_TEHRI_RECORDS: list[dict[str, Any]] = json.loads(
    FFS_TEHRI_SAMPLE_PATH.read_text(encoding="utf-8")
)
_FFS_ALMATTI_RECORDS: list[dict[str, Any]] = json.loads(
    FFS_ALMATTI_SAMPLE_PATH.read_text(encoding="utf-8")
)


def _make_http_response(
    status_code: int = 200,
    json_data: Any = None,
    text: str | None = None,
    headers: dict[str, str] | None = None,
    reason: str = "OK",
) -> requests.Response:
    response = requests.Response()
    response.status_code = status_code
    response.reason = reason
    if headers:
        response.headers.update(headers)
    if json_data is not None:
        response._content = json.dumps(json_data).encode("utf-8")
        response.headers.setdefault("Content-Type", "application/json")
    elif text is not None:
        response._content = text.encode("utf-8")
    else:
        response._content = b""
    return response


def _ffs_entry(
    station_code: str,
    data_time: str,
    datatype_code: str,
    data_value: Any,
    data_validated_value: Any = None,
) -> dict[str, Any]:
    return {
        "@class": "com.eptisa.dto.SimpleNewEntryDataDto",
        "id": {
            "dataTime": data_time,
            "datatypeCode": datatype_code,
            "stationCode": station_code,
        },
        "dataValidatedValue": data_validated_value,
        "dataValue": data_value,
        "datatypeCode": datatype_code,
        "stationCode": station_code,
    }


class FakeFfsClient:
    def __init__(self, handler: Any = None) -> None:
        self.calls: list[tuple[str, pd.Timestamp, pd.Timestamp]] = []
        self._handler = handler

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


def _time_filtered_handler(
    by_station: dict[str, list[dict[str, Any]]],
) -> Any:
    def _handle(
        station_code_raw: str,
        start_dt: pd.Timestamp,
        end_dt_exclusive: pd.Timestamp,
    ) -> list[dict[str, Any]]:
        rows = by_station.get(station_code_raw, [])
        matched: list[dict[str, Any]] = []
        for row in rows:
            entry_id = row.get("id") if isinstance(row.get("id"), dict) else {}
            raw_dt = entry_id.get("dataTime") or row.get("dataTime")
            ts = pd.Timestamp(raw_dt)
            if start_dt <= ts < end_dt_exclusive:
                matched.append(row)
        return matched

    return _handle


def test_ffs_registry_loads_145_stations_trailing_whitespace_enriched_frl_and_unreconciled() -> None:
    registry = FfsReservoirRegistry()
    records = registry.list_stations()
    assert len(records) == 145

    codes = {rec.station_code for rec in records}
    raw_codes = {rec.station_code_raw for rec in records}
    assert "5635" not in codes
    assert "5635" not in raw_codes
    assert registry.get_by_station_code("5635") is None

    trailing_ws = {
        rec.station_code: rec.station_code_raw
        for rec in records
        if rec.station_code_raw != rec.station_code
    }
    assert trailing_ws == {
        "030-MAHGAND": "030-MAHGAND ",
        "013-DDASL": "013-DDASL\t",
        "011-DDASL": "011-DDASL\t",
        "005-DDASL": "005-DDASL\t",
        "010-DDASL": "010-DDASL\t",
        "008-DDASL": "008-DDASL\t",
        "001-DDASL": "001-DDASL\t",
    }
    for rec in records:
        assert rec.station_code == rec.station_code.strip()

    nagarjuna = registry.get_by_station_code("017-lkdhyd")
    assert nagarjuna is not None
    assert nagarjuna.name == "Nagarjuna Sagar"
    assert nagarjuna.frl_m == pytest.approx(179.83)

    dharoi = registry.get_by_station_code("018MAHGAND")
    assert dharoi is not None
    assert dharoi.frl_m == pytest.approx(189.59)

    unreconciled = {rec.station_code for rec in records if rec.str_unreconciled}
    assert unreconciled == {
        "50-LGDHYD",
        "001BOBO-INFLOW",
        "010-lkdhyd",
        "031-HDCHENNAI",
    }

    majalgaon = registry.get_by_station_code("035-UGDHYD")
    assert majalgaon is not None
    assert majalgaon.frl_m == pytest.approx(431.8)

    juddo = registry.get_by_station_code("056-UYDDEL")
    assert juddo is not None
    assert juddo.basin == "Ganga"

    for code in ("0038-ERDBWN", "058-erdbwn"):
        rec = registry.get_by_station_code(code)
        assert rec is not None
        assert rec.basin == "Subarnarekha"

    for code in ("43mgd5ptn", "42mgd5ptn"):
        rec = registry.get_by_station_code(code)
        assert rec is not None
        assert rec.river == "North Koel"


def test_ffs_registry_resolution_and_stations_frame_filters() -> None:
    registry = get_ffs_registry()

    tehri = registry.resolve_station("Tehri")
    assert tehri.station_code == "062-HGDDDN"
    assert tehri.reservoir_id == "D00742"

    krs = registry.resolve_station("KRS")
    assert krs.station_code == "0034-cdbng"
    assert krs.name == "Krishnaraja Sagara"
    assert krs.reservoir_id == "D05445"

    almatti = registry.resolve_station("D04310")
    assert almatti.station_code == "001-LKDHYD"
    assert almatti.name == "Almatti"

    maithon_stripped = registry.resolve_station("005-DDASL")
    assert maithon_stripped.name == "Maithon"
    assert maithon_stripped.station_code == "005-DDASL"
    assert maithon_stripped.station_code_raw == "005-DDASL\t"

    maithon_raw = registry.resolve_station("005-DDASL\t")
    assert maithon_raw == maithon_stripped

    full_df = registry.stations_frame()
    assert len(full_df) == 145
    assert list(full_df.columns) == FFS_CATALOG_COLUMNS

    uk_df = registry.stations_frame(state="Uttarakhand")
    assert len(uk_df) == 5
    assert (uk_df["state"] == "Uttarakhand").all()
    assert "Tehri" in set(uk_df["reservoir_name"])

    krishna_df = registry.stations_frame(basin="Krishna")
    krishna_suffix_df = registry.stations_frame(basin="Krishna Basin")
    assert len(krishna_df) == 20
    assert list(krishna_df["ffs_station_code"]) == list(krishna_suffix_df["ffs_station_code"])

    bhagirathi_df = registry.stations_frame(river="Bhagirathi")
    assert len(bhagirathi_df) == 1
    assert bhagirathi_df["reservoir_name"].iloc[0] == "Tehri"

    search_df = registry.stations_frame(search="D04310")
    assert len(search_df) == 1
    assert search_df["reservoir_name"].iloc[0] == "Almatti"

    near_df = registry.stations_frame(near=(12.42, 76.57, 150))
    assert not near_df.empty
    assert "distance_km" in near_df.columns
    assert near_df["distance_km"].is_monotonic_increasing
    assert (near_df["distance_km"] <= 150.0).all()
    assert near_df["reservoir_name"].iloc[0] == "Krishnaraja Sagara"

    bbox_df = registry.stations_frame(bbox=(75.0, 11.5, 78.0, 14.0))
    assert not bbox_df.empty
    assert bbox_df["longitude"].between(75.0, 78.0).all()
    assert bbox_df["latitude"].between(11.5, 14.0).all()
    assert "Krishnaraja Sagara" in set(bbox_df["reservoir_name"])


def test_ffs_client_specification_preserves_trailing_whitespace_and_paginates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = requests.Session()
    captured: list[tuple[str, dict[str, Any]]] = []
    page_0 = [
        _ffs_entry("005-DDASL\t", "2026-12-01T08:00:00", "HHS", 148.5),
        _ffs_entry("005-DDASL\t", "2026-12-01T09:00:00", "HHS", 148.6),
    ]
    page_1 = [
        _ffs_entry("005-DDASL\t", "2026-12-01T10:00:00", "HHS", 148.7),
    ]

    def fake_get(url: str, **kwargs: Any) -> requests.Response:
        params = dict(kwargs.get("params") or {})
        captured.append((url, params))
        if params["page-number"] == 0:
            return _make_http_response(status_code=200, json_data=page_0)
        return _make_http_response(status_code=200, json_data=page_1)

    monkeypatch.setattr(session, "get", fake_get)
    cfg = WrisConfig(rate_limit=0.0, max_retries=1)
    client = FfsClient(config=cfg, session=session, sleep_fn=lambda _: None)

    rows = client.fetch_station_entries(
        "005-DDASL\t",
        pd.Timestamp("2026-12-01 00:00:00"),
        pd.Timestamp("2027-01-01 00:00:00"),
        page_size=2,
    )

    assert len(rows) == 3
    assert len(captured) == 2
    assert captured[0][0] == f"{FFS_BASE_URL}{FFS_ENTRIES_PATH}"
    assert captured[0][1]["page-number"] == 0
    assert captured[1][1]["page-number"] == 1
    assert captured[0][1]["page-size"] == 2

    sent_spec = json.loads(captured[0][1]["specification"])
    assert sent_spec == {
        "where": {
            "where": {
                "expression": {
                    "valueIsRelationField": False,
                    "fieldName": "id.stationCode",
                    "operator": "eq",
                    "value": "005-DDASL\t",
                }
            },
            "and": {
                "expression": {
                    "valueIsRelationField": False,
                    "fieldName": "id.dataTime",
                    "operator": "gte",
                    "value": "2026-12-01T00:00:00",
                }
            },
        },
        "and": {
            "expression": {
                "valueIsRelationField": False,
                "fieldName": "id.dataTime",
                "operator": "lt",
                "value": "2027-01-01T00:00:00",
            }
        },
    }
    sent_sort = json.loads(captured[0][1]["sort-criteria"])
    assert sent_sort == {
        "sortOrderDtos": [{"sortDirection": "ASC", "field": "id.dataTime"}]
    }

    content_calls = 0

    def fake_get_content_dict(url: str, **kwargs: Any) -> requests.Response:
        nonlocal content_calls
        content_calls += 1
        page_num = (kwargs.get("params") or {}).get("page-number", 0)
        if page_num == 0:
            return _make_http_response(status_code=200, json_data={"content": page_0})
        return _make_http_response(status_code=200, json_data={"content": []})

    monkeypatch.setattr(session, "get", fake_get_content_dict)
    dict_rows = client.fetch_station_entries(
        "005-DDASL\t",
        pd.Timestamp("2026-12-01 00:00:00"),
        pd.Timestamp("2027-01-01 00:00:00"),
        page_size=2,
    )
    assert content_calls == 2
    assert len(dict_rows) == 2


def test_ffs_client_geoblock_retry_500_and_fail_400(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = WrisConfig(rate_limit=0.0, max_retries=1)

    timeout_session = requests.Session()
    timeout_sleeps: list[float] = []
    timeout_calls = 0

    def fake_connect_timeout(url: str, **kwargs: Any) -> requests.Response:
        nonlocal timeout_calls
        timeout_calls += 1
        raise requests.exceptions.ConnectTimeout("Connection timed out")

    monkeypatch.setattr(timeout_session, "get", fake_connect_timeout)
    unproxied_client = FfsClient(
        config=cfg,
        session=timeout_session,
        sleep_fn=timeout_sleeps.append,
    )
    with pytest.raises(GeoBlockError, match="ffs.india-water.gov.in"):
        unproxied_client.get_raw_json(FFS_ENTRIES_PATH)
    assert timeout_calls == 2
    assert timeout_sleeps == [RETRY_DELAYS[0]]

    proxied_session = requests.Session()
    monkeypatch.setattr(proxied_session, "get", fake_connect_timeout)
    proxied_client = FfsClient(
        config=cfg,
        proxy="socks5://127.0.0.1:1080",
        session=proxied_session,
        sleep_fn=lambda _: None,
    )
    with pytest.raises(ApiError, match="Network error"):
        proxied_client.get_raw_json(FFS_ENTRIES_PATH)

    retry_session = requests.Session()
    retry_sleeps: list[float] = []
    retry_attempts = 0

    def fake_500_then_200(url: str, **kwargs: Any) -> requests.Response:
        nonlocal retry_attempts
        retry_attempts += 1
        if retry_attempts == 1:
            return _make_http_response(
                status_code=500,
                json_data={"message": "Temporary error"},
                reason="Internal Server Error",
            )
        return _make_http_response(status_code=200, json_data=[{"ok": True}])

    monkeypatch.setattr(retry_session, "get", fake_500_then_200)
    retry_client = FfsClient(
        config=cfg,
        session=retry_session,
        sleep_fn=retry_sleeps.append,
    )
    payload = retry_client.get_raw_json(FFS_ENTRIES_PATH)
    assert payload == [{"ok": True}]
    assert retry_attempts == 2
    assert retry_sleeps == [RETRY_DELAYS[0]]

    bad_session = requests.Session()
    bad_sleeps: list[float] = []
    bad_attempts = 0

    def fake_400(url: str, **kwargs: Any) -> requests.Response:
        nonlocal bad_attempts
        bad_attempts += 1
        return _make_http_response(
            status_code=400,
            json_data={"message": "Malformed specification"},
            reason="Bad Request",
        )

    monkeypatch.setattr(bad_session, "get", fake_400)
    bad_client = FfsClient(
        config=cfg,
        session=bad_session,
        sleep_fn=bad_sleeps.append,
    )
    with pytest.raises(ApiError) as exc_info:
        bad_client.get_raw_json(FFS_ENTRIES_PATH)
    assert exc_info.value.status_code == 400
    assert "Malformed specification" in exc_info.value.message
    assert bad_attempts == 1
    assert bad_sleeps == []


def test_ffs_adapter_parses_real_tehri_and_almatti_fixtures() -> None:
    registry = get_ffs_registry()
    adapter = FfsReservoirAdapter()

    almatti = registry.resolve_station("Almatti")
    almatti_raw = adapter.normalize_raw_records(_FFS_ALMATTI_RECORDS, station=almatti)
    assert list(almatti_raw.columns) == RESERVOIR_OPERATIONS_RAW_COLUMNS
    assert len(almatti_raw) == 27
    assert "HZS" in set(almatti_raw["datatype_code"])
    assert int((almatti_raw["datatype_code"] == "HZS").sum()) == 9

    almatti_hydro = adapter.pivot_hydrology(almatti_raw, station=almatti)
    assert list(almatti_hydro.columns) == RESERVOIR_OPERATIONS_COLUMNS
    assert len(almatti_hydro) == 9
    assert "HZS" not in almatti_hydro.columns
    first_row = almatti_hydro.iloc[0]
    assert first_row["datetime"] == pd.Timestamp("2026-12-05 08:00:00")
    assert first_row["level_m"] == pytest.approx(513.57)
    assert first_row["inflow_cumecs"] == pytest.approx(0.0)
    assert first_row["outflow_cumecs"] == pytest.approx(36.0)
    assert np.isnan(first_row["outflow_fou_cumecs"])
    assert first_row["outflow_fol_cumecs"] == pytest.approx(36.0)
    assert first_row["storage_mcm"] == pytest.approx(958.92)
    assert np.isnan(first_row["rainfall_mm"])
    assert almatti_hydro["qc_flag"].isna().all()
    assert almatti_raw["qc_flag"].isna().all()

    tehri = registry.resolve_station("Tehri")
    tehri_raw = adapter.normalize_raw_records(_FFS_TEHRI_RECORDS, station=tehri)
    assert list(tehri_raw.columns) == RESERVOIR_OPERATIONS_RAW_COLUMNS
    assert len(tehri_raw) == 336
    assert set(tehri_raw["datatype_code"]) == {"HHS", "FIN"}

    tehri_hydro = adapter.pivot_hydrology(tehri_raw, station=tehri)
    assert list(tehri_hydro.columns) == RESERVOIR_OPERATIONS_COLUMNS
    assert len(tehri_hydro) == 168
    assert tehri_hydro["datetime"].min() == pd.Timestamp("2026-12-01 00:00:00")
    assert tehri_hydro["datetime"].max() == pd.Timestamp("2026-12-07 23:00:00")
    assert tehri_hydro["level_m"].notna().all()
    assert tehri_hydro["inflow_cumecs"].notna().all()
    assert tehri_hydro["storage_mcm"].isna().all()
    assert tehri_hydro["qc_flag"].isna().all()


def test_ffs_adapter_excludes_non_hydrology_codes_and_prefers_validated_value() -> None:
    registry = get_ffs_registry()
    adapter = FfsReservoirAdapter()
    almatti = registry.resolve_station("Almatti")
    non_hydro_codes = ("HHT", "BAT", "MPM", "IPC", "ITA", "HZF")

    records = [
        _ffs_entry(
            "001-LKDHYD",
            "2026-12-05T08:00:00",
            "HHS",
            data_value=513.10,
            data_validated_value=514.25,
        ),
        _ffs_entry(
            "001-LKDHYD",
            "2026-12-05T08:00:00",
            "FIN",
            data_value=120.5,
            data_validated_value=None,
        ),
        *[
            _ffs_entry("001-LKDHYD", "2026-12-05T08:00:00", code, data_value=99.0)
            for code in non_hydro_codes
        ],
        _ffs_entry("001-LKDHYD", "2026-12-05T09:00:00", "BAT", data_value=12.4),
        _ffs_entry("001-LKDHYD", "2026-12-05T09:00:00", "HHT", data_value=515.0),
    ]

    raw_df = adapter.normalize_raw_records(records, station=almatti)
    raw_codes = set(raw_df["datatype_code"])
    for code in non_hydro_codes:
        assert code in raw_codes

    hhs_row = raw_df.loc[raw_df["datatype_code"] == "HHS"].iloc[0]
    assert hhs_row["value"] == pytest.approx(514.25)
    assert hhs_row["validated_value"] == pytest.approx(514.25)
    assert hhs_row["raw_value"] == pytest.approx(513.10)

    fin_row = raw_df.loc[raw_df["datatype_code"] == "FIN"].iloc[0]
    assert fin_row["value"] == pytest.approx(120.5)
    assert np.isnan(fin_row["validated_value"])
    assert fin_row["raw_value"] == pytest.approx(120.5)

    hydro_df = adapter.pivot_hydrology(raw_df, station=almatti)
    assert list(hydro_df.columns) == RESERVOIR_OPERATIONS_COLUMNS
    assert len(hydro_df) == 1
    assert hydro_df["datetime"].iloc[0] == pd.Timestamp("2026-12-05 08:00:00")
    assert hydro_df["level_m"].iloc[0] == pytest.approx(514.25)
    assert hydro_df["inflow_cumecs"].iloc[0] == pytest.approx(120.5)
    for code in non_hydro_codes:
        assert code not in FFS_HYDROLOGY_MAP
        assert code not in hydro_df.columns


def test_ffs_adapter_drops_bogus_epoch_timestamps() -> None:
    registry = get_ffs_registry()
    adapter = FfsReservoirAdapter()
    almatti = registry.resolve_station("Almatti")

    records = [
        _ffs_entry("001-LKDHYD", "1970-01-01T00:00:00", "HHS", 510.0),
        _ffs_entry("001-LKDHYD", "1972-05-01T08:00:00", "FIN", 45.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T08:00:00", "HHS", 513.57),
    ]

    raw_df = adapter.normalize_raw_records(records, station=almatti)
    assert len(raw_df) == 1
    assert raw_df["datetime"].iloc[0] == pd.Timestamp("2026-12-05 08:00:00")

    hydro_df = adapter.pivot_hydrology(raw_df, station=almatti)
    assert len(hydro_df) == 1
    assert hydro_df["datetime"].iloc[0] == pd.Timestamp("2026-12-05 08:00:00")


def test_ffs_adapter_all_qc_flag_tokens() -> None:
    registry = get_ffs_registry()
    adapter = FfsReservoirAdapter()

    almatti = registry.resolve_station("Almatti")
    almatti_records = [
        _ffs_entry("001-LKDHYD", "2026-12-05T08:00:00", "HHS", 513.5),
        _ffs_entry("001-LKDHYD", "2026-12-05T08:00:00", "FIN", 50.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T08:00:00", "STR", 900.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T09:00:00", "FIN", -12.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T10:00:00", "STR", -5.5),
        _ffs_entry("001-LKDHYD", "2026-12-05T11:00:00", "HHS", 520.2),
        _ffs_entry("001-LKDHYD", "2026-12-05T12:00:00", "HHS", 520.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T13:00:00", "HHS", None),
    ]
    almatti_raw = adapter.normalize_raw_records(almatti_records, station=almatti)
    almatti_hydro = adapter.pivot_hydrology(almatti_raw, station=almatti)
    almatti_flags = dict(
        zip(almatti_hydro["datetime"].dt.strftime("%Y-%m-%d %H:%M"), almatti_hydro["qc_flag"])
    )
    assert almatti_flags == {
        "2026-12-05 08:00": None,
        "2026-12-05 09:00": "NEGATIVE_FLOW",
        "2026-12-05 10:00": "NEGATIVE_STORAGE",
        "2026-12-05 11:00": "ABOVE_MWL",
        "2026-12-05 12:00": None,
        "2026-12-05 13:00": "MISSING_VALUE",
    }
    raw_missing_row = almatti_raw.loc[
        almatti_raw["datetime"] == pd.Timestamp("2026-12-05 13:00:00")
    ].iloc[0]
    assert raw_missing_row["qc_flag"] == "MISSING_VALUE"

    nagarjuna = registry.get_by_station_code("017-lkdhyd")
    assert nagarjuna is not None
    assert nagarjuna.mwl_m is None
    assert nagarjuna.frl_m == pytest.approx(179.83)
    ns_records = [
        _ffs_entry("017-lkdhyd", "2026-12-05T08:00:00", "HHS", 180.5),
        _ffs_entry("017-lkdhyd", "2026-12-05T09:00:00", "HHS", 180.2),
    ]
    ns_hydro = adapter.pivot_hydrology(
        adapter.normalize_raw_records(ns_records, station=nagarjuna),
        station=nagarjuna,
    )
    assert list(ns_hydro["qc_flag"]) == ["ABOVE_FRL", None]

    tungabhadra = registry.get_by_station_code("010-lkdhyd")
    assert tungabhadra is not None
    assert tungabhadra.str_unreconciled is True
    tb_records = [
        _ffs_entry("010-lkdhyd", "2026-12-05T08:00:00", "HHS", 495.0),
        _ffs_entry("010-lkdhyd", "2026-12-05T08:00:00", "STR", 120.0),
        _ffs_entry("010-lkdhyd", "2026-12-05T09:00:00", "HHS", 495.1),
    ]
    tb_raw = adapter.normalize_raw_records(tb_records, station=tungabhadra)
    raw_str_row = tb_raw.loc[tb_raw["datatype_code"] == "STR"].iloc[0]
    assert raw_str_row["qc_flag"] == "UNRECONCILED_STORAGE"

    tb_hydro = adapter.pivot_hydrology(tb_raw, station=tungabhadra)
    tb_flags = dict(
        zip(tb_hydro["datetime"].dt.strftime("%Y-%m-%d %H:%M"), tb_hydro["qc_flag"])
    )
    assert tb_flags == {
        "2026-12-05 08:00": "UNRECONCILED_STORAGE",
        "2026-12-05 09:00": None,
    }


def test_reservoir_operations_raw_toggle_reuses_cache_and_sets_attrs(
    tmp_path: Path,
) -> None:
    client = FakeFfsClient(handler=_time_filtered_handler({"001-LKDHYD": _FFS_ALMATTI_RECORDS}))
    cache_dir = tmp_path / "ffs_raw_reuse_cache"

    df_hydro = wrislib.reservoir_operations(
        "Almatti",
        start="2026-12-05",
        end="2026-12-07",
        raw=False,
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert list(df_hydro.columns) == RESERVOIR_OPERATIONS_COLUMNS
    assert len(df_hydro) == 9
    assert len(client.calls) == 1
    assert df_hydro.attrs == {
        "dataset": "reservoir_operations",
        "source": "ffs",
        "raw": False,
        "start": "2026-12-05T00:00:00",
        "end": "2026-12-07T23:59:59",
        "station_count": 1,
        "chunks_cached": 0,
        "chunks_fetched": 1,
    }

    df_raw = wrislib.reservoir_operations(
        "Almatti",
        start="2026-12-05",
        end="2026-12-07",
        raw=True,
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert list(df_raw.columns) == RESERVOIR_OPERATIONS_RAW_COLUMNS
    assert len(df_raw) == 27
    assert "HZS" in set(df_raw["datatype_code"])
    assert len(client.calls) == 1
    assert df_raw.attrs["raw"] is True
    assert df_raw.attrs["chunks_cached"] == 1
    assert df_raw.attrs["chunks_fetched"] == 0
    assert df_raw.attrs["station_count"] == 1


def test_reservoir_operations_default_7_day_window_and_cache_reuse(
    tmp_path: Path,
) -> None:
    today = pd.Timestamp(ist_today())
    expected_start = today - pd.Timedelta(days=6)
    expected_end = today + pd.Timedelta(hours=23, minutes=59, seconds=59)

    sample_ts = today.strftime("%Y-%m-%dT08:00:00")
    default_entries = {
        "062-HGDDDN": [
            _ffs_entry("062-HGDDDN", sample_ts, "HHS", 823.5),
            _ffs_entry("062-HGDDDN", sample_ts, "FIN", 85.0),
        ]
    }
    default_client = FakeFfsClient(handler=_time_filtered_handler(default_entries))

    df_default = fetch_reservoir_operations(
        "Tehri",
        cache_dir=tmp_path / "default_window_cache",
        progress=False,
        client=default_client,
    )
    assert pd.Timestamp(df_default.attrs["start"]) == expected_start
    assert pd.Timestamp(df_default.attrs["end"]) == expected_end
    assert (pd.Timestamp(df_default.attrs["end"]).normalize() - pd.Timestamp(df_default.attrs["start"]).normalize()).days == 6
    assert len(df_default) == 1

    multi_client = FakeFfsClient(
        handler=_time_filtered_handler(
            {
                "062-HGDDDN": _FFS_TEHRI_RECORDS,
                "001-LKDHYD": _FFS_ALMATTI_RECORDS,
            }
        )
    )
    ops_cache = tmp_path / "ops_cache"

    df_multi = wrislib.reservoir_operations(
        ["Tehri", "Almatti"],
        start="2026-12-01",
        end="2026-12-07",
        cache_dir=ops_cache,
        progress=False,
        client=multi_client,
    )
    assert not df_multi.empty
    assert set(df_multi["ffs_station_code"]) == {"062-HGDDDN", "001-LKDHYD"}
    assert df_multi.attrs["station_count"] == 2
    assert df_multi.attrs["chunks_fetched"] == 2

    with pytest.raises(TypeError):
        wrislib.reservoir_operations("Almatti", latest=True)


def test_reservoir_operations_monthly_chunking_offline_and_csv_export(
    tmp_path: Path,
) -> None:
    entries = {
        "062-HGDDDN": [
            _ffs_entry("062-HGDDDN", "2026-11-29T08:00:00", "HHS", 822.1),
            _ffs_entry("062-HGDDDN", "2026-11-30T08:00:00", "HHS", 822.4),
            _ffs_entry("062-HGDDDN", "2026-12-01T08:00:00", "HHS", 823.0),
            _ffs_entry("062-HGDDDN", "2026-12-02T08:00:00", "HHS", 823.2),
        ]
    }
    client = FakeFfsClient(handler=_time_filtered_handler(entries))
    cache_dir = tmp_path / "monthly_chunk_cache"
    csv_out = tmp_path / "tehri_operations.csv"

    df_online = wrislib.reservoir_operations(
        "Tehri",
        start="2026-11-28",
        end="2026-12-03",
        cache_dir=cache_dir,
        progress=False,
        out=csv_out,
        client=client,
    )
    assert len(df_online) == 4
    assert len(client.calls) == 2
    assert client.calls[0][1] == pd.Timestamp("2026-11-01 00:00:00")
    assert client.calls[0][2] == pd.Timestamp("2026-12-01 00:00:00")
    assert client.calls[1][1] == pd.Timestamp("2026-12-01 00:00:00")
    assert client.calls[1][2] == pd.Timestamp("2027-01-01 00:00:00")
    assert df_online.attrs["chunks_fetched"] == 2
    assert df_online.attrs["chunks_cached"] == 0

    assert csv_out.is_file()
    loaded_csv = pd.read_csv(csv_out)
    assert len(loaded_csv) == 4
    assert list(loaded_csv.columns) == RESERVOIR_OPERATIONS_COLUMNS

    df_offline = wrislib.reservoir_operations(
        "Tehri",
        start="2026-11-28",
        end="2026-12-03",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
        client=client,
    )
    assert len(client.calls) == 2
    assert df_offline.attrs["chunks_cached"] == 2
    assert df_offline.attrs["chunks_fetched"] == 0
    pd.testing.assert_frame_equal(df_online, df_offline)

    with pytest.raises(DataNotAvailableError, match="offline=True"):
        wrislib.reservoir_operations(
            "Tehri",
            start="2026-11-28",
            end="2026-12-03",
            cache_dir=tmp_path / "empty_offline_cache",
            offline=True,
            progress=False,
            client=client,
        )


def test_resolve_operations_bounds_option_a_and_lookback() -> None:
    today = pd.Timestamp(ist_today()).normalize()
    today_end = today + pd.Timedelta(hours=23, minutes=59, seconds=59)

    assert _resolve_operations_bounds(2025, None) == (
        pd.Timestamp("2025-01-01 00:00:00"),
        today_end,
    )
    assert _resolve_operations_bounds("2025-06", None) == (
        pd.Timestamp("2025-06-01 00:00:00"),
        today_end,
    )
    assert _resolve_operations_bounds("2025-06-15", None) == (
        pd.Timestamp("2025-06-15 00:00:00"),
        today_end,
    )
    assert _resolve_operations_bounds(2025, 2025) == (
        pd.Timestamp("2025-01-01 00:00:00"),
        pd.Timestamp("2025-12-31 23:59:59"),
    )
    assert _resolve_operations_bounds("2025-06", "2025-06") == (
        pd.Timestamp("2025-06-01 00:00:00"),
        pd.Timestamp("2025-06-30 23:59:59"),
    )
    assert _resolve_operations_bounds(None, None) == (
        today - pd.Timedelta(days=6),
        today_end,
    )
    with pytest.raises(ValueError, match="Provide start= when passing end="):
        _resolve_operations_bounds(None, "2025-06-15")


def test_ffs_stations_frame_sequence_filters_empty_sequence_and_locations_alias() -> None:
    registry = get_ffs_registry()

    multi_river = registry.stations_frame(river=["Bhagirathi", "Krishna"])
    assert set(multi_river["river"]) == {"Bhagirathi", "Krishna"}

    multi_state = registry.stations_frame(state=["Uttarakhand", "Karnataka"])
    assert set(multi_state["state"]) == {"Uttarakhand", "Karnataka"}

    for kwargs in (
        {"state": []},
        {"district": []},
        {"basin": []},
        {"river": []},
    ):
        with pytest.raises(ValueError, match="cannot be empty"):
            registry.stations_frame(**kwargs)

    pd.testing.assert_frame_equal(
        wrislib.locations("ffs"),
        wrislib.locations("reservoir_operations"),
    )


def test_ffs_mwl_lt_frl_sanitized_in_json_and_guarded_in_qc_flag() -> None:
    registry = get_ffs_registry()
    sanitized_codes = (
        "43mgd5ptn",
        "38mgd5ptn",
        "011-DDASL",
        "023-DDASL",
        "008-DDASL",
        "001-DDASL",
        "020-DDASL",
    )
    for code in sanitized_codes:
        rec = registry.get_by_station_code(code)
        assert rec is not None
        assert rec.mwl_m is None
        assert rec.frl_m is not None

    for rec in registry.list_stations():
        if rec.mwl_m is not None and rec.frl_m is not None:
            assert rec.mwl_m >= rec.frl_m

    bad_mwl_station = FfsStationRecord(
        station_code_raw="TEST-BAD-MWL",
        station_code="TEST-BAD-MWL",
        reservoir_id=None,
        name="Synthetic Bad MWL",
        ffs_name="Synthetic Bad MWL",
        state="Jharkhand",
        district=None,
        basin="Ganga",
        river="Barakar",
        latitude=24.0,
        longitude=85.0,
        frl_m=274.39,
        mwl_m=269.9,
        str_unreconciled=False,
        aliases=(),
    )
    assert _compute_hydrology_qc_flag({"level_m": 271.5}, bad_mwl_station) is None
    assert _compute_hydrology_qc_flag({"level_m": 274.8}, bad_mwl_station) is None
    assert _compute_hydrology_qc_flag({"level_m": 275.0}, bad_mwl_station) == "ABOVE_FRL"


def test_ffs_adapter_option_b_outflow_columns_and_negative_flow() -> None:
    assert "outflow_river_cumecs" not in RESERVOIR_OPERATIONS_COLUMNS
    assert "outflow_canal_cumecs" not in RESERVOIR_OPERATIONS_COLUMNS
    assert FFS_HYDROLOGY_MAP["FOU"] == "outflow_fou_cumecs"
    assert FFS_HYDROLOGY_MAP["FOL"] == "outflow_fol_cumecs"
    inflow_idx = RESERVOIR_OPERATIONS_COLUMNS.index("inflow_cumecs")
    assert RESERVOIR_OPERATIONS_COLUMNS[inflow_idx + 1 : inflow_idx + 4] == [
        "outflow_cumecs",
        "outflow_fou_cumecs",
        "outflow_fol_cumecs",
    ]

    registry = get_ffs_registry()
    adapter = FfsReservoirAdapter()
    almatti = registry.resolve_station("Almatti")
    records = [
        _ffs_entry("001-LKDHYD", "2026-12-05T08:00:00", "FOU", 120.5),
        _ffs_entry("001-LKDHYD", "2026-12-05T08:00:00", "FOL", 36.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T09:00:00", "FOU", 80.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T10:00:00", "FOL", 25.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T11:00:00", "HHS", 513.5),
        _ffs_entry("001-LKDHYD", "2026-12-05T12:00:00", "FOU", 50.0),
        _ffs_entry("001-LKDHYD", "2026-12-05T12:00:00", "FOL", -10.0),
    ]
    raw_df = adapter.normalize_raw_records(records, station=almatti)
    hydro_df = adapter.pivot_hydrology(raw_df, station=almatti)
    assert len(hydro_df) == 5

    r0 = hydro_df.iloc[0]
    assert r0["outflow_cumecs"] == pytest.approx(156.5)
    assert r0["outflow_fou_cumecs"] == pytest.approx(120.5)
    assert r0["outflow_fol_cumecs"] == pytest.approx(36.0)
    assert r0["qc_flag"] is None

    r1 = hydro_df.iloc[1]
    assert r1["outflow_cumecs"] == pytest.approx(80.0)
    assert r1["outflow_fou_cumecs"] == pytest.approx(80.0)
    assert np.isnan(r1["outflow_fol_cumecs"])
    assert r1["qc_flag"] is None

    r2 = hydro_df.iloc[2]
    assert r2["outflow_cumecs"] == pytest.approx(25.0)
    assert np.isnan(r2["outflow_fou_cumecs"])
    assert r2["outflow_fol_cumecs"] == pytest.approx(25.0)
    assert r2["qc_flag"] is None

    r3 = hydro_df.iloc[3]
    assert np.isnan(r3["outflow_cumecs"])
    assert np.isnan(r3["outflow_fou_cumecs"])
    assert np.isnan(r3["outflow_fol_cumecs"])
    assert r3["qc_flag"] is None

    r4 = hydro_df.iloc[4]
    assert r4["outflow_cumecs"] == pytest.approx(40.0)
    assert r4["outflow_fou_cumecs"] == pytest.approx(50.0)
    assert r4["outflow_fol_cumecs"] == pytest.approx(-10.0)
    assert r4["qc_flag"] == "NEGATIVE_FLOW"


def test_ffs_registry_underscore_river_normalization(tmp_path: Path) -> None:
    registry = get_ffs_registry()
    space_df = registry.stations_frame(river="North Koel")
    underscore_df = registry.stations_frame(river="North_Koel")
    assert set(space_df["reservoir_name"]) == {"Amanat Barrage", "Annaraj Dam"}
    pd.testing.assert_frame_equal(space_df, underscore_df)

    custom_path = tmp_path / "custom_ffs.json"
    custom_path.write_text(
        json.dumps(
            {
                "stations": [
                    {
                        "station_code_raw": "TEST-1",
                        "station_code": "TEST-1",
                        "reservoir_id": None,
                        "name": "Test Underscore",
                        "ffs_name": "Test Underscore",
                        "state": "Jharkhand",
                        "district": "Palamau",
                        "basin": "Ganga",
                        "river": "North_Koel",
                        "latitude": 24.0,
                        "longitude": 84.5,
                        "frl_m": 250.0,
                        "mwl_m": None,
                        "str_unreconciled": False,
                        "aliases": [],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    custom_registry = FfsReservoirRegistry(data_path=custom_path)
    matched = custom_registry.list_stations(river="North Koel")
    assert len(matched) == 1
    assert matched[0].station_code == "TEST-1"


def test_ffs_registry_official_states_variant_districts_and_geometry() -> None:
    registry = get_ffs_registry()

    for empty_state in (
        "Ladakh",
        "Lakshadweep",
        "The Dadra and Nagar Haveli and Daman and Diu",
        "Andaman and Nicobar Islands",
        "Jammu and Kashmir",
    ):
        df_empty = wrislib.reservoirs(state=empty_state, operations=True)
        assert df_empty.empty
        assert list(df_empty.columns) == FFS_CATALOG_COLUMNS

    sikkim_df = wrislib.reservoirs(state="Sikkim", operations=True)
    assert not sikkim_df.empty
    assert (sikkim_df["state"] == "Sikkim").all()

    for variant, canonical in (
        ("Belgaum", "Belagavi"),
        ("Bijapur", "Vijayapura"),
        ("Coorg", "Kodagu"),
        ("Thiruchirapalli", "Tiruchirappalli"),
        ("Villupuram", "Viluppuram"),
        ("Paschim Singbhum", "Pashchimi Singhbhum"),
    ):
        v_df = registry.stations_frame(district=variant)
        c_df = registry.stations_frame(district=canonical)
        assert not v_df.empty
        assert list(v_df["ffs_station_code"]) == list(c_df["ffs_station_code"])

    tehri_poly = box(78.0, 30.0, 79.0, 30.8)
    geom_df = registry.stations_frame(geometry=tehri_poly)
    assert set(geom_df["ffs_station_code"]) == {"062-HGDDDN"}
    pd.testing.assert_frame_equal(
        geom_df,
        wrislib.reservoirs(operations=True, geometry=tehri_poly),
    )
    pd.testing.assert_frame_equal(
        geom_df,
        wrislib.stations("reservoir_operations", geometry=tehri_poly),
    )

    client = FakeFfsClient(
        handler=lambda code, s, e: _FFS_TEHRI_RECORDS if code == "062-HGDDDN" else []
    )
    ops_geom = wrislib.reservoir_operations(
        geometry=tehri_poly,
        start="2026-12-01",
        end="2026-12-02",
        cache=False,
        progress=False,
        client=client,
    )
    assert not ops_geom.empty
    assert set(ops_geom["ffs_station_code"]) == {"062-HGDDDN"}
