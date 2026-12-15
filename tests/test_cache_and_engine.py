from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import warnings

import pandas as pd
import pytest

import wrislib
from wrislib.adapters.engine import _paginate_dataset, _resolve_date_bounds
from wrislib.adapters.groundwater import GROUNDWATER_COLUMNS
from wrislib.config import get_config
from wrislib.core.cache import ChunkCache
from wrislib.exceptions import (
    AmbiguousLocationError,
    ApiError,
    DataNotAvailableError,
    LocationNotFoundError,
)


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
    state: str = "Maharashtra",
    agency: str = "CGWB",
    data_time: str = "2024-01-02T00:00:00",
    data_value: float = -4.5,
    mode: str = "Telemetric",
    datatype_code: str | None = None,
    description: str | None = None,
    lat: float = 21.15,
    lon: float = 79.09,
) -> dict[str, Any]:
    resolved_code = datatype_code if datatype_code is not None else ("GGZ" if mode == "Telemetric" else "HGZ")
    if description is not None:
        resolved_desc = description
    elif resolved_code == "MSL":
        resolved_desc = "Manual Water Level - AMSL"
    elif resolved_code == "MS4":
        resolved_desc = "GPRS Water Level - AMSL4"
    elif resolved_code == "GGZ":
        resolved_desc = "GPRS-Water Level"
    else:
        resolved_desc = "MANUAL-Water Level"
    return {
        "stationCode": station_code,
        "stationName": f"Well {station_code}",
        "dataTime": data_time,
        "dataValue": data_value,
        "unit": "m",
        "dataAcquisitionMode": mode,
        "datatypeCode": resolved_code,
        "description": resolved_desc,
        "agencyName": agency,
        "state": state,
        "district": district,
        "tehsil": "-",
        "block": None,
        "village": None,
        "latitude": lat,
        "longitude": lon,
        "wellType": "Piezometer",
        "wellDepth": 35.0,
        "wellAquiferType": "Unconfined",
        "stationStatus": "Active",
    }


def test_chunk_cache_read_write_info_clear_and_ttl(tmp_path: Path) -> None:
    cache_root = tmp_path / "chunk_cache"
    cache = ChunkCache(cache_dir=cache_root)
    assert cache.info()["file_count"] == 0

    df_gw = pd.DataFrame({"station_code": ["S1"], "depth_m": [4.2]})
    path_gw = cache.write("groundwater", ("admin", "Maharashtra", "Nagpur", "CGWB"), 2023, df_gw)
    assert path_gw.is_file()
    assert cache.has("groundwater", ("admin", "Maharashtra", "Nagpur", "CGWB"), 2023)

    roundtrip = cache.read("groundwater", ("admin", "Maharashtra", "Nagpur", "CGWB"), 2023)
    assert roundtrip is not None
    assert list(roundtrip["station_code"]) == ["S1"]

    df_res = pd.DataFrame({"station_code": ["R1"], "level": [101.0]})
    cache.write("reservoir", ("admin", "Maharashtra", "Nagpur", "CWC"), 2023, df_res)

    cache.write("groundwater", ("admin", "Maharashtra", "Pune", "CGWB"), 2023, pd.DataFrame())
    assert cache.has("groundwater", ("admin", "Maharashtra", "Pune", "CGWB"), 2023)
    empty_read = cache.read("groundwater", ("admin", "Maharashtra", "Pune", "CGWB"), 2023)
    assert empty_read is not None and empty_read.empty

    info = cache.info()
    assert info["file_count"] == 3
    assert info["total_bytes"] > 0
    assert info["datasets"] == ["groundwater", "reservoir"]

    current_year = date.today().year
    curr_path = cache.write("groundwater", ("admin", "Goa", "NORTH GOA", "CGWB"), current_year, df_gw)
    key = curr_path.relative_to(cache_root).as_posix()
    assert cache.is_fresh(key, current_year, ttl_hours=24.0)

    manifest_path = cache_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    manifest["entries"][key]["written_at"] = old_ts
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    assert not cache.has("groundwater", ("admin", "Goa", "NORTH GOA", "CGWB"), current_year)
    assert cache.has(
        "groundwater",
        ("admin", "Goa", "NORTH GOA", "CGWB"),
        current_year,
        allow_stale=True,
    )

    deleted_gw = cache.clear("groundwater")
    assert deleted_gw == 3
    assert cache.info()["datasets"] == ["reservoir"]

    deleted_rest = cache.clear()
    assert deleted_rest == 1
    assert cache.info()["file_count"] == 0


def test_top_level_cache_helpers_use_configured_dir(tmp_path: Path) -> None:
    target = tmp_path / "configured_cache"
    wrislib.configure(cache_dir=target)
    assert wrislib.cache.get_dir() == target
    assert wrislib.cache.info()["file_count"] == 0
    ChunkCache().write("groundwater", ("station", "S1"), 2022, pd.DataFrame({"a": [1]}))
    assert wrislib.cache.info()["file_count"] == 1
    assert wrislib.cache.clear() == 1
    assert wrislib.cache.info()["file_count"] == 0


def test_cache_hit_reuses_full_year_for_narrower_dates_mode_and_sign(
    tmp_path: Path,
) -> None:
    mixed_rows = [
        _gw_row(station_code="T1", district="Nagpur", data_time="2024-01-01T06:00:00", data_value=-4.1, mode="Telemetric"),
        _gw_row(station_code="T1", district="Nagpur", data_time="2024-01-03T06:00:00", data_value=-4.3, mode="Telemetric"),
        _gw_row(station_code="T1", district="Nagpur", data_time="2024-01-06T00:00:00", data_value=-4.6, mode="Telemetric"),
        _gw_row(station_code="M1", district="Nagpur", data_time="2024-01-03T08:00:00", data_value=6.2, mode="Manual"),
        _gw_row(station_code="M1", district="Nagpur", data_time="2024-02-10T08:00:00", data_value=6.8, mode="Manual"),
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: mixed_rows)
    cache_dir = tmp_path / "gw_cache"

    df1 = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-04-01",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert client.dataset_calls[0][1]["startdate"] == "2024-01-01"
    assert client.dataset_calls[0][1]["enddate"] == "2024-12-31"
    assert len(df1) == 5
    assert df1.attrs["chunks_fetched"] == 1
    assert df1.attrs["chunks_cached"] == 0

    df_narrow = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-03",
        end="2024-01-03",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert len(df_narrow) == 2
    assert df_narrow.attrs["chunks_cached"] == 1
    assert df_narrow.attrs["chunks_fetched"] == 0

    df_manual = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-02-28",
        mode="manual",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert len(df_manual) == 2
    assert (df_manual["mode"] == "Manual").all()

    df_raw_sign = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-05",
        mode="telemetric",
        normalize_sign=False,
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert len(df_raw_sign) == 2
    assert (df_raw_sign["depth_m"] < 0).all()
    assert df_raw_sign["qc_flag"].str.contains("NEGATIVE_DEPTH").all()


def test_offline_mode_hits_cache_and_raises_on_miss(tmp_path: Path) -> None:
    cache_dir = tmp_path / "offline_cache"
    rows = [_gw_row(station_code="OFF1", district="Nagpur", data_time="2024-01-02T00:00:00")]
    client = FakeWrisClient(dataset_handler=lambda path, params: rows)

    wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-05",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )

    df_offline = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-05",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
    )
    assert len(df_offline) == 1
    assert df_offline.attrs["chunks_cached"] == 1
    assert df_offline.attrs["chunks_fetched"] == 0

    with pytest.raises(DataNotAvailableError):
        wrislib.groundwater(
            state="Maharashtra",
            district="Pune",
            start="2024-01-01",
            end="2024-01-05",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )

    with pytest.raises(DataNotAvailableError, match="agency='all'"):
        wrislib.groundwater(
            state="Maharashtra",
            district="Nagpur",
            agency="all",
            start="2024-01-01",
            end="2024-01-05",
            cache_dir=cache_dir,
            offline=True,
            progress=False,
        )


def test_multi_district_and_whole_state_fanout(tmp_path: Path) -> None:
    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        dist = params["districtName"]
        state = params["stateName"]
        return [_gw_row(station_code=f"ST_{dist}", district=dist, state=state, data_value=-3.5)]

    client = FakeWrisClient(dataset_handler=dataset_handler)
    cache_dir = tmp_path / "fanout_cache"

    multi_df = wrislib.groundwater(
        state="Maharashtra",
        district=["Nagpur", "Pune"],
        start="2024-01-01",
        end="2024-01-05",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert sorted(multi_df["district"].tolist()) == ["Nagpur", "Pune"]
    assert multi_df.attrs["chunks_total"] == 2

    state_df = wrislib.groundwater(
        state="Goa",
        start="2024-01-01",
        end="2024-01-05",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert sorted(state_df["district"].tolist()) == ["NORTH GOA", "SOUTH GOA"]
    assert state_df.attrs["chunks_total"] == 2


def test_agency_all_discovers_via_agency_list_in_any_case(
    sample_loader: Any,
    tmp_path: Path,
) -> None:
    agencies_payload = sample_loader("verified_agencies_nagpur_gw.json")["data"]

    def master_handler(path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        assert path == "/masterAgency/AgencyListInAnyCase"
        assert body["district_id"] == "127109"
        assert body["datasetcode"] == "GWATERLVL"
        return agencies_payload

    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        agency = params["agencyName"]
        return [
            _gw_row(
                station_code=f"ST_{agency}",
                district="Nagpur",
                agency=agency,
                data_value=-5.0 if agency == "CGWB" else 7.0,
                mode="Telemetric" if agency == "CGWB" else "Manual",
            )
        ]

    client = FakeWrisClient(dataset_handler=dataset_handler, master_handler=master_handler)
    df = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        agency="all",
        start="2024-01-01",
        end="2024-01-05",
        cache_dir=tmp_path / "agency_all_cache",
        progress=False,
        client=client,
    )
    assert len(client.master_calls) == 1
    assert sorted(df["agency"].unique().tolist()) == ["CGWB", "Maharashtra GW"]
    assert len(df) == 2


def test_amravati_spelling_variant_merge(tmp_path: Path) -> None:
    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        dist = params["districtName"]
        if dist == "Amravati":
            return [_gw_row(station_code="AMR_1", district="Amravati", data_value=-3.2)]
        if dist == "Amaravati":
            return [_gw_row(station_code="AMAR_2", district="Amaravati", data_value=-6.4)]
        return []

    client = FakeWrisClient(dataset_handler=dataset_handler)
    df = wrislib.groundwater(
        state="Maharashtra",
        district="Amravati",
        start="2024-01-01",
        end="2024-01-05",
        cache_dir=tmp_path / "variant_cache",
        progress=False,
        client=client,
    )
    queried_districts = [call[1]["districtName"] for call in client.dataset_calls]
    assert queried_districts == ["Amravati", "Amaravati"]
    assert sorted(df["station_code"].tolist()) == ["AMAR_2", "AMR_1"]


def test_direct_station_fetch_uses_master_endpoint_and_clips(
    sample_loader: Any,
    tmp_path: Path,
) -> None:
    station_rows = sample_loader("verified_station_data_nagpur.json")["data"]

    def master_handler(path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        assert path == "/CommonDataSetMasterAPI/getCommonDataSetByStationCode"
        assert body["station_code"] == "CGWBNG0558"
        assert body["dataset"] == "GWATERLVL"
        return station_rows

    client = FakeWrisClient(master_handler=master_handler)
    cache_dir = tmp_path / "station_cache"

    df = wrislib.groundwater(
        station="CGWBNG0558",
        start="2024-01-01",
        end="2024-01-05",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.master_calls) == 1
    assert len(df) == 20
    assert df["datetime"].max() == pd.Timestamp("2024-01-05 18:00:00")
    assert (df["depth_m"] > 0).all()

    cached_df = wrislib.groundwater(
        station="CGWBNG0558",
        start="2024-01-01",
        end="2024-01-03",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
    )
    assert len(cached_df) == 12
    assert cached_df["datetime"].max() == pd.Timestamp("2024-01-03 18:00:00")


def test_streaming_parquet_output_and_validation(tmp_path: Path) -> None:
    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        dist = params["districtName"]
        return [
            _gw_row(station_code=f"S_{dist}", district=dist, data_time="2024-01-02T00:00:00", data_value=-4.0),
            _gw_row(station_code=f"S_{dist}", district=dist, data_time="2024-01-03T00:00:00", data_value=-4.5),
        ]

    client = FakeWrisClient(dataset_handler=dataset_handler)
    out_parquet = tmp_path / "streamed" / "nagpur_pune.parquet"

    df = wrislib.groundwater(
        state="Maharashtra",
        district=["Nagpur", "Pune"],
        start="2024-01-01",
        end="2024-01-05",
        cache_dir=tmp_path / "stream_cache",
        progress=False,
        out=out_parquet,
        client=client,
    )
    assert out_parquet.is_file()
    written = pd.read_parquet(out_parquet)
    assert list(written.columns) == GROUNDWATER_COLUMNS
    assert len(written) == len(df) == 4
    assert sorted(written["district"].unique().tolist()) == ["Nagpur", "Pune"]

    empty_parquet = tmp_path / "streamed" / "empty.parquet"
    empty_client = FakeWrisClient(dataset_handler=lambda path, params: [])
    empty_df = wrislib.groundwater(
        state="Goa",
        district="NORTH GOA",
        start="2024-01-01",
        end="2024-01-05",
        cache=False,
        progress=False,
        out=empty_parquet,
        client=empty_client,
    )
    assert empty_df.empty
    assert empty_parquet.is_file()
    empty_written = pd.read_parquet(empty_parquet)
    assert empty_written.empty
    assert list(empty_written.columns) == GROUNDWATER_COLUMNS

    with pytest.raises(ValueError, match="Unsupported output extension"):
        wrislib.groundwater(
            state="Maharashtra",
            district="Nagpur",
            start="2024-01-01",
            end="2024-01-05",
            out=tmp_path / "bad.xlsx",
            client=client,
        )


def test_basin_query_on_groundwater_and_invalid_scopes_raise() -> None:
    with pytest.raises(DataNotAvailableError):
        wrislib.fetch(
            "groundwater",
            basin="Godavari",
            sub_basin="Wardha",
            start="2024-01-01",
            end="2024-01-05",
            offline=True,
            progress=False,
        )

    with pytest.raises(ValueError, match="mutually exclusive"):
        wrislib.groundwater(
            state="Maharashtra",
            station="CGWBNG0558",
            start="2024-01-01",
            end="2024-01-05",
            progress=False,
        )

    with pytest.raises(ValueError, match="mutually exclusive"):
        wrislib.groundwater(
            basin="Godavari",
            station="CGWBNG0558",
            start="2024-01-01",
            end="2024-01-05",
            progress=False,
        )

    with pytest.raises(ValueError, match="Provide one query scope"):
        wrislib.groundwater(
            start="2024-01-01",
            end="2024-01-05",
            progress=False,
        )


def test_discover_stations_master_and_catalog_paths(
    sample_loader: Any,
    tmp_path: Path,
) -> None:
    agencies_data = sample_loader("verified_agencies_nagpur_gw.json")["data"]
    stations_data = sample_loader("verified_stations_nagpur_live.json")["data"]
    mixed_stations = list(stations_data[:5]) + [
        {
            "stationcode": "CGWBNG0558",
            "stationname": "Kanholibara_2",
            "datasetcode": "GWATERLVL",
            "agencyid": 113,
            "district_id": 127109,
            "telemetric": True,
        }
    ]

    catalog_path = tmp_path / "gw_stations_catalog.parquet"
    pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "CGWBNG0558",
                "station_name": "Kanholibara_2",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Wainganga",
                "latitude": 21.15,
                "longitude": 79.09,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 35.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            },
            {
                "dataset": "groundwater",
                "station_code": "CGWBNG0001",
                "station_name": "Nagpur Dug Well",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Wainganga",
                "latitude": 21.14,
                "longitude": 79.08,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 15.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            },
            {
                "dataset": "groundwater",
                "station_code": "CGWBPN0002",
                "station_name": "Pune Far Well",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Pune",
                "basin": "Krishna",
                "sub_basin": "Bhima",
                "latitude": 18.52,
                "longitude": 73.85,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 20.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            },
        ]
    ).to_parquet(catalog_path, index=False)

    def master_handler(path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        if path == "/masterAgency/AgencyListInAnyCase":
            return agencies_data
        if path == "/masterStationDS/stationDSList":
            assert body["agencyid"] == "113"
            return mixed_stations
        return []

    client = FakeWrisClient(master_handler=master_handler)

    all_st = wrislib.stations(
        "groundwater",
        state="Maharashtra",
        district="Nagpur",
        agency="CGWB",
        catalog_url=catalog_path,
        client=client,
    )
    assert len(client.master_calls) == 0
    assert sorted(all_st["station_code"].tolist()) == ["CGWBNG0001", "CGWBNG0558"]

    tele_st = wrislib.stations(
        "groundwater",
        state="Maharashtra",
        district="Nagpur",
        agency="CGWB",
        mode="telemetric",
        catalog_url=catalog_path,
    )
    assert list(tele_st["station_code"]) == ["CGWBNG0558"]
    assert tele_st.loc[0, "mode"] == "Telemetric"

    manual_st = wrislib.stations(
        "groundwater",
        state="Maharashtra",
        district="Nagpur",
        agency="CGWB",
        mode="manual",
        catalog_url=catalog_path,
    )
    assert list(manual_st["station_code"]) == ["CGWBNG0001"]
    assert manual_st.loc[0, "mode"] == "Manual"

    unfiltered = wrislib.stations("groundwater", catalog_url=catalog_path)
    assert len(unfiltered) == 3

    with_start = wrislib.stations(
        "groundwater",
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-05",
        near=(21.1458, 79.0882, 20.0),
        catalog_url=catalog_path,
    )
    assert sorted(with_start["station_code"].tolist()) == ["CGWBNG0001", "CGWBNG0558"]
    assert "distance_km" in with_start.columns

    with pytest.raises(LocationNotFoundError):
        wrislib.stations("groundwater", state="Atlantis", catalog_url=catalog_path)

    with pytest.raises(AmbiguousLocationError):
        wrislib.stations("groundwater", district="Aurangabad", catalog_url=catalog_path)

    with pytest.raises(ValueError, match="requires station coordinates"):
        wrislib.stations(
            "river_level",
            state="Maharashtra",
            district="Nagpur",
            agency="CGWB",
            near=(21.1458, 79.0882, 50.0),
            client=client,
        )


def test_chunk_cache_monthly_period_and_ttl(tmp_path: Path) -> None:
    cache_root = tmp_path / "monthly_cache"
    cache = ChunkCache(cache_dir=cache_root)
    df = pd.DataFrame({"station_code": ["S1"], "depth_m": [5.0]})

    hist_path = cache.write("groundwater", ("admin", "Maharashtra", "Nagpur", "CGWB"), "2024-01", df)
    assert hist_path.name == "2024-01.parquet"
    assert cache.has("groundwater", ("admin", "Maharashtra", "Nagpur", "CGWB"), "2024-01")
    hist_key = hist_path.relative_to(cache_root).as_posix()
    assert cache.is_fresh(hist_key, "2024-01", ttl_hours=0.0)

    today = date.today()
    curr_period = f"{today.year:04d}-{today.month:02d}"
    curr_path = cache.write("groundwater", ("admin", "Maharashtra", "Nagpur", "CGWB"), curr_period, df)
    curr_key = curr_path.relative_to(cache_root).as_posix()
    assert cache.is_fresh(curr_key, curr_period, ttl_hours=24.0)

    manifest_path = cache_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["entries"][curr_key]["written_at"] = (
        datetime.now(timezone.utc) - timedelta(hours=48)
    ).isoformat()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    assert not cache.has("groundwater", ("admin", "Maharashtra", "Nagpur", "CGWB"), curr_period)
    assert cache.has(
        "groundwater",
        ("admin", "Maharashtra", "Nagpur", "CGWB"),
        curr_period,
        allow_stale=True,
    )


def test_short_query_caches_monthly_instead_of_full_year(tmp_path: Path) -> None:
    rows = [
        _gw_row(station_code="M1", district="Nagpur", data_time="2024-01-05T00:00:00", data_value=-4.2),
        _gw_row(station_code="M1", district="Nagpur", data_time="2024-01-12T00:00:00", data_value=-4.5),
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: rows)
    cache_dir = tmp_path / "short_monthly_cache"

    df = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-15",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(df) == 2
    assert len(client.dataset_calls) == 1
    assert client.dataset_calls[0][1]["startdate"] == "2024-01-01"
    assert client.dataset_calls[0][1]["enddate"] == "2024-01-31"

    cache = ChunkCache(cache_dir=cache_dir)
    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")
    assert cache.chunk_path("groundwater", parts, "2024-01").is_file()
    assert not cache.chunk_path("groundwater", parts, 2024).is_file()

    df_cached = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-05",
        end="2024-01-10",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert len(df_cached) == 1
    assert df_cached.attrs["chunks_cached"] == 1
    assert df_cached.attrs["chunks_fetched"] == 0


def test_short_query_reuses_existing_full_year_cache_with_zero_http_calls(tmp_path: Path) -> None:
    rows = [
        _gw_row(station_code="Y1", district="Nagpur", data_time="2024-01-03T00:00:00", data_value=-3.8),
        _gw_row(station_code="Y1", district="Nagpur", data_time="2024-06-15T00:00:00", data_value=-5.1),
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: rows)
    cache_dir = tmp_path / "full_year_reuse_cache"

    wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start=2024,
        end=2024,
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    cache = ChunkCache(cache_dir=cache_dir)
    parts = ("admin", "Maharashtra", "Nagpur", "CGWB")
    assert cache.chunk_path("groundwater", parts, 2024).is_file()

    short_df = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-10",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert len(short_df) == 1
    assert short_df.attrs["chunks_cached"] == 1
    assert short_df.attrs["chunks_fetched"] == 0
    assert not cache.chunk_path("groundwater", parts, "2024-01").is_file()


def test_toggling_include_elevation_reuses_cache_with_zero_http_calls(tmp_path: Path) -> None:
    rows = [
        _gw_row(
            station_code="GOA1",
            state="Goa",
            district="NORTH GOA",
            data_time="2024-01-02T00:00:00",
            data_value=-4.1,
            mode="Telemetric",
            datatype_code="GGZ",
        ),
        _gw_row(
            station_code="GOA1",
            state="Goa",
            district="NORTH GOA",
            data_time="2024-01-02T00:00:00",
            data_value=3.7,
            mode="Telemetric",
            datatype_code="HGZ",
        ),
        _gw_row(
            station_code="GOA1",
            state="Goa",
            district="NORTH GOA",
            data_time="2024-01-02T00:00:00",
            data_value=48.2,
            mode="Manual",
            datatype_code="MSL",
        ),
        _gw_row(
            station_code="GOA1",
            state="Goa",
            district="NORTH GOA",
            data_time="2024-01-02T06:00:00",
            data_value=102.5,
            mode="Telemetric",
            datatype_code="MS4",
        ),
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: rows)
    cache_dir = tmp_path / "elev_toggle_cache"

    df_no_elev = wrislib.groundwater(
        state="Goa",
        district="NORTH GOA",
        start="2024-01-01",
        end="2024-01-10",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert sorted(df_no_elev["datatype_code"].tolist()) == ["GGZ", "HGZ"]
    assert sorted(df_no_elev["depth_m"].tolist()) == pytest.approx([3.7, 4.1])

    df_with_elev = wrislib.groundwater(
        state="Goa",
        district="NORTH GOA",
        start="2024-01-01",
        end="2024-01-10",
        include_elevation=True,
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert df_with_elev.attrs["chunks_cached"] == 1
    assert df_with_elev.attrs["chunks_fetched"] == 0
    assert sorted(df_with_elev["datatype_code"].tolist()) == ["GGZ", "HGZ", "MS4", "MSL"]
    elev_rows = df_with_elev.loc[df_with_elev["datatype_code"].isin(["MSL", "MS4"])]
    assert len(elev_rows) == 2
    assert elev_rows["depth_m"].isna().all()
    assert (elev_rows["qc_flag"] == "NON_DEPTH_DATATYPE").all()
    assert sorted(elev_rows["raw_value"].tolist()) == pytest.approx([48.2, 102.5])

    df_back_no_elev = wrislib.groundwater(
        state="Goa",
        district="NORTH GOA",
        start="2024-01-01",
        end="2024-01-10",
        include_elevation=False,
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert len(client.dataset_calls) == 1
    assert sorted(df_back_no_elev["datatype_code"].tolist()) == ["GGZ", "HGZ"]


def test_zero_island_and_sentinel_preserved_across_cache_roundtrip(tmp_path: Path) -> None:
    rows = [
        _gw_row(
            station_code="ZERO_WELL",
            district="Nagpur",
            data_time="2024-01-02T00:00:00",
            data_value=-5.5,
            mode="Telemetric",
            datatype_code="GGZ",
            lat=0.0,
            lon=0.0,
        ),
        _gw_row(
            station_code="SENT_WELL",
            district="Nagpur",
            data_time="2024-01-02T00:00:00",
            data_value=-99.90,
            mode="Telemetric",
            datatype_code="GGZ",
            lat=21.15,
            lon=79.09,
        ),
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: rows)
    cache_dir = tmp_path / "qc_roundtrip_cache"

    df_first = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-10",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    ).set_index("station_code")
    assert len(client.dataset_calls) == 1
    assert pd.isna(df_first.loc["ZERO_WELL", "latitude"])
    assert pd.isna(df_first.loc["ZERO_WELL", "longitude"])
    assert df_first.loc["ZERO_WELL", "depth_m"] == pytest.approx(5.5)
    assert df_first.loc["ZERO_WELL", "qc_flag"] == "INVALID_COORDS"
    assert pd.isna(df_first.loc["SENT_WELL", "depth_m"])
    assert df_first.loc["SENT_WELL", "raw_value"] == pytest.approx(-99.9)
    assert df_first.loc["SENT_WELL", "qc_flag"] == "SENTINEL_VALUE"

    df_cached = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-10",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
    ).set_index("station_code")
    assert pd.isna(df_cached.loc["ZERO_WELL", "latitude"])
    assert pd.isna(df_cached.loc["ZERO_WELL", "longitude"])
    assert df_cached.loc["ZERO_WELL", "depth_m"] == pytest.approx(5.5)
    assert df_cached.loc["ZERO_WELL", "qc_flag"] == "INVALID_COORDS"
    assert pd.isna(df_cached.loc["SENT_WELL", "depth_m"])
    assert df_cached.loc["SENT_WELL", "qc_flag"] == "SENTINEL_VALUE"

    df_cached_raw = wrislib.groundwater(
        state="Maharashtra",
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-10",
        normalize_sign=False,
        cache_dir=cache_dir,
        offline=True,
        progress=False,
    ).set_index("station_code")
    assert pd.isna(df_cached_raw.loc["ZERO_WELL", "latitude"])
    assert pd.isna(df_cached_raw.loc["ZERO_WELL", "longitude"])
    assert df_cached_raw.loc["ZERO_WELL", "depth_m"] == pytest.approx(-5.5)
    assert df_cached_raw.loc["ZERO_WELL", "qc_flag"] == "INVALID_COORDS,NEGATIVE_DEPTH"
    assert pd.isna(df_cached_raw.loc["SENT_WELL", "depth_m"])
    assert df_cached_raw.loc["SENT_WELL", "raw_value"] == pytest.approx(-99.9)
    assert df_cached_raw.loc["SENT_WELL", "qc_flag"] == "SENTINEL_VALUE"


def test_resolve_date_bounds_option_a_uniform_open_end_and_explicit_end() -> None:
    today = pd.Timestamp(date.today())

    assert _resolve_date_bounds(2023, None) == (pd.Timestamp("2023-01-01"), today)
    assert _resolve_date_bounds("2023-06", None) == (pd.Timestamp("2023-06-01"), today)
    assert _resolve_date_bounds("2023-06-15", None) == (pd.Timestamp("2023-06-15"), today)
    assert _resolve_date_bounds(2023, 2023) == (
        pd.Timestamp("2023-01-01"),
        pd.Timestamp("2023-12-31"),
    )
    assert _resolve_date_bounds("2023-06", "2023-06") == (
        pd.Timestamp("2023-06-01"),
        pd.Timestamp("2023-06-30"),
    )

    with pytest.raises(ValueError, match="on or before"):
        _resolve_date_bounds("2024-06-01", "2024-05-01")


def test_default_page_size_50000_and_paginate_dataset_fallback() -> None:
    assert get_config().page_size == 50000

    seen_sizes: list[tuple[str, str]] = []

    def handler_step_down(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        size = params["size"]
        page = params["page"]
        seen_sizes.append((size, page))
        if size == "50000":
            raise ApiError("Server timeout", status_code=504)
        if size == "10000":
            if page == "0":
                return [{"id": i} for i in range(10000)]
            raise ApiError("Payload too large", status_code=500)
        if size == "1000":
            if page == "0":
                return [{"id": 1}, {"id": 2}]
            return []
        return []

    client = FakeWrisClient(dataset_handler=handler_step_down)
    rows = _paginate_dataset(client, "/Dataset/Ground Water Level", {"stateName": "Goa"}, 50000)
    assert rows == [{"id": 1}, {"id": 2}]
    assert seen_sizes == [("50000", "0"), ("10000", "0"), ("10000", "1"), ("1000", "0")]

    def always_fail(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        raise ApiError("Down", status_code=503)

    fail_client = FakeWrisClient(dataset_handler=always_fail)
    with pytest.raises(ApiError, match="Down"):
        _paginate_dataset(fail_client, "/Dataset/Ground Water Level", {}, 1000)
    assert len(fail_client.dataset_calls) == 1

    fail_large_client = FakeWrisClient(dataset_handler=always_fail)
    with pytest.raises(ApiError, match="Down"):
        _paginate_dataset(fail_large_client, "/Dataset/Ground Water Level", {}, 50000)
    assert [c[1]["size"] for c in fail_large_client.dataset_calls] == ["50000", "10000", "1000"]


def test_station_fetch_enriches_metadata_from_catalog_and_recomputes_qc(tmp_path: Path) -> None:
    catalog_path = tmp_path / "station_enrich_catalog.parquet"
    pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "ST_EXCEEDS",
                "station_name": "Shallow Well",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Wainganga",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 10.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            },
            {
                "dataset": "groundwater",
                "station_code": "ST_BAD_COORD",
                "station_name": "Misplaced Well",
                "agency": "CGWB",
                "state": "Telangana",
                "district": "Hyderabad",
                "basin": "Krishna",
                "sub_basin": "Musi",
                "latitude": 37.91,
                "longitude": 77.05,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 30.0,
                "aquifer_type": "Hard Rock",
                "station_status": "Active",
            },
        ]
    ).to_parquet(catalog_path, index=False)

    def master_handler(path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        code = body["station_code"]
        if code == "ST_EXCEEDS":
            return [
                {
                    "dataTime": "2024-01-02T00:00:00",
                    "dataValue": -15.0,
                    "unitCode": "m",
                    "datatypeCode": "GGD",
                    "datatypeDescription": "GPRS Deep",
                }
            ]
        return [
            {
                "dataTime": "2024-01-02T00:00:00",
                "dataValue": 5.0,
                "unitCode": "m",
                "datatypeCode": "WLM",
                "datatypeDescription": "Unknown code",
            }
        ]

    client = FakeWrisClient(master_handler=master_handler)
    with pytest.warns(UserWarning, match="mixes Manual"):
        df = wrislib.groundwater(
            station=["ST_EXCEEDS", "ST_BAD_COORD"],
            start="2024-01-01",
            end="2024-01-05",
            cache_dir=tmp_path / "enrich_cache",
            catalog_url=catalog_path,
            progress=False,
            client=client,
        ).set_index("station_code")

    assert df.loc["ST_EXCEEDS", "station_name"] == "Shallow Well"
    assert df.loc["ST_EXCEEDS", "agency"] == "CGWB"
    assert df.loc["ST_EXCEEDS", "state"] == "Maharashtra"
    assert df.loc["ST_EXCEEDS", "district"] == "Nagpur"
    assert df.loc["ST_EXCEEDS", "basin"] == "Godavari"
    assert df.loc["ST_EXCEEDS", "sub_basin"] == "Wainganga"
    assert df.loc["ST_EXCEEDS", "well_depth_m"] == pytest.approx(10.0)
    assert df.loc["ST_EXCEEDS", "depth_m"] == pytest.approx(15.0)
    assert df.loc["ST_EXCEEDS", "qc_flag"] == "EXCEEDS_WELL_DEPTH"

    assert df.loc["ST_BAD_COORD", "mode"] == "Manual"
    assert df.loc["ST_BAD_COORD", "qc_flag"] == "INVALID_COORDS"

    df_no_cat = wrislib.groundwater(
        station="ST_EXCEEDS",
        start="2024-01-01",
        end="2024-01-05",
        cache=False,
        catalog_url=tmp_path / "missing_catalog.parquet",
        progress=False,
        client=client,
    )
    assert len(df_no_cat) == 1
    assert pd.isna(df_no_cat.loc[0, "station_name"])
    assert pd.isna(df_no_cat.loc[0, "qc_flag"])


def test_mixed_mode_user_warning_only_when_unrestricted_and_both_modes_present(
    tmp_path: Path,
) -> None:
    mixed_rows = [
        _gw_row(station_code="T1", district="Nagpur", data_time="2024-01-01T00:00:00", data_value=-4.0, mode="Telemetric"),
        _gw_row(station_code="M1", district="Nagpur", data_time="2024-01-02T00:00:00", data_value=6.0, mode="Manual"),
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: mixed_rows)
    cache_dir = tmp_path / "mixed_warn_cache"

    with pytest.warns(UserWarning, match="mode='manual' or mode='telemetric'"):
        wrislib.groundwater(
            state="Maharashtra",
            district="Nagpur",
            start="2024-01-01",
            end="2024-01-05",
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        wrislib.groundwater(
            state="Maharashtra",
            district="Nagpur",
            mode="telemetric",
            start="2024-01-01",
            end="2024-01-05",
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )
    assert not [w for w in caught if issubclass(w.category, UserWarning)]


@pytest.mark.parametrize("agency", ["all", ["all", "Maharashtra GW"]])
def test_missing_agency_list_warns_once(tmp_path: Path, agency: Any) -> None:
    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        name = params["agencyName"]
        return [_gw_row(station_code=f"ST_{name}", district="Nagpur", agency=name, data_value=-5.0)]

    client = FakeWrisClient(dataset_handler=dataset_handler, master_handler=lambda path, body: [])
    with pytest.warns(UserWarning, match="listed no agencies for Nagpur.*Using CGWB") as captured:
        result = wrislib.groundwater(
            district="Nagpur", agency=agency, start=2024, end=2024,
            cache_dir=tmp_path, progress=False, client=client,
        )
    assert len(captured) == 1
    assert set(result.agency) == ({"CGWB"} if agency == "all" else {"CGWB", "Maharashtra GW"})
    with pytest.raises(DataNotAvailableError, match="agency='all'.*offline"):
        wrislib.groundwater(
            district="Nagpur", agency=agency, start=2024, end=2024,
            cache_dir=tmp_path, offline=True, progress=False,
        )
    saved = wrislib.groundwater(
        district="Nagpur", agency=sorted(result.agency.unique()), start=2024, end=2024,
        cache_dir=tmp_path, offline=True, progress=False,
    )
    assert set(saved.agency) == set(result.agency)


def test_missing_agency_list_groups_districts(tmp_path: Path) -> None:
    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        district = params["districtName"]
        return [_gw_row(station_code=f"ST_{district}", district=district, data_value=-5.0)]

    client = FakeWrisClient(dataset_handler=dataset_handler)
    with pytest.warns(UserWarning, match="listed no agencies") as captured:
        result = wrislib.groundwater(
            state="Maharashtra", district=["Nagpur", "Pune"], agency="all",
            start=2024, end=2024, cache_dir=tmp_path, progress=False, client=client,
        )
    assert len(captured) == 1
    for name in ["Nagpur", "Pune"]:
        assert name in str(captured[0].message)
    assert len(result) == 2


def test_groundwater_parquet_matches_combined_result(tmp_path: Path) -> None:
    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        district = params["districtName"]
        local = "Z" if district == "Nagpur" else "A"
        return [
            _gw_row(station_code=code, district=district, data_value=-4.0)
            for code in [local, "SHARED"]
        ]

    out = tmp_path / "observations.parquet"
    result = wrislib.groundwater(
        state="Maharashtra", district=["Nagpur", "Pune"], start=2024, end=2024,
        cache=False, progress=False, out=out, client=FakeWrisClient(dataset_handler=dataset_handler),
    )
    assert result.station_code.tolist() == ["A", "SHARED", "Z"]
    pd.testing.assert_frame_equal(pd.read_parquet(out), result, check_dtype=False, check_exact=True)


@pytest.mark.parametrize("status_code", [400, 403, 404])
def test_non_groundwater_paginate_stops_on_4xx(status_code: int) -> None:
    def fail_4xx(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        raise ApiError(f"HTTP {status_code}", status_code=status_code)

    client = FakeWrisClient(dataset_handler=fail_4xx)
    with pytest.raises(ApiError, match=f"HTTP {status_code}"):
        _paginate_dataset(client, "/Dataset/RainFall", {"stateName": "Goa"}, 50000)
    assert [c[1]["size"] for c in client.dataset_calls] == ["50000"]


def test_groundwater_warnings_point_to_caller_frame(tmp_path: Path) -> None:
    mixed_rows = [
        _gw_row(station_code="T1", district="Nagpur", data_time="2024-01-01T00:00:00", data_value=-4.0, mode="Telemetric"),
        _gw_row(station_code="M1", district="Nagpur", data_time="2024-01-02T00:00:00", data_value=6.0, mode="Manual"),
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: mixed_rows, master_handler=lambda path, body: [])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        wrislib.groundwater(
            district="Nagpur",
            agency="all",
            start=2024,
            end=2024,
            cache_dir=tmp_path / "stack_warn",
            progress=False,
            client=client,
        )
    user_warnings = [w for w in caught if issubclass(w.category, UserWarning)]
    assert len(user_warnings) == 2
    for item in user_warnings:
        assert Path(item.filename).resolve() == Path(__file__).resolve()

    empty_client = FakeWrisClient(dataset_handler=lambda path, params: [])
    with warnings.catch_warnings(record=True) as caught_empty:
        warnings.simplefilter("always")
        wrislib.groundwater(
            district="Nagpur",
            start=2024,
            end=2024,
            cache_dir=tmp_path / "stack_empty",
            progress=False,
            client=empty_client,
        )
    assert len(caught_empty) == 1
    assert Path(caught_empty[0].filename).resolve() == Path(__file__).resolve()


def test_groundwater_progress_zero_total_and_elevation_only_coverage(capsys: Any) -> None:
    from wrislib.core.groundwater_progress import GroundwaterProgress

    progress = GroundwaterProgress([], pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-31"), offline=False)
    progress.update(0)
    progress.close()

    rows = [
        _gw_row(
            station_code="EL1",
            state="Goa",
            district="NORTH GOA",
            data_time="2024-05-01T00:00:00",
            data_value=48.2,
            mode="Manual",
            datatype_code="MSL",
        )
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: rows)
    capsys.readouterr()
    df = wrislib.groundwater(
        state="Goa",
        district="NORTH GOA",
        start=2024,
        end=2024,
        include_elevation=True,
        cache=False,
        progress=True,
        client=client,
    )
    assert len(df) == 1
    assert pd.isna(df.loc[0, "depth_m"])
    log = capsys.readouterr().err
    assert "Coverage | 1/1 year" in log
    assert "Only missing depths" not in log
