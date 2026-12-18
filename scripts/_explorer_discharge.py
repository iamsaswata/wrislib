from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd
from shapely import STRtree
from shapely.geometry import Point

DISCHARGE_ALLOWED_KEYS: tuple[str, ...] = (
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
)

_DEFAULT_BASIN_ALIASES: dict[str, str] = {
    "subernarekha": "Subarnarekha",
    "yamuna basin": "Ganga",
    "yamuna": "Ganga",
}


def _clean_float(val: Any, digits: int = 5) -> float | None:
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
    text = " ".join(str(val).strip().split())
    if not text or text == "-":
        return None
    return text


def _lookup_basin(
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


def _normalize_mode(val: Any) -> str:
    mode_val = _clean_str(val) or "Manual"
    lowered = mode_val.lower()
    if lowered.startswith("tele"):
        return "Telemetric"
    if lowered.startswith("man"):
        return "Manual"
    return mode_val


def build_discharge_json(
    out_dir: Path,
    catalog_path: Path,
    alias_to_canon: dict[str, str] | None = None,
    spatial_bundle: tuple[STRtree, list[tuple[str | None, str | None]], list[Any]] | None = None,
) -> tuple[Path, int]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    alias_map = alias_to_canon if alias_to_canon is not None else _DEFAULT_BASIN_ALIASES

    df = pd.read_parquet(catalog_path)
    if "dataset" in df.columns:
        df = df[df["dataset"] == "discharge"].copy()
    else:
        df = df.copy()

    if len(df) > 0:
        df = df.dropna(subset=["station_code", "latitude", "longitude"])
        df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
        df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
        df = df[df["latitude"].between(6.0, 38.0) & df["longitude"].between(68.0, 98.0)]
        df = df.drop_duplicates(subset=["station_code"], keep="last")

    required_cols = [
        "station_code",
        "station_name",
        "state",
        "district",
        "basin",
        "sub_basin",
        "river",
        "agency",
        "mode",
        "source",
        "latitude",
        "longitude",
    ]
    for col in required_cols:
        if col not in df.columns:
            df[col] = None

    records: list[dict[str, Any]] = []
    if len(df) > 0:
        for (
            code_raw,
            name_raw,
            state_raw,
            dist_raw,
            basin_raw,
            sub_raw,
            river_raw,
            agency_raw,
            mode_raw,
            source_raw,
            lat_raw,
            lon_raw,
        ) in df[required_cols].itertuples(index=False, name=None):
            code = _clean_str(code_raw)
            lat = _clean_float(lat_raw, 5)
            lon = _clean_float(lon_raw, 5)
            if not code or lat is None or lon is None:
                continue
            basin_c = _clean_str(basin_raw)
            basin = alias_map.get(basin_c.lower(), basin_c) if basin_c else None
            sub_basin = _clean_str(sub_raw)
            if not basin:
                sp_basin, sp_sub = _lookup_basin(lat, lon, spatial_bundle)
                basin = sp_basin
                sub_basin = sub_basin or sp_sub
            records.append(
                {
                    "id": code,
                    "name": _clean_str(name_raw) or code,
                    "state": _clean_str(state_raw),
                    "district": _clean_str(dist_raw),
                    "basin": basin,
                    "sub_basin": sub_basin,
                    "river": _clean_str(river_raw),
                    "agency": _clean_str(agency_raw),
                    "mode": _normalize_mode(mode_raw),
                    "source": _clean_str(source_raw),
                    "lat": lat,
                    "lon": lon,
                }
            )

    out_path = out_dir / "discharge.json"
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(records, fh, separators=(",", ":"))
    return out_path, len(records)
