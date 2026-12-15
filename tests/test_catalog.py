from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

import wrislib
from wrislib.adapters.groundwater import GROUNDWATER_COLUMNS
from wrislib.config import DEFAULT_DATA_RELEASE_BASE_URL
from wrislib.core import CATALOG_COLUMNS, DEFAULT_CATALOG_URL, StationCatalog
from wrislib.exceptions import DataNotAvailableError, LocationNotFoundError


class FakeResponse:
    def __init__(
        self,
        content: bytes = b"",
        status_code: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.content = content
        self.status_code = status_code
        self.headers = headers or {}


class FakeWrisClient:
    def __init__(
        self,
        dataset_handler: Any = None,
        master_handler: Any = None,
    ) -> None:
        self.dataset_calls: list[tuple[str, dict[str, Any]]] = []
        self.master_calls: list[tuple[str, dict[str, Any]]] = []
        self._dataset_handler = dataset_handler
        self._master_handler = master_handler

    def post_dataset(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        self.dataset_calls.append((path, dict(params)))
        if self._dataset_handler is None:
            return []
        return self._dataset_handler(path, params)

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        self.master_calls.append((path, dict(json_body)))
        if self._master_handler is None:
            return []
        return self._master_handler(path, json_body)

    def close(self) -> None:
        return None


def _gw_row(
    *,
    station_code: str,
    district: str,
    state: str,
    agency: str = "CGWB",
    data_time: str = "2024-01-05T00:00:00",
    data_value: float = -5.2,
    mode: str = "Telemetric",
    lat: float = 12.42,
    lon: float = 75.74,
) -> dict[str, Any]:
    return {
        "stationCode": station_code,
        "stationName": f"Well {station_code}",
        "dataTime": data_time,
        "dataValue": data_value,
        "unit": "m",
        "dataAcquisitionMode": mode,
        "datatypeCode": "GGZ" if mode == "Telemetric" else "HGZ",
        "description": "GPRS-Water Level" if mode == "Telemetric" else "MANUAL-Water Level",
        "agencyName": agency,
        "state": state,
        "district": district,
        "tehsil": "-",
        "block": None,
        "village": None,
        "latitude": lat,
        "longitude": lon,
        "wellType": "Piezometer",
        "wellDepth": 40.0,
        "wellAquiferType": "Unconfined",
        "stationStatus": "Active",
    }


def _sample_catalog_df() -> pd.DataFrame:
    rows = [
        {
            "dataset": "groundwater",
            "station_code": "GW_KOD_UPPER_1",
            "station_name": "Madikeri PZ",
            "agency": "CGWB",
            "state": "Karnataka",
            "district": "Kodagu",
            "basin": "Cauvery",
            "sub_basin": "Cauvery Upper",
            "latitude": 12.4208,
            "longitude": 75.7397,
            "mode": "Telemetric",
            "well_type": "Piezometer",
            "well_depth_m": 45.0,
            "aquifer_type": "Hard Rock",
            "station_status": "Active",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_KOD_UPPER_2",
            "station_name": "Kushalnagar DW",
            "agency": "Karnataka GW",
            "state": "Karnataka",
            "district": "Kodagu",
            "basin": "Cauvery",
            "sub_basin": "Cauvery Upper",
            "latitude": 12.4600,
            "longitude": 75.9600,
            "mode": "Manual",
            "well_type": "Dug Well",
            "well_depth_m": 18.5,
            "aquifer_type": "Unconfined",
            "station_status": "Active",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_KOD_WEST_OUT",
            "station_name": "Bhagamandala West",
            "agency": "CGWB",
            "state": "Karnataka",
            "district": "Kodagu",
            "basin": "West flowing rivers from Tadri to Kanyakumari",
            "sub_basin": "Netravati and others",
            "latitude": 12.3900,
            "longitude": 75.5300,
            "mode": "Telemetric",
            "well_type": "Piezometer",
            "well_depth_m": 50.0,
            "aquifer_type": "Hard Rock",
            "station_status": "Active",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_MYS_UPPER_1",
            "station_name": "Mysore North",
            "agency": "CGWB",
            "state": "Karnataka",
            "district": "Mysore",
            "basin": "Cauvery Basin",
            "sub_basin": "Cauvery Upper",
            "latitude": 12.3100,
            "longitude": 76.6500,
            "mode": "Telemetric",
            "well_type": "Piezometer",
            "well_depth_m": 60.0,
            "aquifer_type": "Fractured",
            "station_status": "Active",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_ERO_MID_1",
            "station_name": "Erode Town",
            "agency": "CGWB",
            "state": "Tamil Nadu",
            "district": "Erode",
            "basin": "Cauvery",
            "sub_basin": "Cauvery Middle",
            "latitude": 11.3410,
            "longitude": 77.7172,
            "mode": "Manual",
            "well_type": "Dug Well",
            "well_depth_m": 22.0,
            "aquifer_type": "Unconfined",
            "station_status": "Active",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_AMR_1",
            "station_name": "Amravati City",
            "agency": "CGWB",
            "state": "Maharashtra",
            "district": "Amravati",
            "basin": "Godavari",
            "sub_basin": "Wardha",
            "latitude": 20.9374,
            "longitude": 77.7796,
            "mode": "Telemetric",
            "well_type": "Piezometer",
            "well_depth_m": 32.0,
            "aquifer_type": "Basalt",
            "station_status": "Active",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_AMAR_2",
            "station_name": "Amaravati East",
            "agency": "CGWB",
            "state": "Maharashtra",
            "district": "Amaravati",
            "basin": "Godavari",
            "sub_basin": "Wardha",
            "latitude": 20.9600,
            "longitude": 77.8100,
            "mode": "Manual",
            "well_type": "Dug Well",
            "well_depth_m": 15.0,
            "aquifer_type": "Basalt",
            "station_status": "Active",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_BURD_1",
            "station_name": "Barddhaman Hub",
            "agency": "CGWB",
            "state": "West Bengal",
            "district": "Barddhaman",
            "basin": "Ganga",
            "sub_basin": "Damodar",
            "latitude": 23.2324,
            "longitude": 87.8615,
            "mode": "Manual",
            "well_type": "Dug Well",
            "well_depth_m": 12.0,
            "aquifer_type": "Alluvial",
            "station_status": "Active",
        },
        {
            "dataset": "reservoir_operations",
            "station_code": "FFS_KRS_1",
            "station_name": "Krishnaraja Sagar",
            "agency": "CWC",
            "state": "Karnataka",
            "district": "Mandya",
            "basin": "Cauvery",
            "sub_basin": "Cauvery Upper",
            "latitude": 12.4244,
            "longitude": 76.5761,
            "reservoir_id": "KRS",
            "ffs_station_code": "001-KRS",
            "frl_m": 752.49,
            "live_cap_bcm": 1.276,
        },
    ]
    return pd.DataFrame(rows)


def _write_catalog_parquet(path: Path, df: pd.DataFrame | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = _sample_catalog_df() if df is None else df
    frame.to_parquet(path, index=False)
    return path


def test_station_catalog_local_file_uri_and_empty_frame(tmp_path: Path) -> None:
    empty = StationCatalog.empty_frame()
    assert list(empty.columns) == CATALOG_COLUMNS
    for col in ("latitude", "longitude", "well_depth_m", "frl_m", "live_cap_bcm"):
        assert str(empty[col].dtype) == "float64"
    for col in ("dataset", "station_code", "basin", "sub_basin"):
        assert str(empty[col].dtype) == "object"

    local_parquet = _write_catalog_parquet(tmp_path / "fixture_catalog.parquet")
    cache_dir = tmp_path / "local_cache"

    cat_path = StationCatalog(cache_dir=cache_dir, catalog_url=local_parquet)
    df_local = cat_path.load(offline=True)
    assert list(df_local.columns) == CATALOG_COLUMNS
    assert len(df_local) == 9
    assert not cat_path.parquet_path.exists()

    cat_uri = StationCatalog(cache_dir=cache_dir, catalog_url=local_parquet.as_uri())
    df_uri = cat_uri.load(offline=True)
    assert len(df_uri) == 9
    assert not cat_uri.parquet_path.exists()

    missing = StationCatalog(cache_dir=cache_dir, catalog_url=tmp_path / "does_not_exist.parquet")
    with pytest.raises(DataNotAvailableError, match="not found"):
        missing.load()


def test_station_catalog_http_cache_ttl_refresh_and_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src_parquet = _write_catalog_parquet(tmp_path / "remote_src.parquet")
    raw_bytes = src_parquet.read_bytes()
    cache_dir = tmp_path / "http_cache"
    remote_url = "https://example.org/releases/station_catalog.parquet"
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_get(url: str, **kwargs: Any) -> FakeResponse:
        calls.append((url, kwargs))
        return FakeResponse(
            content=raw_bytes,
            status_code=200,
            headers={"ETag": '"v1"', "Last-Modified": "Mon, 01 Jan 2026 00:00:00 GMT"},
        )

    monkeypatch.setattr(requests, "get", fake_get)

    catalog = StationCatalog(cache_dir=cache_dir, catalog_url=remote_url, ttl_hours=24.0)
    with pytest.raises(DataNotAvailableError, match="offline=True"):
        catalog.load(offline=True)

    df1 = catalog.load(proxies={"http": "http://proxy:8080", "https": "http://proxy:8080"})
    assert len(df1) == 9
    assert len(calls) == 1
    assert calls[0][0] == remote_url
    assert calls[0][1]["proxies"]["https"] == "http://proxy:8080"
    assert catalog.parquet_path == cache_dir / "catalog" / "station_catalog.parquet"
    assert catalog.parquet_path.is_file()
    assert catalog.meta_path.is_file()
    meta = json.loads(catalog.meta_path.read_text(encoding="utf-8"))
    assert meta["url"] == remote_url
    assert meta["etag"] == '"v1"'

    df_fresh = catalog.load()
    assert len(df_fresh) == 9
    assert len(calls) == 1

    df_offline = catalog.load(offline=True)
    assert len(df_offline) == 9
    assert len(calls) == 1

    df_refreshed = catalog.load(refresh=True)
    assert len(df_refreshed) == 9
    assert len(calls) == 2

    meta["fetched_at"] = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
    catalog.meta_path.write_text(json.dumps(meta), encoding="utf-8")
    df_stale_refetch = catalog.load()
    assert len(df_stale_refetch) == 9
    assert len(calls) == 3

    def fake_error(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(content=b"", status_code=404)

    monkeypatch.setattr(requests, "get", fake_error)
    with pytest.raises(DataNotAvailableError, match="HTTP 404"):
        catalog.load(refresh=True)

    def fake_exc(url: str, **kwargs: Any) -> FakeResponse:
        raise requests.ConnectionError("connection reset")

    monkeypatch.setattr(requests, "get", fake_exc)
    with pytest.raises(DataNotAvailableError, match="Failed to download"):
        catalog.load(refresh=True)


def test_station_catalog_url_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert StationCatalog().catalog_url == DEFAULT_CATALOG_URL

    env_path = str(tmp_path / "env_cat.parquet")
    cfg_path = str(tmp_path / "cfg_cat.parquet")
    arg_path = str(tmp_path / "arg_cat.parquet")

    monkeypatch.setenv("WRIS_CATALOG_URL", env_path)
    assert StationCatalog().catalog_url == env_path

    wrislib.configure(catalog_url=cfg_path)
    assert StationCatalog().catalog_url == cfg_path
    assert StationCatalog(catalog_url=arg_path).catalog_url == arg_path


def test_station_catalog_query_filters(tmp_path: Path) -> None:
    parquet_path = _write_catalog_parquet(tmp_path / "query_catalog.parquet")
    catalog = StationCatalog(catalog_url=parquet_path)

    gw_only = catalog.query(dataset="gw")
    assert len(gw_only) == 8
    assert set(gw_only["dataset"]) == {"groundwater"}

    ops_only = catalog.query(dataset="reservoir_operations")
    assert list(ops_only["station_code"]) == ["FFS_KRS_1"]

    burdwan = catalog.query(dataset="groundwater", district="Burdwan")
    assert list(burdwan["station_code"]) == ["GW_BURD_1"]

    amravati = catalog.query(dataset="groundwater", state="Maharashtra", district="Amravati")
    assert sorted(amravati["station_code"].tolist()) == ["GW_AMAR_2", "GW_AMR_1"]

    kaveri = catalog.query(dataset="groundwater", basin="Kaveri")
    assert sorted(kaveri["station_code"].tolist()) == [
        "GW_ERO_MID_1",
        "GW_KOD_UPPER_1",
        "GW_KOD_UPPER_2",
        "GW_MYS_UPPER_1",
    ]

    cauvery_upper = catalog.query(dataset="groundwater", basin="Kaveri", sub_basin="Cauvery Upper")
    assert sorted(cauvery_upper["station_code"].tolist()) == [
        "GW_KOD_UPPER_1",
        "GW_KOD_UPPER_2",
        "GW_MYS_UPPER_1",
    ]

    with pytest.raises(LocationNotFoundError):
        catalog.query(dataset="groundwater", basin="Cauvery", sub_basin="Wardha")

    cgwb_upper = catalog.query(
        dataset="groundwater",
        sub_basin="Cauvery Upper",
        agency="cgwb",
    )
    assert sorted(cgwb_upper["station_code"].tolist()) == ["GW_KOD_UPPER_1", "GW_MYS_UPPER_1"]

    manual_upper = catalog.query(
        dataset="groundwater",
        sub_basin="Cauvery Upper",
        agency="all",
        mode="manual",
    )
    assert list(manual_upper["station_code"]) == ["GW_KOD_UPPER_2"]

    searched = catalog.query(dataset="groundwater", search="madikeri")
    assert list(searched["station_code"]) == ["GW_KOD_UPPER_1"]

    near_df = catalog.query(dataset="groundwater", near=(12.4208, 75.7397, 30.0))
    assert list(near_df["station_code"]) == [
        "GW_KOD_UPPER_1",
        "GW_KOD_WEST_OUT",
        "GW_KOD_UPPER_2",
    ]
    assert near_df["distance_km"].is_monotonic_increasing
    assert near_df.loc[0, "distance_km"] == pytest.approx(0.0, abs=1e-6)

    bbox_df = catalog.query(dataset="groundwater", bbox=(75.6, 12.35, 76.1, 12.50))
    assert sorted(bbox_df["station_code"].tolist()) == ["GW_KOD_UPPER_1", "GW_KOD_UPPER_2"]


def test_groundwater_sub_basin_routing_clips_watershed_divide_and_caches(
    tmp_path: Path,
) -> None:
    parquet_path = _write_catalog_parquet(tmp_path / "gw_routing_catalog.parquet")
    cache_dir = tmp_path / "gw_routing_cache"

    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        district = params["districtName"]
        agency = params["agencyName"]
        if district == "Kodagu" and agency == "CGWB":
            return [
                _gw_row(
                    station_code="GW_KOD_UPPER_1",
                    state="Karnataka",
                    district="Kodagu",
                    agency="CGWB",
                    data_value=-4.2,
                    lat=12.4208,
                    lon=75.7397,
                ),
                _gw_row(
                    station_code="GW_KOD_WEST_OUT",
                    state="Karnataka",
                    district="Kodagu",
                    agency="CGWB",
                    data_value=-7.9,
                    lat=12.3900,
                    lon=75.5300,
                ),
            ]
        if district == "Kodagu" and agency == "Karnataka GW":
            return [
                _gw_row(
                    station_code="GW_KOD_UPPER_2",
                    state="Karnataka",
                    district="Kodagu",
                    agency="Karnataka GW",
                    data_value=6.1,
                    mode="Manual",
                    lat=12.4600,
                    lon=75.9600,
                ),
            ]
        if district == "Mysore" and agency == "CGWB":
            return [
                _gw_row(
                    station_code="GW_MYS_UPPER_1",
                    state="Karnataka",
                    district="Mysore",
                    agency="CGWB",
                    data_value=-5.5,
                    lat=12.3100,
                    lon=76.6500,
                ),
                _gw_row(
                    station_code="GW_MYS_UNRELATED",
                    state="Karnataka",
                    district="Mysore",
                    agency="CGWB",
                    data_value=-9.1,
                    lat=12.1000,
                    lon=76.9000,
                ),
            ]
        raise AssertionError(f"Unexpected district/agency call: {district!r}/{agency!r}")

    client = FakeWrisClient(dataset_handler=dataset_handler)
    df = wrislib.groundwater(
        sub_basin="Cauvery Upper",
        start="2024-01-01",
        end="2024-01-15",
        cache_dir=cache_dir,
        catalog_url=parquet_path,
        progress=False,
        client=client,
    )

    fetched_pairs = [(call[1]["stateName"], call[1]["districtName"], call[1]["agencyName"]) for call in client.dataset_calls]
    assert fetched_pairs == [
        ("Karnataka", "Kodagu", "CGWB"),
        ("Karnataka", "Mysore", "CGWB"),
    ]
    assert sorted(df["station_code"].tolist()) == ["GW_KOD_UPPER_1", "GW_MYS_UPPER_1"]
    assert "GW_KOD_WEST_OUT" not in set(df["station_code"])
    assert "GW_MYS_UNRELATED" not in set(df["station_code"])
    assert list(df.columns) == [*GROUNDWATER_COLUMNS, "basin", "sub_basin"]
    assert set(df["sub_basin"]) == {"Cauvery Upper"}
    assert df.attrs["catalog_stations_matched"] == 2
    assert df.attrs["chunks_fetched"] == 2
    assert df.attrs["chunks_cached"] == 0

    df_all_agencies = wrislib.groundwater(
        sub_basin="Cauvery Upper",
        agency="all",
        start="2024-01-01",
        end="2024-01-15",
        cache_dir=cache_dir,
        catalog_url=parquet_path,
        progress=False,
        client=client,
    )
    assert len(client.master_calls) == 0
    assert len(client.dataset_calls) == 3
    assert client.dataset_calls[2][1]["districtName"] == "Kodagu"
    assert client.dataset_calls[2][1]["agencyName"] == "Karnataka GW"
    assert sorted(df_all_agencies["station_code"].tolist()) == [
        "GW_KOD_UPPER_1",
        "GW_KOD_UPPER_2",
        "GW_MYS_UPPER_1",
    ]
    assert df_all_agencies.attrs["chunks_cached"] == 2
    assert df_all_agencies.attrs["chunks_fetched"] == 1

    df_district_cached = wrislib.groundwater(
        state="Karnataka",
        district="Mysore",
        start="2024-01-01",
        end="2024-01-15",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
    )
    assert sorted(df_district_cached["station_code"].tolist()) == [
        "GW_MYS_UNRELATED",
        "GW_MYS_UPPER_1",
    ]
    assert df_district_cached.attrs["chunks_cached"] == 1
    assert df_district_cached.attrs["chunks_fetched"] == 0

    df_sub_basin_offline = wrislib.groundwater(
        sub_basin="Cauvery Upper",
        start="2024-01-01",
        end="2024-01-15",
        cache_dir=cache_dir,
        catalog_url=parquet_path,
        offline=True,
        progress=False,
    )
    assert sorted(df_sub_basin_offline["station_code"].tolist()) == [
        "GW_KOD_UPPER_1",
        "GW_MYS_UPPER_1",
    ]
    assert df_sub_basin_offline.attrs["chunks_cached"] == 2
    assert df_sub_basin_offline.attrs["chunks_fetched"] == 0


def test_groundwater_near_bbox_empty_and_streaming_parquet(tmp_path: Path) -> None:
    parquet_path = _write_catalog_parquet(tmp_path / "spatial_catalog.parquet")
    cache_dir = tmp_path / "spatial_cache"

    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        if params["districtName"] == "Kodagu":
            return [
                _gw_row(
                    station_code="GW_KOD_UPPER_1",
                    state="Karnataka",
                    district="Kodagu",
                    data_value=-3.4,
                    lat=12.4208,
                    lon=75.7397,
                ),
                _gw_row(
                    station_code="GW_KOD_WEST_OUT",
                    state="Karnataka",
                    district="Kodagu",
                    data_value=-8.2,
                    lat=12.3900,
                    lon=75.5300,
                ),
            ]
        return []

    client = FakeWrisClient(dataset_handler=dataset_handler)
    near_out = tmp_path / "exports" / "near_gw.parquet"

    df_near = wrislib.groundwater(
        near=(12.4208, 75.7397, 10.0),
        start="2024-01-01",
        end="2024-01-10",
        cache_dir=cache_dir,
        catalog_url=parquet_path,
        progress=False,
        out=near_out,
        client=client,
    )
    assert list(df_near["station_code"]) == ["GW_KOD_UPPER_1"]
    assert list(df_near.columns) == [*GROUNDWATER_COLUMNS, "basin", "sub_basin", "distance_km"]
    assert df_near.loc[0, "distance_km"] == pytest.approx(0.0, abs=1e-6)
    assert df_near.loc[0, "basin"] == "Cauvery"
    assert df_near.loc[0, "sub_basin"] == "Cauvery Upper"
    assert near_out.is_file()
    written_near = pd.read_parquet(near_out)
    assert list(written_near.columns) == [*GROUNDWATER_COLUMNS, "basin", "sub_basin", "distance_km"]
    assert list(written_near["station_code"]) == ["GW_KOD_UPPER_1"]

    bbox_out = tmp_path / "exports" / "bbox_gw.parquet"
    df_bbox = wrislib.groundwater(
        bbox=(75.6, 12.35, 76.1, 12.50),
        start="2024-01-01",
        end="2024-01-10",
        cache_dir=cache_dir,
        catalog_url=parquet_path,
        offline=True,
        progress=False,
        out=bbox_out,
    )
    assert list(df_bbox["station_code"]) == ["GW_KOD_UPPER_1"]
    assert list(df_bbox.columns) == [*GROUNDWATER_COLUMNS, "basin", "sub_basin"]
    written_bbox = pd.read_parquet(bbox_out)
    assert list(written_bbox.columns) == [*GROUNDWATER_COLUMNS, "basin", "sub_basin"]

    empty_out = tmp_path / "exports" / "empty_sub_basin.parquet"
    empty_client = FakeWrisClient(dataset_handler=lambda path, params: [])
    df_empty_obs = wrislib.groundwater(
        sub_basin="Cauvery Middle",
        start="2024-01-01",
        end="2024-01-10",
        cache=False,
        catalog_url=parquet_path,
        progress=False,
        out=empty_out,
        client=empty_client,
    )
    assert df_empty_obs.empty
    assert list(df_empty_obs.columns) == [*GROUNDWATER_COLUMNS, "basin", "sub_basin"]
    assert list(pd.read_parquet(empty_out).columns) == [*GROUNDWATER_COLUMNS, "basin", "sub_basin"]

    with pytest.raises(DataNotAvailableError, match="No groundwater stations matched"):
        wrislib.groundwater(
            basin="Brahmaputra",
            start="2024-01-01",
            end="2024-01-10",
            catalog_url=parquet_path,
            progress=False,
            client=client,
        )


def test_stations_catalog_lookup_by_basin_and_near_without_start(tmp_path: Path) -> None:
    parquet_path = _write_catalog_parquet(tmp_path / "stations_catalog.parquet")

    cauvery_st = wrislib.stations(
        "groundwater",
        basin="Cauvery",
        catalog_url=parquet_path,
    )
    assert sorted(cauvery_st["station_code"].tolist()) == [
        "GW_ERO_MID_1",
        "GW_KOD_UPPER_1",
        "GW_KOD_UPPER_2",
        "GW_MYS_UPPER_1",
    ]
    for col in ("latitude", "longitude", "basin", "sub_basin", "well_type", "well_depth_m", "aquifer_type"):
        assert col in cauvery_st.columns

    near_st = wrislib.stations(
        "groundwater",
        near=(12.4208, 75.7397, 30.0),
        catalog_url=parquet_path,
    )
    assert list(near_st["station_code"]) == [
        "GW_KOD_UPPER_1",
        "GW_KOD_WEST_OUT",
        "GW_KOD_UPPER_2",
    ]
    assert "distance_km" in near_st.columns
    assert near_st["distance_km"].is_monotonic_increasing

    searched_st = wrislib.stations(
        "groundwater",
        sub_basin="Cauvery Upper",
        search="kushalnagar",
        catalog_url=parquet_path,
    )
    assert list(searched_st["station_code"]) == ["GW_KOD_UPPER_2"]

    mysuru_st = wrislib.stations(
        "groundwater",
        district="Mysuru",
        catalog_url=parquet_path,
    )
    assert list(mysuru_st["station_code"]) == ["GW_MYS_UPPER_1"]

    all_gw = wrislib.stations("groundwater", catalog_url=parquet_path)
    assert len(all_gw) == 8

    with pytest.raises(LocationNotFoundError):
        wrislib.stations("groundwater", state="NonexistentState", catalog_url=parquet_path)


def test_default_catalog_url_uses_unified_release_base_and_cache_false_refreshes_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert DEFAULT_CATALOG_URL == (
        f"{DEFAULT_DATA_RELEASE_BASE_URL}/station_catalog.parquet"
    )

    parquet_path = _write_catalog_parquet(tmp_path / "remote_catalog.parquet")
    parquet_bytes = parquet_path.read_bytes()
    remote_url = "https://example.invalid/station_catalog.parquet"
    download_calls: list[str] = []

    def fake_get(url: str, **kwargs: Any) -> FakeResponse:
        download_calls.append(url)
        return FakeResponse(content=parquet_bytes, status_code=200)

    monkeypatch.setattr(requests, "get", fake_get)

    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        if params.get("districtName") == "Kodagu":
            return [
                _gw_row(
                    station_code="GW_KOD_UPPER_1",
                    district="Kodagu",
                    state="Karnataka",
                    data_time="2024-01-05T06:00:00",
                    data_value=-6.0,
                ),
            ]
        return []

    client = FakeWrisClient(dataset_handler=dataset_handler)
    cache_dir = tmp_path / "gw_refresh_cache"

    wrislib.groundwater(
        basin="Cauvery",
        sub_basin="Cauvery Upper",
        start="2024-01-01",
        end="2024-01-10",
        cache=True,
        cache_dir=cache_dir,
        catalog_url=remote_url,
        progress=False,
        client=client,
    )
    assert len(download_calls) == 1

    wrislib.groundwater(
        basin="Cauvery",
        sub_basin="Cauvery Upper",
        start="2024-01-01",
        end="2024-01-10",
        cache=True,
        cache_dir=cache_dir,
        catalog_url=remote_url,
        progress=False,
        client=client,
    )
    assert len(download_calls) == 1

    wrislib.groundwater(
        basin="Cauvery",
        sub_basin="Cauvery Upper",
        start="2024-01-01",
        end="2024-01-10",
        cache=False,
        cache_dir=cache_dir,
        catalog_url=remote_url,
        progress=False,
        client=client,
    )
    assert len(download_calls) == 2


@pytest.mark.parametrize("invalid", ["html", "truncated", "empty", "wrong_schema", "no_pair"])
def test_invalid_catalog_refresh_preserves_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid: str,
) -> None:
    frame = _sample_catalog_df()
    good = frame.to_parquet(index=False)
    bad = {
        "html": b"<html>Service unavailable</html>",
        "truncated": good[:-12],
        "empty": frame.iloc[:0].to_parquet(index=False),
        "wrong_schema": frame.drop(columns="station_code").to_parquet(index=False),
        "no_pair": pd.DataFrame({
            "dataset": ["groundwater", None], "station_code": [" ", "X"],
        }).to_parquet(index=False),
    }[invalid]
    catalog = StationCatalog(cache_dir=tmp_path, catalog_url="https://example.org/catalog")
    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeResponse(good))
    original = catalog.load()
    metadata = catalog.meta_path.read_bytes()
    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeResponse(bad))
    with pytest.raises(DataNotAvailableError, match="Invalid station catalog"):
        catalog.load(refresh=True)
    assert catalog.parquet_path.read_bytes() == good
    assert catalog.meta_path.read_bytes() == metadata
    pd.testing.assert_frame_equal(catalog.load(offline=True), original)


def test_offline_catalog_cannot_silently_switch_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = _sample_catalog_df().to_parquet(index=False)
    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeResponse(data))
    catalog = StationCatalog(cache_dir=tmp_path, catalog_url="https://example.org/one")
    original = catalog.load()
    other = StationCatalog(cache_dir=tmp_path, catalog_url="https://example.org/two")
    with pytest.raises(DataNotAvailableError, match="different source"):
        other.load(offline=True)
    pd.testing.assert_frame_equal(catalog.load(offline=True), original)


@pytest.mark.parametrize("dates", [{"start": 2099}, {"end": 2010}, {"start": 2015, "end": 2020}])
def test_station_dates_warn_without_changing_list(tmp_path: Path, dates: dict[str, int]) -> None:
    catalog = _write_catalog_parquet(tmp_path / "local.parquet")
    point = (12.4208, 75.7397, 30.0)
    expected = wrislib.stations(near=point, catalog_url=catalog)
    with pytest.warns(UserWarning, match="ignore start and end") as notices:
        result = wrislib.stations(near=point, catalog_url=catalog, **dates)
    assert len(notices) == 1
    pd.testing.assert_frame_equal(result, expected)


def test_empty_nearby_lookup_explains_coordinate_order_and_default(tmp_path: Path) -> None:
    catalog = _write_catalog_parquet(tmp_path / "local.parquet")
    for agency in ["CGWB", "all"]:
        with pytest.raises(DataNotAvailableError, match="latitude, longitude, radius_km") as error:
            wrislib.groundwater(
                near=(75.7397, 12.4208, 30.0), agency=agency,
                start=2024, end=2024, catalog_url=catalog, offline=True,
            )
        assert ("Try agency='all'" in str(error.value)) == (agency == "CGWB")


def test_station_catalog_honors_verify_ssl_and_session_verify(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_bytes = _sample_catalog_df().to_parquet(index=False)
    remote_url = "https://example.org/releases/station_catalog.parquet"
    ca_bundle = tmp_path / "corp-ca.pem"
    session_ca = tmp_path / "session-ca.pem"
    verify_calls: list[Any] = []

    def fake_get(url: str, **kwargs: Any) -> FakeResponse:
        verify_calls.append(kwargs.get("verify"))
        return FakeResponse(content=raw_bytes, status_code=200)

    monkeypatch.setattr(requests, "get", fake_get)
    catalog = StationCatalog(cache_dir=tmp_path / "tls_cache", catalog_url=remote_url)

    wrislib.configure(verify_ssl=ca_bundle)
    catalog.load(refresh=True)
    assert verify_calls[-1] == str(ca_bundle)

    wrislib.configure(verify_ssl=False)
    catalog.load(refresh=True)
    assert verify_calls[-1] is False

    wrislib.reset_config()
    session_verify_calls: list[Any] = []
    with requests.Session() as session:
        session.verify = str(session_ca)

        def fake_session_get(url: str, **kwargs: Any) -> FakeResponse:
            session_verify_calls.append(kwargs.get("verify"))
            return FakeResponse(content=raw_bytes, status_code=200)

        monkeypatch.setattr(session, "get", fake_session_get)
        catalog.load(refresh=True, session=session)
        assert session_verify_calls[-1] == str(session_ca)

        wrislib.configure(verify_ssl=False)
        catalog.load(refresh=True, session=session)
        assert session_verify_calls[-1] is False

    wrislib.reset_config()

    def fake_ssl_error(url: str, **kwargs: Any) -> FakeResponse:
        raise requests.exceptions.SSLError("certificate verify failed")

    monkeypatch.setattr(requests, "get", fake_ssl_error)
    with pytest.raises(DataNotAvailableError, match="Failed to download") as caught:
        catalog.load(refresh=True)
    assert isinstance(caught.value.__cause__, requests.exceptions.SSLError)
