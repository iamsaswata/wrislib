from __future__ import annotations

import gzip
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

MAX_GZIP_BYTES = 250 * 1024

_EXPLORER_BASIN_ALIASES: dict[str, str] = {
    "subernarekha": "Subarnarekha",
    "yamuna basin": "Ganga",
    "yamuna": "Ganga",
}


def _canonical_explorer_basin(val: str | None) -> str | None:
    if val is None:
        return None
    return _EXPLORER_BASIN_ALIASES.get(val.strip().lower(), val)


def _clean_float(val: Any, digits: int = 4) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return round(num, digits)


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    if not isinstance(val, str):
        try:
            if pd.isna(val):
                return None
        except (TypeError, ValueError):
            pass
    text = str(val)
    return text if text != "" else None


def _intern(val: str | None, values: list[str], index_map: dict[str, int]) -> int:
    if val is None:
        return -1
    idx = index_map.get(val)
    if idx is None:
        idx = len(values)
        values.append(val)
        index_map[val] = idx
    return idx


def build_explorer_swq_json(
    swq_catalog: pd.DataFrame,
    swq_data: pd.DataFrame,
    swq_parameters: pd.DataFrame,
    out_path: Path,
    *,
    max_gzip_bytes: int = MAX_GZIP_BYTES,
) -> dict[str, Any]:
    measured_params = swq_parameters[swq_parameters["n_stations"] > 0].sort_values(
        ["n_stations", "parameter"], ascending=[False, True], kind="mergesort"
    )
    param_index: list[dict[str, Any]] = []
    param_to_idx: dict[str, int] = {}
    for idx, row in enumerate(measured_params.itertuples(index=False)):
        pcode = str(row.parameter)
        param_to_idx[pcode] = idx
        clean_label = _clean_str(row.wris_label)
        display_label = clean_label.strip() if clean_label is not None else ""
        param_index.append(
            {
                "id": pcode,
                "label": display_label or pcode,
                "unit": None if pd.isna(row.reported_unit) else str(row.reported_unit),
                "n_stations": int(row.n_stations),
            }
        )

    measured_cols = [entry["id"] for entry in param_index]
    station_param_indices: dict[str, list[int]] = {}
    if len(swq_data) > 0 and measured_cols:
        presence = (
            swq_data[measured_cols]
            .notna()
            .groupby(swq_data["station_code"], sort=False)
            .any()
        )
        col_indices = [param_to_idx[c] for c in presence.columns]
        for code, row_vals in zip(presence.index.tolist(), presence.to_numpy()):
            station_param_indices[str(code)] = [
                col_indices[i] for i, flag in enumerate(row_vals) if bool(flag)
            ]

    dicts: dict[str, list[str]] = {
        "state": [],
        "district": [],
        "basin": [],
        "sub_basin": [],
        "agency": [],
    }
    maps: dict[str, dict[str, int]] = {k: {} for k in dicts}

    cols: dict[str, list[Any]] = {
        "code": [],
        "name": [],
        "lat": [],
        "lon": [],
        "s": [],
        "d": [],
        "b": [],
        "sb": [],
        "a": [],
        "n": [],
        "d0": [],
        "d1": [],
        "p": [],
    }

    sorted_cat = swq_catalog.sort_values(
        ["state", "district", "agency", "station_code"], kind="mergesort"
    )
    for row in sorted_cat.itertuples(index=False):
        code = str(row.station_code)
        lat = _clean_float(row.latitude, 4)
        lon = _clean_float(row.longitude, 4)
        if lat is None or lon is None:
            continue
        cols["code"].append(code)
        cols["name"].append(_clean_str(row.station_name) or code)
        cols["lat"].append(lat)
        cols["lon"].append(lon)
        cols["s"].append(_intern(_clean_str(row.state), dicts["state"], maps["state"]))
        cols["d"].append(_intern(_clean_str(row.district), dicts["district"], maps["district"]))
        cols["b"].append(
            _intern(_canonical_explorer_basin(_clean_str(row.basin)), dicts["basin"], maps["basin"])
        )
        cols["sb"].append(_intern(_clean_str(row.sub_basin), dicts["sub_basin"], maps["sub_basin"]))
        cols["a"].append(_intern(_clean_str(row.agency), dicts["agency"], maps["agency"]))
        cols["n"].append(int(row.n_samples))
        cols["d0"].append(_clean_str(row.date_min))
        cols["d1"].append(_clean_str(row.date_max))
        cols["p"].append(station_param_indices.get(code, []))

    total = len(cols["code"])
    payload = {
        "format": "dict_columnar_swq_v1",
        "count": total,
        "param_index": param_index,
        "dict": dicts,
        "cols": cols,
        "meta": {
            "total_stations": total,
            "states_covered": len(dicts["state"]),
            "basins_covered": len(dicts["basin"]),
            "agencies_covered": len(dicts["agency"]),
            "parameters_measured": len(param_index),
            "parameters_total": int(len(swq_parameters)),
        },
    }
    raw_bytes = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    gz_bytes = gzip.compress(raw_bytes, compresslevel=6)
    if len(gz_bytes) > max_gzip_bytes:
        raise ValueError(
            f"Explorer swq.json gzip size {len(gz_bytes)} bytes exceeds limit {max_gzip_bytes} bytes"
        )
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(raw_bytes)
    return {
        "out_path": str(out_path),
        "count": total,
        "parameters_measured": len(param_index),
        "raw_bytes": len(raw_bytes),
        "gzip_bytes": len(gz_bytes),
        "gzip_kb": round(len(gz_bytes) / 1024.0, 2),
    }


__all__ = [
    "MAX_GZIP_BYTES",
    "build_explorer_swq_json",
]
