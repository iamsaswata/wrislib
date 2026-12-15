from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

import wrislib
from wrislib.adapters.groundwater import GROUNDWATER_COLUMNS
from wrislib.core.inputs import normalize_str_or_iterable
from wrislib.core.spatial import (
    filter_spatial,
    haversine_km,
    validate_bbox,
    validate_near,
)
from wrislib.exceptions import (
    AmbiguousLocationError,
    DataNotAvailableError,
    LocationNotFoundError,
)
from wrislib.reservoir.adapter import RESERVOIR_COLUMNS
from wrislib.reservoir.bulletins import BulletinStore
from wrislib.reservoir.engine import fetch_reservoir
from wrislib.reservoir.operations import (
    RESERVOIR_OPERATIONS_COLUMNS,
    RESERVOIR_OPERATIONS_RAW_COLUMNS,
)

FIXTURES_DIR: Path = Path(__file__).resolve().parent / "fixtures"
SAMPLE_BULLETIN_PATH: Path = FIXTURES_DIR / "cwc_weekly_sample.parquet"
FFS_ALMATTI_SAMPLE_PATH: Path = FIXTURES_DIR / "ffs_almatti_sample.json"
FFS_TEHRI_SAMPLE_PATH: Path = FIXTURES_DIR / "ffs_tehri_sample.json"


class FakeWrisClient:
    def __init__(
        self,
        dataset_handler: Any = None,
        master_handler: Any = None,
        raw_handler: Any = None,
    ) -> None:
        self.dataset_calls: list[tuple[str, dict[str, Any]]] = []
        self.master_calls: list[tuple[str, dict[str, Any]]] = []
        self.raw_calls: list[tuple[str, dict[str, Any] | None]] = []
        self._dataset_handler = dataset_handler
        self._master_handler = master_handler
        self._raw_handler = raw_handler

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

    def post_raw_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        empty_on_500_markers: tuple[str, ...] = (),
    ) -> Any:
        self.raw_calls.append((path, json_body))
        if self._raw_handler is None:
            return []
        return self._raw_handler(path, json_body, empty_on_500_markers)

    def close(self) -> None:
        return None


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


def _gw_row(
    *,
    station_code: str,
    district: str,
    state: str,
    agency: str = "CGWB",
    data_time: str = "2024-01-05T00:00:00",
    data_value: float = -5.2,
    lat: float = 12.42,
    lon: float = 75.74,
) -> dict[str, Any]:
    return {
        "stationCode": station_code,
        "stationName": f"Well {station_code}",
        "dataTime": data_time,
        "dataValue": data_value,
        "unit": "m",
        "dataAcquisitionMode": "Telemetric",
        "datatypeCode": "GGZ",
        "description": "GPRS-Water Level",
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


def _wris_res_row(
    *,
    reservoir_name: str,
    date_str: str,
    level: float = 515.0,
    storage: float = 2.0,
    agency: str = "CWC",
    state: str = "Karnataka",
    district: str = "Mandya",
    basin: str = "Cauvery Basin",
    sub_basin: str = "Cauvery Upper",
    frl: float = 519.6,
    live_cap: float = 3.1,
    latitude: float = 12.42,
    longitude: float = 76.57,
) -> dict[str, Any]:
    return {
        "Reservoir Name": reservoir_name,
        "Agency Name": agency,
        "Parent": state,
        "Child": district,
        "basinName": basin,
        "subBasinName": sub_basin,
        "Date": date_str,
        "FRL": frl,
        "Live Cap FRL": live_cap,
        "Level": level,
        "Current Live Storage": storage,
        "latitude": latitude,
        "longitude": longitude,
    }


def _sample_gw_catalog_parquet(path: Path) -> Path:
    df = pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "GW_KOD_1",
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
                "station_code": "GW_ERO_1",
                "station_name": "Erode DW",
                "agency": "CGWB",
                "state": "Tamil Nadu",
                "district": "Erode",
                "basin": "Cauvery",
                "sub_basin": "Cauvery Middle",
                "latitude": 11.3410,
                "longitude": 77.7172,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 28.0,
                "aquifer_type": "Hard Rock",
                "station_status": "Active",
            },
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path


def test_normalize_str_or_iterable_accepts_iterables_and_rejects_invalid_types() -> None:
    assert normalize_str_or_iterable(None, "state") is None
    assert normalize_str_or_iterable("  Karnataka ", "state") == ["Karnataka"]
    assert normalize_str_or_iterable("005-DDASL\t", "station_code", strip_items=False) == [
        "005-DDASL\t"
    ]

    for container in (
        ["Tehri", "Almatti", "Tehri"],
        ("Tehri", "Almatti"),
        {"Tehri", "Almatti"},
        pd.Series(["Tehri", "Almatti"]),
        pd.Index(["Tehri", "Almatti"]),
        np.array(["Tehri", "Almatti"]),
        (x for x in ["Tehri", "Almatti"]),
    ):
        result = normalize_str_or_iterable(container, "name")
        assert result is not None
        assert set(result) == {"Tehri", "Almatti"}
        assert len(result) == 2
        assert all(type(item) is str for item in result)

    for bad_empty in (
        "",
        "   ",
        [],
        (),
        set(),
        pd.Series([], dtype="object"),
        pd.Index([]),
        np.array([], dtype=str),
        [""],
        ["Tehri", "   "],
    ):
        with pytest.raises(ValueError, match="cannot be empty"):
            normalize_str_or_iterable(bad_empty, "name")

    with pytest.raises(ValueError, match="cannot be empty"):
        normalize_str_or_iterable("   \t ", "station_code", strip_items=False)

    for bad_type in (
        b"Tehri",
        bytearray(b"Tehri"),
        {"a": "Tehri"},
        pd.DataFrame({"name": ["Tehri"]}),
        42,
        ["Tehri", 123],
        pd.Series(["Tehri", None]),
    ):
        with pytest.raises(TypeError, match="Unsupported"):
            normalize_str_or_iterable(bad_type, "name")


def test_iterable_inputs_across_all_public_apis(tmp_path: Path) -> None:
    catalog_path = _sample_gw_catalog_parquet(tmp_path / "cat.parquet")

    res_series = wrislib.reservoirs(
        state=pd.Series(["Karnataka", "Kerala"]),
        basin=pd.Index(["Cauvery", "Krishna"]),
    )
    assert not res_series.empty
    assert set(res_series["state"]).issubset({"Karnataka", "Kerala"})
    assert set(res_series["basin"]).issubset({"Cauvery", "Krishna"})

    res_set = wrislib.reservoirs(
        state={"Uttarakhand", "Himachal Pradesh"},
    )
    assert set(res_set["state"]) == {"Uttarakhand", "Himachal Pradesh"}

    res_ndarray = wrislib.reservoirs(
        basin=np.array(["Cauvery", "Godavari"]),
    )
    assert set(res_ndarray["basin"]) == {"Cauvery", "Godavari"}

    snap = wrislib.reservoir(
        pd.Series(["Tehri", "Bhakra"]),
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
    )
    assert set(snap["reservoir_id"]) == {"D00742", "D00993"}

    snap_arr = wrislib.reservoir(
        np.array(["Tehri", "Bhakra"]),
        state=pd.Index(["Uttarakhand", "Himachal Pradesh"]),
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
    )
    assert set(snap_arr["reservoir_id"]) == {"D00742", "D00993"}

    almatti_records = json.loads(FFS_ALMATTI_SAMPLE_PATH.read_text(encoding="utf-8"))
    tehri_records = json.loads(FFS_TEHRI_SAMPLE_PATH.read_text(encoding="utf-8"))
    ffs_client = FakeFfsClient(
        handler=lambda code, s, e: {
            "001-LKDHYD": almatti_records,
            "062-HGDDDN": tehri_records,
        }.get(code, [])
    )
    ops_df = wrislib.reservoir_operations(
        pd.Index(["Tehri", "Almatti"]),
        state={"Uttarakhand", "Karnataka"},
        start="2026-12-05",
        end="2026-12-07",
        cache=False,
        progress=False,
        client=ffs_client,
    )
    assert set(ops_df["ffs_station_code"]) == {"001-LKDHYD", "062-HGDDDN"}

    gw_client = FakeWrisClient(
        dataset_handler=lambda path, params: [
            _gw_row(
                station_code="GW_KOD_1" if params["districtName"] == "Kodagu" else "GW_ERO_1",
                district=params["districtName"],
                state=params["stateName"],
            )
        ]
    )
    gw_df = wrislib.groundwater(
        state=pd.Series(["Karnataka", "Tamil Nadu"]),
        basin=np.array(["Cauvery"]),
        agency=pd.Index(["CGWB"]),
        start="2024-01-01",
        end="2024-01-10",
        cache=False,
        catalog_url=catalog_path,
        progress=False,
        client=gw_client,
    )
    assert set(gw_df["station_code"]) == {"GW_KOD_1", "GW_ERO_1"}

    fetch_client = FakeWrisClient(
        dataset_handler=lambda path, params: [
            _gw_row(
                station_code=f"GW_{params['districtName']}",
                district=params["districtName"],
                state=params["stateName"],
            )
        ]
    )
    fetch_df = wrislib.fetch(
        "groundwater",
        state={"Goa", "Maharashtra"},
        district=np.array(["NORTH GOA", "Nagpur"]),
        agency=pd.Series(["CGWB"]),
        start="2024-01-01",
        end="2024-01-10",
        cache=False,
        progress=False,
        client=fetch_client,
    )
    assert set(fetch_df["district"]) == {"NORTH GOA", "Nagpur"}

    st_df = wrislib.stations(
        "groundwater",
        state=pd.Series(["Karnataka", "Tamil Nadu"]),
        basin={"Cauvery"},
        agency=np.array(["CGWB"]),
        catalog_url=catalog_path,
    )
    assert set(st_df["station_code"]) == {"GW_KOD_1", "GW_ERO_1"}


def test_reservoir_operations_end_without_start_raises_value_error() -> None:
    def _fail(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("FFS client must not be called when end= is passed without start=")

    client = FakeFfsClient(handler=_fail)

    with pytest.raises(ValueError, match="Provide start= when passing end="):
        wrislib.reservoir_operations("Tehri", end="2026-12-07", client=client)

    with pytest.raises(ValueError, match="Provide start= when passing end="):
        wrislib.reservoir_operations("Tehri", end=2026, client=client)

    assert len(client.calls) == 0


def test_core_spatial_shared_module_and_haversine() -> None:
    assert wrislib.filter_spatial is filter_spatial

    assert validate_near((21.0, 79.0, 50.0)) == (21.0, 79.0, 50.0)
    assert validate_bbox((75.0, 11.0, 78.0, 14.0)) == (75.0, 11.0, 78.0, 14.0)

    scalar_dist = haversine_km(21.0, 79.0, 22.0, 79.0)
    assert isinstance(scalar_dist, float)
    assert scalar_dist == pytest.approx(111.195, abs=0.1)

    vec_dist = haversine_km(21.0, 79.0, np.array([21.0, 22.0]), np.array([79.0, 79.0]))
    assert isinstance(vec_dist, np.ndarray)
    assert vec_dist[0] == pytest.approx(0.0, abs=1e-9)
    assert vec_dist[1] == pytest.approx(111.195, abs=0.1)

    df = pd.DataFrame(
        {"id": ["A", "B"], "latitude": [22.0, 21.0], "longitude": [79.0, 79.0]},
        index=[10, 20],
    )
    untouched = filter_spatial(df)
    assert list(untouched.index) == [0, 1]
    assert untouched is not df

    empty_with_near = filter_spatial(df.iloc[0:0], near=(21.0, 79.0, 50.0))
    assert empty_with_near.empty
    assert "distance_km" in empty_with_near.columns
    assert str(empty_with_near["distance_km"].dtype) == "float64"


def test_reservoir_near_and_bbox_cwc_snapshot_timeseries_and_non_cwc(
    tmp_path: Path,
) -> None:
    snap_near = wrislib.reservoir(
        near=(12.42, 76.57, 150.0),
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
    )
    assert len(snap_near) == 6
    assert list(snap_near.columns) == [*RESERVOIR_COLUMNS, "distance_km"]
    assert str(snap_near["distance_km"].dtype) == "float64"
    assert (snap_near["distance_km"] <= 150.0).all()
    krs_row = snap_near.loc[snap_near["reservoir_id"] == "D05445"].iloc[0]
    assert krs_row["distance_km"] < 15.0

    snap_bbox = wrislib.reservoir(
        bbox=(75.0, 11.5, 78.0, 14.0),
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
    )
    assert len(snap_bbox) == 9
    assert list(snap_bbox.columns) == RESERVOIR_COLUMNS
    assert "distance_km" not in snap_bbox.columns

    out_csv = tmp_path / "near_res.csv"
    ts_near = wrislib.reservoir(
        near=(12.42, 76.57, 50.0),
        start="2025-07-01",
        end="2026-12-07",
        source="bulletin",
        bulletin_url=SAMPLE_BULLETIN_PATH,
        out=out_csv,
        progress=False,
    )
    assert not ts_near.empty
    assert list(ts_near.columns) == [*RESERVOIR_COLUMNS, "distance_km"]
    assert str(ts_near["distance_km"].dtype) == "float64"
    assert (ts_near["distance_km"] <= 50.0).all()
    assert "distance_km" in pd.read_csv(out_csv).columns

    non_cwc_rows = [
        _wris_res_row(
            reservoir_name="Near Dam",
            date_str="2026-12-01",
            agency="APWRIMS",
            state="Andhra Pradesh",
            latitude=16.08,
            longitude=78.89,
        ),
        _wris_res_row(
            reservoir_name="Far Dam",
            date_str="2026-12-01",
            agency="APWRIMS",
            state="Andhra Pradesh",
            latitude=19.50,
            longitude=83.50,
        ),
    ]
    non_cwc_client = FakeWrisClient(raw_handler=lambda path, body, markers: non_cwc_rows)
    non_cwc_near = wrislib.reservoir(
        agency="APWRIMS",
        state="Andhra Pradesh",
        near=(16.08, 78.89, 50.0),
        start="2026-12-01",
        end="2026-12-02",
        freq="daily",
        cache=False,
        progress=False,
        client=non_cwc_client,
    )
    assert list(non_cwc_near["reservoir_name"]) == ["Near Dam"]
    assert list(non_cwc_near.columns) == [*RESERVOIR_COLUMNS, "distance_km"]
    assert non_cwc_near.loc[0, "distance_km"] == pytest.approx(0.0, abs=1e-6)

    non_cwc_bbox = wrislib.reservoir(
        agency="APWRIMS",
        state="Andhra Pradesh",
        bbox=(78.0, 15.5, 79.5, 16.5),
        start="2026-12-01",
        end="2026-12-02",
        freq="daily",
        cache=False,
        progress=False,
        client=non_cwc_client,
    )
    assert list(non_cwc_bbox["reservoir_name"]) == ["Near Dam"]
    assert "distance_km" not in non_cwc_bbox.columns

    with pytest.raises(ValueError, match="radius_km"):
        wrislib.reservoir(near=(12.42, 76.57, -10.0), bulletin_url=SAMPLE_BULLETIN_PATH)
    with pytest.raises(ValueError, match="min_lon"):
        wrislib.reservoir(bbox=(80.0, 12.0, 75.0, 14.0), bulletin_url=SAMPLE_BULLETIN_PATH)


def test_reservoir_operations_near_and_bbox_hydrology_raw_and_empty(
    tmp_path: Path,
) -> None:
    almatti_records = json.loads(FFS_ALMATTI_SAMPLE_PATH.read_text(encoding="utf-8"))
    tehri_records = json.loads(FFS_TEHRI_SAMPLE_PATH.read_text(encoding="utf-8"))
    client = FakeFfsClient(
        handler=lambda code, s, e: {
            "001-LKDHYD": almatti_records,
            "062-HGDDDN": tehri_records,
        }.get(code, [])
    )

    df_near_hydro = wrislib.reservoir_operations(
        near=(16.33, 75.88, 25.0),
        start="2026-12-05",
        end="2026-12-07",
        raw=False,
        cache_dir=tmp_path / "ops_spatial_cache",
        progress=False,
        client=client,
    )
    assert not df_near_hydro.empty
    assert set(df_near_hydro["ffs_station_code"]) == {"001-LKDHYD"}
    assert list(df_near_hydro.columns) == [*RESERVOIR_OPERATIONS_COLUMNS, "distance_km"]
    assert str(df_near_hydro["distance_km"].dtype) == "float64"
    assert (df_near_hydro["distance_km"] <= 25.0).all()

    df_near_raw = wrislib.reservoir_operations(
        near=(16.33, 75.88, 25.0),
        start="2026-12-05",
        end="2026-12-07",
        raw=True,
        cache_dir=tmp_path / "ops_spatial_cache",
        progress=False,
        client=client,
    )
    assert not df_near_raw.empty
    assert list(df_near_raw.columns) == [*RESERVOIR_OPERATIONS_RAW_COLUMNS, "distance_km"]
    assert str(df_near_raw["distance_km"].dtype) == "float64"

    df_bbox = wrislib.reservoir_operations(
        bbox=(78.0, 30.0, 79.0, 30.8),
        start="2026-12-01",
        end="2026-12-02",
        cache=False,
        progress=False,
        client=client,
    )
    assert not df_bbox.empty
    assert set(df_bbox["ffs_station_code"]) == {"062-HGDDDN"}
    assert "distance_km" not in df_bbox.columns

    empty_client = FakeFfsClient(handler=lambda code, s, e: [])
    df_empty_near = wrislib.reservoir_operations(
        near=(16.33, 75.88, 25.0),
        start="2026-12-05",
        end="2026-12-07",
        raw=False,
        cache=False,
        progress=False,
        client=empty_client,
    )
    assert df_empty_near.empty
    assert list(df_empty_near.columns) == [*RESERVOIR_OPERATIONS_COLUMNS, "distance_km"]
    assert str(df_empty_near["distance_km"].dtype) == "float64"

    with pytest.raises(ValueError, match="radius_km"):
        wrislib.reservoir_operations(near=(16.33, 75.88, -5.0), client=empty_client)
    with pytest.raises(ValueError, match="min_lat"):
        wrislib.reservoir_operations(bbox=(75.0, 20.0, 78.0, 10.0), client=empty_client)


def test_groundwater_and_stations_multi_state_fanout_and_validation(
    tmp_path: Path,
) -> None:
    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        st = params["stateName"]
        dt = params["districtName"]
        return [_gw_row(station_code=f"ST_{st}_{dt}", state=st, district=dt)]

    client = FakeWrisClient(dataset_handler=dataset_handler)

    multi_state_df = wrislib.groundwater(
        state=["Goa", "Chandigarh"],
        start="2024-01-01",
        end="2024-01-05",
        cache=False,
        progress=False,
        client=client,
    )
    assert set(multi_state_df["state"]) == {"Goa", "Chandigarh"}
    assert {"NORTH GOA", "SOUTH GOA", "Chandigarh"}.issubset(set(multi_state_df["district"]))
    assert len(multi_state_df["district"].unique()) == len(client.dataset_calls)

    alias_client = FakeWrisClient(dataset_handler=dataset_handler)
    dedup_df = wrislib.groundwater(
        state=["Goa", "goa"],
        start="2024-01-01",
        end="2024-01-05",
        cache=False,
        progress=False,
        client=alias_client,
    )
    assert len(alias_client.dataset_calls) == 2
    assert set(dedup_df["district"]) == {"NORTH GOA", "SOUTH GOA"}

    paired_client = FakeWrisClient(dataset_handler=dataset_handler)
    paired_df = wrislib.groundwater(
        state=["Maharashtra", "Karnataka"],
        district=["Nagpur", "Mysore"],
        start="2024-01-01",
        end="2024-01-05",
        cache=False,
        progress=False,
        client=paired_client,
    )
    assert set(zip(paired_df["state"], paired_df["district"])) == {
        ("Maharashtra", "Nagpur"),
        ("Karnataka", "Mysore"),
    }

    with pytest.raises(AmbiguousLocationError, match="ambiguous"):
        wrislib.groundwater(
            state=["Maharashtra", "Bihar"],
            district="Aurangabad",
            start="2024-01-01",
            end="2024-01-05",
            cache=False,
            progress=False,
            client=paired_client,
        )

    with pytest.raises(LocationNotFoundError):
        wrislib.groundwater(
            state=["Goa", "Karnataka"],
            district="Nagpur",
            start="2024-01-01",
            end="2024-01-05",
            cache=False,
            progress=False,
            client=paired_client,
        )

    with pytest.raises(LocationNotFoundError):
        wrislib.groundwater(
            state=["Goa", "AtlantisState"],
            start="2024-01-01",
            end="2024-01-05",
            cache=False,
            progress=False,
            client=paired_client,
        )

    catalog_path = tmp_path / "multi_state_catalog.parquet"
    pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "ST_GOA_1",
                "station_name": "North Goa Well",
                "agency": "CGWB",
                "state": "Goa",
                "district": "NORTH GOA",
                "basin": "West flowing rivers from Tadri to Kanyakumari",
                "sub_basin": "Tadri to Kanyakumari",
                "latitude": 15.55,
                "longitude": 73.82,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 45.0,
                "aquifer_type": "Unconfined",
                "station_status": "Installed",
                "reservoir_id": None,
                "ffs_station_code": None,
                "frl_m": None,
                "live_cap_bcm": None,
            },
            {
                "dataset": "groundwater",
                "station_code": "ST_MH_1",
                "station_name": "Nagpur Well",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Wainganga",
                "latitude": 21.15,
                "longitude": 79.08,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 60.0,
                "aquifer_type": "Unconfined",
                "station_status": "Installed",
                "reservoir_id": None,
                "ffs_station_code": None,
                "frl_m": None,
                "live_cap_bcm": None,
            },
        ]
    ).to_parquet(catalog_path, index=False)

    st_multi = wrislib.stations(
        "groundwater",
        state=["Goa", "Maharashtra"],
        district=["NORTH GOA", "Nagpur"],
        agency="CGWB",
        catalog_url=catalog_path,
        cache_dir=tmp_path / "cat_cache",
    )
    assert set(zip(st_multi["state"], st_multi["district"])) == {
        ("Goa", "NORTH GOA"),
        ("Maharashtra", "Nagpur"),
    }


def test_uniform_zero_match_data_not_available_vs_unknown_location_not_found(
    tmp_path: Path,
) -> None:
    class FailingBulletinStore(BulletinStore):
        def load(self, **kwargs: Any) -> pd.DataFrame:
            raise AssertionError("BulletinStore must not be loaded when 0 reservoirs match")

    def _fail_wris(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("WRIS must not be called when 0 reservoirs match")

    def _fail_ffs(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("FFS must not be called when 0 stations match")

    strict_wris = FakeWrisClient(raw_handler=_fail_wris)
    strict_ffs = FakeFfsClient(handler=_fail_ffs)
    failing_store = FailingBulletinStore()

    for kwargs in (
        {"state": "Chandigarh"},
        {"state": "Kerala", "basin": "Ganga"},
        {"near": (0.0, 0.0, 1.0)},
        {"bbox": (0.0, 0.0, 1.0, 1.0)},
        {"name": "Tehri", "state": "Kerala"},
        {"name": "Tehri", "near": (12.42, 76.57, 10.0)},
    ):
        with pytest.raises(DataNotAvailableError, match="No CWC reservoirs match"):
            fetch_reservoir(
                **kwargs,
                client=strict_wris,
                bulletin_store=failing_store,
                progress=False,
            )
        with pytest.raises(DataNotAvailableError, match="No CWC reservoirs match"):
            fetch_reservoir(
                **kwargs,
                start="2024-01-01",
                end="2024-01-10",
                client=strict_wris,
                bulletin_store=failing_store,
                progress=False,
            )

    for bad_kwargs in (
        {"name": "NotARealDamXYZ"},
        {"state": "NotARealStateXYZ"},
        {"basin": "NotARealBasinXYZ"},
        {"district": "NotARealDistrictXYZ"},
        {"sub_basin": "NotARealSubBasinXYZ"},
    ):
        with pytest.raises(LocationNotFoundError):
            fetch_reservoir(
                **bad_kwargs,
                client=strict_wris,
                bulletin_store=failing_store,
                progress=False,
            )

    for kwargs in (
        {"state": "Chandigarh"},
        {"state": "Kerala", "basin": "Ganga"},
        {"near": (0.0, 0.0, 1.0)},
        {"bbox": (0.0, 0.0, 1.0, 1.0)},
        {"name": "Tehri", "state": "Kerala"},
        {"name": "Tehri", "near": (12.42, 76.57, 10.0)},
    ):
        with pytest.raises(DataNotAvailableError, match="No CWC FFS reservoir stations match"):
            wrislib.reservoir_operations(
                **kwargs,
                start="2026-12-05",
                end="2026-12-07",
                client=strict_ffs,
                progress=False,
            )

    with pytest.raises(DataNotAvailableError, match=r"wris\.reservoir"):
        wrislib.reservoir_operations(
            "Bhakra",
            start="2026-12-05",
            end="2026-12-07",
            client=strict_ffs,
            progress=False,
        )

    for bad_kwargs in (
        {"name": "NotARealDamXYZ"},
        {"station_code": "NO-SUCH-CODE"},
        {"state": "NotARealStateXYZ"},
        {"basin": "NotARealBasinXYZ"},
        {"district": "NotARealDistrictXYZ"},
        {"river": "NotARealRiverXYZ"},
    ):
        with pytest.raises(LocationNotFoundError):
            wrislib.reservoir_operations(
                **bad_kwargs,
                start="2026-12-05",
                end="2026-12-07",
                client=strict_ffs,
                progress=False,
            )

    catalog_path = _sample_gw_catalog_parquet(tmp_path / "gw_zero_match.parquet")
    with pytest.raises(LocationNotFoundError):
        wrislib.groundwater(
            state="NotARealStateXYZ",
            basin="Cauvery",
            start="2024-01-01",
            end="2024-01-10",
            catalog_url=catalog_path,
            progress=False,
            client=strict_wris,
        )
    with pytest.raises(DataNotAvailableError, match="No groundwater stations matched"):
        wrislib.groundwater(
            state="Goa",
            basin="Cauvery",
            start="2024-01-01",
            end="2024-01-10",
            catalog_url=catalog_path,
            progress=False,
            client=strict_wris,
        )
    with pytest.raises(DataNotAvailableError, match="No groundwater stations matched"):
        wrislib.groundwater(
            near=(0.0, 0.0, 1.0),
            start="2024-01-01",
            end="2024-01-10",
            catalog_url=catalog_path,
            progress=False,
            client=strict_wris,
        )

    assert wrislib.reservoirs(state="Chandigarh").empty
    assert wrislib.reservoirs(near=(0.0, 0.0, 1.0)).empty
    assert wrislib.reservoirs(state="Goa", operations=True).empty
    assert wrislib.stations("groundwater", state="Goa", basin="Cauvery", catalog_url=catalog_path).empty
    assert wrislib.locations("reservoir", state="Chandigarh").empty


@pytest.mark.parametrize(
    ("dataset", "date_kwargs"),
    [
        ("reservoir", {"start": 2024}),
        ("reservoir", {"end": 2024}),
        ("reservoir_operations", {"end": 2024}),
        ("reservoir_operations", {"start": 2024, "end": 2025}),
    ],
)
def test_stations_reservoir_and_operations_warn_when_dates_passed(
    dataset: str,
    date_kwargs: dict[str, int],
) -> None:
    expected = wrislib.stations(dataset)
    with pytest.warns(UserWarning, match="ignore start and end") as notices:
        result = wrislib.stations(dataset, **date_kwargs)
    assert len(notices) == 1
    assert notices[0].filename == __file__
    pd.testing.assert_frame_equal(result, expected)
