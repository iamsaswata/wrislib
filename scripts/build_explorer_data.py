from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import time
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from shapely import STRtree
from shapely.geometry import MultiPolygon, Point, Polygon, mapping, shape
from shapely.ops import unary_union
from shapely.prepared import prep
from shapely.validation import make_valid

try:
    from _explorer_discharge import build_discharge_json
    from _explorer_swq import build_explorer_swq_json
except ImportError:
    from scripts._explorer_discharge import build_discharge_json
    from scripts._explorer_swq import build_explorer_swq_json

_REPO_ROOT: Path = Path(__file__).resolve().parent.parent
_PACKAGE_DATA_DIR: Path = _REPO_ROOT / "wrislib" / "data"
_BASINS_JSON_PATH: Path = _PACKAGE_DATA_DIR / "basins.json"
_CWC_PATH: Path = _PACKAGE_DATA_DIR / "reservoirs_cwc.json"
_FFS_PATH: Path = _PACKAGE_DATA_DIR / "reservoirs_ffs.json"
_DEFAULT_OUT_DIR: Path = _REPO_ROOT / "docs" / "explorer" / "data"

STATE_CODE_NAMES: dict[str, str] = {
    "AN": "Andaman and Nicobar Islands",
    "AP": "Andhra Pradesh",
    "AR": "Arunachal Pradesh",
    "AS": "Assam",
    "BR": "Bihar",
    "CG": "Chhattisgarh",
    "CH": "Chandigarh",
    "DD": "The Dadra and Nagar Haveli and Daman and Diu",
    "DL": "Delhi",
    "DN": "The Dadra and Nagar Haveli and Daman and Diu",
    "GA": "Goa",
    "GJ": "Gujarat",
    "HP": "Himachal Pradesh",
    "HR": "Haryana",
    "JH": "Jharkhand",
    "JK": "Jammu and Kashmir",
    "KA": "Karnataka",
    "KL": "Kerala",
    "LD": "Lakshadweep",
    "LK": "Ladakh",
    "MH": "Maharashtra",
    "ML": "Meghalaya",
    "MN": "Manipur",
    "MP": "Madhya Pradesh",
    "MZ": "Mizoram",
    "NL": "Nagaland",
    "OD": "Odisha",
    "PB": "Punjab",
    "PY": "Puducherry",
    "RJ": "Rajasthan",
    "SK": "Sikkim",
    "TN": "Tamil Nadu",
    "TR": "Tripura",
    "TS": "Telangana",
    "UK": "Uttarakhand",
    "UP": "Uttar Pradesh",
    "WB": "West Bengal",
}

STATE_NAME_ALIASES: dict[str, str] = {
    "andaman & nicobar": "Andaman and Nicobar Islands",
    "andaman & nicobar islands": "Andaman and Nicobar Islands",
    "andaman and nicobar": "Andaman and Nicobar Islands",
    "jammu & kashmir": "Jammu and Kashmir",
    "dadra & nagar haveli": "The Dadra and Nagar Haveli and Daman and Diu",
    "dadra and nagar haveli": "The Dadra and Nagar Haveli and Daman and Diu",
    "daman & diu": "The Dadra and Nagar Haveli and Daman and Diu",
    "daman and diu": "The Dadra and Nagar Haveli and Daman and Diu",
    "dadra and nagar haveli and daman and diu": "The Dadra and Nagar Haveli and Daman and Diu",
    "dadra & nagar haveli and daman & diu": "The Dadra and Nagar Haveli and Daman and Diu",
}


def round_coords(obj: Any, digits: int = 3) -> Any:
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(float(v), digits) for v in obj]
        return [round_coords(item, digits) for item in obj]
    return obj


def clean_float(val: Any, digits: int = 4) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return round(num, digits)


def clean_str(val: Any) -> str | None:
    if val is None:
        return None
    if not isinstance(val, str):
        try:
            if pd.isna(val):
                return None
        except (TypeError, ValueError):
            pass
    text = " ".join(str(val).strip().split())
    if not text or text == "-":
        return None
    return text


def extract_polygonal(geom: Any) -> Any:
    if isinstance(geom, (Polygon, MultiPolygon)):
        return geom
    polys: list[Polygon] = []
    for part in getattr(geom, "geoms", []):
        if isinstance(part, Polygon) and not part.is_empty:
            polys.append(part)
        elif isinstance(part, MultiPolygon):
            polys.extend(p for p in part.geoms if not p.is_empty)
    if not polys:
        return geom
    return unary_union(polys)


def load_basin_maps(
    basins_json_path: Path = _BASINS_JSON_PATH,
) -> tuple[dict[str, str], dict[str, str]]:
    with open(basins_json_path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    wris_to_canon: dict[str, str] = {}
    alias_to_canon: dict[str, str] = {}
    for entry in payload.get("basins", []):
        canon = entry["basin"]
        wris_to_canon[entry["basin_wris"]] = canon
        alias_to_canon[canon.lower()] = canon
        alias_to_canon[entry["basin_wris"].lower()] = canon
        for alias in entry.get("aliases", []):
            alias_to_canon[alias.lower()] = canon
    alias_to_canon["subernarekha"] = "Subarnarekha"
    alias_to_canon["yamuna basin"] = "Ganga"
    alias_to_canon["yamuna"] = "Ganga"
    return wris_to_canon, alias_to_canon


def _build_spatial_index(
    geoms: list[Any],
    meta: list[tuple[str | None, str | None]],
) -> tuple[STRtree, list[tuple[str | None, str | None]], list[Any]] | None:
    if not geoms:
        return None
    return STRtree(geoms), meta, [prep(g) for g in geoms]


def build_basins_geojson(
    out_dir: Path,
    wris_to_canon: dict[str, str],
    subbasins_geojson: Path | None = None,
) -> tuple[Path | None, int, tuple[STRtree, list[tuple[str | None, str | None]], list[Any]] | None]:
    out_path = out_dir / "basins.geojson"
    if subbasins_geojson is None:
        if not out_path.exists():
            return None, 0, None
        with open(out_path, "r", encoding="utf-8") as fh:
            existing = json.load(fh)
        geoms: list[Any] = []
        meta: list[tuple[str | None, str | None]] = []
        for feat in existing.get("features", []):
            props = feat.get("properties") or {}
            basin = clean_str(props.get("basin"))
            geom = shape(feat["geometry"])
            if not geom.is_valid:
                geom = extract_polygonal(make_valid(geom))
            geoms.append(geom)
            meta.append((basin, None))
        return out_path, len(existing.get("features", [])), _build_spatial_index(geoms, meta)

    with open(subbasins_geojson, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    grouped: dict[str, list[Any]] = defaultdict(list)
    sub_geoms: list[Any] = []
    sub_meta: list[tuple[str | None, str | None]] = []
    for feat in raw.get("features", []):
        props = feat.get("properties") or {}
        ba_name = clean_str(props.get("ba_name")) or clean_str(props.get("basin"))
        if not ba_name:
            continue
        basin = wris_to_canon.get(ba_name, ba_name)
        sub_basin = clean_str(props.get("sub_basin")) or basin
        geom = shape(feat["geometry"])
        if not geom.is_valid:
            geom = extract_polygonal(make_valid(geom))
        grouped[basin].append(geom)
        sub_geoms.append(geom)
        sub_meta.append((basin, sub_basin))

    out_features: list[dict[str, Any]] = []
    for fid, basin in enumerate(sorted(grouped.keys()), start=1):
        merged = extract_polygonal(
            unary_union([g.buffer(0.002) for g in grouped[basin]]).buffer(-0.002)
        )
        if merged.is_empty:
            merged = extract_polygonal(unary_union(grouped[basin]))
        simplified = extract_polygonal(merged.simplify(0.03, preserve_topology=True))
        if simplified.is_empty:
            simplified = merged
        geom_dict = mapping(simplified)
        if "coordinates" in geom_dict:
            geom_dict["coordinates"] = round_coords(geom_dict["coordinates"], 3)
        out_features.append(
            {
                "type": "Feature",
                "id": fid,
                "properties": {"basin": basin},
                "geometry": geom_dict,
            }
        )

    fc = {"type": "FeatureCollection", "features": out_features}
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(fc, fh, separators=(",", ":"))
    return out_path, len(out_features), _build_spatial_index(sub_geoms, sub_meta)


def build_states_and_outline(
    out_dir: Path,
    states_geojson: Path | None = None,
) -> tuple[Path | None, int, Path | None]:
    states_path = out_dir / "states.geojson"
    outline_path = out_dir / "india_outline.geojson"

    if states_geojson is None:
        if states_path.exists() and outline_path.exists():
            with open(states_path, "r", encoding="utf-8") as fh:
                existing = json.load(fh)
            return states_path, len(existing.get("features", [])), outline_path
        if not states_path.exists():
            return None, 0, outline_path if outline_path.exists() else None
        source_path = states_path
    else:
        source_path = states_geojson

    with open(source_path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)

    grouped: dict[str, list[tuple[str | None, Any, dict[str, Any], bool]]] = defaultdict(list)
    for feat in raw.get("features", []):
        props = feat.get("properties") or {}
        raw_state = clean_str(props.get("state"))
        raw_code = clean_str(props.get("code"))
        if not raw_state:
            continue
        if raw_state in STATE_CODE_NAMES:
            code = raw_code or raw_state
            state_name = STATE_CODE_NAMES[raw_state]
            needs_simplify = raw_code is None
        else:
            alias = STATE_NAME_ALIASES.get(raw_state.lower())
            if alias is not None:
                state_name = alias
            elif raw_code and raw_code in STATE_CODE_NAMES:
                state_name = STATE_CODE_NAMES[raw_code]
            else:
                state_name = raw_state
            code = raw_code
            needs_simplify = False

        geom = shape(feat["geometry"])
        if not geom.is_valid:
            geom = extract_polygonal(make_valid(geom))

        grouped[state_name].append((code, geom, feat["geometry"], needs_simplify))

    out_features: list[dict[str, Any]] = []
    state_geoms: list[Any] = []
    for fid, state_name in enumerate(sorted(grouped.keys()), start=1):
        items = grouped[state_name]
        codes = [c for c, _, _, _ in items if c]
        if len(items) > 1:
            code = "DN" if "DN" in codes else (codes[0] if codes else None)
            merged = extract_polygonal(unary_union([item_geom for _, item_geom, _, _ in items]))
            if any(flag for _, _, _, flag in items):
                simplified = extract_polygonal(merged.simplify(0.03, preserve_topology=True))
                if not simplified.is_empty:
                    merged = simplified
            geom = merged
            geom_dict = mapping(geom)
            if "coordinates" in geom_dict:
                geom_dict["coordinates"] = round_coords(geom_dict["coordinates"], 3)
        else:
            code, geom, raw_geom_dict, needs_simplify = items[0]
            if needs_simplify:
                simplified = extract_polygonal(geom.simplify(0.03, preserve_topology=True))
                if not simplified.is_empty:
                    geom = simplified
                geom_dict = mapping(geom)
                if "coordinates" in geom_dict:
                    geom_dict["coordinates"] = round_coords(geom_dict["coordinates"], 3)
            else:
                geom_dict = raw_geom_dict

        state_geoms.append(geom)
        out_features.append(
            {
                "type": "Feature",
                "id": fid,
                "properties": {"state": state_name, "code": code},
                "geometry": geom_dict,
            }
        )

    with open(states_path, "w", encoding="utf-8") as fh:
        json.dump(
            {"type": "FeatureCollection", "features": out_features},
            fh,
            separators=(",", ":"),
        )

    if state_geoms:
        dissolved = extract_polygonal(
            unary_union([g.buffer(0.01) for g in state_geoms]).buffer(-0.01)
        )
        if dissolved.is_empty:
            dissolved = extract_polygonal(unary_union(state_geoms))
        outline_simp = extract_polygonal(dissolved.simplify(0.03, preserve_topology=True))
        if outline_simp.is_empty:
            outline_simp = dissolved
        outline_dict = mapping(outline_simp)
        if "coordinates" in outline_dict:
            outline_dict["coordinates"] = round_coords(outline_dict["coordinates"], 3)
        outline_fc = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "id": 1,
                    "properties": {"name": "India"},
                    "geometry": outline_dict,
                }
            ],
        }
    else:
        outline_fc = {"type": "FeatureCollection", "features": []}

    with open(outline_path, "w", encoding="utf-8") as fh:
        json.dump(outline_fc, fh, separators=(",", ":"))
    return states_path, len(out_features), outline_path


def lookup_basin(
    lat: float,
    lon: float,
    spatial_bundle: tuple[STRtree, list[tuple[str | None, str | None]], list[Any]] | None,
) -> tuple[str | None, str | None]:
    if spatial_bundle is None:
        return None, None
    tree, sub_meta, sub_preps = spatial_bundle
    pt = Point(lon, lat)
    for idx in tree.query(pt):
        if sub_preps[idx].covers(pt):
            return sub_meta[idx]
    return None, None


def build_reservoir_json(
    out_dir: Path,
    alias_to_canon: dict[str, str],
    cwc_path: Path = _CWC_PATH,
) -> tuple[Path, int]:
    with open(cwc_path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    records: list[dict[str, Any]] = []
    for item in raw.get("reservoirs", []):
        lat = clean_float(item.get("latitude"), 5)
        lon = clean_float(item.get("longitude"), 5)
        if lat is None or lon is None:
            continue
        basin_raw = clean_str(item.get("basin"))
        basin = alias_to_canon.get(basin_raw.lower(), basin_raw) if basin_raw else None
        has_wris = bool(item.get("wris_min_date"))
        records.append(
            {
                "id": clean_str(item.get("reservoir_id")),
                "name": clean_str(item.get("name")),
                "state": clean_str(item.get("state")),
                "district": clean_str(item.get("district")),
                "basin": basin,
                "sub_basin": clean_str(item.get("sub_basin")),
                "lat": lat,
                "lon": lon,
                "frl_m": clean_float(item.get("frl_m"), 2),
                "live_cap_bcm": clean_float(item.get("live_cap_bcm"), 3),
                "has_wris_history": has_wris,
                "wris_min_date": clean_str(item.get("wris_min_date")),
                "wris_max_date": clean_str(item.get("wris_max_date")),
                "ffs_station_code": clean_str(item.get("ffs_station_code")),
            }
        )
    out_path = out_dir / "reservoir.json"
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(records, fh, separators=(",", ":"))
    return out_path, len(records)


def build_reservoir_operations_json(
    out_dir: Path,
    alias_to_canon: dict[str, str],
    spatial_bundle: tuple[STRtree, list[tuple[str | None, str | None]], list[Any]] | None,
    ffs_path: Path = _FFS_PATH,
) -> tuple[Path, int]:
    with open(ffs_path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    valid_basins = set(alias_to_canon.values())
    records: list[dict[str, Any]] = []
    for item in raw.get("stations", []):
        lat = clean_float(item.get("latitude"), 5)
        lon = clean_float(item.get("longitude"), 5)
        if lat is None or lon is None:
            continue
        basin_raw = clean_str(item.get("basin"))
        basin = alias_to_canon.get(basin_raw.lower(), basin_raw) if basin_raw else None
        if not basin or basin not in valid_basins:
            sp_basin, _ = lookup_basin(lat, lon, spatial_bundle)
            if sp_basin:
                basin = sp_basin
        records.append(
            {
                "id": clean_str(item.get("station_code")),
                "reservoir_id": clean_str(item.get("reservoir_id")),
                "name": clean_str(item.get("name")),
                "state": clean_str(item.get("state")),
                "district": clean_str(item.get("district")),
                "basin": basin,
                "river": clean_str(item.get("river")),
                "lat": lat,
                "lon": lon,
                "frl_m": clean_float(item.get("frl_m"), 2),
                "mwl_m": clean_float(item.get("mwl_m"), 2),
            }
        )
    out_path = out_dir / "reservoir_operations.json"
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(records, fh, separators=(",", ":"))
    return out_path, len(records)


def intern_value(val: str | None, values_list: list[str], index_map: dict[str, int]) -> int:
    if val is None:
        return -1
    idx = index_map.get(val)
    if idx is None:
        idx = len(values_list)
        values_list.append(val)
        index_map[val] = idx
    return idx


def build_groundwater_json(
    out_dir: Path,
    catalog_path: Path,
    alias_to_canon: dict[str, str],
    spatial_bundle: tuple[STRtree, list[tuple[str | None, str | None]], list[Any]] | None,
    boundaries_stations_path: Path | None = None,
) -> tuple[Path, int, int, int, float]:
    df = pd.read_parquet(catalog_path)
    if "dataset" in df.columns:
        df = df[df["dataset"] == "groundwater"].copy()
    else:
        df = df.copy()

    boundary_cols = ("state", "district", "basin", "sub_basin")
    missing_boundary_cols = [col for col in boundary_cols if col not in df.columns]
    if boundaries_stations_path is not None:
        if "station_code" not in df.columns:
            raise ValueError(
                f"Groundwater catalog {catalog_path} is missing required column 'station_code' "
                "needed to join --boundaries-stations."
            )
        bnd = pd.read_parquet(boundaries_stations_path)
        missing_bnd = [
            col for col in ("station_code", *boundary_cols) if col not in bnd.columns
        ]
        if missing_bnd:
            raise ValueError(
                f"Boundaries stations file {boundaries_stations_path} is missing required "
                f"column(s): {missing_bnd}."
            )
        bnd_dedup = (
            bnd[["station_code", *boundary_cols]]
            .dropna(subset=["station_code"])
            .drop_duplicates(subset=["station_code"], keep="first")
        )
        drop_cols = [col for col in boundary_cols if col in df.columns]
        if drop_cols:
            df = df.drop(columns=drop_cols)
        df = df.merge(bnd_dedup, on="station_code", how="left")
    elif missing_boundary_cols:
        raise ValueError(
            f"Groundwater catalog {catalog_path} is missing boundary column(s) "
            f"{missing_boundary_cols}; pass --boundaries-stations to join them by station_code."
        )

    if len(df) > 0:
        df = df.dropna(subset=["station_code", "latitude", "longitude"])
        df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
        df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
        df = df[df["latitude"].between(6.0, 38.0) & df["longitude"].between(68.0, 98.0)]
        df = df.drop_duplicates(subset=["station_code"], keep="last")

    dicts: dict[str, list[str]] = {
        "state": [],
        "district": [],
        "basin": [],
        "sub_basin": [],
        "agency": [],
        "mode": ["Manual", "Telemetric"],
        "well_type": [],
        "aquifer": [],
    }
    maps: dict[str, dict[str, int]] = {
        k: {v: i for i, v in enumerate(vals)} for k, vals in dicts.items()
    }

    cols: dict[str, list[Any]] = {
        "code": [],
        "name": [],
        "lat": [],
        "lon": [],
        "depth": [],
        "s": [],
        "d": [],
        "b": [],
        "sb": [],
        "a": [],
        "m": [],
        "wt": [],
        "aq": [],
    }

    required_cols = [
        "station_code",
        "station_name",
        "latitude",
        "longitude",
        "well_depth_m",
        "state",
        "district",
        "basin",
        "sub_basin",
        "agency",
        "mode",
        "well_type",
        "aquifer_type",
    ]
    for col in required_cols:
        if col not in df.columns:
            df[col] = None

    if len(df) > 0:
        records_iter = df[required_cols].itertuples(index=False, name=None)
        for (
            code_raw,
            name_raw,
            lat_raw,
            lon_raw,
            depth_raw,
            state_raw,
            dist_raw,
            basin_raw,
            sub_raw,
            agency_raw,
            mode_raw,
            wt_raw,
            aq_raw,
        ) in records_iter:
            code = clean_str(code_raw)
            lat = clean_float(lat_raw, 4)
            lon = clean_float(lon_raw, 4)
            if not code or lat is None or lon is None:
                continue
            basin_c = clean_str(basin_raw)
            basin = alias_to_canon.get(basin_c.lower(), basin_c) if basin_c else None
            sub_basin = clean_str(sub_raw)
            if not basin:
                sp_basin, sp_sub = lookup_basin(lat, lon, spatial_bundle)
                basin = sp_basin
                sub_basin = sub_basin or sp_sub
            mode_val = clean_str(mode_raw) or "Manual"
            if mode_val.lower().startswith("tele"):
                mode_val = "Telemetric"
            elif mode_val.lower().startswith("man"):
                mode_val = "Manual"
            cols["code"].append(code)
            cols["name"].append(clean_str(name_raw) or code)
            cols["lat"].append(lat)
            cols["lon"].append(lon)
            cols["depth"].append(clean_float(depth_raw, 1))
            cols["s"].append(intern_value(clean_str(state_raw), dicts["state"], maps["state"]))
            cols["d"].append(intern_value(clean_str(dist_raw), dicts["district"], maps["district"]))
            cols["b"].append(intern_value(basin, dicts["basin"], maps["basin"]))
            cols["sb"].append(intern_value(sub_basin, dicts["sub_basin"], maps["sub_basin"]))
            cols["a"].append(
                intern_value(clean_str(agency_raw), dicts["agency"], maps["agency"])
            )
            cols["m"].append(intern_value(mode_val, dicts["mode"], maps["mode"]))
            cols["wt"].append(intern_value(clean_str(wt_raw), dicts["well_type"], maps["well_type"]))
            cols["aq"].append(intern_value(clean_str(aq_raw), dicts["aquifer"], maps["aquifer"]))

    total = len(cols["code"])
    payload = {
        "format": "dict_columnar_v1",
        "count": total,
        "dict": dicts,
        "cols": cols,
        "meta": {
            "total_stations": total,
            "states_covered": len(dicts["state"]),
            "agencies_covered": len(dicts["agency"]),
        },
    }
    raw_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    out_path = out_dir / "groundwater.json"
    with open(out_path, "wb") as fh:
        fh.write(raw_bytes)
    gz_kb = len(gzip.compress(raw_bytes, compresslevel=6)) / 1024.0
    return out_path, total, len(dicts["state"]), len(dicts["agency"]), gz_kb


def build_manifest(
    out_dir: Path,
    counts: dict[str, int],
) -> Path:
    manifest = {
        "version": 1,
        "india_outline_file": "data/india_outline.geojson",
        "basins_file": "data/basins.geojson",
        "states_file": "data/states.geojson",
        "datasets": [
            {
                "id": "discharge",
                "label": "River Discharge",
                "short_label": "River Discharge",
                "unit_singular": "gauge",
                "unit_plural": "gauges",
                "data_file": "data/discharge.json",
                "count": counts.get("discharge", 0),
                "accent": "#2563eb",
                "id_field": "id",
                "python_fn": "wris.discharge",
                "id_kwarg": "station",
                "default_start": 2024,
                "default_end": 2025,
                "categoryField": "mode",
                "categoryLabel": "Mode",
                "marker_radius": 4.6,
                "categories": [
                    {"value": "Manual", "label": "Manual", "color": "#2563eb"},
                    {"value": "Telemetric", "label": "Telemetric", "color": "#ea580c"},
                ],
                "detail_fields": [
                    {"key": "state", "label": "State"},
                    {"key": "district", "label": "District"},
                    {"key": "basin", "label": "Basin"},
                    {"key": "sub_basin", "label": "Sub-basin"},
                    {"key": "river", "label": "River"},
                    {"key": "agency", "label": "Agency"},
                    {"key": "mode", "label": "Mode"},
                    {"key": "source", "label": "Source"},
                ],
            },
            {
                "id": "groundwater",
                "label": "Groundwater",
                "short_label": "Groundwater",
                "unit_singular": "well",
                "unit_plural": "wells",
                "data_file": "data/groundwater.json",
                "count": counts["groundwater"],
                "accent": "#0d9488",
                "id_field": "id",
                "python_fn": "wris.groundwater",
                "id_kwarg": "station",
                "default_start": 2023,
                "default_end": 2023,
                "categoryField": "mode",
                "categoryLabel": "Mode",
                "marker_radius": 4.0,
                "categories": [
                    {"value": "Manual", "label": "Manual", "color": "#0d9488"},
                    {"value": "Telemetric", "label": "Telemetric", "color": "#ea580c"},
                ],
                "detail_fields": [
                    {"key": "state", "label": "State"},
                    {"key": "district", "label": "District"},
                    {"key": "basin", "label": "Basin"},
                    {"key": "sub_basin", "label": "Sub-basin"},
                    {"key": "agency", "label": "Agency"},
                    {"key": "mode", "label": "Mode"},
                    {"key": "well_type", "label": "Well Type"},
                    {"key": "well_depth_m", "label": "Well Depth", "suffix": " m"},
                    {"key": "aquifer_type", "label": "Aquifer"},
                ],
            },
            {
                "id": "swq",
                "label": "Surface Water Quality",
                "short_label": "Surface WQ",
                "unit_singular": "station",
                "unit_plural": "stations",
                "data_file": "data/swq.json",
                "count": counts.get("swq", 0),
                "accent": "#059669",
                "id_field": "id",
                "python_fn": "wris.swq",
                "id_kwarg": "station",
                "default_start": 2020,
                "default_end": 2025,
                "cluster": False,
                "has_parameter_filter": True,
                "categoryField": None,
                "categoryLabel": None,
                "marker_radius": 4.2,
                "categories": [],
                "detail_fields": [
                    {"key": "state", "label": "State"},
                    {"key": "district", "label": "District"},
                    {"key": "basin", "label": "Basin"},
                    {"key": "sub_basin", "label": "Sub-basin"},
                    {"key": "agency", "label": "Agency"},
                    {"key": "n_samples", "label": "Samples"},
                    {"key": "date_range", "label": "Record"},
                    {"key": "parameters_count", "label": "Parameters"},
                ],
            },
            {
                "id": "gwq",
                "label": "Groundwater Quality",
                "short_label": "Groundwater WQ",
                "unit_singular": "well",
                "unit_plural": "wells",
                "data_file": "data/gwq.json",
                "count": counts.get("gwq", 0),
                "accent": "#0d9488",
                "id_field": "id",
                "python_fn": "wris.gwq",
                "id_kwarg": "station",
                "default_start": 2020,
                "default_end": 2025,
                "cluster": True,
                "has_parameter_filter": True,
                "categoryField": None,
                "categoryLabel": None,
                "marker_radius": 4.0,
                "categories": [],
                "detail_fields": [
                    {"key": "state", "label": "State"},
                    {"key": "district", "label": "District"},
                    {"key": "basin", "label": "Basin"},
                    {"key": "sub_basin", "label": "Sub-basin"},
                    {"key": "agency", "label": "Agency"},
                    {"key": "well_type", "label": "Well Type"},
                    {"key": "well_depth_m", "label": "Well Depth", "suffix": " m"},
                    {"key": "aquifer_type", "label": "Aquifer"},
                    {"key": "n_samples", "label": "Samples"},
                    {"key": "date_range", "label": "Record"},
                    {"key": "parameters_count", "label": "Parameters"},
                ],
            },
            {
                "id": "reservoir",
                "label": "Reservoir Storage",
                "short_label": "Reservoir Storage",
                "unit_singular": "dam",
                "unit_plural": "dams",
                "data_file": "data/reservoir.json",
                "count": counts["reservoir"],
                "accent": "#0284c7",
                "id_field": "id",
                "python_fn": "wris.reservoir",
                "id_kwarg": None,
                "default_start": 2020,
                "default_end": 2025,
                "categoryField": "has_wris_history",
                "categoryLabel": "Record Length",
                "marker_radius": 5.2,
                "categories": [
                    {"value": True, "label": "Long-term (1991–present)", "color": "#0284c7"},
                    {"value": False, "label": "Recent (2024–present)", "color": "#d97706"},
                ],
                "detail_fields": [
                    {"key": "state", "label": "State"},
                    {"key": "district", "label": "District"},
                    {"key": "basin", "label": "Basin"},
                    {"key": "sub_basin", "label": "Sub-basin"},
                    {"key": "frl_m", "label": "FRL", "suffix": " m"},
                    {"key": "live_cap_bcm", "label": "Live Capacity", "suffix": " BCM"},
                    {"key": "wris_min_date", "label": "History From"},
                    {"key": "wris_max_date", "label": "Latest Record"},
                ],
            },
            {
                "id": "reservoir_operations",
                "label": "Reservoir Operations",
                "short_label": "Reservoir Operations",
                "unit_singular": "dam",
                "unit_plural": "dams",
                "data_file": "data/reservoir_operations.json",
                "count": counts["reservoir_operations"],
                "accent": "#ea580c",
                "id_field": "id",
                "python_fn": "wris.reservoir_operations",
                "id_kwarg": "station_code",
                "default_start": 2024,
                "default_end": 2025,
                "categoryField": None,
                "categoryLabel": None,
                "marker_radius": 5.0,
                "categories": [],
                "detail_fields": [
                    {"key": "state", "label": "State"},
                    {"key": "district", "label": "District"},
                    {"key": "basin", "label": "Basin"},
                    {"key": "river", "label": "River"},
                    {"key": "frl_m", "label": "FRL", "suffix": " m"},
                    {"key": "mwl_m", "label": "MWL", "suffix": " m"},
                ],
            },
        ],
    }
    out_path = out_dir / "manifest.json"
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    return out_path


def build_explorer_data(
    *,
    out_dir: Path = _DEFAULT_OUT_DIR,
    catalog: Path | None = None,
    discharge_catalog: Path | None = None,
    swq_catalog: Path | None = None,
    swq_data: Path | None = None,
    swq_parameters: Path | None = None,
    gwq_json: Path | None = None,
    boundaries_stations: Path | None = None,
    subbasins_geojson: Path | None = None,
    states_geojson: Path | None = None,
    basins_json_path: Path = _BASINS_JSON_PATH,
    cwc_path: Path = _CWC_PATH,
    ffs_path: Path = _FFS_PATH,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wris_to_canon, alias_to_canon = load_basin_maps(basins_json_path)
    basins_path, basin_count, spatial_bundle = build_basins_geojson(
        out_dir, wris_to_canon, subbasins_geojson
    )
    states_path, state_count, outline_path = build_states_and_outline(
        out_dir, states_geojson
    )
    res_path, res_count = build_reservoir_json(out_dir, alias_to_canon, cwc_path)
    ops_path, ops_count = build_reservoir_operations_json(
        out_dir, alias_to_canon, spatial_bundle, ffs_path
    )

    gw_path: Path | None = None
    gw_total = 0
    gw_states = 0
    gw_agencies = 0
    gw_gz_kb = 0.0
    if catalog is not None:
        gw_path, gw_total, gw_states, gw_agencies, gw_gz_kb = build_groundwater_json(
            out_dir,
            Path(catalog),
            alias_to_canon,
            spatial_bundle,
            boundaries_stations_path=(
                Path(boundaries_stations) if boundaries_stations is not None else None
            ),
        )
    else:
        existing_gw = out_dir / "groundwater.json"
        if existing_gw.exists():
            gw_path = existing_gw
            with open(existing_gw, "r", encoding="utf-8") as fh:
                existing_payload = json.load(fh)
            gw_total = int(existing_payload.get("count", 0))
            meta = existing_payload.get("meta") or {}
            gw_states = int(meta.get("states_covered", 0))
            gw_agencies = int(meta.get("agencies_covered", 0))

    discharge_path: Path | None = None
    discharge_count = 0
    if discharge_catalog is not None:
        discharge_path, discharge_count = build_discharge_json(
            out_dir,
            Path(discharge_catalog),
            alias_to_canon=alias_to_canon,
            spatial_bundle=spatial_bundle,
        )
    else:
        existing_discharge = out_dir / "discharge.json"
        if existing_discharge.exists():
            discharge_path = existing_discharge
            with open(existing_discharge, "r", encoding="utf-8") as fh:
                existing_records = json.load(fh)
            discharge_count = len(existing_records) if isinstance(existing_records, list) else 0

    swq_path: Path | None = None
    swq_count = 0
    swq_gz_kb = 0.0
    swq_inputs = (swq_catalog, swq_data, swq_parameters)
    if any(p is not None for p in swq_inputs):
        if not all(p is not None for p in swq_inputs):
            raise ValueError(
                "--swq-catalog, --swq-data, and --swq-parameters must be provided together"
            )
        assert swq_catalog is not None and swq_data is not None and swq_parameters is not None
        swq_info = build_explorer_swq_json(
            pd.read_parquet(Path(swq_catalog)),
            pd.read_parquet(Path(swq_data)),
            pd.read_parquet(Path(swq_parameters)),
            out_dir / "swq.json",
        )
        swq_path = Path(swq_info["out_path"])
        swq_count = int(swq_info["count"])
        swq_gz_kb = float(swq_info["gzip_kb"])
    else:
        existing_swq = out_dir / "swq.json"
        if existing_swq.exists():
            swq_path = existing_swq
            with open(existing_swq, "r", encoding="utf-8") as fh:
                existing_swq_payload = json.load(fh)
            swq_count = int(existing_swq_payload.get("count", 0))

    gwq_path: Path | None = None
    gwq_count = 0
    if gwq_json is not None:
        gwq_path = out_dir / "gwq.json"
        gwq_path.write_bytes(Path(gwq_json).read_bytes())
    else:
        existing_gwq = out_dir / "gwq.json"
        if existing_gwq.exists():
            gwq_path = existing_gwq
    if gwq_path is not None and gwq_path.exists():
        with open(gwq_path, "r", encoding="utf-8") as fh:
            gwq_count = int(json.load(fh).get("count", 0))

    manifest_path = build_manifest(
        out_dir,
        {
            "reservoir": res_count,
            "reservoir_operations": ops_count,
            "groundwater": gw_total,
            "discharge": discharge_count,
            "swq": swq_count,
            "gwq": gwq_count,
        },
    )
    elapsed = time.perf_counter() - t0
    return {
        "out_dir": out_dir,
        "files": {
            "india_outline.geojson": outline_path,
            "basins.geojson": basins_path,
            "states.geojson": states_path,
            "reservoir.json": res_path,
            "reservoir_operations.json": ops_path,
            "groundwater.json": gw_path,
            "discharge.json": discharge_path,
            "swq.json": swq_path,
            "gwq.json": gwq_path,
            "manifest.json": manifest_path,
        },
        "counts": {
            "outline": 1 if outline_path and outline_path.exists() else 0,
            "basins": basin_count,
            "states": state_count,
            "reservoir": res_count,
            "reservoir_operations": ops_count,
            "groundwater": gw_total,
            "groundwater_states": gw_states,
            "groundwater_agencies": gw_agencies,
            "discharge": discharge_count,
            "swq": swq_count,
            "gwq": gwq_count,
        },
        "groundwater_gzip_kb": gw_gz_kb,
        "swq_gzip_kb": swq_gz_kb,
        "elapsed_s": elapsed,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="build_explorer_data",
        description="Build static GeoJSON and JSON assets for the wrislib Explorer.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=_DEFAULT_OUT_DIR,
        help="Output directory for Explorer data assets.",
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=None,
        help="Path to groundwater_catalog.parquet for generating groundwater.json.",
    )
    parser.add_argument(
        "--discharge-catalog",
        type=Path,
        default=None,
        help="Path to discharge_catalog.parquet for generating discharge.json.",
    )
    parser.add_argument(
        "--swq-catalog",
        type=Path,
        default=None,
        help="Path to swq_catalog.parquet for generating swq.json.",
    )
    parser.add_argument(
        "--swq-data",
        type=Path,
        default=None,
        help="Path to swq_data.parquet for generating swq.json.",
    )
    parser.add_argument(
        "--swq-parameters",
        type=Path,
        default=None,
        help="Path to swq_parameters.parquet for generating swq.json.",
    )
    parser.add_argument(
        "--gwq-json",
        type=Path,
        default=None,
        help="Path to prebuilt gwq.json to include in Explorer assets.",
    )
    parser.add_argument(
        "--boundaries-stations",
        type=Path,
        default=None,
        help="Path to boundaries_<version>_stations.parquet for joining station boundaries.",
    )
    parser.add_argument(
        "--subbasins-geojson",
        type=Path,
        default=None,
        help="Path to WRIS subbasins_wrp.geojson for building basins.geojson.",
    )
    parser.add_argument(
        "--states-geojson",
        type=Path,
        default=None,
        help="Path to SOI states.geojson for building states.geojson and india_outline.geojson.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    summary = build_explorer_data(
        out_dir=args.out_dir,
        catalog=args.catalog,
        discharge_catalog=args.discharge_catalog,
        swq_catalog=args.swq_catalog,
        swq_data=args.swq_data,
        swq_parameters=args.swq_parameters,
        gwq_json=args.gwq_json,
        boundaries_stations=args.boundaries_stations,
        subbasins_geojson=args.subbasins_geojson,
        states_geojson=args.states_geojson,
    )
    for label, path in summary["files"].items():
        if path is not None and path.exists():
            size_kb = os.path.getsize(path) / 1024.0
            print(f"{label:28s} {size_kb:8.1f} KB")
    counts = summary["counts"]
    print(
        f"Counts: outline={counts['outline']}, basins={counts['basins']}, "
        f"states={counts['states']}, reservoir={counts['reservoir']}, "
        f"reservoir_operations={counts['reservoir_operations']}, "
        f"groundwater={counts['groundwater']} "
        f"(states={counts['groundwater_states']}, agencies={counts['groundwater_agencies']}, "
        f"gzip={summary['groundwater_gzip_kb']:.1f} KB), "
        f"discharge={counts['discharge']}, swq={counts['swq']}, "
        f"gwq={counts['gwq']} in {summary['elapsed_s']:.2f}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
