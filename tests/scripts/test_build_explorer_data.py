from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

_SCRIPTS_DIR: Path = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import build_explorer_data


def _make_square(lon0: float, lat0: float, lon1: float, lat1: float) -> dict[str, Any]:
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [lon0, lat0],
                [lon1, lat0],
                [lon1, lat1],
                [lon0, lat1],
                [lon0, lat0],
            ]
        ],
    }


def _write_synthetic_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    subbasins_path = tmp_path / "subbasins.geojson"
    subbasins_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "ba_name": "Ganga Basin",
                    "sub_basin": "Upper Ganga",
                },
                "geometry": _make_square(77.0, 26.0, 80.0, 29.0),
            },
            {
                "type": "Feature",
                "properties": {
                    "ba_name": "Ganga Basin",
                    "sub_basin": "Lower Ganga",
                },
                "geometry": _make_square(80.0, 26.0, 83.0, 29.0),
            },
            {
                "type": "Feature",
                "properties": {
                    "ba_name": "Krishna Basin",
                    "sub_basin": "Upper Krishna",
                },
                "geometry": _make_square(74.0, 16.0, 78.0, 19.0),
            },
        ],
    }
    subbasins_path.write_text(json.dumps(subbasins_fc), encoding="utf-8")

    states_path = tmp_path / "states.geojson"
    states_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"state": "MH"},
                "geometry": _make_square(73.0, 16.0, 79.0, 21.0),
            },
            {
                "type": "Feature",
                "properties": {"state": "Uttar Pradesh", "code": "UP"},
                "geometry": _make_square(77.0, 25.0, 83.0, 29.0),
            },
        ],
    }
    states_path.write_text(json.dumps(states_fc), encoding="utf-8")

    catalog_path = tmp_path / "station_catalog.parquet"
    rows = [
        {
            "dataset": "groundwater",
            "station_code": "GW001",
            "station_name": "Pune Old",
            "agency": "CGWB",
            "state": "Maharashtra",
            "district": "Pune",
            "basin": None,
            "sub_basin": None,
            "latitude": 17.5,
            "longitude": 75.5,
            "mode": "manual",
            "well_type": "Dug Well",
            "well_depth_m": 12.34,
            "aquifer_type": "Basalt",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW001",
            "station_name": "Pune Updated",
            "agency": "CGWB",
            "state": "Maharashtra",
            "district": "Pune",
            "basin": None,
            "sub_basin": None,
            "latitude": 17.5,
            "longitude": 75.5,
            "mode": "telemetric",
            "well_type": "Piezometer",
            "well_depth_m": 45.67,
            "aquifer_type": "Basalt",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW002",
            "station_name": "Kanpur Well",
            "agency": "UPGWD",
            "state": "Uttar Pradesh",
            "district": "Kanpur",
            "basin": "Ganga Basin",
            "sub_basin": "Upper Ganga",
            "latitude": 27.5,
            "longitude": 78.5,
            "mode": "Manual",
            "well_type": "Tube Well",
            "well_depth_m": 30.0,
            "aquifer_type": "Alluvium",
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_NULL",
            "station_name": "Missing Coords",
            "agency": "CGWB",
            "state": "Maharashtra",
            "district": "Pune",
            "basin": "Krishna",
            "sub_basin": None,
            "latitude": None,
            "longitude": None,
            "mode": "Manual",
            "well_type": None,
            "well_depth_m": None,
            "aquifer_type": None,
        },
        {
            "dataset": "groundwater",
            "station_code": "GW_OUTLIER",
            "station_name": "Out Of Bounds",
            "agency": "CGWB",
            "state": "Maharashtra",
            "district": "Pune",
            "basin": "Krishna",
            "sub_basin": None,
            "latitude": 52.0,
            "longitude": 10.0,
            "mode": "Manual",
            "well_type": None,
            "well_depth_m": None,
            "aquifer_type": None,
        },
        {
            "dataset": "reservoir",
            "station_code": "RES001",
            "station_name": "Ignored Reservoir Row",
            "agency": "CWC",
            "state": "Maharashtra",
            "district": "Pune",
            "basin": "Krishna",
            "sub_basin": None,
            "latitude": 18.0,
            "longitude": 75.0,
            "mode": None,
            "well_type": None,
            "well_depth_m": None,
            "aquifer_type": None,
        },
    ]
    pd.DataFrame(rows).to_parquet(catalog_path, index=False)
    return subbasins_path, states_path, catalog_path


def test_build_explorer_data_full_offline(tmp_path: Path) -> None:
    subbasins_path, states_path, catalog_path = _write_synthetic_inputs(tmp_path)
    out_dir = tmp_path / "out"

    summary = build_explorer_data.build_explorer_data(
        out_dir=out_dir,
        catalog=catalog_path,
        subbasins_geojson=subbasins_path,
        states_geojson=states_path,
    )

    data_dir = Path(__file__).resolve().parents[2] / "wrislib" / "data"
    expected_res = len(json.loads((data_dir / "reservoirs_cwc.json").read_text(encoding="utf-8"))["reservoirs"])
    expected_ops = len(json.loads((data_dir / "reservoirs_ffs.json").read_text(encoding="utf-8"))["stations"])
    assert expected_res >= 178
    assert expected_ops >= 145

    counts = summary["counts"]
    assert counts["outline"] == 1
    assert counts["basins"] == 2
    assert counts["states"] == 2
    assert counts["reservoir"] == expected_res
    assert counts["reservoir_operations"] == expected_ops
    assert counts["groundwater"] == 2

    basins_fc = json.loads((out_dir / "basins.geojson").read_text(encoding="utf-8"))
    basin_names = [f["properties"]["basin"] for f in basins_fc["features"]]
    assert basin_names == ["Ganga", "Krishna"]

    states_fc = json.loads((out_dir / "states.geojson").read_text(encoding="utf-8"))
    assert [(f["properties"]["state"], f["properties"]["code"]) for f in states_fc["features"]] == [
        ("Maharashtra", "MH"),
        ("Uttar Pradesh", "UP"),
    ]

    outline_fc = json.loads((out_dir / "india_outline.geojson").read_text(encoding="utf-8"))
    assert len(outline_fc["features"]) == 1
    assert outline_fc["features"][0]["properties"]["name"] == "India"

    gw = json.loads((out_dir / "groundwater.json").read_text(encoding="utf-8"))
    assert gw["format"] == "dict_columnar_v1"
    assert gw["count"] == 2
    assert gw["cols"]["code"] == ["GW001", "GW002"]
    assert gw["cols"]["name"] == ["Pune Updated", "Kanpur Well"]
    assert gw["dict"]["mode"][gw["cols"]["m"][0]] == "Telemetric"
    assert gw["dict"]["mode"][gw["cols"]["m"][1]] == "Manual"
    assert gw["dict"]["basin"][gw["cols"]["b"][0]] == "Krishna"
    assert gw["dict"]["sub_basin"][gw["cols"]["sb"][0]] == "Upper Krishna"
    assert gw["dict"]["basin"][gw["cols"]["b"][1]] == "Ganga"

    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == 1
    by_id = {d["id"]: d for d in manifest["datasets"]}
    assert by_id["reservoir"]["count"] == expected_res
    assert by_id["reservoir_operations"]["count"] == expected_ops
    assert by_id["groundwater"]["count"] == 2
    assert "fallback_file" not in by_id["groundwater"]


def test_build_explorer_data_preserves_existing_and_supports_cli(tmp_path: Path) -> None:
    subbasins_path, states_path, catalog_path = _write_synthetic_inputs(tmp_path)
    out_dir = tmp_path / "out"

    rc = build_explorer_data.main(
        [
            "--out-dir",
            str(out_dir),
            "--catalog",
            str(catalog_path),
            "--subbasins-geojson",
            str(subbasins_path),
            "--states-geojson",
            str(states_path),
        ]
    )
    assert rc == 0

    basins_before = (out_dir / "basins.geojson").read_text(encoding="utf-8")
    states_before = (out_dir / "states.geojson").read_text(encoding="utf-8")
    outline_before = (out_dir / "india_outline.geojson").read_text(encoding="utf-8")
    gw_before = (out_dir / "groundwater.json").read_text(encoding="utf-8")

    rc2 = build_explorer_data.main(["--out-dir", str(out_dir)])
    assert rc2 == 0
    assert (out_dir / "basins.geojson").read_text(encoding="utf-8") == basins_before
    assert (out_dir / "states.geojson").read_text(encoding="utf-8") == states_before
    assert (out_dir / "india_outline.geojson").read_text(encoding="utf-8") == outline_before
    assert (out_dir / "groundwater.json").read_text(encoding="utf-8") == gw_before

    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    gw_ds = next(d for d in manifest["datasets"] if d["id"] == "groundwater")
    assert gw_ds["count"] == 2


def test_build_explorer_data_skips_groundwater_when_catalog_omitted(tmp_path: Path) -> None:
    out_dir = tmp_path / "fresh"
    summary = build_explorer_data.build_explorer_data(out_dir=out_dir)

    data_dir = Path(__file__).resolve().parents[2] / "wrislib" / "data"
    expected_res = len(json.loads((data_dir / "reservoirs_cwc.json").read_text(encoding="utf-8"))["reservoirs"])
    expected_ops = len(json.loads((data_dir / "reservoirs_ffs.json").read_text(encoding="utf-8"))["stations"])

    assert not (out_dir / "groundwater.json").exists()
    assert summary["counts"]["groundwater"] == 0
    assert summary["counts"]["reservoir"] == expected_res
    assert summary["counts"]["reservoir_operations"] == expected_ops
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    gw_ds = next(d for d in manifest["datasets"] if d["id"] == "groundwater")
    assert gw_ds["count"] == 0


def test_build_explorer_data_requires_and_joins_boundaries_stations(tmp_path: Path) -> None:
    catalog_path = tmp_path / "groundwater_catalog.parquet"
    pd.DataFrame(
        [
            {
                "station_code": "GW100",
                "station_name": "Leh Well",
                "agency": "CGWB",
                "latitude": 34.15,
                "longitude": 77.58,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 12.0,
                "aquifer_type": "Alluvium",
            }
        ]
    ).to_parquet(catalog_path, index=False)

    boundaries_path = tmp_path / "boundaries_2026_stations.parquet"
    pd.DataFrame(
        [
            {
                "station_code": "GW100",
                "state": "Ladakh",
                "district": "Leh Ladakh",
                "basin": "Indus",
                "sub_basin": "Indus Upper",
            }
        ]
    ).to_parquet(boundaries_path, index=False)

    out_dir = tmp_path / "out"
    with pytest.raises(ValueError, match="boundaries-stations"):
        build_explorer_data.build_explorer_data(
            out_dir=out_dir,
            catalog=catalog_path,
        )

    rc = build_explorer_data.main(
        [
            "--out-dir",
            str(out_dir),
            "--catalog",
            str(catalog_path),
            "--boundaries-stations",
            str(boundaries_path),
        ]
    )
    assert rc == 0
    gw = json.loads((out_dir / "groundwater.json").read_text(encoding="utf-8"))
    assert gw["count"] == 1
    assert gw["dict"]["state"] == ["Ladakh"]
    assert gw["dict"]["district"] == ["Leh Ladakh"]
    assert gw["dict"]["basin"] == ["Indus (Up to border)"]
    assert gw["dict"]["sub_basin"] == ["Indus Upper"]


def test_build_states_normalizes_and_dissolves_2026_canonical_names(tmp_path: Path) -> None:
    states_path = tmp_path / "states_old.geojson"
    states_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"state": "Andaman & Nicobar", "code": "AN"},
                "geometry": _make_square(92.0, 11.0, 93.0, 12.0),
            },
            {
                "type": "Feature",
                "properties": {"state": "Jammu & Kashmir", "code": "JK"},
                "geometry": _make_square(74.0, 33.0, 75.0, 34.0),
            },
            {
                "type": "Feature",
                "properties": {"state": "Dadra & Nagar Haveli", "code": "DN"},
                "geometry": _make_square(72.9, 20.0, 73.1, 20.2),
            },
            {
                "type": "Feature",
                "properties": {"state": "Daman & Diu", "code": "DD"},
                "geometry": _make_square(70.8, 20.7, 71.0, 20.8),
            },
        ],
    }
    states_path.write_text(json.dumps(states_fc), encoding="utf-8")

    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path, count, outline_path = build_explorer_data.build_states_and_outline(
        out_dir, states_path
    )
    assert out_path == out_dir / "states.geojson"
    assert outline_path == out_dir / "india_outline.geojson"
    assert count == 3

    result = json.loads(out_path.read_text(encoding="utf-8"))
    props = [(f["properties"]["state"], f["properties"]["code"]) for f in result["features"]]
    assert props == [
        ("Andaman and Nicobar Islands", "AN"),
        ("Jammu and Kashmir", "JK"),
        ("The Dadra and Nagar Haveli and Daman and Diu", "DN"),
    ]
    dnhdd = result["features"][2]
    assert dnhdd["geometry"]["type"] == "MultiPolygon"


def test_build_groundwater_keeps_null_agency(tmp_path: Path) -> None:
    catalog_path = tmp_path / "gw_null_agency.parquet"
    pd.DataFrame(
        [
            {
                "station_code": "GW200",
                "station_name": "Null Agency Well",
                "agency": None,
                "state": "Goa",
                "district": "North Goa",
                "basin": "West flowing rivers from Tapi to Tadri",
                "sub_basin": None,
                "latitude": 15.5,
                "longitude": 73.8,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 10.0,
                "aquifer_type": "Laterite",
            }
        ]
    ).to_parquet(catalog_path, index=False)

    out_dir = tmp_path / "out"
    summary = build_explorer_data.build_explorer_data(out_dir=out_dir, catalog=catalog_path)
    assert summary["counts"]["groundwater"] == 1
    assert summary["counts"]["groundwater_agencies"] == 0
    gw = json.loads((out_dir / "groundwater.json").read_text(encoding="utf-8"))
    assert gw["dict"]["agency"] == []
    assert gw["cols"]["a"] == [-1]


def _write_synthetic_discharge_catalog(tmp_path: Path) -> Path:
    discharge_path = tmp_path / "discharge_catalog.parquet"
    rows = [
        {
            "station_code": "001-CDBNG",
            "station_name": "Shimoga Old",
            "agency": "CWC",
            "state": "Karnataka",
            "district": "Shivamogga",
            "basin": None,
            "sub_basin": None,
            "river": "Krishna",
            "latitude": 17.5,
            "longitude": 75.5,
            "mode": "manual",
            "source": "nwdp",
            "nwdp_package": "pkg-old",
            "nwdp_station": "Shimoga",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Karnataka",
            "wris_station_code": "001-CDBNG",
        },
        {
            "station_code": "001-CDBNG",
            "station_name": "Shimoga",
            "agency": "CWC",
            "state": "Karnataka",
            "district": "Shivamogga",
            "basin": None,
            "sub_basin": None,
            "river": "Tunga",
            "latitude": 17.5,
            "longitude": 75.5,
            "mode": "telemetric",
            "source": "wris",
            "nwdp_package": "pkg-new",
            "nwdp_station": "Shimoga",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Karnataka",
            "wris_station_code": "001-CDBNG",
        },
        {
            "station_code": "002-SUB",
            "station_name": "Ghatsila",
            "agency": "CWC",
            "state": "Jharkhand",
            "district": "East Singhbhum",
            "basin": "Subernarekha",
            "sub_basin": "Subarnarekha Lower",
            "river": "Subarnarekha",
            "latitude": 22.58,
            "longitude": 86.48,
            "mode": "Manual",
            "source": "nwdp",
            "nwdp_package": "pkg-sub",
            "nwdp_station": "Ghatsila",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": "Jharkhand",
            "wris_station_code": "002-SUB",
        },
        {
            "station_code": "003-NULL",
            "station_name": "Missing Coords",
            "agency": "CWC",
            "state": "Bihar",
            "district": "Patna",
            "basin": "Ganga",
            "sub_basin": None,
            "river": "Ganga",
            "latitude": None,
            "longitude": None,
            "mode": "Manual",
            "source": "nwdp",
            "nwdp_package": "pkg-null",
            "nwdp_station": "Missing",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": None,
            "wris_station_code": None,
        },
        {
            "station_code": "004-OUT",
            "station_name": "Out Of Bounds",
            "agency": "CWC",
            "state": "Bihar",
            "district": "Patna",
            "basin": "Ganga",
            "sub_basin": None,
            "river": "Ganga",
            "latitude": 52.0,
            "longitude": 10.0,
            "mode": "Manual",
            "source": "nwdp",
            "nwdp_package": "pkg-out",
            "nwdp_station": "Out",
            "nwdp_filter_field": "Station",
            "nwdp_state_hint": None,
            "wris_station_code": None,
        },
    ]
    pd.DataFrame(rows).to_parquet(discharge_path, index=False)
    return discharge_path


def test_build_explorer_data_discharge_catalog_and_preserves_existing(tmp_path: Path) -> None:
    subbasins_path, states_path, catalog_path = _write_synthetic_inputs(tmp_path)
    discharge_path = _write_synthetic_discharge_catalog(tmp_path)
    out_dir = tmp_path / "out"

    rc = build_explorer_data.main(
        [
            "--out-dir",
            str(out_dir),
            "--catalog",
            str(catalog_path),
            "--discharge-catalog",
            str(discharge_path),
            "--subbasins-geojson",
            str(subbasins_path),
            "--states-geojson",
            str(states_path),
        ]
    )
    assert rc == 0

    records = json.loads((out_dir / "discharge.json").read_text(encoding="utf-8"))
    assert len(records) == 2
    expected_keys = {
        "id",
        "name",
        "state",
        "district",
        "basin",
        "sub_basin",
        "river",
        "agency",
        "mode",
        "source",
        "lat",
        "lon",
    }
    for rec in records:
        assert set(rec.keys()) == expected_keys
        for forbidden in (
            "nwdp_package",
            "nwdp_station",
            "nwdp_filter_field",
            "nwdp_state_hint",
            "wris_station_code",
        ):
            assert forbidden not in rec

    assert records[0]["id"] == "001-CDBNG"
    assert records[0]["name"] == "Shimoga"
    assert records[0]["mode"] == "Telemetric"
    assert records[0]["source"] == "wris"
    assert records[0]["basin"] == "Krishna"
    assert records[0]["sub_basin"] == "Upper Krishna"
    assert records[1]["id"] == "002-SUB"
    assert records[1]["basin"] == "Subarnarekha"
    assert records[1]["mode"] == "Manual"
    assert records[1]["source"] == "nwdp"

    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert [d["id"] for d in manifest["datasets"]] == [
        "discharge",
        "groundwater",
        "swq",
        "gwq",
        "reservoir",
        "reservoir_operations",
    ]
    ds = manifest["datasets"][0]
    assert ds["label"] == "River Discharge"
    assert ds["unit_singular"] == "gauge"
    assert ds["unit_plural"] == "gauges"
    assert ds["data_file"] == "data/discharge.json"
    assert ds["count"] == 2
    assert ds["python_fn"] == "wris.discharge"
    assert ds["id_kwarg"] == "station"
    assert ds["default_start"] == 2024
    assert ds["default_end"] == 2025
    assert ds["categoryField"] == "mode"
    assert [c["value"] for c in ds["categories"]] == ["Manual", "Telemetric"]

    discharge_before = (out_dir / "discharge.json").read_text(encoding="utf-8")
    rc2 = build_explorer_data.main(["--out-dir", str(out_dir)])
    assert rc2 == 0
    assert (out_dir / "discharge.json").read_text(encoding="utf-8") == discharge_before
    manifest2 = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    ds2 = next(d for d in manifest2["datasets"] if d["id"] == "discharge")
    assert ds2["count"] == 2


def test_build_discharge_json_direct_and_omitted_default(tmp_path: Path) -> None:
    fresh_dir = tmp_path / "fresh"
    summary = build_explorer_data.build_explorer_data(out_dir=fresh_dir)
    assert not (fresh_dir / "discharge.json").exists()
    assert summary["counts"]["discharge"] == 0
    manifest = json.loads((fresh_dir / "manifest.json").read_text(encoding="utf-8"))
    ds = next(d for d in manifest["datasets"] if d["id"] == "discharge")
    assert ds["count"] == 0

    discharge_path = _write_synthetic_discharge_catalog(tmp_path)
    direct_dir = tmp_path / "direct"
    out_path, count = build_explorer_data.build_discharge_json(direct_dir, discharge_path)
    assert out_path == direct_dir / "discharge.json"
    assert count == 2
    records = json.loads(out_path.read_text(encoding="utf-8"))
    assert records[1]["basin"] == "Subarnarekha"


def test_build_swq_json_cli_preservation_and_validation(tmp_path: Path) -> None:
    fresh_dir = tmp_path / "fresh_swq"
    summary = build_explorer_data.build_explorer_data(out_dir=fresh_dir)
    assert not (fresh_dir / "swq.json").exists()
    assert summary["counts"]["swq"] == 0
    fresh_manifest = json.loads((fresh_dir / "manifest.json").read_text(encoding="utf-8"))
    assert next(d for d in fresh_manifest["datasets"] if d["id"] == "swq")["count"] == 0

    cat_path = tmp_path / "swq_catalog.parquet"
    data_path = tmp_path / "swq_data.parquet"
    params_path = tmp_path / "swq_parameters.parquet"

    pd.DataFrame(
        [
            {
                "station_code": "SWQ_1",
                "station_name": "Ghatshila",
                "state": "Jharkhand",
                "district": "East Singhbhum",
                "basin": "Subernarekha",
                "sub_basin": "Subernarekha",
                "agency": "CWC",
                "latitude": 22.58,
                "longitude": 86.48,
                "n_samples": 12,
                "date_min": "2022-01-01",
                "date_max": "2024-12-01",
            },
            {
                "station_code": "SWQ_2",
                "station_name": "Agra",
                "state": "Uttar Pradesh",
                "district": "Agra",
                "basin": "Yamuna Basin",
                "sub_basin": "Yamuna Lower",
                "agency": "CPCB",
                "latitude": 27.18,
                "longitude": 78.02,
                "n_samples": 5,
                "date_min": "2023-05-01",
                "date_max": "2023-05-01",
            },
        ]
    ).to_parquet(cat_path, index=False)

    pd.DataFrame(
        [
            {"station_code": "SWQ_1", "_do": 7.2, "ph_gen": 7.5},
            {"station_code": "SWQ_2", "_do": 6.1, "ph_gen": None},
        ]
    ).to_parquet(data_path, index=False)

    pd.DataFrame(
        [
            {"parameter": "_do", "wris_label": "Dissolved Oxygen (mg/L)", "reported_unit": "mg/L", "n_stations": 2},
            {"parameter": "ph_gen", "wris_label": "pH", "reported_unit": None, "n_stations": 1},
            {"parameter": "uranium", "wris_label": "Uranium", "reported_unit": None, "n_stations": 0},
        ]
    ).to_parquet(params_path, index=False)

    out_dir = tmp_path / "swq_out"
    with pytest.raises(ValueError, match="provided together"):
        build_explorer_data.build_explorer_data(out_dir=out_dir, swq_catalog=cat_path)

    rc = build_explorer_data.main(
        [
            "--out-dir",
            str(out_dir),
            "--swq-catalog",
            str(cat_path),
            "--swq-data",
            str(data_path),
            "--swq-parameters",
            str(params_path),
        ]
    )
    assert rc == 0
    swq_payload = json.loads((out_dir / "swq.json").read_text(encoding="utf-8"))
    assert swq_payload["format"] == "dict_columnar_swq_v1"
    assert swq_payload["count"] == 2
    assert set(swq_payload["dict"]["basin"]) == {"Subarnarekha", "Ganga"}
    assert [p["id"] for p in swq_payload["param_index"]] == ["_do", "ph_gen"]

    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["datasets"][2]["id"] == "swq"
    assert manifest["datasets"][2]["count"] == 2
    assert manifest["datasets"][2]["accent"] == "#059669"
    assert manifest["datasets"][2]["cluster"] is False

    swq_before = (out_dir / "swq.json").read_text(encoding="utf-8")
    rc2 = build_explorer_data.main(["--out-dir", str(out_dir)])
    assert rc2 == 0
    assert (out_dir / "swq.json").read_text(encoding="utf-8") == swq_before
    manifest2 = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest2["datasets"][2]["count"] == 2
    assert manifest2["datasets"][2]["short_label"] == "Surface WQ"


def test_build_gwq_json_cli_and_manifest_slot(tmp_path: Path) -> None:
    fresh_dir = tmp_path / "fresh_gwq"
    summary = build_explorer_data.build_explorer_data(out_dir=fresh_dir)
    assert not (fresh_dir / "gwq.json").exists()
    assert summary["counts"]["gwq"] == 0
    fresh_manifest = json.loads((fresh_dir / "manifest.json").read_text(encoding="utf-8"))
    gwq_ds = fresh_manifest["datasets"][3]
    assert gwq_ds["id"] == "gwq"
    assert gwq_ds["short_label"] == "Groundwater WQ"
    assert gwq_ds["accent"] == "#0d9488"
    assert gwq_ds["cluster"] is True
    assert gwq_ds["has_parameter_filter"] is True
    assert gwq_ds["count"] == 0

    src_gwq = tmp_path / "src_gwq.json"
    src_payload = {"format": "dict_columnar_gwq_v1", "count": 42, "dict": {}, "cols": {}}
    src_gwq.write_text(json.dumps(src_payload), encoding="utf-8")

    out_dir = tmp_path / "gwq_out"
    rc = build_explorer_data.main(["--out-dir", str(out_dir), "--gwq-json", str(src_gwq)])
    assert rc == 0
    assert json.loads((out_dir / "gwq.json").read_text(encoding="utf-8"))["count"] == 42
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["datasets"][3]["id"] == "gwq"
    assert manifest["datasets"][3]["count"] == 42

    rc2 = build_explorer_data.main(["--out-dir", str(out_dir)])
    assert rc2 == 0
    manifest2 = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest2["datasets"][3]["count"] == 42
