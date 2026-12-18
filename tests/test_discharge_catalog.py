from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from shapely.geometry import box

import wrislib
from wrislib.discharge.catalog import (
    CATALOG_COLUMNS,
    PUBLIC_CATALOG_COLUMNS,
    ROUTING_COLUMNS,
    DischargeCatalog,
    load_discharge_lookup_exceptions,
    resolve_wris_discharge_code,
)
from wrislib.exceptions import AmbiguousLocationError, DataNotAvailableError, LocationNotFoundError


def _write_boundary_fixture(base_dir: Path) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    index_payload: dict[str, Any] = {
        "meta": {"version": "2026"},
        "states": ["Karnataka", "Maharashtra", "Odisha", "Gujarat"],
        "districts": [
            {"district": "Shivamogga", "state": "Karnataka", "lgd_code": 546},
            {"district": "Bengaluru Rural", "state": "Karnataka", "lgd_code": 526},
            {"district": "Bengaluru Urban", "state": "Karnataka", "lgd_code": 525},
            {"district": "Pune", "state": "Maharashtra", "lgd_code": 490},
            {"district": "Dhule", "state": "Maharashtra", "lgd_code": 472},
            {"district": "Cuttack", "state": "Odisha", "lgd_code": 353},
            {"district": "Surat", "state": "Gujarat", "lgd_code": 459},
        ],
        "basins": ["Krishna", "Mahanadi", "Tapi"],
        "sub_basins": [
            {"sub_basin": "Tungabhadra Upper", "basin": "Krishna"},
            {"sub_basin": "Bhima Upper", "basin": "Krishna"},
            {"sub_basin": "Mahanadi Lower", "basin": "Mahanadi"},
            {"sub_basin": "Tapi Middle", "basin": "Tapi"},
        ],
        "state_aliases": {"orissa": "Odisha"},
        "district_aliases": {"poona": [{"district": "Pune", "state": "Maharashtra"}]},
        "split_districts": {
            "bengaluru": {
                "state": "Karnataka",
                "districts": ["Bengaluru Rural", "Bengaluru Urban"],
            }
        },
        "newer_districts": {},
        "not_districts": {},
    }
    (base_dir / "boundaries_2026_index.json").write_text(
        json.dumps(index_payload), encoding="utf-8"
    )
    return base_dir


def _write_sample_catalog(path: Path) -> Path:
    rows = [
        {
            "station_code": "001-CDBNG",
            "station_name": "Shimoga",
            "agency": "CWC",
            "state": "Karnataka",
            "district": "Shivamogga",
            "basin": "Krishna",
            "sub_basin": "Tungabhadra Upper",
            "river": "Krishna",
            "latitude": 13.9269,
            "longitude": 75.585,
            "mode": "Manual",
            "source": "nwdp",
            "nwdp_package": "cwc-manual",
            "nwdp_station": "Shimoga",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Karnataka",
            "wris_station_code": "001-CDBNG",
        },
        {
            "station_code": "002-PUNE",
            "station_name": "Pune Bridge",
            "agency": "Maharashtra SW",
            "state": "Maharashtra",
            "district": "Pune",
            "basin": "Krishna",
            "sub_basin": "Bhima Upper",
            "river": "Bhima",
            "latitude": 18.5204,
            "longitude": 73.8567,
            "mode": "Manual",
            "source": "nwdp",
            "nwdp_package": "mh-manual",
            "nwdp_station": "Pune Bridge",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": None,
            "wris_station_code": None,
        },
        {
            "station_code": "003-ODISHA",
            "station_name": "Naraj",
            "agency": "Odisha SW",
            "state": "Odisha",
            "district": "Cuttack",
            "basin": "Mahanadi",
            "sub_basin": "Mahanadi Lower",
            "river": "Mahanadi",
            "latitude": 20.4625,
            "longitude": 85.775,
            "mode": "Telemetric",
            "source": "nwdp",
            "nwdp_package": "od-tele",
            "nwdp_station": "Naraj",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Odisha",
            "wris_station_code": "003-ODISHA",
        },
        {
            "station_code": "01 02 17 014",
            "station_name": "GIDHADE",
            "agency": "CWC",
            "state": "Maharashtra",
            "district": "Dhule",
            "basin": "Tapi",
            "sub_basin": "Tapi Middle",
            "river": "Unch",
            "latitude": 21.2969,
            "longitude": 74.8108,
            "mode": "Telemetric",
            "source": "wris",
            "nwdp_package": None,
            "nwdp_station": None,
            "nwdp_filter_field": None,
            "nwdp_state_hint": None,
            "wris_station_code": "01 02 17 014",
        },
        {
            "station_code": "004-NULLBASIN",
            "station_name": "Coastal Gauge",
            "agency": "Gujarat SW",
            "state": "Gujarat",
            "district": "Surat",
            "basin": None,
            "sub_basin": None,
            "river": "Mindhola",
            "latitude": 21.1702,
            "longitude": 72.8311,
            "mode": "Manual",
            "source": "nwdp",
            "nwdp_package": "gj-manual",
            "nwdp_station": "Coastal Gauge",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Gujarat",
            "wris_station_code": None,
        },
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False)
    return path


def test_catalog_load_strips_routing_and_normalizes_dtypes(tmp_path: Path) -> None:
    cat_path = _write_sample_catalog(tmp_path / "discharge_catalog.parquet")
    cat = DischargeCatalog(cache_dir=tmp_path / "cache", catalog_url=cat_path)

    public_df = cat.load()
    assert list(public_df.columns) == PUBLIC_CATALOG_COLUMNS
    for col in ROUTING_COLUMNS:
        assert col not in public_df.columns
    assert public_df["station_code"].dtype == object
    assert public_df["river"].dtype == object
    assert public_df["latitude"].dtype == "float64"
    assert public_df["longitude"].dtype == "float64"
    assert public_df.loc[public_df["station_code"] == "004-NULLBASIN", "basin"].iloc[0] is None

    full_df = cat.load(include_routing=True)
    assert list(full_df.columns) == CATALOG_COLUMNS
    assert full_df["nwdp_package"].dtype == object
    assert full_df.loc[full_df["station_code"] == "01 02 17 014", "nwdp_package"].iloc[0] is None


def test_catalog_query_filters_and_river_fuzzy_error(tmp_path: Path) -> None:
    cat_path = _write_sample_catalog(tmp_path / "discharge_catalog.parquet")
    bnd_dir = _write_boundary_fixture(tmp_path / "boundaries")
    cache_dir = tmp_path / "cache"

    all_st = wrislib.stations(
        "discharge",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(all_st.columns) == PUBLIC_CATALOG_COLUMNS
    assert len(all_st) == 5

    by_alias_state = wrislib.stations(
        "discharge",
        state="Orissa",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_alias_state["station_code"]) == ["003-ODISHA"]

    by_alias_dist = wrislib.stations(
        "discharge",
        district="Poona",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_alias_dist["station_code"]) == ["002-PUNE"]

    with pytest.raises(AmbiguousLocationError, match="split"):
        wrislib.stations(
            "discharge",
            district="Bengaluru",
            catalog_url=cat_path,
            boundary_url=bnd_dir,
            cache_dir=cache_dir,
        )

    by_basin_sb = wrislib.stations(
        "discharge",
        basin="Krishna",
        sub_basin="Tungabhadra Upper",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_basin_sb["station_code"]) == ["001-CDBNG"]

    by_river = wrislib.stations(
        "discharge",
        river="krishna",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_river["station_code"]) == ["001-CDBNG"]

    by_rivers = wrislib.stations(
        "discharge",
        river=["Krishna", "Mahanadi"],
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert set(by_rivers["station_code"]) == {"001-CDBNG", "003-ODISHA"}

    with pytest.raises(LocationNotFoundError, match="Krishna"):
        wrislib.stations(
            "discharge",
            river="Krishn",
            catalog_url=cat_path,
            boundary_url=bnd_dir,
            cache_dir=cache_dir,
        )

    by_agency_mode = wrislib.stations(
        "discharge",
        agency="cwc",
        mode="telemetric",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_agency_mode["station_code"]) == ["01 02 17 014"]

    by_search = wrislib.stations(
        "discharge",
        search="mahanadi",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_search["station_code"]) == ["003-ODISHA"]

    by_near = wrislib.stations(
        "discharge",
        near=(13.93, 75.59, 25.0),
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_near["station_code"]) == ["001-CDBNG"]

    by_bbox = wrislib.stations(
        "discharge",
        bbox=(85.0, 20.0, 86.5, 21.0),
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_bbox["station_code"]) == ["003-ODISHA"]

    by_geom = wrislib.stations(
        "discharge",
        geometry=box(73.5, 18.0, 74.5, 19.0),
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(by_geom["station_code"]) == ["002-PUNE"]


def test_numeric_station_code_type_error_and_api_guardrails(tmp_path: Path) -> None:
    cat_path = _write_sample_catalog(tmp_path / "discharge_catalog.parquet")
    bad_df = pd.DataFrame({"station_code": [70212, 70213]})

    with pytest.raises(TypeError, match="dtype=\\{'station_code': str\\}"):
        wrislib.stations("discharge", station=bad_df, catalog_url=cat_path)

    with pytest.raises(ValueError, match="start or end"):
        wrislib.stations("discharge", start=2024, catalog_url=cat_path)

    with pytest.raises(ValueError, match="start or end"):
        wrislib.stations("discharge", end=2025, catalog_url=cat_path)

    with pytest.raises(ValueError, match="river"):
        wrislib.stations("groundwater", river="Krishna")

    with pytest.raises(ValueError, match="river"):
        wrislib.stations("reservoir", river="Krishna")

    ops_river = wrislib.stations("reservoir_operations", river="Bhagirathi")
    assert not ops_river.empty

    bad_cat_path = tmp_path / "bad_cat.parquet"
    pd.DataFrame([{"station_code": "X1"}]).to_parquet(bad_cat_path, index=False)
    with pytest.raises(DataNotAvailableError, match="missing required"):
        DischargeCatalog(cache_dir=tmp_path / "c2", catalog_url=bad_cat_path).load()


def test_locations_discharge_all_levels_and_null_basin(tmp_path: Path) -> None:
    cat_path = _write_sample_catalog(tmp_path / "discharge_catalog.parquet")
    bnd_dir = _write_boundary_fixture(tmp_path / "boundaries")
    cache_dir = tmp_path / "cache"

    rivers = wrislib.locations(
        "discharge",
        level="river",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(rivers.columns) == ["river", "basin", "station_count"]
    assert str(rivers["station_count"].dtype) == "int64"
    assert len(rivers) == 5
    assert rivers.iloc[-1]["river"] == "Mindhola"
    assert rivers.iloc[-1]["basin"] is None

    krishna_rivers = wrislib.locations(
        "discharge",
        level="river",
        basin="Krishna",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(krishna_rivers["river"]) == ["Bhima", "Krishna"]
    assert list(krishna_rivers["station_count"]) == [1, 1]

    od_rivers = wrislib.locations(
        "discharge",
        level="river",
        state="Orissa",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert list(od_rivers["river"]) == ["Mahanadi"]

    states = wrislib.locations(
        "discharge",
        level="state",
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert set(states["state"]) == {"Karnataka", "Maharashtra", "Odisha", "Gujarat"}

    basins = wrislib.locations(
        "discharge",
        level="basin",
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
    )
    assert set(basins["basin"]) == {"Krishna", "Mahanadi", "Tapi"}

    with pytest.raises(ValueError, match="Invalid level"):
        wrislib.locations(
            "discharge",
            level="country",
            catalog_url=cat_path,
            boundary_url=bnd_dir,
            cache_dir=cache_dir,
        )


def test_agencies_discharge_and_lookup_exceptions() -> None:
    df = wrislib.agencies("discharge")
    assert df.equals(wrislib.agencies("river_discharge"))
    assert df.equals(wrislib.agencies("flow"))
    assert len(df) == 46
    assert df["agency"].nunique() == 16
    assert df["state"].nunique() == 27

    od_ag = wrislib.agencies("discharge", state="Orissa")
    assert set(od_ag["agency"]) == {"Andhra Pradesh SW", "CWC", "Odisha SW"}

    exceptions = load_discharge_lookup_exceptions()
    assert len(exceptions) == 5
    assert resolve_wris_discharge_code("029-MAHGAND", exceptions) == "029-MAHGAND "
    assert resolve_wris_discharge_code("029-MAHGAND ", exceptions) == "029-MAHGAND "
    assert resolve_wris_discharge_code("001-CDBNG", exceptions) == "001-CDBNG"


def test_locations_river_case_insensitive_dedup_prefers_title_case(tmp_path: Path) -> None:
    rows = [
        {
            "station_code": "S1", "station_name": "A", "agency": "CWC", "state": "Bihar",
            "district": "Supaul", "basin": "Ganga", "sub_basin": "Kosi", "river": "kosi",
            "latitude": 26.2, "longitude": 86.6, "mode": "Manual", "source": "nwdp",
            "nwdp_package": "p1", "nwdp_station": "A", "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Bihar", "wris_station_code": None,
        },
        {
            "station_code": "S2", "station_name": "B", "agency": "CWC", "state": "Bihar",
            "district": "Supaul", "basin": "Ganga", "sub_basin": "Kosi", "river": "Kosi",
            "latitude": 26.3, "longitude": 86.7, "mode": "Manual", "source": "nwdp",
            "nwdp_package": "p1", "nwdp_station": "B", "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Bihar", "wris_station_code": None,
        },
        {
            "station_code": "S3", "station_name": "C", "agency": "CWC", "state": "Bihar",
            "district": "Supaul", "basin": "ganga", "sub_basin": "Kosi", "river": "KOSI",
            "latitude": 26.4, "longitude": 86.8, "mode": "Manual", "source": "nwdp",
            "nwdp_package": "p1", "nwdp_station": "C", "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Bihar", "wris_station_code": None,
        },
    ]
    cat_path = tmp_path / "case_cat.parquet"
    pd.DataFrame(rows).to_parquet(cat_path, index=False)
    loc = DischargeCatalog(cache_dir=tmp_path / "cache", catalog_url=cat_path).locations_frame("river")
    assert len(loc) == 1
    assert loc.loc[0, "river"] == "Kosi"
    assert loc.loc[0, "basin"] == "Ganga"
    assert int(loc.loc[0, "station_count"]) == 3
