from __future__ import annotations

import json
import threading
import warnings
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Polygon

import wrislib
from wrislib.config import WrisConfig
from wrislib.core.cache import ChunkCache
from wrislib.core.client import WrisClient
from wrislib.exceptions import DataNotAvailableError
from wrislib.groundwater.adapter import GROUNDWATER_COLUMNS
from wrislib.groundwater.engine import STATION_ENDPOINT, _station_cache_key


class _FakeStationWrisClient:
    def __init__(self, handler: Any) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._handler = handler
        self._lock = threading.Lock()

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        with self._lock:
            self.calls.append((path, dict(json_body)))
        return self._handler(path, json_body)

    def close(self) -> None:
        return None


def _row(
    ts: str,
    val: float,
    code: str = "GGZ",
    desc: str = "GPRS-Water Level",
) -> dict[str, Any]:
    return {
        "dataTime": ts,
        "dataValue": val,
        "unitCode": "m",
        "datatypeCode": code,
        "datatypeDescription": desc,
    }


def _build_catalog(path: Path) -> Path:
    df = pd.DataFrame(
        [
            {
                "station_code": "00123",
                "station_name": "Nagpur Central",
                "agency": "CGWB",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 60.0,
                "aquifer_type": "Unconfined",
            },
            {
                "station_code": "GW 02",
                "station_name": "Nagpur State Well",
                "agency": "Maharashtra GW",
                "latitude": 21.1600,
                "longitude": 79.1100,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 20.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "GWHY35",
                "station_name": "Exception Tab Well",
                "agency": "CGWB",
                "latitude": 18.5204,
                "longitude": 73.8567,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 25.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "21KI06BW040",
                "station_name": "Exception Space Well",
                "agency": "Karnataka GW",
                "latitude": 12.9716,
                "longitude": 77.5946,
                "mode": "Telemetric",
                "well_type": "Bore Well",
                "well_depth_m": 45.0,
                "aquifer_type": "Hard Rock",
            },
        ]
    )
    df.to_parquet(path, index=False)
    return path


def _station_store() -> dict[str, list[dict[str, Any]]]:
    return {
        "00123": [
            _row("2022-06-15T00:00:00", -4.1, "GGZ"),
            _row("2023-06-15T00:00:00", -5.2, "GGZ"),
            _row("2024-01-10T00:00:00", -6.3, "GGZ"),
            _row("2024-01-10T06:00:00", 300.5, "MS4", "Telemetric MSL"),
            _row("2024-05-15T00:00:00", -2.5, "HGZ", "Manual WL"),
            _row("2025-01-01T00:00:00", -9.9, "GGZ"),
        ],
        "GW 02": [
            _row("2024-01-12T00:00:00", 7.4, "HGZ", "Manual WL"),
            _row("2024-05-20T00:00:00", 9.1, "HGZ", "Manual WL"),
        ],
        "GWHY35\t": [
            _row("2024-02-01T00:00:00", 3.3, "HGZ", "Manual WL"),
        ],
        "21KI06BW040 ": [
            _row("2024-03-01T00:00:00", -8.8, "GGZ"),
        ],
        "UNCATALOGED_99": [
            _row("2024-04-01T00:00:00", -11.2, "GGZ"),
        ],
    }


def _make_handler(store: dict[str, list[dict[str, Any]]]) -> Any:
    def _handle(path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        assert path == STATION_ENDPOINT
        assert body["dataset"] == "GWATERLVL"
        rows = store.get(body["station_code"], [])
        first = body["starttime"]
        last = body["endtime"]
        return [r for r in rows if first <= r["dataTime"][:10] <= last]

    return _handle


def test_single_multi_dataframe_and_spatial_queries_default_all_agencies(tmp_path: Path) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    client = _FakeStationWrisClient(_make_handler(store))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        single = wrislib.groundwater(
            "00123",
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert list(single.columns) == GROUNDWATER_COLUMNS
        assert len(single) == 2
        assert single["depth_m"].tolist() == [6.3, -2.5]
        assert single["station_name"].tolist() == ["Nagpur Central", "Nagpur Central"]
        assert single["agency"].tolist() == ["CGWB", "CGWB"]

        near_all = wrislib.groundwater(
            near=(21.1458, 79.0882, 20.0),
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert set(near_all["station_code"]) == {"00123", "GW 02"}
        assert set(near_all["agency"]) == {"CGWB", "Maharashtra GW"}
        assert "distance_km" not in near_all.columns

        near_cgwb = wrislib.groundwater(
            near=(21.1458, 79.0882, 20.0),
            agency="CGWB",
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert set(near_cgwb["station_code"]) == {"00123"}

        bbox_df = wrislib.groundwater(
            bbox=(78.8, 21.0, 79.3, 21.3),
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert set(bbox_df["station_code"]) == {"00123", "GW 02"}

        poly = Polygon([(78.8, 21.0), (79.3, 21.0), (79.3, 21.3), (78.8, 21.3), (78.8, 21.0)])
        geojson_path = tmp_path / "aoi.geojson"
        gpd.GeoDataFrame({"name": ["nagpur"]}, geometry=[poly], crs="EPSG:4326").to_file(
            geojson_path, driver="GeoJSON"
        )
        geom_df = wrislib.groundwater(
            geometry=geojson_path,
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert set(geom_df["station_code"]) == {"00123", "GW 02"}

        st_df = wrislib.stations("groundwater", geometry=poly, catalog_url=cat_path)
        from_df = wrislib.groundwater(
            st_df,
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert set(from_df["station_code"]) == {"00123", "GW 02"}

    assert caught == []


def test_lookup_exceptions_and_uncataloged_station_direct_fetch(tmp_path: Path) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    client = _FakeStationWrisClient(_make_handler(store))

    df = wrislib.groundwater(
        ["GWHY35", "21KI06BW040"],
        start="2024-01-01",
        end="2024-12-31",
        cache=False,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    sent_codes = {body["station_code"] for _, body in client.calls}
    assert sent_codes == {"GWHY35\t", "21KI06BW040 "}
    assert set(df["station_code"]) == {"GWHY35", "21KI06BW040"}
    assert set(df["station_name"]) == {"Exception Tab Well", "Exception Space Well"}

    client.calls.clear()
    uncat = wrislib.groundwater(
        "UNCATALOGED_99",
        start="2024-01-01",
        end="2024-12-31",
        cache=False,
        catalog_url=tmp_path / "missing_catalog.parquet",
        progress=False,
        client=client,
    )
    assert list(uncat.columns) == GROUNDWATER_COLUMNS
    assert len(uncat) == 1
    assert uncat.loc[0, "station_code"] == "UNCATALOGED_99"
    assert uncat.loc[0, "depth_m"] == pytest.approx(11.2)
    assert uncat.loc[0, "station_name"] is None
    assert pd.isna(uncat.loc[0, "latitude"])


def test_per_year_caching_single_multiyear_span_and_read_filters(tmp_path: Path) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    client = _FakeStationWrisClient(_make_handler(store))
    cache_dir = tmp_path / "gw_cache"

    df_full = wrislib.groundwater(
        "00123",
        start="2022-01-01",
        end="2024-12-31",
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert len(client.calls) == 1
    assert client.calls[0][1]["starttime"] == "2022-01-01"
    assert client.calls[0][1]["endtime"] == "2024-12-31"
    assert len(df_full) == 4
    assert df_full["datetime"].max() == pd.Timestamp("2024-05-15 00:00:00")

    client.calls.clear()
    df_repeat = wrislib.groundwater(
        "00123",
        start="2023-01-01",
        end="2024-12-31",
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert client.calls == []
    assert len(df_repeat) == 3

    df_tele = wrislib.groundwater(
        "00123",
        start="2024-01-01",
        end="2024-12-31",
        mode="telemetric",
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert client.calls == []
    assert df_tele["depth_m"].tolist() == [6.3]

    df_elev = wrislib.groundwater(
        "00123",
        start="2024-01-01",
        end="2024-12-31",
        include_elevation=True,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert client.calls == []
    assert len(df_elev) == 3
    assert "MS4" in set(df_elev["datatype_code"])

    df_off = wrislib.groundwater(
        "00123",
        start="2022-01-01",
        end="2024-12-31",
        offline=True,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
    )
    assert len(df_off) == 4

    df_ref = wrislib.groundwater(
        "00123",
        start="2024-01-01",
        end="2024-12-31",
        refresh=True,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert len(client.calls) == 1
    assert len(df_ref) == 2


def test_concurrency_determinism_transforms_export_and_errors(tmp_path: Path) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    stations = ["21KI06BW040", "GW 02", "GWHY35", "00123"]

    seq_client = _FakeStationWrisClient(_make_handler(store))
    par_client = _FakeStationWrisClient(_make_handler(store))

    df_seq = wrislib.groundwater(
        stations,
        start="2024-01-01",
        end="2024-12-31",
        max_workers=1,
        cache_dir=tmp_path / "seq_cache",
        catalog_url=cat_path,
        progress=False,
        client=seq_client,
    )
    df_par = wrislib.groundwater(
        stations,
        start="2024-01-01",
        end="2024-12-31",
        max_workers=4,
        cache_dir=tmp_path / "par_cache",
        catalog_url=cat_path,
        progress=False,
        client=par_client,
    )
    pd.testing.assert_frame_equal(df_seq, df_par)
    assert len(par_client.calls) == 4

    out_pq = tmp_path / "out.parquet"
    out_geojson = tmp_path / "out.geojson"
    df_exported = wrislib.groundwater(
        stations,
        start="2024-01-01",
        end="2024-12-31",
        cache_dir=tmp_path / "par_cache",
        catalog_url=cat_path,
        out=out_pq,
        progress=False,
    )
    assert out_pq.is_file()
    assert len(pd.read_parquet(out_pq)) == len(df_exported)

    wrislib.export(df_exported, out_geojson)
    gj = json.loads(out_geojson.read_text(encoding="utf-8"))
    assert gj["type"] == "FeatureCollection"
    assert len(gj["features"]) == len(df_exported)

    wide = wrislib.to_wide(df_exported)
    assert set(wide.columns) == set(stations)

    seasonal = wrislib.seasonal_summary(df_exported)
    assert set(seasonal["station_code"]) == set(stations)

    gdf = wrislib.to_geodataframe(df_exported)
    assert len(gdf) == len(df_exported)

    summary = wrislib.stations.from_dataframe(df_exported)
    assert set(summary["station_code"]) == set(stations)
    assert "n_flagged" not in summary.columns
    assert {"n_obs", "first_date", "last_date"}.issubset(summary.columns)

    with pytest.raises(ValueError, match="Specify at least one selector"):
        wrislib.groundwater(start="2024-01-01", end="2024-12-31")

    with pytest.raises(ValueError, match="max_workers"):
        wrislib.groundwater("00123", start="2024-01-01", max_workers=0)

    empty_client = _FakeStationWrisClient(lambda _p, _b: [])
    with pytest.raises(DataNotAvailableError, match="No groundwater observations found"):
        wrislib.groundwater(
            "00123",
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=empty_client,
        )


def test_wris_client_clone_used_in_concurrent_groundwater_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    handler = _make_handler(store)
    cloned_clients: list[WrisClient] = []
    real_clone = WrisClient.clone

    def tracked_clone(self: WrisClient) -> WrisClient:
        worker = real_clone(self)
        cloned_clients.append(worker)
        return worker

    def fake_post_master(self: WrisClient, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        return handler(path, json_body)

    monkeypatch.setattr(WrisClient, "clone", tracked_clone)
    monkeypatch.setattr(WrisClient, "post_master", fake_post_master)

    with WrisClient(config=WrisConfig(rate_limit=0.0)) as owned_client:
        df = wrislib.groundwater(
            ["00123", "GW 02", "GWHY35", "21KI06BW040"],
            start="2024-01-01",
            end="2024-12-31",
            max_workers=2,
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=owned_client,
        )
    assert len(df) == 6
    assert 1 <= len(cloned_clients) <= 2


def test_stations_geometry_validates_once_and_reads_file_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib

    spatial_mod = importlib.import_module("wrislib.core.spatial")
    catalog_mod = importlib.import_module("wrislib.groundwater.catalog")
    engine_mod = importlib.import_module("wrislib.groundwater.engine")

    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    poly = Polygon([(78.8, 21.0), (79.3, 21.0), (79.3, 21.3), (78.8, 21.3), (78.8, 21.0)])
    geojson_path = tmp_path / "aoi.geojson"
    gpd.GeoDataFrame({"name": ["nagpur"]}, geometry=[poly], crs="EPSG:4326").to_file(
        geojson_path, driver="GeoJSON"
    )

    validate_calls: list[Any] = []
    read_file_calls: list[Any] = []
    real_validate = spatial_mod.validate_geometry
    real_read_file = gpd.read_file

    def tracked_validate(geom: Any) -> Any:
        validate_calls.append(geom)
        return real_validate(geom)

    def tracked_read_file(*args: Any, **kwargs: Any) -> Any:
        read_file_calls.append(args[0] if args else kwargs.get("filename"))
        return real_read_file(*args, **kwargs)

    monkeypatch.setattr(spatial_mod, "validate_geometry", tracked_validate)
    monkeypatch.setattr(catalog_mod, "validate_geometry", tracked_validate)
    monkeypatch.setattr(engine_mod, "validate_geometry", tracked_validate)
    monkeypatch.setattr(gpd, "read_file", tracked_read_file)

    st_df = wrislib.stations("groundwater", geometry=geojson_path, catalog_url=cat_path)
    assert set(st_df["station_code"]) == {"00123", "GW 02"}
    assert len(validate_calls) == 1
    assert len(read_file_calls) == 1

    validate_calls.clear()
    read_file_calls.clear()
    client = _FakeStationWrisClient(_make_handler(_station_store()))
    gw_df = wrislib.groundwater(
        geometry=geojson_path,
        start="2024-01-01",
        end="2024-12-31",
        cache=False,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert set(gw_df["station_code"]) == {"00123", "GW 02"}
    assert len(read_file_calls) == 1


def test_concurrent_fetch_cancels_pending_futures_on_worker_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from concurrent.futures import Future

    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    started_blocker = threading.Event()
    release_blocker = threading.Event()
    executed: list[str] = []
    cancelled_count = 0
    real_cancel = Future.cancel

    def tracked_cancel(self: Future[Any]) -> bool:
        nonlocal cancelled_count
        did_cancel = real_cancel(self)
        if did_cancel:
            cancelled_count += 1
            release_blocker.set()
        return did_cancel

    monkeypatch.setattr(Future, "cancel", tracked_cancel)

    def failing_handler(path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        code = body["station_code"]
        executed.append(code)
        if code == "ST_BLOCK":
            started_blocker.set()
            release_blocker.wait(timeout=2.0)
            return []
        if code == "ST_FAIL":
            started_blocker.wait(timeout=2.0)
            raise RuntimeError("worker failure")
        return []

    client = _FakeStationWrisClient(failing_handler)
    stations = ["ST_BLOCK", "ST_FAIL", "ST_PENDING_1", "ST_PENDING_2", "ST_PENDING_3"]

    try:
        with pytest.raises(RuntimeError, match="worker failure"):
            wrislib.groundwater(
                stations,
                start="2024-01-01",
                end="2024-12-31",
                max_workers=2,
                cache=False,
                catalog_url=cat_path,
                progress=False,
                client=client,
            )
    finally:
        release_blocker.set()

    assert cancelled_count >= 1
    assert len(executed) < len(stations)


def test_area_query_mode_filters_observations_after_retrieval(tmp_path: Path) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = {
        "00123": [
            _row("2024-01-10T00:00:00", -6.3, "GGZ", "GPRS-Water Level"),
            _row("2024-05-15T00:00:00", -2.5, "HGZ", "Manual WL"),
        ],
        "GW 02": [
            _row("2024-01-12T00:00:00", 7.4, "HGZ", "Manual WL"),
            _row("2024-06-20T00:00:00", -8.1, "GGZ", "GPRS-Water Level"),
        ],
    }
    client = _FakeStationWrisClient(_make_handler(store))

    st_manual = wrislib.stations(
        "groundwater",
        near=(21.1458, 79.0882, 20.0),
        mode="manual",
        catalog_url=cat_path,
    )
    assert list(st_manual["station_code"]) == ["GW 02"]

    st_tele = wrislib.stations(
        "groundwater",
        near=(21.1458, 79.0882, 20.0),
        mode="telemetric",
        catalog_url=cat_path,
    )
    assert list(st_tele["station_code"]) == ["00123"]

    gw_all = wrislib.groundwater(
        near=(21.1458, 79.0882, 20.0),
        start="2024-01-01",
        end="2024-12-31",
        mode="all",
        cache=False,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    gw_manual = wrislib.groundwater(
        near=(21.1458, 79.0882, 20.0),
        start="2024-01-01",
        end="2024-12-31",
        mode="manual",
        cache=False,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    gw_tele = wrislib.groundwater(
        near=(21.1458, 79.0882, 20.0),
        start="2024-01-01",
        end="2024-12-31",
        mode="telemetric",
        cache=False,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )

    assert set(gw_manual["station_code"]) == {"00123", "GW 02"}
    assert set(gw_manual["mode"]) == {"Manual"}
    pd.testing.assert_frame_equal(
        gw_manual.reset_index(drop=True),
        gw_all[gw_all["mode"] == "Manual"].reset_index(drop=True),
    )

    assert set(gw_tele["station_code"]) == {"00123", "GW 02"}
    assert set(gw_tele["mode"]) == {"Telemetric"}
    pd.testing.assert_frame_equal(
        gw_tele.reset_index(drop=True),
        gw_all[gw_all["mode"] == "Telemetric"].reset_index(drop=True),
    )


def test_station_cache_identity_isolation_and_defense_in_depth(tmp_path: Path) -> None:
    keys = [
        _station_cache_key("MAHGW 510"),
        _station_cache_key("MAHGW-510"),
        _station_cache_key("mahgw 510"),
        _station_cache_key("A/1"),
        _station_cache_key("A-1"),
    ]
    assert len(set(keys)) == len(keys)

    chunk_cache = ChunkCache(tmp_path / "key_paths")
    paths = [chunk_cache.chunk_path("groundwater", ("station", k), 2024) for k in keys]
    assert len(set(paths)) == len(paths)

    cat_path = tmp_path / "cat.parquet"
    pd.DataFrame(
        [
            {
                "station_code": "MAHGW 510",
                "station_name": "Rise_1",
                "agency": "Maharashtra GW",
                "latitude": 18.5,
                "longitude": 73.9,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 40.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "mahgw 510",
                "station_name": "Lowercase_Well",
                "agency": "Maharashtra GW",
                "latitude": 18.6,
                "longitude": 73.8,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 15.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "A/1",
                "station_name": "Slash_Well",
                "agency": "CGWB",
                "latitude": 19.0,
                "longitude": 74.0,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 50.0,
                "aquifer_type": "Basalt",
            },
        ]
    ).to_parquet(cat_path, index=False)

    store = {
        "MAHGW 510": [_row("2024-06-15T12:00:00", -12.34, "GGZ")],
        "MAHGW-510": [],
        "mahgw 510": [_row("2024-06-16T12:00:00", 5.5, "HGZ", "Manual WL")],
        "A/1": [_row("2024-06-17T12:00:00", -9.0, "GGZ")],
        "A-1": [],
    }

    fwd_cache = tmp_path / "fwd_cache"
    fwd_client = _FakeStationWrisClient(_make_handler(store))
    df_real = wrislib.groundwater(
        "MAHGW 510",
        start="2024-06-01",
        end="2024-06-30",
        cache=True,
        cache_dir=fwd_cache,
        catalog_url=cat_path,
        progress=False,
        client=fwd_client,
    )
    assert len(df_real) == 1
    assert df_real.loc[0, "station_code"] == "MAHGW 510"
    assert df_real.loc[0, "station_name"] == "Rise_1"
    assert len(fwd_client.calls) == 1

    with pytest.raises(DataNotAvailableError):
        wrislib.groundwater(
            "MAHGW-510",
            start="2024-06-01",
            end="2024-06-30",
            cache=True,
            cache_dir=fwd_cache,
            catalog_url=cat_path,
            progress=False,
            client=fwd_client,
        )
    assert len(fwd_client.calls) == 2
    assert fwd_client.calls[1][1]["station_code"] == "MAHGW-510"

    df_lower = wrislib.groundwater(
        "mahgw 510",
        start="2024-06-01",
        end="2024-06-30",
        cache=True,
        cache_dir=fwd_cache,
        catalog_url=cat_path,
        progress=False,
        client=fwd_client,
    )
    assert len(df_lower) == 1
    assert df_lower.loc[0, "station_code"] == "mahgw 510"
    assert df_lower.loc[0, "station_name"] == "Lowercase_Well"
    assert len(fwd_client.calls) == 3

    df_slash = wrislib.groundwater(
        "A/1",
        start="2024-06-01",
        end="2024-06-30",
        cache=True,
        cache_dir=fwd_cache,
        catalog_url=cat_path,
        progress=False,
        client=fwd_client,
    )
    assert df_slash.loc[0, "station_code"] == "A/1"
    with pytest.raises(DataNotAvailableError):
        wrislib.groundwater(
            "A-1",
            start="2024-06-01",
            end="2024-06-30",
            cache=True,
            cache_dir=fwd_cache,
            catalog_url=cat_path,
            progress=False,
            client=fwd_client,
        )

    rev_cache = tmp_path / "rev_cache"
    rev_client = _FakeStationWrisClient(_make_handler(store))
    with pytest.raises(DataNotAvailableError):
        wrislib.groundwater(
            "MAHGW-510",
            start="2024-06-01",
            end="2024-06-30",
            cache=True,
            cache_dir=rev_cache,
            catalog_url=cat_path,
            progress=False,
            client=rev_client,
        )
    assert len(rev_client.calls) == 1

    df_after_empty = wrislib.groundwater(
        "MAHGW 510",
        start="2024-06-01",
        end="2024-06-30",
        cache=True,
        cache_dir=rev_cache,
        catalog_url=cat_path,
        progress=False,
        client=rev_client,
    )
    assert len(df_after_empty) == 1
    assert df_after_empty.loc[0, "station_code"] == "MAHGW 510"
    assert df_after_empty.loc[0, "station_name"] == "Rise_1"
    assert len(rev_client.calls) == 2

    tampered_cache = ChunkCache(tmp_path / "tampered_cache")
    foreign_df = pd.DataFrame(
        [
            {
                "station_code": "MAHGW 510",
                "datetime": pd.Timestamp("2024-06-15 12:00:00"),
                "depth_m": 12.34,
                "unit": "m",
                "datatype_code": "GGZ",
                "datatype_description": "GPRS-Water Level",
                "mode": "Telemetric",
            }
        ]
    )
    tampered_cache.write(
        "groundwater",
        ("station", _station_cache_key("MAHGW-510")),
        2024,
        foreign_df,
    )
    tampered_client = _FakeStationWrisClient(
        _make_handler(
            {
                "MAHGW-510": [_row("2024-06-20T00:00:00", -9.87, "GGZ")],
            }
        )
    )
    df_recovered = wrislib.groundwater(
        "MAHGW-510",
        start="2024-06-01",
        end="2024-06-30",
        cache=True,
        cache_dir=tmp_path / "tampered_cache",
        catalog_url=cat_path,
        progress=False,
        client=tampered_client,
    )
    assert len(tampered_client.calls) == 1
    assert tampered_client.calls[0][1]["station_code"] == "MAHGW-510"
    assert list(df_recovered["station_code"]) == ["MAHGW-510"]
    assert df_recovered["depth_m"].tolist() == [9.87]


def test_max_workers_validation_in_configure_and_groundwater(tmp_path: Path) -> None:
    for bad_type in (True, False, "4", 2.5):
        with pytest.raises(TypeError, match="max_workers"):
            wrislib.configure(max_workers=bad_type)
        with pytest.raises(TypeError, match="max_workers"):
            wrislib.groundwater("GW001", start="2024-01-01", max_workers=bad_type)

    for bad_val in (0, -3, 33, 1000):
        with pytest.raises(ValueError, match="max_workers"):
            wrislib.configure(max_workers=bad_val)
        with pytest.raises(ValueError, match="max_workers"):
            wrislib.groundwater("GW001", start="2024-01-01", max_workers=bad_val)

    wrislib.configure(max_workers=32)
    assert wrislib.get_config().max_workers == 32
    wrislib.reset_config()


def test_cached_null_mode_backfilled_from_catalog_before_mode_filter(tmp_path: Path) -> None:
    cat_path = tmp_path / "catalog.parquet"
    pd.DataFrame(
        [
            {
                "station_code": "GW_MANUAL_NULL",
                "station_name": "Manual Well",
                "agency": "CGWB",
                "latitude": 18.5,
                "longitude": 73.8,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 15.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "GW_TELE_NULL",
                "station_name": "Tele Well",
                "agency": "CGWB",
                "latitude": 18.6,
                "longitude": 73.9,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 45.0,
                "aquifer_type": "Basalt",
            },
        ]
    ).to_parquet(cat_path, index=False)

    cache_dir = tmp_path / "cache"
    chunk_cache = ChunkCache(cache_dir)
    for code, depth in (("GW_MANUAL_NULL", 6.2), ("GW_TELE_NULL", 14.8)):
        cached_df = pd.DataFrame(
            [
                {
                    "station_code": code,
                    "datetime": pd.Timestamp("2024-06-15 00:00:00"),
                    "depth_m": depth,
                    "raw_value": depth,
                    "unit": "m",
                    "datatype_code": "UNK",
                    "mode": None,
                    "is_elevation": False,
                }
            ]
        )
        chunk_cache.write(
            "groundwater",
            ("station", _station_cache_key(code)),
            2024,
            cached_df,
        )

    manual_df = wrislib.groundwater(
        ["GW_MANUAL_NULL", "GW_TELE_NULL"],
        start="2024-06-01",
        end="2024-06-30",
        mode="manual",
        cache=True,
        offline=True,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
    )
    assert list(manual_df["station_code"]) == ["GW_MANUAL_NULL"]
    assert list(manual_df["mode"]) == ["Manual"]

    tele_df = wrislib.groundwater(
        ["GW_MANUAL_NULL", "GW_TELE_NULL"],
        start="2024-06-01",
        end="2024-06-30",
        mode="telemetric",
        cache=True,
        offline=True,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
    )
    assert list(tele_df["station_code"]) == ["GW_TELE_NULL"]
    assert list(tele_df["mode"]) == ["Telemetric"]


def test_offline_partial_station_and_partial_year_raise_and_full_cache_succeeds(
    tmp_path: Path,
) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    client = _FakeStationWrisClient(_make_handler(store))
    cache_dir = tmp_path / "offline_cache"

    df_one = wrislib.groundwater(
        "00123",
        start=2024,
        end=2024,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert len(df_one) == 2

    with pytest.raises(DataNotAvailableError, match=r"GW 02: 2024.*offline=False"):
        wrislib.groundwater(
            ["00123", "GW 02"],
            start=2024,
            end=2024,
            offline=True,
            cache_dir=cache_dir,
            catalog_url=cat_path,
            progress=False,
        )

    with pytest.raises(DataNotAvailableError, match=r"00123: 2023.*offline=False"):
        wrislib.groundwater(
            "00123",
            start=2023,
            end=2024,
            offline=True,
            cache_dir=cache_dir,
            catalog_url=cat_path,
            progress=False,
        )

    wrislib.groundwater(
        ["00123", "GW 02"],
        start=2023,
        end=2024,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )

    df_off = wrislib.groundwater(
        ["00123", "GW 02"],
        start=2023,
        end=2024,
        offline=True,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
    )
    assert set(df_off["station_code"]) == {"00123", "GW 02"}
    assert len(df_off) == 5
    assert df_off.attrs["stations_requested"] == 2
    assert df_off.attrs["stations_fetched"] == 0
    assert df_off.attrs["stations_cached"] == 2


def test_agency_all_variants_match_agency_none_and_preserve_uncataloged_stations(
    tmp_path: Path,
) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    client = _FakeStationWrisClient(_make_handler(store))
    codes = ["00123", "UNCATALOGED_99"]

    baseline = wrislib.groundwater(
        codes,
        start=2024,
        end=2024,
        agency=None,
        cache=False,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert set(baseline["station_code"]) == {"00123", "UNCATALOGED_99"}

    for agency_value in ("all", "ALL", ["all"], ["CGWB", "all"]):
        actual = wrislib.groundwater(
            codes,
            start=2024,
            end=2024,
            agency=agency_value,
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        pd.testing.assert_frame_equal(actual, baseline)

    missing_cat = tmp_path / "missing_catalog.parquet"
    uncat_none = wrislib.groundwater(
        "UNCATALOGED_99",
        start=2024,
        end=2024,
        agency=None,
        cache=False,
        catalog_url=missing_cat,
        progress=False,
        client=client,
    )
    uncat_all = wrislib.groundwater(
        "UNCATALOGED_99",
        start=2024,
        end=2024,
        agency="all",
        cache=False,
        catalog_url=missing_cat,
        progress=False,
        client=client,
    )
    pd.testing.assert_frame_equal(uncat_all, uncat_none)


def test_groundwater_batch_writes_manifest_once_and_skips_empty_parquet_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from wrislib.core import cache as cache_mod

    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    stations = ["00123", "GW 02", "GWHY35", "21KI06BW040"]

    orig_write_text = cache_mod._atomic_write_text
    manifest_writes: list[int] = []

    def tracked_write_text(path: Path, content: str) -> None:
        if path.name == "manifest.json":
            manifest_writes.append(len(content.encode("utf-8")))
        orig_write_text(path, content)

    monkeypatch.setattr(cache_mod, "_atomic_write_text", tracked_write_text)

    for workers in (1, 4):
        cache_dir = tmp_path / f"batch_w{workers}"
        client = _FakeStationWrisClient(_make_handler(store))
        manifest_writes.clear()

        df = wrislib.groundwater(
            stations,
            start=2015,
            end=2024,
            max_workers=workers,
            cache_dir=cache_dir,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert len(df) == 8
        assert len(manifest_writes) == 1

        chunk_cache = ChunkCache(cache_dir)
        empty_year_path = chunk_cache.chunk_path(
            "groundwater", ("station", _station_cache_key("GW 02")), 2018
        )
        assert not empty_year_path.exists()
        assert chunk_cache.has("groundwater", ("station", _station_cache_key("GW 02")), 2018)

        client.calls.clear()
        df_cached = wrislib.groundwater(
            stations,
            start=2015,
            end=2024,
            cache_dir=cache_dir,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert client.calls == []
        pd.testing.assert_frame_equal(df_cached, df)

        df_offline = wrislib.groundwater(
            stations,
            start=2015,
            end=2024,
            offline=True,
            cache_dir=cache_dir,
            catalog_url=cat_path,
            progress=False,
        )
        pd.testing.assert_frame_equal(df_offline, df)

        chunk_cache.clear("groundwater")
        assert not chunk_cache.has(
            "groundwater", ("station", _station_cache_key("GW 02")), 2018
        )


def test_external_session_client_clamps_workers_to_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import requests

    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    handler = _make_handler(store)
    seen_threads: set[int] = set()
    caller_thread = threading.get_ident()

    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        seen_threads.add(threading.get_ident())
        body = kwargs["json"]
        resp = requests.Response()
        resp.status_code = 200
        resp._content = json.dumps(
            {"statusCode": 200, "message": "ok", "data": handler(STATION_ENDPOINT, body)}
        ).encode("utf-8")
        return resp

    monkeypatch.setattr(session, "post", fake_post)
    client = WrisClient(
        config=WrisConfig(rate_limit=0.0, max_retries=0),
        session=session,
        sleep_fn=lambda _: None,
    )
    df = wrislib.groundwater(
        ["00123", "GW 02", "GWHY35", "21KI06BW040"],
        start="2024-01-01",
        end="2024-12-31",
        max_workers=4,
        cache=False,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert len(df) == 6
    assert seen_threads == {caller_thread}


def test_groundwater_self_heals_corrupt_parquet_cache(tmp_path: Path) -> None:
    cat_path = _build_catalog(tmp_path / "gw_cat.parquet")
    store = _station_store()
    cache_dir = tmp_path / "corrupt_cache"
    client = _FakeStationWrisClient(_make_handler(store))

    first = wrislib.groundwater(
        "00123",
        start="2024-01-01",
        end="2024-12-31",
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert len(first) == 2

    chunk_path = ChunkCache(cache_dir).chunk_path(
        "groundwater", ("station", _station_cache_key("00123")), 2024
    )
    chunk_path.write_bytes(b"")

    client.calls.clear()
    healed = wrislib.groundwater(
        "00123",
        start="2024-01-01",
        end="2024-12-31",
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert len(client.calls) == 1
    pd.testing.assert_frame_equal(healed, first)

    chunk_path.write_bytes(b"corrupt")
    client.calls.clear()
    healed_refresh = wrislib.groundwater(
        "00123",
        start="2024-01-01",
        end="2024-12-31",
        refresh=True,
        cache_dir=cache_dir,
        catalog_url=cat_path,
        progress=False,
        client=client,
    )
    assert len(client.calls) == 1
    pd.testing.assert_frame_equal(healed_refresh, first)
