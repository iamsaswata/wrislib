from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from wrislib.swq.constants import SWQ_ALL_PARAMETERS, SWQ_METADATA_COLUMNS


def _empty_param_dict() -> dict[str, float]:
    return {name: np.nan for name in SWQ_ALL_PARAMETERS}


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
    objectid: int,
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
    row.update(_empty_param_dict())
    row.update(values)
    return row


def write_minimal_boundary_index(dest_dir: Path) -> bytes:
    payload = {
        "meta": {"version": "2026"},
        "states": [
            "Bihar",
            "Gujarat",
            "Karnataka",
            "Maharashtra",
            "Odisha",
            "Uttar Pradesh",
            "West Bengal",
        ],
        "state_aliases": {"orissa": "Odisha"},
        "districts": [
            {"district": "Aurangabad", "state": "Bihar", "lgd_code": 189},
            {"district": "Chhatrapati Sambhajinagar", "state": "Maharashtra", "lgd_code": 469},
            {"district": "Chikkamagaluru", "state": "Karnataka", "lgd_code": 527},
            {"district": "Cuttack", "state": "Odisha", "lgd_code": 351},
            {"district": "Gandhinagar", "state": "Gujarat", "lgd_code": 446},
            {"district": "Jalpaiguri", "state": "West Bengal", "lgd_code": 314},
            {"district": "Prayagraj", "state": "Uttar Pradesh", "lgd_code": 134},
            {"district": "Purba Bardhaman", "state": "West Bengal", "lgd_code": 306},
        ],
        "district_aliases": {
            "aurangabad": [{"district": "Chhatrapati Sambhajinagar", "state": "Maharashtra"}],
            "allahabad": [{"district": "Prayagraj", "state": "Uttar Pradesh"}],
        },
        "basins": ["Brahmaputra", "Ganga", "Godavari", "Krishna", "Mahanadi", "Sabarmati"],
        "basin_aliases": {},
        "sub_basins": [
            {"sub_basin": "Bhagirathi", "basin": "Ganga"},
            {"sub_basin": "Mahanadi Lower", "basin": "Mahanadi"},
            {"sub_basin": "Sabarmati Lower", "basin": "Sabarmati"},
            {"sub_basin": "Sone", "basin": "Ganga"},
            {"sub_basin": "Teesta", "basin": "Brahmaputra"},
            {"sub_basin": "Tungabhadra", "basin": "Krishna"},
            {"sub_basin": "Wainganga", "basin": "Godavari"},
            {"sub_basin": "Yamuna Lower", "basin": "Ganga"},
        ],
        "sub_basin_aliases": {},
    }
    raw = json.dumps(payload).encode("utf-8")
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / "boundaries_2026_index.json").write_bytes(raw)
    return raw


def build_swq_fixtures(base: Path) -> dict[str, Path]:
    base.mkdir(parents=True, exist_ok=True)
    boundary_dir = base / "boundaries"
    write_minimal_boundary_index(boundary_dir)

    rows = [
        _make_row(
            station_code="015-lgd3BEH",
            station_name="KATWA",
            state="West Bengal",
            district="Purba Bardhaman",
            basin="Ganga",
            sub_basin="Bhagirathi",
            agency="CWC",
            latitude=23.6488,
            longitude=88.1405,
            dt="2023-01-15 08:00:00",
            sample_id=100101,
            objectid=1001,
            values={
                "_do": 7.4,
                "bod3_27": 2.1,
                "ph_gen": 7.6,
                "na": 42.5,
                "na_": 31.2,
                "_as": 0.004,
                "_24d": 0.01,
                "fe": 0.45,
            },
        ),
        _make_row(
            station_code="015-lgd3BEH",
            station_name="KATWA",
            state="West Bengal",
            district="Purba Bardhaman",
            basin="Ganga",
            sub_basin="Bhagirathi",
            agency="CWC",
            latitude=23.6488,
            longitude=88.1405,
            dt="2023-07-18 08:00:00",
            sample_id=100102,
            objectid=1002,
            values={
                "_do": 6.8,
                "bod3_27": 2.9,
                "ph_gen": 7.3,
                "fe": 450.0,
            },
        ),
        _make_row(
            station_code="015-lgd3BEH",
            station_name="KATWA",
            state="West Bengal",
            district="Purba Bardhaman",
            basin="Ganga",
            sub_basin="Bhagirathi",
            agency="CWC",
            latitude=23.6488,
            longitude=88.1405,
            dt="2023-10-10 08:00:00",
            sample_id=100103,
            objectid=1003,
            values={},
        ),
        _make_row(
            station_code="049-cdbng",
            station_name="Balehonnur",
            state="Karnataka",
            district="Chikkamagaluru",
            basin="Krishna",
            sub_basin="Tungabhadra",
            agency="CWC",
            latitude=13.3562,
            longitude=75.4648,
            dt="2023-04-12 08:00:00",
            sample_id=200101,
            objectid=2001,
            values={"_do": 8.1, "ph_gen": 7.2},
        ),
        _make_row(
            station_code="049-CDBNG",
            station_name="LAKKAVALLI",
            state="Karnataka",
            district="Chikkamagaluru",
            basin="Krishna",
            sub_basin="Tungabhadra",
            agency="CWC",
            latitude=13.7021,
            longitude=75.6365,
            dt="2023-04-12 08:00:00",
            sample_id=200102,
            objectid=2002,
            values={"_do": 5.5, "ph_gen": 7.9},
        ),
        _make_row(
            station_code="028-MAHGAND",
            station_name="Gandhinagar Clean",
            state="Gujarat",
            district="Gandhinagar",
            basin="Sabarmati",
            sub_basin="Sabarmati Lower",
            agency="Gujarat SW",
            latitude=23.2156,
            longitude=72.6369,
            dt="2023-05-05 09:00:00",
            sample_id=300101,
            objectid=3001,
            values={"_do": 6.4, "tds": 320.0},
        ),
        _make_row(
            station_code="028-MAHGAND ",
            station_name="Gandhinagar Trailing Space",
            state="Gujarat",
            district="Gandhinagar",
            basin="Sabarmati",
            sub_basin="Sabarmati Lower",
            agency="Gujarat SW",
            latitude=23.2256,
            longitude=72.6469,
            dt="2023-05-05 09:00:00",
            sample_id=300102,
            objectid=3002,
            values={"_do": 4.2, "tds": 510.0},
        ),
        _make_row(
            station_code="008-WGDNGP",
            station_name="Wainganga Conflict Site",
            state="Maharashtra",
            district="Aurangabad",
            basin="Godavari",
            sub_basin="Wainganga",
            agency="CWC",
            latitude=21.1458,
            longitude=79.0882,
            dt="2018-04-02 08:00:00",
            sample_id=400101,
            objectid=4001,
            values={"_do": 7.1, "bod3_27": 1.8},
        ),
        _make_row(
            station_code="008-WGDNGP",
            station_name="Wainganga Conflict Site",
            state="Maharashtra",
            district="Aurangabad",
            basin="Godavari",
            sub_basin="Wainganga",
            agency="CWC",
            latitude=21.1458,
            longitude=79.0882,
            dt="2018-04-02 08:00:00",
            sample_id=400101,
            objectid=4002,
            values={"_do": 6.3, "bod3_27": 3.2},
        ),
        _make_row(
            station_code="025-LBDJPG",
            station_name="Jalpaiguri Conflict Site",
            state="West Bengal",
            district="Jalpaiguri",
            basin="Brahmaputra",
            sub_basin="Teesta",
            agency="CWC",
            latitude=26.5271,
            longitude=88.7196,
            dt="2026-10-01 08:00:00",
            sample_id=500101,
            objectid=5001,
            values={"_do": 8.4, "ph_gen": 7.5},
        ),
        _make_row(
            station_code="025-LBDJPG",
            station_name="Jalpaiguri Conflict Site",
            state="West Bengal",
            district="Jalpaiguri",
            basin="Brahmaputra",
            sub_basin="Teesta",
            agency="CWC",
            latitude=26.5271,
            longitude=88.7196,
            dt="2026-10-01 08:00:00",
            sample_id=500102,
            objectid=5002,
            values={"_do": 7.9, "ph_gen": 7.1},
        ),
        _make_row(
            station_code="CPCB_1035",
            station_name="Patna Ganga",
            state="Bihar",
            district="Aurangabad",
            basin="Ganga",
            sub_basin="Sone",
            agency="CPCB",
            latitude=25.5941,
            longitude=85.1376,
            dt="2023-08-20 10:30:00",
            sample_id=600101,
            objectid=6001,
            values={"_do": 6.2, "ph_gen": 7.4},
        ),
    ]

    data_df = pd.DataFrame(rows, columns=[*SWQ_METADATA_COLUMNS, *SWQ_ALL_PARAMETERS])
    data_df["sample_collection_id"] = data_df["sample_collection_id"].astype("Int64")
    data_df["objectid"] = data_df["objectid"].astype("int64")
    data_path = base / "swq_data.parquet"
    data_df.to_parquet(data_path, index=False)

    cat_rows = []
    for code, grp in data_df.groupby("station_code", sort=False):
        first = grp.iloc[0]
        measured = sorted(p for p in SWQ_ALL_PARAMETERS if grp[p].notna().any())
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
                "n_samples": int(len(grp)),
                "date_min": grp["datetime"].min().strftime("%Y-%m-%d"),
                "date_max": grp["datetime"].max().strftime("%Y-%m-%d"),
                "n_parameters": len(measured),
                "parameters": ",".join(measured),
            }
        )
    catalog_path = base / "swq_catalog.parquet"
    pd.DataFrame(cat_rows).to_parquet(catalog_path, index=False)

    unit_overrides = {
        "ph_gen": ("pH", None, "Physico-Chemical", "WRIS prints no unit; keep separate from ph_fld."),
        "ec_gen": (
            "Electrical Conductivity (µS/cm) at 25°C)",
            "µS/cm at 25°C",
            "Physico-Chemical",
            "Distinct from sibling ec_fld.",
        ),
        "_do": ("Dissolved Oxygen (mg/L)", "mg/L", "Oxygen & Organics", "Keep separate from do_sat_."),
        "bod3_27": ("BOD3-27 (mg/L)", "mg/L", "Oxygen & Organics", "Keep separate from bod."),
        "fe": (
            "Iron (mg/L)",
            "mg/L",
            "Trace Metals & Metalloids",
            "WRIS labels mg/L; CWC mixes mg/L and µg/L in the same year; values returned unchanged.",
        ),
        "na": ("Sodium (mg/L)", "mg/L", "Major Ions", "Keep separate from na_ (% Sodium)."),
        "na_": ("% Sodium", "%", "Irrigation Indices", "Percent sodium; distinct from na (mg/L)."),
        "_as": (
            "Arsenic (mg/L)",
            "mg/L",
            "Trace Metals & Metalloids",
            "CWC mixes mg/L and µg/L; raw WRIS column name starts with underscore.",
        ),
        "_24d": ("2,4-D", None, "Pesticides & Organics", "Raw WRIS pesticide field."),
        "tds": ("Total Dissolved Solids (mg/L)", "mg/L", "Solids", "Raw lab TDS values."),
        "temp": ("Temperature", None, "Physico-Chemical", "WRIS prints no unit."),
    }
    param_rows = []
    for name in SWQ_ALL_PARAMETERS:
        label, unit, category, note = unit_overrides.get(
            name,
            (name, "mg/L", "Other", f"Raw WRIS parameter {name}."),
        )
        non_null = data_df.loc[data_df[name].notna()]
        param_rows.append(
            {
                "parameter": name,
                "wris_label": label,
                "reported_unit": unit,
                "category": category,
                "n_rows": int(len(non_null)),
                "n_stations": int(non_null["station_code"].nunique()) if len(non_null) else 0,
                "date_min": non_null["datetime"].min().strftime("%Y-%m-%d") if len(non_null) else None,
                "date_max": non_null["datetime"].max().strftime("%Y-%m-%d") if len(non_null) else None,
                "note": note,
            }
        )
    params_path = base / "swq_parameters.parquet"
    pd.DataFrame(param_rows).to_parquet(params_path, index=False)

    return {
        "data": data_path,
        "catalog": catalog_path,
        "parameters": params_path,
        "boundary_dir": boundary_dir,
    }
