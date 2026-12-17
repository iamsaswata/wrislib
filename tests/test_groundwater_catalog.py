from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pytest
import requests
from shapely.geometry import Polygon

import wrislib
from wrislib.exceptions import DataNotAvailableError
from wrislib.groundwater.catalog import (
    CATALOG_COLUMNS,
    GroundwaterCatalog,
    canonical_station_code,
    extract_station_codes,
    load_lookup_exceptions,
    normalize_agency_filter,
    resolve_api_station_code,
)


def _sample_catalog_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "station_code": "00123",
                "station_name": "Nagpur Central PZ",
                "agency": "CGWB",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 65.0,
                "aquifer_type": "Unconfined",
            },
            {
                "station_code": "GW 02",
                "station_name": "Nagpur East DW",
                "agency": "Maharashtra GW",
                "latitude": 21.1600,
                "longitude": 79.1200,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 18.5,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "GWHY35",
                "station_name": "Pune South PZ",
                "agency": "CGWB",
                "latitude": 18.5204,
                "longitude": 73.8567,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 80.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "21KI06BW040",
                "station_name": "Chennai North BW",
                "agency": "Tamil Nadu GW",
                "latitude": 13.0827,
                "longitude": 80.2707,
                "mode": "Manual",
                "well_type": "Bore Well",
                "well_depth_m": 42.0,
                "aquifer_type": "Alluvium",
            },
        ]
    )


def _write_catalog(path: Path, df: pd.DataFrame | None = None) -> Path:
    target = df if df is not None else _sample_catalog_df()
    target.to_parquet(path, index=False)
    return path


def _parquet_bytes(df: pd.DataFrame) -> bytes:
    buf = BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue()


class _FakeHttpResponse:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code
        self.headers: dict[str, str] = {"ETag": '"gw-cat-v1"'}


def test_catalog_schema_local_loading_and_missing_column_rejection(tmp_path: Path) -> None:
    cat_path = _write_catalog(tmp_path / "gw.parquet")
    cat = GroundwaterCatalog(cache_dir=tmp_path / "cache", catalog_url=cat_path)
    df = cat.load()

    assert list(df.columns) == CATALOG_COLUMNS
    assert len(CATALOG_COLUMNS) == 9
    assert len(df) == 4
    assert list(df["station_code"]) == ["00123", "GW 02", "GWHY35", "21KI06BW040"]
    assert str(df["latitude"].dtype) == "float64"
    assert str(df["longitude"].dtype) == "float64"
    assert str(df["well_depth_m"].dtype) == "float64"

    bad_path = tmp_path / "bad.parquet"
    _sample_catalog_df().drop(columns=["aquifer_type"]).to_parquet(bad_path, index=False)
    bad_cat = GroundwaterCatalog(cache_dir=tmp_path / "cache", catalog_url=bad_path)
    with pytest.raises(DataNotAvailableError, match="missing required column"):
        bad_cat.load()


def test_catalog_query_station_agency_mode_search_and_spatial(tmp_path: Path) -> None:
    cat_path = _write_catalog(tmp_path / "gw.parquet")
    cat = GroundwaterCatalog(cache_dir=tmp_path / "cache", catalog_url=cat_path)

    all_df = cat.query()
    assert list(all_df.columns) == CATALOG_COLUMNS
    assert len(all_df) == 4

    by_str = cat.query(station="00123")
    assert list(by_str["station_code"]) == ["00123"]

    by_list = cat.query(station=["00123", "GW 02"])
    assert list(by_list["station_code"]) == ["00123", "GW 02"]

    by_df = cat.query(station=by_list)
    assert list(by_df["station_code"]) == ["00123", "GW 02"]

    with pytest.raises(KeyError, match="station_code"):
        cat.query(station=pd.DataFrame({"code": ["00123"]}))
    with pytest.raises(ValueError, match="cannot be empty"):
        cat.query(station=pd.DataFrame({"station_code": []}))

    assert len(cat.query(agency="all")) == 4
    assert list(cat.query(agency="cgwb")["station_code"]) == ["00123", "GWHY35"]
    assert list(cat.query(agency=["CGWB", "Tamil Nadu GW"])["station_code"]) == [
        "00123",
        "GWHY35",
        "21KI06BW040",
    ]
    assert cat.query(agency="NoSuchAgency").empty

    assert list(cat.query(mode="telemetric")["station_code"]) == ["00123", "GWHY35"]
    assert list(cat.query(mode="MANUAL")["station_code"]) == ["GW 02", "21KI06BW040"]
    with pytest.raises(ValueError, match="Invalid mode"):
        cat.query(mode="daily")

    assert list(cat.query(search="nagpur")["station_code"]) == ["00123", "GW 02"]
    assert list(cat.query(search="gwhy")["station_code"]) == ["GWHY35"]

    near_df = cat.query(near=(21.1458, 79.0882, 20.0))
    assert list(near_df["station_code"]) == ["00123", "GW 02"]
    assert list(near_df.columns) == CATALOG_COLUMNS
    assert "distance_km" not in near_df.columns

    bbox_df = cat.query(bbox=(73.0, 18.0, 74.5, 19.0))
    assert list(bbox_df["station_code"]) == ["GWHY35"]
    assert "distance_km" not in bbox_df.columns

    nagpur_poly = Polygon([(78.8, 21.0), (79.3, 21.0), (79.3, 21.3), (78.8, 21.3), (78.8, 21.0)])
    poly_df = cat.query(geometry=nagpur_poly)
    assert list(poly_df["station_code"]) == ["00123", "GW 02"]
    assert list(poly_df.columns) == CATALOG_COLUMNS

    proj_gdf = gpd.GeoDataFrame(
        {"aoi": ["nagpur"]},
        geometry=[nagpur_poly],
        crs="EPSG:4326",
    ).to_crs("EPSG:32644")
    gdf_df = cat.query(geometry=proj_gdf)
    assert list(gdf_df["station_code"]) == ["00123", "GW 02"]

    geojson_path = tmp_path / "nagpur.geojson"
    gpd.GeoDataFrame({"aoi": ["nagpur"]}, geometry=[nagpur_poly], crs="EPSG:4326").to_file(
        geojson_path, driver="GeoJSON"
    )
    file_df = wrislib.stations("groundwater", geometry=geojson_path, catalog_url=cat_path)
    assert list(file_df["station_code"]) == ["00123", "GW 02"]
    assert list(file_df.columns) == CATALOG_COLUMNS


def test_lookup_exceptions_and_code_resolution() -> None:
    exceptions = load_lookup_exceptions()
    assert exceptions == {
        "21KI06BW040": "21KI06BW040 ",
        "GWHY35": "GWHY35\t",
        "GWJI12": "GWJI12\t",
        "GWMD67": "GWMD67\t",
    }

    assert resolve_api_station_code("21KI06BW040") == "21KI06BW040 "
    assert resolve_api_station_code("21KI06BW040 ") == "21KI06BW040 "
    assert resolve_api_station_code("GWHY35") == "GWHY35\t"
    assert resolve_api_station_code("GWHY35\t") == "GWHY35\t"
    assert resolve_api_station_code("00123") == "00123"
    assert resolve_api_station_code("GW 02") == "GW 02"
    assert resolve_api_station_code("  CGWBMH0123  ") == "CGWBMH0123"
    assert canonical_station_code("GWHY35\t") == "GWHY35"
    assert canonical_station_code("00123") == "00123"
    assert canonical_station_code("GW 02") == "GW 02"


def test_catalog_http_cache_offline_and_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    df_v1 = _sample_catalog_df().iloc[:2].copy()
    df_v2 = _sample_catalog_df().iloc[2:].copy()
    payload = [_parquet_bytes(df_v1)]
    calls: list[str] = []

    def fake_get(url: str, **kwargs: Any) -> _FakeHttpResponse:
        calls.append(url)
        return _FakeHttpResponse(payload[0])

    monkeypatch.setattr(requests, "get", fake_get)
    cat = GroundwaterCatalog(
        cache_dir=tmp_path / "http_cache",
        catalog_url="https://example.test/groundwater_catalog.parquet",
    )

    with pytest.raises(DataNotAvailableError):
        cat.load(offline=True)

    mem_df = cat.load(cache=False)
    assert list(mem_df["station_code"]) == ["00123", "GW 02"]
    assert len(calls) == 1
    assert not cat.parquet_path.exists()

    cached_df = cat.load(cache=True)
    assert list(cached_df["station_code"]) == ["00123", "GW 02"]
    assert len(calls) == 2
    assert cat.parquet_path.is_file()

    hit_df = cat.load(cache=True)
    assert list(hit_df["station_code"]) == ["00123", "GW 02"]
    assert len(calls) == 2

    off_df = cat.load(offline=True)
    assert list(off_df["station_code"]) == ["00123", "GW 02"]
    assert len(calls) == 2

    payload[0] = _parquet_bytes(df_v2)
    refreshed_df = cat.load(refresh=True)
    assert list(refreshed_df["station_code"]) == ["GWHY35", "21KI06BW040"]
    assert len(calls) == 3


def test_catalog_in_process_memoization_and_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat_path = _write_catalog(tmp_path / "memo_gw.parquet")
    read_calls = 0
    real_read_parquet = pd.read_parquet

    def tracked_read_parquet(*args: Any, **kwargs: Any) -> pd.DataFrame:
        nonlocal read_calls
        read_calls += 1
        return real_read_parquet(*args, **kwargs)

    monkeypatch.setattr(pd, "read_parquet", tracked_read_parquet)

    cat_a = GroundwaterCatalog(cache_dir=tmp_path / "cache", catalog_url=cat_path)
    cat_b = GroundwaterCatalog(cache_dir=tmp_path / "cache", catalog_url=cat_path)

    df1 = cat_a.query(agency="CGWB")
    df2 = cat_b.query(mode="manual")
    assert len(df1) == 2
    assert len(df2) == 2
    assert read_calls == 1

    df_ref = cat_a.load(refresh=True)
    assert len(df_ref) == 4
    assert read_calls == 2

    df_nocache = cat_a.load(cache=False)
    assert len(df_nocache) == 4
    assert read_calls == 3

    _write_catalog(cat_path, _sample_catalog_df().iloc[:2].copy())
    df_updated = cat_b.query()
    assert len(df_updated) == 2
    assert read_calls == 4


def test_normalize_agency_filter_variants() -> None:
    assert normalize_agency_filter(None) is None
    assert normalize_agency_filter("all") is None
    assert normalize_agency_filter("ALL") is None
    assert normalize_agency_filter(" all ") is None
    assert normalize_agency_filter(["all"]) is None
    assert normalize_agency_filter(["CGWB", "all"]) is None
    assert normalize_agency_filter("CGWB") == ["CGWB"]
    assert normalize_agency_filter(["CGWB", "Maharashtra GW"]) == ["CGWB", "Maharashtra GW"]
    with pytest.raises(ValueError, match="agency cannot be empty"):
        normalize_agency_filter("")
    with pytest.raises(ValueError, match="agency cannot be empty"):
        normalize_agency_filter([])
    with pytest.raises(TypeError, match="Unsupported agency type"):
        normalize_agency_filter(123)


def test_extract_station_codes_rejects_numeric_types_with_csv_hint(tmp_path: Path) -> None:
    csv_path = tmp_path / "stations.csv"
    csv_path.write_text("station_code\n070212\n", encoding="utf-8")

    df_numeric = pd.read_csv(csv_path)
    with pytest.raises(TypeError, match=r"dtype=\{'station_code': str\}"):
        extract_station_codes(df_numeric)
    with pytest.raises(TypeError, match=r"dtype=\{'station_code': str\}"):
        wrislib.groundwater(df_numeric, start=2024, end=2024)

    csv_with_null = tmp_path / "stations_null.csv"
    csv_with_null.write_text("station_code\n070212\n\n", encoding="utf-8")
    df_float = pd.read_csv(csv_with_null)
    with pytest.raises(TypeError, match=r"dtype=\{'station_code': str\}"):
        extract_station_codes(df_float)

    df_str = pd.read_csv(csv_path, dtype={"station_code": str})
    assert extract_station_codes(df_str) == ["070212"]

    df_mixed_nulls = pd.DataFrame({"station_code": ["070212", None, pd.NA, float("nan")]})
    assert extract_station_codes(df_mixed_nulls) == ["070212"]

    with pytest.raises(ValueError, match="station cannot be empty"):
        extract_station_codes(pd.DataFrame({"station_code": []}))
    with pytest.raises(ValueError, match="station cannot be empty"):
        extract_station_codes(pd.DataFrame({"station_code": [None, pd.NA, float("nan")]}))

    for bad_input in (70212, [70212], pd.Series([70212]), pd.Index([70212])):
        with pytest.raises(TypeError, match=r"dtype=\{'station_code': str\}"):
            extract_station_codes(bad_input)
