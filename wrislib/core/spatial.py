from __future__ import annotations

import functools
import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

EARTH_RADIUS_KM: float = 6371.0088
INDIA_LAT_BOUNDS: tuple[float, float] = (6.0, 38.0)
INDIA_LON_BOUNDS: tuple[float, float] = (68.0, 98.0)

_DEFAULT_COORD_OVERRIDES_PATH: Path = (
    Path(__file__).resolve().parent.parent / "data" / "coord_overrides.json"
)
_STATE_PUNCT_RE = re.compile(r"[.,\-/'()]")
_STATE_SPACE_RE = re.compile(r"\s+")

STATE_BBOXES: dict[str, tuple[float, float, float, float]] = {
    "Andaman & Nicobar": (6.506, 13.925, 91.965, 94.526),
    "Andhra Pradesh": (12.374, 19.416, 76.515, 85.016),
    "Arunachal Pradesh": (26.406, 29.716, 91.316, 97.663),
    "Assam": (23.886, 28.21, 89.449, 96.268),
    "Bihar": (24.036, 27.771, 83.07, 88.544),
    "Chandigarh": (30.416, 31.045, 76.455, 77.087),
    "Chhattisgarh": (17.541, 24.347, 79.994, 84.631),
    "Dadra & Nagar Haveli": (19.8, 20.608, 72.662, 73.468),
    "Daman & Diu": (20.118, 21.021, 70.621, 73.147),
    "Delhi": (28.16, 29.12, 76.592, 77.597),
    "Goa": (14.662, 16.034, 73.43, 74.586),
    "Gujarat": (19.872, 24.962, 67.934, 74.726),
    "Haryana": (27.404, 31.179, 74.223, 77.855),
    "Himachal Pradesh": (30.127, 33.504, 75.345, 79.259),
    "Jammu & Kashmir": (32.028, 35.38, 73.146, 77.029),
    "Jharkhand": (21.721, 25.583, 83.079, 88.213),
    "Karnataka": (11.347, 18.723, 73.804, 78.83),
    "Kerala": (8.043, 13.039, 74.614, 77.662),
    "Ladakh": (32.086, 37.314, 72.267, 80.595),
    "Lakshadweep": (8.02, 12.653, 71.481, 74.351),
    "Madhya Pradesh": (20.823, 27.113, 73.783, 83.063),
    "Maharashtra": (15.356, 22.272, 72.396, 81.145),
    "Manipur": (23.583, 25.938, 92.722, 94.994),
    "Meghalaya": (24.778, 26.366, 89.581, 93.052),
    "Mizoram": (21.69, 24.763, 92.007, 93.687),
    "Nagaland": (24.952, 27.285, 93.077, 95.491),
    "Odisha": (17.565, 22.818, 81.142, 87.735),
    "Puducherry": (10.577, 16.987, 75.277, 82.564),
    "Punjab": (29.292, 32.753, 73.63, 77.189),
    "Rajasthan": (22.809, 30.448, 69.234, 78.522),
    "Sikkim": (26.829, 28.379, 87.762, 89.169),
    "Tamil Nadu": (7.828, 13.815, 75.983, 80.604),
    "Telangana": (15.586, 20.164, 76.986, 81.573),
    "Tripura": (22.688, 24.781, 90.904, 92.582),
    "Uttar Pradesh": (23.621, 30.65, 76.834, 84.885),
    "Uttarakhand": (28.473, 31.712, 77.322, 81.297),
    "West Bengal": (21.292, 27.47, 85.57, 90.133),
}

_STATE_BBOX_ALIASES: dict[str, str] = {
    "andaman and nicobar": "Andaman & Nicobar",
    "andaman and nicobar islands": "Andaman & Nicobar",
    "andaman nicobar": "Andaman & Nicobar",
    "jammu and kashmir": "Jammu & Kashmir",
    "jammu kashmir": "Jammu & Kashmir",
    "j and k": "Jammu & Kashmir",
    "dadra and nagar haveli": "Dadra & Nagar Haveli",
    "dadra nagar haveli": "Dadra & Nagar Haveli",
    "dadra and nagar haveli and daman and diu": "Dadra & Nagar Haveli",
    "daman and diu": "Daman & Diu",
    "orissa": "Odisha",
    "pondicherry": "Puducherry",
    "nct of delhi": "Delhi",
    "new delhi": "Delhi",
    "uttaranchal": "Uttarakhand",
    "chattisgarh": "Chhattisgarh",
}


def _normalize_state_key(text: str) -> str:
    lowered = text.lower().replace("&", " and ")
    depunct = _STATE_PUNCT_RE.sub(" ", lowered)
    return _STATE_SPACE_RE.sub(" ", depunct).strip()


def _build_state_bbox_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for canonical in STATE_BBOXES:
        lookup[canonical.lower()] = canonical
        lookup[_normalize_state_key(canonical)] = canonical
    for alias, target in _STATE_BBOX_ALIASES.items():
        lookup[alias.lower()] = target
        lookup[_normalize_state_key(alias)] = target
    return lookup


_STATE_BBOX_LOOKUP: dict[str, str] = _build_state_bbox_lookup()


def resolve_state_bbox_key(state: str | None) -> str | None:
    if state is None or not isinstance(state, str):
        return None
    stripped = state.strip()
    if not stripped:
        return None
    direct = _STATE_BBOX_LOOKUP.get(stripped.lower())
    if direct is not None:
        return direct
    return _STATE_BBOX_LOOKUP.get(_normalize_state_key(stripped))


def _parse_coord_overrides(raw: Any, source: Path) -> dict[str, dict[str, Any]]:
    if isinstance(raw, dict):
        items = raw.get("overrides")
        if not isinstance(items, list):
            raise ValueError(f"Expected 'overrides' list in {source}")
    elif isinstance(raw, list):
        items = raw
    else:
        raise ValueError(f"Unsupported coordinate overrides payload in {source}")

    parsed: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"Invalid override entry in {source}: {item!r}")
        raw_code = item.get("station_code")
        if not isinstance(raw_code, str) or not raw_code.strip():
            raise ValueError(f"Override entry missing station_code in {source}: {item!r}")
        code = raw_code.strip()
        action = str(item.get("action") or "").strip()
        if action not in ("keep_coords", "override_coords"):
            raise ValueError(f"Unsupported override action {action!r} for {code} in {source}")
        entry = dict(item)
        entry["station_code"] = code
        entry["action"] = action
        if action == "override_coords":
            try:
                lat_val = float(entry["latitude"])
                lon_val = float(entry["longitude"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"override_coords entry for {code} requires numeric latitude/longitude in {source}"
                ) from exc
            if not (math.isfinite(lat_val) and math.isfinite(lon_val)):
                raise ValueError(
                    f"override_coords entry for {code} requires finite latitude/longitude in {source}"
                )
            entry["latitude"] = lat_val
            entry["longitude"] = lon_val
        parsed[code] = entry
    return parsed


@functools.lru_cache(maxsize=1)
def _load_default_coord_overrides() -> dict[str, dict[str, Any]]:
    if not _DEFAULT_COORD_OVERRIDES_PATH.is_file():
        return {}
    payload = json.loads(_DEFAULT_COORD_OVERRIDES_PATH.read_text(encoding="utf-8"))
    return _parse_coord_overrides(payload, _DEFAULT_COORD_OVERRIDES_PATH)


def load_coord_overrides(path: Path | str | None = None) -> dict[str, dict[str, Any]]:
    if path is None:
        return _load_default_coord_overrides()
    resolved = Path(path)
    payload = json.loads(resolved.read_text(encoding="utf-8"))
    return _parse_coord_overrides(payload, resolved)


def _coerce_float(value: Any) -> float:
    if value is None or isinstance(value, bool):
        return float("nan")
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def is_coord_in_state_bbox(lat: float, lon: float, state: str | None) -> bool:
    lat_f = _coerce_float(lat)
    lon_f = _coerce_float(lon)
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        return False
    state_key = resolve_state_bbox_key(state)
    if state_key is None:
        return (
            INDIA_LAT_BOUNDS[0] <= lat_f <= INDIA_LAT_BOUNDS[1]
            and INDIA_LON_BOUNDS[0] <= lon_f <= INDIA_LON_BOUNDS[1]
        )
    min_lat, max_lat, min_lon, max_lon = STATE_BBOXES[state_key]
    return min_lat <= lat_f <= max_lat and min_lon <= lon_f <= max_lon


def _restore_missing_decimal(value: float) -> float:
    if abs(value) <= 1000.0:
        return value
    digits = f"{abs(value):.0f}"
    restored = float(digits[:2] + "." + digits[2:])
    return -restored if value < 0.0 else restored


def repair_coordinate_pair(
    lat: float,
    lon: float,
    state: str | None,
    *,
    station_code: str | None = None,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> tuple[float, float, str | None]:
    override_map = load_coord_overrides() if overrides is None else overrides
    lat_f = _coerce_float(lat)
    lon_f = _coerce_float(lon)

    code = station_code.strip() if isinstance(station_code, str) else ""
    if code and code in override_map:
        entry = override_map[code]
        action = entry.get("action")
        if action == "override_coords":
            return float(entry["latitude"]), float(entry["longitude"]), "override_coords"
        if action == "keep_coords":
            return lat_f, lon_f, "keep_coords"

    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        return lat_f, lon_f, None
    if lat_f == 0.0 and lon_f == 0.0:
        return lat_f, lon_f, None

    in_india = (
        INDIA_LAT_BOUNDS[0] <= lat_f <= INDIA_LAT_BOUNDS[1]
        and INDIA_LON_BOUNDS[0] <= lon_f <= INDIA_LON_BOUNDS[1]
    )
    if in_india and is_coord_in_state_bbox(lat_f, lon_f, state):
        return lat_f, lon_f, None

    if (
        INDIA_LON_BOUNDS[0] <= lat_f <= INDIA_LON_BOUNDS[1]
        and INDIA_LAT_BOUNDS[0] <= lon_f <= INDIA_LAT_BOUNDS[1]
        and is_coord_in_state_bbox(lon_f, lat_f, state)
    ):
        return lon_f, lat_f, "swapped"

    if abs(lat_f) > 1000.0 or abs(lon_f) > 1000.0:
        new_lat = _restore_missing_decimal(lat_f)
        new_lon = _restore_missing_decimal(lon_f)
        if is_coord_in_state_bbox(new_lat, new_lon, state):
            return new_lat, new_lon, "decimal_restored"

    if (
        INDIA_LAT_BOUNDS[0] <= lat_f <= INDIA_LAT_BOUNDS[1]
        and 0.0 < lon_f < 10.0
        and resolve_state_bbox_key(state) is not None
    ):
        candidates = [
            cand
            for cand in (lon_f + 70.0, lon_f + 80.0, lon_f + 90.0)
            if is_coord_in_state_bbox(lat_f, cand, state)
        ]
        if len(candidates) == 1:
            return lat_f, candidates[0], "leading_digit_restored"

    return lat_f, lon_f, None


def validate_near(near: tuple[float, float, float]) -> tuple[float, float, float]:
    if len(near) != 3:
        raise ValueError("near must be a 3-tuple of (latitude, longitude, radius_km)")
    lat, lon, radius_km = float(near[0]), float(near[1]), float(near[2])
    if not (math.isfinite(lat) and math.isfinite(lon) and math.isfinite(radius_km)):
        raise ValueError("near coordinates and radius_km must be finite numbers")
    if lat < -90.0 or lat > 90.0:
        raise ValueError(f"near latitude out of range [-90, 90]: {lat}")
    if lon < -180.0 or lon > 180.0:
        raise ValueError(f"near longitude out of range [-180, 180]: {lon}")
    if radius_km < 0.0:
        raise ValueError(f"near radius_km must be non-negative: {radius_km}")
    return lat, lon, radius_km


def validate_bbox(
    bbox: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    if len(bbox) != 4:
        raise ValueError("bbox must be a 4-tuple of (min_lon, min_lat, max_lon, max_lat)")
    min_lon, min_lat, max_lon, max_lat = (
        float(bbox[0]),
        float(bbox[1]),
        float(bbox[2]),
        float(bbox[3]),
    )
    if not all(math.isfinite(v) for v in (min_lon, min_lat, max_lon, max_lat)):
        raise ValueError("bbox values must be finite numbers")
    if min_lon > max_lon:
        raise ValueError(f"bbox min_lon ({min_lon}) must be <= max_lon ({max_lon})")
    if min_lat > max_lat:
        raise ValueError(f"bbox min_lat ({min_lat}) must be <= max_lat ({max_lat})")
    return min_lon, min_lat, max_lon, max_lat


def haversine_km(lat1: Any, lon1: Any, lat2: Any, lon2: Any) -> Any:
    r_lat1 = np.radians(lat1)
    r_lon1 = np.radians(lon1)
    r_lat2 = np.radians(lat2)
    r_lon2 = np.radians(lon2)
    dlat = r_lat2 - r_lat1
    dlon = r_lon2 - r_lon1
    a = np.sin(dlat / 2.0) ** 2 + np.cos(r_lat1) * np.cos(r_lat2) * np.sin(dlon / 2.0) ** 2
    a = np.clip(a, 0.0, 1.0)
    dist = 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))
    if np.ndim(dist) == 0:
        return float(dist)
    return dist


def filter_spatial(
    df: pd.DataFrame,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
) -> pd.DataFrame:
    validated_near = validate_near(near) if near is not None else None
    validated_bbox = validate_bbox(bbox) if bbox is not None else None
    if validated_near is None and validated_bbox is None:
        return df.copy().reset_index(drop=True)
    missing = [col for col in (lat_col, lon_col) if col not in df.columns]
    if missing:
        raise KeyError(f"Missing required coordinate column(s): {missing}")
    if df.empty:
        out = df.copy().reset_index(drop=True)
        if validated_near is not None and "distance_km" not in out.columns:
            out["distance_km"] = pd.Series(dtype="float64")
        return out
    work = df.copy()
    lat = pd.to_numeric(work[lat_col], errors="coerce")
    lon = pd.to_numeric(work[lon_col], errors="coerce")
    mask = lat.notna() & lon.notna()
    if validated_bbox is not None:
        min_lon, min_lat, max_lon, max_lat = validated_bbox
        mask &= (lon >= min_lon) & (lon <= max_lon) & (lat >= min_lat) & (lat <= max_lat)
    if validated_near is not None:
        target_lat, target_lon, radius_km = validated_near
        distances = haversine_km(
            target_lat,
            target_lon,
            lat.to_numpy(dtype="float64"),
            lon.to_numpy(dtype="float64"),
        )
        dist_series = pd.Series(distances, index=work.index, dtype="float64")
        mask &= dist_series <= radius_km
        result = work.loc[mask].copy()
        result["distance_km"] = dist_series.loc[mask]
        return result.sort_values("distance_km", kind="mergesort").reset_index(drop=True)
    return work.loc[mask].copy().reset_index(drop=True)


__all__ = [
    "EARTH_RADIUS_KM",
    "INDIA_LAT_BOUNDS",
    "INDIA_LON_BOUNDS",
    "STATE_BBOXES",
    "filter_spatial",
    "haversine_km",
    "is_coord_in_state_bbox",
    "load_coord_overrides",
    "repair_coordinate_pair",
    "resolve_state_bbox_key",
    "validate_bbox",
    "validate_near",
]
