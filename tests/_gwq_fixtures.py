from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from wrislib.gwq.constants import (
    GWQ_ALL_PARAMETERS,
    GWQ_METADATA_COLUMNS,
    GWQ_POPULATED_PARAMETERS,
)


def _empty_populated_param_dict() -> dict[str, float]:
    return {name: np.nan for name in GWQ_POPULATED_PARAMETERS}


def _make_row(
    *,
    station_code: str,
    station_name: str,
    state: str,
    district: str,
    basin: str,
    sub_basin: str,
    agency: str,
    latitude: float,
    longitude: float,
    dt: str,
    sample_id: int | None,
    objectid: int | None,
    values: dict[str, float],
) -> dict[str, object]:
    row: dict[str, object] = {
        "station_code": station_code,
        "station_name": station_name,
        "state": state,
        "district": district,
        "basin": basin,
        "sub_basin": sub_basin,
        "agency": agency,
        "latitude": latitude,
        "longitude": longitude,
        "datetime": pd.Timestamp(dt),
        "sample_collection_id": sample_id,
        "objectid": objectid,
    }
    row.update(_empty_populated_param_dict())
    row.update(values)
    return row


def write_minimal_boundary_index(dest_dir: Path) -> bytes:
    payload = {
        "meta": {"version": "2026"},
        "states": [
            "Bihar",
            "Chhattisgarh",
            "Kerala",
            "Maharashtra",
            "Odisha",
            "Punjab",
            "Rajasthan",
            "Uttar Pradesh",
            "West Bengal",
        ],
        "state_aliases": {"orissa": "Odisha"},
        "districts": [
            {"district": "Ajmer", "state": "Rajasthan", "lgd_code": 86},
            {"district": "Aurangabad", "state": "Bihar", "lgd_code": 189},
            {"district": "Chhatrapati Sambhajinagar", "state": "Maharashtra", "lgd_code": 469},
            {"district": "Cuttack", "state": "Odisha", "lgd_code": 351},
            {"district": "Ernakulam", "state": "Kerala", "lgd_code": 555},
            {"district": "Ludhiana", "state": "Punjab", "lgd_code": 33},
            {"district": "Nadia", "state": "West Bengal", "lgd_code": 320},
            {"district": "Prayagraj", "state": "Uttar Pradesh", "lgd_code": 134},
            {"district": "Raipur", "state": "Chhattisgarh", "lgd_code": 387},
        ],
        "district_aliases": {
            "aurangabad": [{"district": "Chhatrapati Sambhajinagar", "state": "Maharashtra"}],
            "allahabad": [{"district": "Prayagraj", "state": "Uttar Pradesh"}],
        },
        "basins": [
            "Ganga",
            "Indus (Up to border)",
            "Mahanadi",
            "West flowing rivers from Tadri to Kanyakumari",
        ],
        "basin_aliases": {},
        "sub_basins": [
            {"sub_basin": "Bhagirathi", "basin": "Ganga"},
            {"sub_basin": "Chambal Upper", "basin": "Ganga"},
            {"sub_basin": "Mahanadi Upper", "basin": "Mahanadi"},
            {"sub_basin": "Periyar", "basin": "West flowing rivers from Tadri to Kanyakumari"},
            {"sub_basin": "Sutlej", "basin": "Indus (Up to border)"},
        ],
        "sub_basin_aliases": {},
    }
    raw = json.dumps(payload).encode("utf-8")
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / "boundaries_2026_index.json").write_bytes(raw)
    return raw


def build_gwq_fixtures(base: Path) -> dict[str, Path]:
    base.mkdir(parents=True, exist_ok=True)
    boundary_dir = base / "boundaries"
    write_minimal_boundary_index(boundary_dir)

    rows = [
        _make_row(
            station_code="RJGW_0001",
            station_name="Almas (Arain)",
            state="Rajasthan",
            district="Ajmer",
            basin="Ganga",
            sub_basin="Chambal Upper",
            agency="Rajasthan GW",
            latitude=26.4499,
            longitude=74.6399,
            dt="2021-05-01 00:00:00",
            sample_id=100101,
            objectid=1001,
            values={"no3": 54.0, "ec_gen": 1820.0, "f": 1.8, "ph_gen": 7.7},
        ),
        _make_row(
            station_code="RJGW_0001",
            station_name="Almas (Arain)",
            state="Rajasthan",
            district="Ajmer",
            basin="Ganga",
            sub_basin="Chambal Upper",
            agency="Rajasthan GW",
            latitude=26.4499,
            longitude=74.6399,
            dt="2022-05-01 00:00:00",
            sample_id=100102,
            objectid=1002,
            values={"no3": 61.5, "ec_gen": 1950.0, "f": 2.1},
        ),
        _make_row(
            station_code="RJGW_0001",
            station_name="Almas (Arain)",
            state="Rajasthan",
            district="Ajmer",
            basin="Ganga",
            sub_basin="Chambal Upper",
            agency="Rajasthan GW",
            latitude=26.4499,
            longitude=74.6399,
            dt="2023-05-01 00:00:00",
            sample_id=100103,
            objectid=1003,
            values={"ec_gen": 1700.0},
        ),
        _make_row(
            station_code="PB_CGWB_01",
            station_name="Ludhiana PZ",
            state="Punjab",
            district="Ludhiana",
            basin="Indus (Up to border)",
            sub_basin="Sutlej",
            agency="CGWB",
            latitude=30.9010,
            longitude=75.8573,
            dt="2022-05-20 00:00:00",
            sample_id=200101,
            objectid=2001,
            values={"ec_gen": 940.0, "f": 0.9, "uranium": 48.2, "na": 88.0, "na_": 41.5},
        ),
        _make_row(
            station_code="KL_NWDP_01",
            station_name="Kochi Open Well",
            state="Kerala",
            district="Ernakulam",
            basin="West flowing rivers from Tadri to Kanyakumari",
            sub_basin="Periyar",
            agency="Kerala GW",
            latitude=9.9312,
            longitude=76.2673,
            dt="2020-04-10 00:00:00",
            sample_id=None,
            objectid=None,
            values={"ec_gen": 310.0, "ph_gen": 6.8, "no3": 8.4},
        ),
        _make_row(
            station_code="KL_NWDP_01",
            station_name="Kochi Open Well",
            state="Kerala",
            district="Ernakulam",
            basin="West flowing rivers from Tadri to Kanyakumari",
            sub_basin="Periyar",
            agency="Kerala GW",
            latitude=9.9312,
            longitude=76.2673,
            dt="2021-04-12 00:00:00",
            sample_id=None,
            objectid=None,
            values={"ec_gen": 345.0, "ph_gen": 6.9},
        ),
        _make_row(
            station_code="WBGW_0001",
            station_name="Nadia Arsenic Well",
            state="West Bengal",
            district="Nadia",
            basin="Ganga",
            sub_basin="Bhagirathi",
            agency="West Bengal GW",
            latitude=23.4710,
            longitude=88.5565,
            dt="2024-04-15 00:00:00",
            sample_id=None,
            objectid=None,
            values={"ec_gen": 680.0, "_as": 0.085, "fe": 1.25},
        ),
        _make_row(
            station_code="CG_NWDP_01",
            station_name="Raipur Borewell",
            state="Chhattisgarh",
            district="Raipur",
            basin="Mahanadi",
            sub_basin="Mahanadi Upper",
            agency="Chhattisgarh GW",
            latitude=21.2514,
            longitude=81.6296,
            dt="2023-06-15 00:00:00",
            sample_id=None,
            objectid=None,
            values={"ec_gen": 520.0, "f": 0.65},
        ),
        _make_row(
            station_code="049-gwcase",
            station_name="Lower Case Well",
            state="Odisha",
            district="Cuttack",
            basin="Mahanadi",
            sub_basin="Mahanadi Upper",
            agency="CGWB",
            latitude=20.4625,
            longitude=85.8830,
            dt="2022-05-15 00:00:00",
            sample_id=300101,
            objectid=3001,
            values={"ec_gen": 410.0},
        ),
        _make_row(
            station_code="049-GWCASE",
            station_name="Upper Case Well",
            state="Odisha",
            district="Cuttack",
            basin="Mahanadi",
            sub_basin="Mahanadi Upper",
            agency="CGWB",
            latitude=20.4825,
            longitude=85.8930,
            dt="2022-05-15 00:00:00",
            sample_id=300102,
            objectid=3002,
            values={"ec_gen": 790.0},
        ),
        _make_row(
            station_code="BR_AUR_01 ",
            station_name="Aurangabad Bihar Well",
            state="Bihar",
            district="Aurangabad",
            basin="Ganga",
            sub_basin="Bhagirathi",
            agency="CGWB",
            latitude=24.7520,
            longitude=84.3742,
            dt="2023-05-15 00:00:00",
            sample_id=400101,
            objectid=4001,
            values={"ec_gen": 620.0, "no3": 22.0},
        ),
    ]

    data_df = pd.DataFrame(rows, columns=[*GWQ_METADATA_COLUMNS, *GWQ_POPULATED_PARAMETERS])
    data_df["sample_collection_id"] = data_df["sample_collection_id"].astype("Int64")
    data_df["objectid"] = data_df["objectid"].astype("Int64")
    data_path = base / "gwq_data.parquet"
    data_df.to_parquet(data_path, index=False)

    well_meta = {
        "RJGW_0001": ("Dug Well", "Unconfined", 18.5),
        "PB_CGWB_01": ("Piezometer", "Confined", 120.0),
        "KL_NWDP_01": ("Dug Well", "Unconfined", 9.2),
        "WBGW_0001": ("Tube Well", "Semi-Confined", 65.0),
        "CG_NWDP_01": ("Bore Well", None, np.nan),
        "049-gwcase": ("Dug Well", "Unconfined", 12.0),
        "049-GWCASE": ("Bore Well", "Fractured", 80.0),
        "BR_AUR_01 ": (None, None, np.nan),
    }

    cat_rows = []
    for code, grp in data_df.groupby("station_code", sort=False):
        first = grp.iloc[0]
        measured = sorted(p for p in GWQ_POPULATED_PARAMETERS if grp[p].notna().any())
        w_type, aq_type, depth_m = well_meta[str(code)]
        cat_rows.append(
            {
                "station_code": code,
                "station_name": first["station_name"],
                "state": first["state"],
                "district": first["district"],
                "basin": first["basin"],
                "sub_basin": first["sub_basin"],
                "agency": first["agency"],
                "latitude": float(first["latitude"]),
                "longitude": float(first["longitude"]),
                "well_type": w_type,
                "aquifer_type": aq_type,
                "well_depth_m": depth_m,
                "n_samples": int(len(grp)),
                "date_min": grp["datetime"].min().strftime("%Y-%m-%d"),
                "date_max": grp["datetime"].max().strftime("%Y-%m-%d"),
                "n_parameters": len(measured),
                "parameters": ",".join(measured),
            }
        )
    catalog_path = base / "gwq_catalog.parquet"
    pd.DataFrame(cat_rows).to_parquet(catalog_path, index=False)

    meta_overrides = {
        "ec_gen": (
            "Electrical Conductivity (µS/cm at 25°C)",
            "µS/cm at 25°C",
            "Physico-Chemical",
            "Laboratory electrical conductivity in uS/cm at 25 C.",
        ),
        "ph_gen": ("pH", None, "Physico-Chemical", "Laboratory pH reported without unit."),
        "no3": ("Nitrate", None, "Nutrients", "Nitrate concentration returned verbatim."),
        "f": ("Fluoride (mg/L)", "mg/L", "Minor Ions & Silica", "Fluoride in mg/L."),
        "uranium": (
            "Uranium",
            None,
            "Trace Metals & Elements",
            "Uranium concentration returned verbatim.",
        ),
        "_as": (
            "Arsenic (mg/L)",
            "mg/L",
            "Trace Metals & Elements",
            "Arsenic concentration returned verbatim.",
        ),
        "fe": (
            "Iron (mg/L)",
            "mg/L",
            "Trace Metals & Elements",
            "Iron concentration returned verbatim.",
        ),
        "na": ("Sodium (mg/L)", "mg/L", "Major Ions", "Sodium in mg/L."),
        "na_": ("% Sodium", "%", "Irrigation Indices", "Percent sodium."),
    }
    param_rows = []
    for name in GWQ_ALL_PARAMETERS:
        label, unit, category, note = meta_overrides.get(
            name,
            (name, "mg/L", "Other", f"Groundwater quality parameter {name}."),
        )
        if name in data_df.columns:
            non_null = data_df.loc[data_df[name].notna()]
            n_rows = int(len(non_null))
            n_stations = int(non_null["station_code"].nunique()) if n_rows else 0
            dmin = non_null["datetime"].min().strftime("%Y-%m-%d") if n_rows else None
            dmax = non_null["datetime"].max().strftime("%Y-%m-%d") if n_rows else None
        else:
            n_rows = 0
            n_stations = 0
            dmin = None
            dmax = None
        param_rows.append(
            {
                "parameter": name,
                "wris_label": label,
                "reported_unit": unit,
                "category": category,
                "n_rows": n_rows,
                "n_stations": n_stations,
                "date_min": dmin,
                "date_max": dmax,
                "note": note,
            }
        )
    params_path = base / "gwq_parameters.parquet"
    pd.DataFrame(param_rows).to_parquet(params_path, index=False)

    return {
        "data": data_path,
        "catalog": catalog_path,
        "parameters": params_path,
        "boundary_dir": boundary_dir,
    }
