from __future__ import annotations

import importlib.util
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from wrislib.core.catalog import CATALOG_COLUMNS, StationCatalog
from wrislib.exceptions import ApiError, GeoBlockError

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "build_station_catalog.py"


def _load_builder_module() -> Any:
    spec = importlib.util.spec_from_file_location("build_station_catalog", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


builder = _load_builder_module()


class FakeJsonResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        return self._payload


class FakeGeoSession:
    def __init__(self, responses: list[FakeJsonResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get(self, url: str, **kwargs: Any) -> FakeJsonResponse:
        self.calls.append((url, dict(kwargs.get("params") or {})))
        if not self._responses:
            raise AssertionError("Unexpected HTTP GET call")
        return self._responses.pop(0)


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


def _rect_polygon(min_lon: float, min_lat: float, max_lon: float, max_lat: float) -> dict[str, Any]:
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [min_lon, min_lat],
                [max_lon, min_lat],
                [max_lon, max_lat],
                [min_lon, max_lat],
                [min_lon, min_lat],
            ]
        ],
    }


def _synthetic_sub_basin_features() -> list[dict[str, Any]]:
    return [
        {
            "type": "Feature",
            "properties": {
                "bacode": "05",
                "ba_name": "Cauvery Basin",
                "sub_basin": "Cauvery Upper",
            },
            "geometry": _rect_polygon(75.0, 12.0, 76.5, 13.0),
        },
        {
            "type": "Feature",
            "properties": {
                "bacode": None,
                "ba_name": "Brahamaputra",
                "sub_basin": "Brahmaputra Upper",
            },
            "geometry": {
                "type": "MultiPolygon",
                "coordinates": [
                    [
                        [
                            [93.0, 26.5],
                            [95.0, 26.5],
                            [95.0, 28.0],
                            [93.0, 28.0],
                            [93.0, 26.5],
                        ]
                    ]
                ],
            },
        },
    ]


def _gw_observation(
    *,
    station_code: str,
    state: str,
    district: str,
    agency: str = "CGWB",
    lat: float | None = 12.42,
    lon: float | None = 75.74,
    data_time: str = "2024-01-15T00:00:00",
    mode: str = "Telemetric",
) -> dict[str, Any]:
    return {
        "stationCode": station_code,
        "stationName": f"Well {station_code}",
        "dataTime": data_time,
        "dataValue": -6.5,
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
        "wellDepth": 55.0,
        "wellAquiferType": "Unconfined",
        "stationStatus": "Active",
    }


@pytest.mark.parametrize("use_shapely", [True, False])
def test_assign_basins_to_points_covers_all_cases(
    monkeypatch: pytest.MonkeyPatch,
    use_shapely: bool,
) -> None:
    if not use_shapely:
        monkeypatch.setattr(builder, "_HAS_SHAPELY", False)

    features = _synthetic_sub_basin_features()
    points = pd.DataFrame(
        [
            {
                "station_code": "S_CAUVERY",
                "latitude": 12.42,
                "longitude": 75.74,
                "basin": None,
                "sub_basin": None,
            },
            {
                "station_code": "S_BRAHMA",
                "latitude": 27.20,
                "longitude": 94.10,
                "basin": None,
                "sub_basin": None,
            },
            {
                "station_code": "S_COASTAL_NEAR",
                "latitude": 12.50,
                "longitude": 74.97,
                "basin": None,
                "sub_basin": None,
            },
            {
                "station_code": "S_COASTAL_FAR",
                "latitude": 12.50,
                "longitude": 74.80,
                "basin": None,
                "sub_basin": None,
            },
            {
                "station_code": "S_PRESERVE_BOTH",
                "latitude": 12.42,
                "longitude": 75.74,
                "basin": "Krishna",
                "sub_basin": "Krishna Upper",
            },
            {
                "station_code": "S_PRESERVE_BASIN_ONLY",
                "latitude": 12.42,
                "longitude": 75.74,
                "basin": "Custom Basin",
                "sub_basin": None,
            },
            {
                "station_code": "S_NULL_COORDS",
                "latitude": np.nan,
                "longitude": np.nan,
                "basin": None,
                "sub_basin": None,
            },
        ]
    )

    result = builder.assign_basins_to_points(
        points,
        features,
        coastal_tolerance_deg=0.05,
    )
    by_code = result.set_index("station_code")

    assert by_code.loc["S_CAUVERY", "basin"] == "Cauvery"
    assert by_code.loc["S_CAUVERY", "sub_basin"] == "Cauvery Upper"

    assert by_code.loc["S_BRAHMA", "basin"] == "Brahmaputra"
    assert by_code.loc["S_BRAHMA", "sub_basin"] == "Brahmaputra Upper"

    assert by_code.loc["S_COASTAL_NEAR", "basin"] == "Cauvery"
    assert by_code.loc["S_COASTAL_NEAR", "sub_basin"] == "Cauvery Upper"

    assert pd.isna(by_code.loc["S_COASTAL_FAR", "basin"])
    assert pd.isna(by_code.loc["S_COASTAL_FAR", "sub_basin"])

    assert by_code.loc["S_PRESERVE_BOTH", "basin"] == "Krishna"
    assert by_code.loc["S_PRESERVE_BOTH", "sub_basin"] == "Krishna Upper"

    assert by_code.loc["S_PRESERVE_BASIN_ONLY", "basin"] == "Custom Basin"
    assert by_code.loc["S_PRESERVE_BASIN_ONLY", "sub_basin"] == "Cauvery Upper"

    assert pd.isna(by_code.loc["S_NULL_COORDS", "basin"])
    assert pd.isna(by_code.loc["S_NULL_COORDS", "sub_basin"])


def test_fetch_sub_basin_polygons_pagination_retries_and_cache(tmp_path: Path) -> None:
    features = _synthetic_sub_basin_features()
    cache_file = tmp_path / "sub_basins.geojson"
    sleeps: list[float] = []

    session = FakeGeoSession(
        [
            FakeJsonResponse({}, status_code=503),
            FakeJsonResponse(
                {
                    "type": "FeatureCollection",
                    "exceededTransferLimit": True,
                    "features": [features[0]],
                },
                status_code=200,
            ),
            FakeJsonResponse(
                {
                    "type": "FeatureCollection",
                    "exceededTransferLimit": False,
                    "features": [features[1]],
                },
                status_code=200,
            ),
        ]
    )

    fetched = builder.fetch_sub_basin_polygons(
        cache_path=cache_file,
        max_allowable_offset=0.002,
        max_retries=3,
        session=session,
        sleep_fn=sleeps.append,
    )

    assert len(fetched) == 2
    assert len(session.calls) == 3
    assert len(sleeps) == 1
    assert "resultOffset" not in session.calls[1][1]
    assert session.calls[2][1]["resultOffset"] == "1"
    assert cache_file.is_file()

    empty_session = FakeGeoSession([])
    cached = builder.fetch_sub_basin_polygons(
        cache_path=cache_file,
        session=empty_session,
    )
    assert len(cached) == 2
    assert len(empty_session.calls) == 0


def test_reservoir_catalog_rows_schema_and_counts() -> None:
    df = builder.reservoir_catalog_rows()
    assert list(df.columns) == CATALOG_COLUMNS
    assert len(df) == 323

    counts = df["dataset"].value_counts().to_dict()
    assert counts["reservoir"] == 178
    assert counts["reservoir_operations"] == 145

    res_rows = df.loc[df["dataset"] == "reservoir"]
    ffs_rows = df.loc[df["dataset"] == "reservoir_operations"]

    assert (res_rows["agency"] == "CWC").all()
    assert (ffs_rows["agency"] == "CWC").all()
    assert (res_rows["station_code"] == res_rows["reservoir_id"]).all()
    assert (ffs_rows["station_code"] == ffs_rows["ffs_station_code"]).all()
    assert ffs_rows["sub_basin"].isna().all()
    assert ffs_rows["live_cap_bcm"].isna().all()

    for col in ("latitude", "longitude", "well_depth_m", "frl_m", "live_cap_bcm"):
        assert df[col].dtype == "float64"


def test_harvest_groundwater_stations_checkpoints_and_resume(tmp_path: Path) -> None:
    ckpt_dir = tmp_path / "gw_checkpoints"

    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        assert path == "/Dataset/Ground Water Level"
        if params.get("page") != "0":
            return []
        district = params["districtName"]
        if district == "Kodagu":
            return [
                _gw_observation(
                    station_code="GW_KOD_01",
                    state="Karnataka",
                    district="Kodagu",
                    lat=12.42,
                    lon=75.74,
                    data_time="2024-01-10T00:00:00",
                ),
                _gw_observation(
                    station_code="GW_KOD_01",
                    state="Karnataka",
                    district="Kodagu",
                    lat=12.42,
                    lon=75.74,
                    data_time="2024-02-10T00:00:00",
                ),
                _gw_observation(
                    station_code="GW_KOD_02",
                    state="Karnataka",
                    district="Kodagu",
                    lat=12.45,
                    lon=75.80,
                    mode="Manual",
                ),
            ]
        return []

    first_client = FakeWrisClient(dataset_handler=dataset_handler)
    first_df = builder.harvest_groundwater_stations(
        states="Karnataka",
        districts=["Kodagu", "Hassan"],
        agencies=("CGWB",),
        start="2024-01-01",
        end="2024-12-31",
        checkpoint_dir=ckpt_dir,
        client=first_client,
    )

    assert len(first_client.dataset_calls) == 7
    assert list(first_df.columns) == CATALOG_COLUMNS
    assert len(first_df) == 2
    assert set(first_df["station_code"]) == {"GW_KOD_01", "GW_KOD_02"}
    assert (first_df["dataset"] == "groundwater").all()
    assert (ckpt_dir / "karnataka__kodagu__cgwb.parquet").is_file()
    assert (ckpt_dir / "karnataka__coorg__cgwb.parquet").is_file()
    assert (ckpt_dir / "karnataka__hassan__cgwb.parquet").is_file()

    second_client = FakeWrisClient(dataset_handler=dataset_handler)
    second_df = builder.harvest_groundwater_stations(
        states="Karnataka",
        districts=["Kodagu", "Hassan"],
        agencies=("CGWB",),
        start="2024-01-01",
        end="2024-12-31",
        checkpoint_dir=ckpt_dir,
        client=second_client,
    )

    assert len(second_client.dataset_calls) == 0
    assert len(second_client.master_calls) == 0
    pd.testing.assert_frame_equal(first_df, second_df)


def test_harvest_groundwater_stations_all_agencies_discovery_and_resume(
    tmp_path: Path,
) -> None:
    ckpt_dir = tmp_path / "gw_all_ckpt"

    def master_handler(path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        assert path == "/masterAgency/AgencyListInAnyCase"
        assert body["datasetcode"] == "GWATERLVL"
        return [
            {"agencyid": 1, "agencyname": "CGWB"},
            {"agencyid": 2, "agencyname": "Karnataka GW"},
        ]

    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        if params.get("page") != "0":
            return []
        ag = params["agencyName"]
        code = "GW_CGWB_1" if ag == "CGWB" else "GW_STATE_1"
        return [
            _gw_observation(
                station_code=code,
                state="Karnataka",
                district="Kodagu",
                agency=ag,
                lat=12.42,
                lon=75.74,
            )
        ]

    client1 = FakeWrisClient(dataset_handler=dataset_handler, master_handler=master_handler)
    df1 = builder.harvest_groundwater_stations(
        states="Karnataka",
        districts=["Kodagu"],
        agencies=("all",),
        start="2024-01-01",
        end="2024-12-31",
        checkpoint_dir=ckpt_dir,
        client=client1,
    )

    assert len(client1.master_calls) >= 2
    assert len(client1.dataset_calls) == 4
    assert set(df1["agency"]) == {"CGWB", "Karnataka GW"}
    assert (ckpt_dir / "karnataka__kodagu__agencies.json").is_file()
    assert (ckpt_dir / "karnataka__coorg__agencies.json").is_file()

    client2 = FakeWrisClient(dataset_handler=dataset_handler, master_handler=master_handler)
    df2 = builder.harvest_groundwater_stations(
        states="Karnataka",
        districts=["Kodagu"],
        agencies=("all",),
        start="2024-01-01",
        end="2024-12-31",
        checkpoint_dir=ckpt_dir,
        client=client2,
    )

    assert len(client2.master_calls) == 0
    assert len(client2.dataset_calls) == 0
    pd.testing.assert_frame_equal(df1, df2)


def test_build_catalog_frame_write_parquet_and_station_catalog_roundtrip(
    tmp_path: Path,
) -> None:
    features = _synthetic_sub_basin_features()
    gw_df = pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "GW_DUP_1",
                "station_name": "Madikeri PZ",
                "agency": "CGWB",
                "state": "Karnataka",
                "district": "Kodagu",
                "basin": None,
                "sub_basin": None,
                "latitude": np.nan,
                "longitude": np.nan,
                "mode": "Telemetric",
            },
            {
                "dataset": "groundwater",
                "station_code": "GW_DUP_1",
                "station_name": "Madikeri PZ",
                "agency": "CGWB",
                "state": "Karnataka",
                "district": "Kodagu",
                "basin": None,
                "sub_basin": None,
                "latitude": 12.42,
                "longitude": 75.74,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 45.0,
                "aquifer_type": "Hard Rock",
                "station_status": "Active",
            },
            {
                "dataset": "groundwater",
                "station_code": "GW_ASSAM_1",
                "station_name": "Dibrugarh DW",
                "agency": "CGWB",
                "state": "Assam",
                "district": "Dibrugarh",
                "basin": None,
                "sub_basin": None,
                "latitude": 27.20,
                "longitude": 94.10,
                "mode": "Manual",
            },
        ]
    )

    catalog_df = builder.build_catalog_frame(
        gw_df,
        polygon_features=features,
    )
    assert list(catalog_df.columns) == CATALOG_COLUMNS
    assert len(catalog_df) == 2 + 178 + 145

    dup_rows = catalog_df.loc[catalog_df["station_code"] == "GW_DUP_1"]
    assert len(dup_rows) == 1
    assert dup_rows.iloc[0]["latitude"] == pytest.approx(12.42)
    assert dup_rows.iloc[0]["basin"] == "Cauvery"
    assert dup_rows.iloc[0]["sub_basin"] == "Cauvery Upper"

    out_path = tmp_path / "station_catalog.parquet"
    written = builder.write_catalog_parquet(catalog_df, out_path)
    assert written == out_path
    assert out_path.is_file()

    catalog = StationCatalog(catalog_url=out_path)
    loaded = catalog.load()
    assert list(loaded.columns) == CATALOG_COLUMNS
    assert len(loaded) == len(catalog_df)

    cauvery_upper_gw = catalog.query(dataset="groundwater", sub_basin="Cauvery Upper")
    assert len(cauvery_upper_gw) == 1
    assert cauvery_upper_gw.iloc[0]["station_code"] == "GW_DUP_1"
    assert cauvery_upper_gw.iloc[0]["basin"] == "Cauvery"
    assert cauvery_upper_gw.iloc[0]["sub_basin"] == "Cauvery Upper"

    brahma_gw = catalog.query(dataset="groundwater", basin="Brahmaputra")
    assert len(brahma_gw) == 1
    assert brahma_gw.iloc[0]["station_code"] == "GW_ASSAM_1"


def test_cli_skip_groundwater_and_skip_polygons_offline(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out_path = tmp_path / "cli_catalog.parquet"
    rc = builder.main(["--out", str(out_path), "--skip-groundwater", "--skip-polygons"])
    assert rc == 0
    assert out_path.is_file()

    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert summary["total_rows"] == 323
    assert summary["dataset_counts"]["reservoir"] == 178
    assert summary["dataset_counts"]["reservoir_operations"] == 145


def test_page_size_ladder_and_fallback_retry(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert builder._page_size_ladder(200000) == (200000, 100000, 50000, 10000, 1000)
    assert builder._page_size_ladder(50000) == (50000, 10000, 1000)
    assert builder._page_size_ladder(100000) == (100000, 50000, 10000, 1000)
    assert builder._page_size_ladder(1000) == (1000,)
    assert builder._page_size_ladder(500) == (500,)
    with pytest.raises(ValueError):
        builder._page_size_ladder(0)

    seen_sizes: list[str] = []

    def fallback_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        seen_sizes.append(params["size"])
        if params["size"] == "50000":
            raise ApiError("upstream timeout", status_code=504)
        if params.get("page") != "0":
            return []
        return [
            _gw_observation(
                station_code="GW_FB_1",
                state="Karnataka",
                district="Kodagu",
            )
        ]

    client = FakeWrisClient(dataset_handler=fallback_handler)
    rows = builder._fetch_stations_with_page_fallback(
        client,
        "/Dataset/Ground Water Level",
        {
            "stateName": "Karnataka",
            "districtName": "Kodagu",
            "agencyName": "CGWB",
            "startdate": "2024-01-01",
            "enddate": "2024-12-31",
        },
        50000,
        empty_retry_delay=0.0,
    )
    assert seen_sizes == ["50000", "10000"]
    assert len(rows) == 1
    assert rows[0]["stationCode"] == "GW_FB_1"
    assert "retrying with page_size=10000" in capsys.readouterr().err

    timeout_sizes: list[str] = []

    def always_timeout(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        timeout_sizes.append(params["size"])
        raise TimeoutError(f"timed out at size {params['size']}")

    timeout_client = FakeWrisClient(dataset_handler=always_timeout)
    with pytest.raises(TimeoutError, match="1000"):
        builder._fetch_stations_with_page_fallback(
            timeout_client,
            "/Dataset/Ground Water Level",
            {"stateName": "Karnataka", "districtName": "Kodagu", "agencyName": "CGWB"},
            50000,
            empty_retry_delay=0.0,
        )
    assert timeout_sizes == ["50000", "10000", "1000"]

    geoblock_sizes: list[str] = []

    def raise_geoblock(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        geoblock_sizes.append(params["size"])
        raise GeoBlockError("blocked")

    geoblock_client = FakeWrisClient(dataset_handler=raise_geoblock)
    with pytest.raises(GeoBlockError):
        builder._fetch_stations_with_page_fallback(
            geoblock_client,
            "/Dataset/Ground Water Level",
            {"stateName": "Karnataka", "districtName": "Kodagu", "agencyName": "CGWB"},
            50000,
            empty_retry_delay=0.0,
        )
    assert geoblock_sizes == ["50000"]


def test_paginate_dataset_spurious_empty_retries_page0_and_page1() -> None:
    base_params = {
        "stateName": "Karnataka",
        "districtName": "Kodagu",
        "agencyName": "CGWB",
        "startdate": "2024-01-01",
        "enddate": "2024-12-31",
    }

    page0_calls = 0
    page0_sleeps: list[float] = []

    def page0_flaky_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        nonlocal page0_calls
        page0_calls += 1
        if page0_calls == 1:
            return []
        return [
            _gw_observation(
                station_code="GW_RECOVER_0",
                state="Karnataka",
                district="Kodagu",
            )
        ]

    client_p0 = FakeWrisClient(dataset_handler=page0_flaky_handler)
    rows_p0 = builder._paginate_dataset_with_empty_retries(
        client_p0,
        "/Dataset/Ground Water Level",
        base_params,
        page_size=200000,
        empty_retries=2,
        empty_retry_delay=1.0,
        sleep_fn=page0_sleeps.append,
    )
    assert page0_calls == 2
    assert page0_sleeps == [1.0]
    assert [row["stationCode"] for row in rows_p0] == ["GW_RECOVER_0"]

    page1_attempts = 0
    page1_sleeps: list[float] = []

    def page1_flaky_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        nonlocal page1_attempts
        if params["page"] == "0":
            return [
                _gw_observation(station_code="GW_P0_A", state="Karnataka", district="Kodagu"),
                _gw_observation(station_code="GW_P0_B", state="Karnataka", district="Kodagu"),
            ]
        if params["page"] == "1":
            page1_attempts += 1
            if page1_attempts == 1:
                return []
            return [
                _gw_observation(station_code="GW_P1_TAIL", state="Karnataka", district="Kodagu"),
            ]
        return []

    client_p1 = FakeWrisClient(dataset_handler=page1_flaky_handler)
    rows_p1 = builder._paginate_dataset_with_empty_retries(
        client_p1,
        "/Dataset/Ground Water Level",
        base_params,
        page_size=2,
        empty_retries=2,
        empty_retry_delay=1.0,
        sleep_fn=page1_sleeps.append,
    )
    assert page1_attempts == 2
    assert page1_sleeps == [1.0]
    assert [row["stationCode"] for row in rows_p1] == ["GW_P0_A", "GW_P0_B", "GW_P1_TAIL"]

    empty_sleeps: list[float] = []
    client_empty = FakeWrisClient(dataset_handler=lambda path, params: [])
    rows_empty = builder._paginate_dataset_with_empty_retries(
        client_empty,
        "/Dataset/Ground Water Level",
        base_params,
        page_size=200000,
        empty_retries=2,
        empty_retry_delay=1.0,
        sleep_fn=empty_sleeps.append,
    )
    assert rows_empty == []
    assert len(client_empty.dataset_calls) == 3
    assert empty_sleeps == [1.0, 2.0]


def test_harvest_groundwater_stations_api_error_isolation_and_geoblock(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ckpt_dir = tmp_path / "ckpt_errors"

    def partial_error_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        district = params["districtName"]
        if district == "Kodagu":
            raise ApiError('For input string: "GGZ"', status_code=500)
        if district == "Hassan" and params.get("page") == "0":
            return [
                _gw_observation(
                    station_code="GW_HAS_OK",
                    state="Karnataka",
                    district="Hassan",
                    lat=13.00,
                    lon=76.10,
                )
            ]
        return []

    client = FakeWrisClient(dataset_handler=partial_error_handler)
    result = builder.harvest_groundwater_stations(
        states="Karnataka",
        districts=["Kodagu", "Hassan"],
        agencies=("CGWB",),
        start="2024-01-01",
        end="2024-12-31",
        checkpoint_dir=ckpt_dir,
        page_size=50000,
        client=client,
    )

    assert list(result["station_code"]) == ["GW_HAS_OK"]
    assert not (ckpt_dir / "karnataka__kodagu__cgwb.parquet").exists()
    assert (ckpt_dir / "karnataka__hassan__cgwb.parquet").is_file()
    assert (ckpt_dir / "karnataka__coorg__cgwb.parquet").is_file()

    errors_file = ckpt_dir / "errors.jsonl"
    assert errors_file.is_file()
    error_lines = [
        json.loads(line)
        for line in errors_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(error_lines) == 1
    assert error_lines[0]["state"] == "Karnataka"
    assert error_lines[0]["district"] == "Kodagu"
    assert error_lines[0]["agency"] == "CGWB"
    assert 'For input string: "GGZ"' in error_lines[0]["error"]
    assert "WARNING" in capsys.readouterr().err

    geo_ckpt_dir = tmp_path / "ckpt_geoblock"

    def geoblock_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        raise GeoBlockError("geo-blocked")

    geo_client = FakeWrisClient(dataset_handler=geoblock_handler)
    with pytest.raises(GeoBlockError):
        builder.harvest_groundwater_stations(
            states="Karnataka",
            districts=["Kodagu", "Hassan"],
            agencies=("CGWB",),
            start="2024-01-01",
            end="2024-12-31",
            checkpoint_dir=geo_ckpt_dir,
            page_size=50000,
            client=geo_client,
        )
    assert not (geo_ckpt_dir / "errors.jsonl").exists()


def test_harvest_groundwater_stations_concurrent_workers_and_checkpoints(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created_clients: list[Any] = []
    creation_lock = threading.Lock()
    call_threads: set[int] = set()

    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        if params.get("page") != "0":
            return []
        district = params["districtName"]
        if district == "Kodagu":
            time.sleep(0.03)
            return [
                _gw_observation(
                    station_code="GW_KOD_01",
                    state="Karnataka",
                    district="Kodagu",
                    lat=12.42,
                    lon=75.74,
                )
            ]
        if district == "Hassan":
            return [
                _gw_observation(
                    station_code="GW_HAS_01",
                    state="Karnataka",
                    district="Hassan",
                    lat=13.00,
                    lon=76.10,
                )
            ]
        return []

    class TrackingFakeClient(FakeWrisClient):
        def __init__(self, config: Any = None, proxy: Any = None) -> None:
            super().__init__(dataset_handler=dataset_handler)
            self._limiter: Any = object()
            self.closed = False
            with creation_lock:
                created_clients.append(self)

        def post_dataset(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
            with creation_lock:
                call_threads.add(threading.get_ident())
            return super().post_dataset(path, params)

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(builder, "WrisClient", TrackingFakeClient)

    ckpt_seq = tmp_path / "ckpt_seq"
    df_seq = builder.harvest_groundwater_stations(
        states="Karnataka",
        districts=["Kodagu", "Hassan"],
        agencies=("CGWB",),
        start="2024-01-01",
        end="2024-12-31",
        checkpoint_dir=ckpt_seq,
        rate_limit=100.0,
        page_size=200000,
        workers=1,
        empty_retry_delay=0.0,
    )

    created_clients.clear()
    call_threads.clear()

    ckpt_par = tmp_path / "ckpt_par"
    df_par = builder.harvest_groundwater_stations(
        states="Karnataka",
        districts=["Kodagu", "Hassan"],
        agencies=("CGWB",),
        start="2024-01-01",
        end="2024-12-31",
        checkpoint_dir=ckpt_par,
        rate_limit=100.0,
        page_size=200000,
        workers=2,
        empty_retry_delay=0.0,
    )

    pd.testing.assert_frame_equal(df_seq, df_par)
    assert set(df_par["station_code"]) == {"GW_HAS_01", "GW_KOD_01"}
    assert (ckpt_par / "karnataka__kodagu__cgwb.parquet").is_file()
    assert (ckpt_par / "karnataka__coorg__cgwb.parquet").is_file()
    assert (ckpt_par / "karnataka__hassan__cgwb.parquet").is_file()
    assert len(created_clients) >= 1
    assert all(client.closed for client in created_clients)
    shared_limiters = {id(client._limiter) for client in created_clients}
    assert len(shared_limiters) == 1
    assert all(
        params["size"] == "200000"
        for client in created_clients
        for _, params in client.dataset_calls
    )

    created_clients.clear()
    df_resume = builder.harvest_groundwater_stations(
        states="Karnataka",
        districts=["Kodagu", "Hassan"],
        agencies=("CGWB",),
        start="2024-01-01",
        end="2024-12-31",
        checkpoint_dir=ckpt_par,
        rate_limit=100.0,
        page_size=200000,
        workers=2,
        empty_retry_delay=0.0,
    )
    assert len(created_clients) == 0
    pd.testing.assert_frame_equal(df_par, df_resume)


def test_cli_parser_page_size_and_workers_defaults_and_validation() -> None:
    parser = builder._build_arg_parser()
    defaults = parser.parse_args(["--out", "catalog.parquet"])
    assert defaults.page_size == 200000
    assert defaults.workers == 3
    assert defaults.rate_limit == 2.0

    custom = parser.parse_args(
        [
            "--out",
            "catalog.parquet",
            "--page-size",
            "10000",
            "--workers",
            "8",
            "--rate-limit",
            "5.0",
        ]
    )
    assert custom.page_size == 10000
    assert custom.workers == 8
    assert custom.rate_limit == 5.0

    with pytest.raises(SystemExit):
        parser.parse_args(["--out", "catalog.parquet", "--page-size", "0"])

    with pytest.raises(SystemExit):
        parser.parse_args(["--out", "catalog.parquet", "--workers", "0"])


def _synthetic_state_features() -> list[dict[str, Any]]:
    return [
        {
            "type": "Feature",
            "properties": {"state": "Karnataka"},
            "geometry": _rect_polygon(74.0, 11.5, 78.5, 18.5),
        },
        {
            "type": "Feature",
            "properties": {"state": "Delhi"},
            "geometry": _rect_polygon(76.8, 28.4, 77.4, 28.9),
        },
        {
            "type": "Feature",
            "properties": {"state": "Telangana"},
            "geometry": _rect_polygon(77.2, 15.8, 81.3, 19.9),
        },
        {
            "type": "Feature",
            "properties": {"state": "Andhra Pradesh"},
            "geometry": _rect_polygon(76.8, 12.6, 84.8, 19.2),
        },
        {
            "type": "Feature",
            "properties": {"state": "Maharashtra"},
            "geometry": _rect_polygon(72.6, 15.6, 80.9, 22.0),
        },
    ]


@pytest.mark.parametrize("use_shapely", [True, False])
def test_clean_catalog_coordinates_repairs_overrides_and_nulls(
    monkeypatch: pytest.MonkeyPatch,
    use_shapely: bool,
) -> None:
    if not use_shapely:
        monkeypatch.setattr(builder, "_HAS_SHAPELY", False)

    state_features = _synthetic_state_features()
    overrides = {
        "194300074290001": {
            "station_code": "194300074290001",
            "action": "keep_coords",
            "reason": "Verified genuine Rahata well",
        },
        "GW_MANUAL_FIX": {
            "station_code": "GW_MANUAL_FIX",
            "action": "override_coords",
            "latitude": 12.42,
            "longitude": 75.74,
            "reason": "Manual GPS correction",
        },
    }

    input_df = pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "GW_SWAPPED",
                "station_name": "Swapped Well",
                "agency": "CGWB",
                "state": "Karnataka",
                "district": "Kodagu",
                "basin": "Stale",
                "sub_basin": "Stale Sub",
                "latitude": 75.74,
                "longitude": 12.42,
            },
            {
                "dataset": "groundwater",
                "station_code": "GW_DEC",
                "station_name": "Decimal Well",
                "agency": "CGWB",
                "state": "Delhi",
                "district": "New Delhi",
                "basin": None,
                "sub_basin": None,
                "latitude": 28.6576,
                "longitude": 77120175.0,
            },
            {
                "dataset": "groundwater",
                "station_code": "GW_LEAD",
                "station_name": "Leading Digit Well",
                "agency": "CGWB",
                "state": "Delhi",
                "district": "North Delhi",
                "basin": None,
                "sub_basin": None,
                "latitude": 28.816,
                "longitude": 7.0572,
            },
            {
                "dataset": "groundwater",
                "station_code": "194300074290001",
                "station_name": "Rahata",
                "agency": "CGWB",
                "state": "Andhra Pradesh",
                "district": "Anantapur",
                "basin": None,
                "sub_basin": None,
                "latitude": 19.7167,
                "longitude": 74.4833,
            },
            {
                "dataset": "groundwater",
                "station_code": "GW_MANUAL_FIX",
                "station_name": "Manual Fix",
                "agency": "CGWB",
                "state": "Karnataka",
                "district": "Kodagu",
                "basin": None,
                "sub_basin": None,
                "latitude": np.nan,
                "longitude": np.nan,
            },
            {
                "dataset": "groundwater",
                "station_code": "GW_OUT_INDIA",
                "station_name": "Out India",
                "agency": "CGWB",
                "state": "Karnataka",
                "district": "Kodagu",
                "basin": "BadBasin",
                "sub_basin": "BadSub",
                "latitude": 45.0,
                "longitude": 75.0,
            },
            {
                "dataset": "groundwater",
                "station_code": "GW_WRONG_STATE",
                "station_name": "Wrong State",
                "agency": "CGWB",
                "state": "Telangana",
                "district": "Hyderabad",
                "basin": "BadBasin",
                "sub_basin": "BadSub",
                "latitude": 28.65,
                "longitude": 77.15,
            },
            {
                "dataset": "reservoir",
                "station_code": "D00001",
                "station_name": "Untouched Dam",
                "agency": "CWC",
                "state": "Telangana",
                "district": "Hyderabad",
                "basin": "Krishna",
                "sub_basin": "Krishna Lower",
                "latitude": 28.65,
                "longitude": 77.15,
            },
        ]
    )

    cleaned, audit = builder.clean_catalog_coordinates(
        input_df,
        state_features=state_features,
        overrides=overrides,
    )
    by_code = cleaned.set_index("station_code")
    audit_by_code = audit.set_index("station_code")

    assert by_code.loc["GW_SWAPPED", "latitude"] == pytest.approx(12.42)
    assert by_code.loc["GW_SWAPPED", "longitude"] == pytest.approx(75.74)
    assert pd.isna(by_code.loc["GW_SWAPPED", "basin"])
    assert audit_by_code.loc["GW_SWAPPED", "action"] == "swapped"

    assert by_code.loc["GW_DEC", "longitude"] == pytest.approx(77.120175)
    assert audit_by_code.loc["GW_DEC", "action"] == "decimal_restored"

    assert by_code.loc["GW_LEAD", "longitude"] == pytest.approx(77.0572)
    assert audit_by_code.loc["GW_LEAD", "action"] == "leading_digit_restored"

    assert by_code.loc["194300074290001", "latitude"] == pytest.approx(19.7167)
    assert by_code.loc["194300074290001", "longitude"] == pytest.approx(74.4833)
    assert audit_by_code.loc["194300074290001", "action"] == "keep_coords"

    assert by_code.loc["GW_MANUAL_FIX", "latitude"] == pytest.approx(12.42)
    assert by_code.loc["GW_MANUAL_FIX", "longitude"] == pytest.approx(75.74)
    assert audit_by_code.loc["GW_MANUAL_FIX", "action"] == "override_coords"

    assert pd.isna(by_code.loc["GW_OUT_INDIA", "latitude"])
    assert pd.isna(by_code.loc["GW_OUT_INDIA", "longitude"])
    assert pd.isna(by_code.loc["GW_OUT_INDIA", "basin"])
    assert pd.isna(by_code.loc["GW_OUT_INDIA", "sub_basin"])
    assert audit_by_code.loc["GW_OUT_INDIA", "action"] == "nulled_out_of_india"

    assert pd.isna(by_code.loc["GW_WRONG_STATE", "latitude"])
    assert pd.isna(by_code.loc["GW_WRONG_STATE", "longitude"])
    assert pd.isna(by_code.loc["GW_WRONG_STATE", "basin"])
    assert pd.isna(by_code.loc["GW_WRONG_STATE", "sub_basin"])
    assert audit_by_code.loc["GW_WRONG_STATE", "action"] == "nulled_wrong_state"

    assert by_code.loc["D00001", "latitude"] == pytest.approx(28.65)
    assert "D00001" not in audit_by_code.index


def test_build_catalog_cleans_before_basin_tagging_and_cli_from_checkpoints(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    subbasin_path = tmp_path / "subbasins.geojson"
    subbasin_path.write_text(
        json.dumps({"type": "FeatureCollection", "features": _synthetic_sub_basin_features()}),
        encoding="utf-8",
    )
    states_path = tmp_path / "states.geojson"
    states_path.write_text(
        json.dumps({"type": "FeatureCollection", "features": _synthetic_state_features()}),
        encoding="utf-8",
    )

    ckpt_dir = tmp_path / "checkpoints"
    ckpt_df = pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "GW_SWAP_TAG",
                "station_name": "Swapped Kodagu",
                "agency": "CGWB",
                "state": "Karnataka",
                "district": "Kodagu",
                "basin": None,
                "sub_basin": None,
                "latitude": 75.74,
                "longitude": 12.42,
                "mode": "Telemetric",
            },
            {
                "dataset": "groundwater",
                "station_code": "GW_BAD_OUTLIER",
                "station_name": "Bad Outlier",
                "agency": "CGWB",
                "state": "Telangana",
                "district": "Hyderabad",
                "basin": None,
                "sub_basin": None,
                "latitude": 12.42,
                "longitude": 75.74,
                "mode": "Manual",
            },
        ]
    )
    builder.write_catalog_parquet(ckpt_df, ckpt_dir / "karnataka__kodagu__cgwb.parquet")

    out_parquet = tmp_path / "station_catalog.parquet"
    audit_csv = tmp_path / "coord_audit.csv"
    rc = builder.main(
        [
            "--out",
            str(out_parquet),
            "--checkpoint-dir",
            str(ckpt_dir),
            "--from-checkpoints",
            "--polygons-cache",
            str(subbasin_path),
            "--states-geojson",
            str(states_path),
            "--coord-audit-out",
            str(audit_csv),
        ]
    )
    assert rc == 0
    assert out_parquet.is_file()
    assert audit_csv.is_file()

    summary = json.loads(capsys.readouterr().out)
    assert summary["coord_audit_counts"]["swapped"] == 1
    assert summary["coord_audit_counts"]["nulled_wrong_state"] == 1

    loaded = pd.read_parquet(out_parquet)
    gw = loaded.loc[loaded["dataset"] == "groundwater"].set_index("station_code")
    assert gw.loc["GW_SWAP_TAG", "latitude"] == pytest.approx(12.42)
    assert gw.loc["GW_SWAP_TAG", "longitude"] == pytest.approx(75.74)
    assert gw.loc["GW_SWAP_TAG", "basin"] == "Cauvery"
    assert gw.loc["GW_SWAP_TAG", "sub_basin"] == "Cauvery Upper"

    assert pd.isna(gw.loc["GW_BAD_OUTLIER", "latitude"])
    assert pd.isna(gw.loc["GW_BAD_OUTLIER", "longitude"])
    assert pd.isna(gw.loc["GW_BAD_OUTLIER", "basin"])
    assert pd.isna(gw.loc["GW_BAD_OUTLIER", "sub_basin"])

    audit_back = pd.read_csv(audit_csv)
    assert set(audit_back["station_code"]) == {"GW_SWAP_TAG", "GW_BAD_OUTLIER"}
