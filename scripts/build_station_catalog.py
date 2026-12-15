from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import json
import math
import os
import re
import sys
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from wrislib.adapters.engine import (
    _fetch_district_agency_records,
    _parse_date,
    stations_from_dataframe,
)
from wrislib.adapters.groundwater import GroundwaterAdapter
from wrislib.config import get_config, resolve_proxy
from wrislib.core.basins import BasinRecord, BasinRegistry, get_basin_registry
from wrislib.core.catalog import (
    CATALOG_COLUMNS,
    StationCatalog,
    _CATALOG_FLOAT_COLUMNS,
    _normalize_catalog_frame,
)
from wrislib.core.store import atomic_write_text as _atomic_write_text
from wrislib.core.client import DEFAULT_USER_AGENT, RETRY_DELAYS, TokenBucket, WrisClient
from wrislib.core.datasets import get_dataset
from wrislib.core.locations import DistrictRecord, LocationRegistry, get_registry
from wrislib.core.spatial import (
    INDIA_LAT_BOUNDS,
    INDIA_LON_BOUNDS,
    is_coord_in_state_bbox,
    load_coord_overrides,
    repair_coordinate_pair,
    resolve_state_bbox_key,
)
from wrislib.exceptions import (
    AmbiguousLocationError,
    ApiError,
    GeoBlockError,
    LocationNotFoundError,
)
from wrislib.reservoir.operations import FfsReservoirRegistry, get_ffs_registry
from wrislib.reservoir.registry import ReservoirRegistry, get_reservoir_registry

try:
    from shapely.geometry import Point as _ShapelyPoint
    from shapely.geometry import shape as _shapely_shape
    from shapely.ops import unary_union as _shapely_unary_union
    from shapely.prepared import prep as _shapely_prep
    from shapely.validation import make_valid as _shapely_make_valid

    _HAS_SHAPELY = True
except ImportError:
    _ShapelyPoint = None
    _shapely_shape = None
    _shapely_unary_union = None
    _shapely_prep = None
    _shapely_make_valid = None
    _HAS_SHAPELY = False

BASIN_WRP_SUBBASIN_URL: str = (
    "https://arc.indiawris.gov.in/server/rest/services/Common/Basin_WRP/MapServer/1/query"
)
INDIA_BUFFER_DEG: float = 0.10
STATE_TOLERANCE_DEG: float = 0.27
COORD_AUDIT_COLUMNS: list[str] = [
    "station_code",
    "station_name",
    "agency",
    "state",
    "district",
    "action",
    "orig_latitude",
    "orig_longitude",
    "new_latitude",
    "new_longitude",
    "reason",
]
_REPAIR_REASONS: dict[str, str] = {
    "swapped": "Swapped latitude and longitude",
    "decimal_restored": "Restored missing decimal point",
    "leading_digit_restored": "Restored dropped leading longitude digit",
}
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_WHITESPACE_RE = re.compile(r"\s+")
_PAGE_SIZE_FALLBACKS: tuple[int, ...] = (200000, 100000, 50000, 10000, 1000)
_CATALOG_ARROW_SCHEMA = pa.schema(
    [
        pa.field(col, pa.float64())
        if col in _CATALOG_FLOAT_COLUMNS
        else pa.field(col, pa.string())
        for col in CATALOG_COLUMNS
    ]
)


class _ShapelyPolygonIndexEntry(NamedTuple):
    basin: str | None
    sub_basin: str | None
    bounds: tuple[float, float, float, float]
    geometry: Any
    prepared: Any


class _PurePolygonIndexEntry(NamedTuple):
    basin: str | None
    sub_basin: str | None
    bounds: tuple[float, float, float, float]
    parts: tuple[tuple[tuple[tuple[float, float], ...], tuple[tuple[tuple[float, float], ...], ...]], ...]


class _ShapelyStateEntry(NamedTuple):
    bounds: tuple[float, float, float, float]
    geometry: Any
    prepared: Any


class _PureStateEntry(NamedTuple):
    bounds: tuple[float, float, float, float]
    parts: tuple[tuple[tuple[tuple[float, float], ...], tuple[tuple[tuple[float, float], ...], ...]], ...]


def _slug(text: str) -> str:
    cleaned = _SLUG_RE.sub("_", str(text).strip().lower()).strip("_")
    return cleaned or "unknown"


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) and pd.isna(value):
        return None
    cleaned = _WHITESPACE_RE.sub(" ", str(value).strip())
    return cleaned or None


def _is_missing_text(value: Any) -> bool:
    return _clean_text(value) is None


def _to_finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _build_proxies(proxy: str | None) -> dict[str, str] | None:
    resolved = resolve_proxy(proxy)
    if resolved is None:
        return None
    return {"http": resolved, "https": resolved}


def _normalize_optional_list(value: Sequence[str] | str | None) -> list[str] | None:
    if value is None:
        return None
    raw_items = [value] if isinstance(value, str) else list(value)
    items: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        for piece in str(raw).split(","):
            cleaned = piece.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                items.append(cleaned)
    return items or None


def _read_cached_geojson_features(cache_file: Path) -> list[dict[str, Any]]:
    payload = json.loads(cache_file.read_text(encoding="utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("features"), list):
        return payload["features"]
    if isinstance(payload, list):
        return payload
    raise ValueError(f"Unsupported GeoJSON cache format in {cache_file}")


def _request_arcgis_page(
    http_session: Any,
    params: dict[str, str],
    *,
    timeout: float,
    max_retries: int,
    proxies: dict[str, str] | None,
    sleep_fn: Callable[[float], None],
) -> dict[str, Any]:
    attempts = max(int(max_retries), 0) + 1
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            kwargs: dict[str, Any] = {"params": params, "timeout": timeout}
            if proxies is not None:
                kwargs["proxies"] = proxies
            response = http_session.get(BASIN_WRP_SUBBASIN_URL, **kwargs)
        except requests.RequestException as exc:
            last_error = exc
            if attempt < attempts - 1:
                delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                sleep_fn(delay)
                continue
            raise RuntimeError(f"Failed fetching WRIS sub-basin polygons: {exc}") from exc

        status_code = getattr(response, "status_code", 200)
        if status_code == 429 or status_code >= 500:
            last_error = RuntimeError(
                f"HTTP {status_code} fetching WRIS sub-basin polygons"
            )
            if attempt < attempts - 1:
                delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                sleep_fn(delay)
                continue
            raise last_error
        if status_code >= 400:
            raise RuntimeError(f"HTTP {status_code} fetching WRIS sub-basin polygons")

        try:
            payload = response.json()
        except ValueError as exc:
            last_error = exc
            if attempt < attempts - 1:
                delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                sleep_fn(delay)
                continue
            raise RuntimeError("Invalid JSON response from WRIS sub-basin layer") from exc

        if not isinstance(payload, dict):
            raise RuntimeError("Unexpected non-object payload from WRIS sub-basin layer")
        if "error" in payload:
            error_info = payload["error"]
            last_error = RuntimeError(f"ArcGIS error fetching sub-basins: {error_info}")
            if attempt < attempts - 1:
                delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                sleep_fn(delay)
                continue
            raise last_error
        return payload

    raise RuntimeError(f"Exhausted retries fetching WRIS sub-basin polygons: {last_error}")


def fetch_sub_basin_polygons(
    *,
    proxy: str | None = None,
    cache_path: Path | str | None = None,
    max_allowable_offset: float = 0.002,
    timeout: float = 45.0,
    max_retries: int = 4,
    session: Any | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> list[dict[str, Any]]:
    cache_file = Path(cache_path) if cache_path is not None else None
    if cache_file is not None and cache_file.is_file():
        return _read_cached_geojson_features(cache_file)

    sleeper = sleep_fn if sleep_fn is not None else time.sleep
    proxies = _build_proxies(proxy)
    owns_session = session is None
    http_session = session if session is not None else requests.Session()
    request_proxies: dict[str, str] | None = None

    if owns_session:
        http_session.headers.update(
            {
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "application/geo+json, application/json, */*",
            }
        )
        if proxies is not None:
            http_session.proxies.update(proxies)
    elif proxies is not None:
        request_proxies = proxies

    all_features: list[dict[str, Any]] = []
    offset = 0
    try:
        while True:
            params: dict[str, str] = {
                "where": "1=1",
                "outFields": "bacode,ba_name,sub_basin",
                "outSR": "4326",
                "f": "geojson",
                "maxAllowableOffset": str(max_allowable_offset),
            }
            if offset > 0:
                params["resultOffset"] = str(offset)

            payload = _request_arcgis_page(
                http_session,
                params,
                timeout=timeout,
                max_retries=max_retries,
                proxies=request_proxies,
                sleep_fn=sleeper,
            )
            features = payload.get("features")
            if not isinstance(features, list) or not features:
                break
            all_features.extend(features)
            props = payload.get("properties")
            exceeded = bool(
                payload.get("exceededTransferLimit")
                or (isinstance(props, dict) and props.get("exceededTransferLimit"))
            )
            if not exceeded:
                break
            offset += len(features)
    finally:
        if owns_session:
            http_session.close()

    if cache_file is not None:
        collection = {"type": "FeatureCollection", "features": all_features}
        _atomic_write_text(cache_file, json.dumps(collection))

    return all_features


def _extract_property(props: dict[str, Any], *candidate_keys: str) -> Any:
    lowered = {str(k).lower(): v for k, v in props.items()}
    for key in candidate_keys:
        val = lowered.get(key.lower())
        if val is not None and str(val).strip():
            return val
    return None


def _resolve_feature_basin_labels(
    properties: dict[str, Any],
    registry: BasinRegistry,
) -> tuple[str | None, str | None]:
    raw_code = _extract_property(properties, "bacode", "basin_code", "ba_code")
    raw_ba_name = _extract_property(properties, "ba_name", "basin", "basin_name")
    raw_sub = _extract_property(properties, "sub_basin", "subbasin", "sub_basin_name")

    basin_record: BasinRecord | None = None
    if raw_code is not None:
        code_text = str(raw_code).strip()
        for candidate in (
            (code_text, code_text.zfill(2))
            if code_text.isdigit() and len(code_text) == 1
            else (code_text,)
        ):
            try:
                basin_record = registry.resolve_basin(candidate)
                break
            except LocationNotFoundError:
                continue

    cleaned_ba_name = _clean_text(raw_ba_name)
    if basin_record is None and cleaned_ba_name is not None:
        try:
            basin_record = registry.resolve_basin(cleaned_ba_name)
        except LocationNotFoundError:
            basin_record = None

    canonical_basin: str | None = (
        basin_record.basin if basin_record is not None else cleaned_ba_name
    )

    cleaned_sub = _clean_text(raw_sub)
    canonical_sub: str | None = None
    if cleaned_sub is not None:
        try:
            if basin_record is not None:
                _, canonical_sub = registry.resolve_sub_basin(
                    cleaned_sub,
                    basin=basin_record.basin,
                )
            else:
                sub_rec, canonical_sub = registry.resolve_sub_basin(cleaned_sub)
                if canonical_basin is None:
                    canonical_basin = sub_rec.basin
        except (LocationNotFoundError, AmbiguousLocationError):
            canonical_sub = cleaned_sub

    return canonical_basin, canonical_sub


def _build_shapely_index(
    features: list[dict[str, Any]],
    registry: BasinRegistry,
) -> list[_ShapelyPolygonIndexEntry]:
    entries: list[_ShapelyPolygonIndexEntry] = []
    for feature in features:
        geom_dict = feature.get("geometry")
        if not isinstance(geom_dict, dict):
            continue
        geom = _shapely_shape(geom_dict)
        if geom.is_empty:
            continue
        props = feature.get("properties")
        props_dict = props if isinstance(props, dict) else {}
        basin, sub_basin = _resolve_feature_basin_labels(props_dict, registry)
        if basin is None and sub_basin is None:
            continue
        minx, miny, maxx, maxy = geom.bounds
        entries.append(
            _ShapelyPolygonIndexEntry(
                basin=basin,
                sub_basin=sub_basin,
                bounds=(float(minx), float(miny), float(maxx), float(maxy)),
                geometry=geom,
                prepared=_shapely_prep(geom),
            )
        )
    return entries


def _parse_ring(coords: Any) -> tuple[tuple[float, float], ...]:
    ring: list[tuple[float, float]] = []
    if not isinstance(coords, Sequence):
        return ()
    for point in coords:
        if isinstance(point, Sequence) and len(point) >= 2:
            x = _to_finite_float(point[0])
            y = _to_finite_float(point[1])
            if x is not None and y is not None:
                ring.append((x, y))
    return tuple(ring)


def _extract_pure_polygon_parts(
    geom_dict: dict[str, Any],
) -> tuple[tuple[tuple[tuple[float, float], ...], tuple[tuple[tuple[float, float], ...], ...]], ...]:
    geom_type = str(geom_dict.get("type") or "")
    coords = geom_dict.get("coordinates")
    if not isinstance(coords, Sequence):
        return ()
    raw_polygons: Sequence[Any]
    if geom_type == "Polygon":
        raw_polygons = [coords]
    elif geom_type == "MultiPolygon":
        raw_polygons = coords
    else:
        return ()

    parts: list[
        tuple[tuple[tuple[float, float], ...], tuple[tuple[tuple[float, float], ...], ...]]
    ] = []
    for poly in raw_polygons:
        if not isinstance(poly, Sequence) or not poly:
            continue
        exterior = _parse_ring(poly[0])
        if len(exterior) < 3:
            continue
        holes = tuple(
            ring for ring in (_parse_ring(h) for h in poly[1:]) if len(ring) >= 3
        )
        parts.append((exterior, holes))
    return tuple(parts)


def _build_pure_index(
    features: list[dict[str, Any]],
    registry: BasinRegistry,
) -> list[_PurePolygonIndexEntry]:
    entries: list[_PurePolygonIndexEntry] = []
    for feature in features:
        geom_dict = feature.get("geometry")
        if not isinstance(geom_dict, dict):
            continue
        parts = _extract_pure_polygon_parts(geom_dict)
        if not parts:
            continue
        props = feature.get("properties")
        props_dict = props if isinstance(props, dict) else {}
        basin, sub_basin = _resolve_feature_basin_labels(props_dict, registry)
        if basin is None and sub_basin is None:
            continue
        xs = [pt[0] for exterior, _ in parts for pt in exterior]
        ys = [pt[1] for exterior, _ in parts for pt in exterior]
        entries.append(
            _PurePolygonIndexEntry(
                basin=basin,
                sub_basin=sub_basin,
                bounds=(min(xs), min(ys), max(xs), max(ys)),
                parts=parts,
            )
        )
    return entries


def _point_on_segment(
    px: float,
    py: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    eps: float = 1e-12,
) -> bool:
    cross = abs((px - x1) * (y2 - y1) - (py - y1) * (x2 - x1))
    if cross > eps * (abs(x2 - x1) + abs(y2 - y1) + 1.0):
        return False
    return (
        min(x1, x2) - eps <= px <= max(x1, x2) + eps
        and min(y1, y2) - eps <= py <= max(y1, y2) + eps
    )


def _point_in_ring(
    px: float,
    py: float,
    ring: tuple[tuple[float, float], ...],
    *,
    include_boundary: bool,
) -> bool:
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if _point_on_segment(px, py, x1, y1, x2, y2):
            return include_boundary
        if (y1 > py) != (y2 > py):
            x_intersect = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < x_intersect:
                inside = not inside
    return inside


def _point_covered_by_pure_entry(
    lon: float,
    lat: float,
    entry: _PurePolygonIndexEntry,
) -> bool:
    for exterior, holes in entry.parts:
        if _point_in_ring(lon, lat, exterior, include_boundary=True):
            if not any(
                _point_in_ring(lon, lat, hole, include_boundary=False) for hole in holes
            ):
                return True
    return False


def _point_to_segment_distance(
    px: float,
    py: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
) -> float:
    dx = x2 - x1
    dy = y2 - y1
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq <= 0.0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg_len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _distance_to_pure_entry(
    lon: float,
    lat: float,
    entry: _PurePolygonIndexEntry,
) -> float:
    best = float("inf")
    for exterior, holes in entry.parts:
        for ring in (exterior, *holes):
            n = len(ring)
            for i in range(n):
                x1, y1 = ring[i]
                x2, y2 = ring[(i + 1) % n]
                dist = _point_to_segment_distance(lon, lat, x1, y1, x2, y2)
                if dist < best:
                    best = dist
    return best


def _match_point_shapely(
    lon: float,
    lat: float,
    entries: list[_ShapelyPolygonIndexEntry],
    tolerance_deg: float,
) -> tuple[str | None, str | None] | None:
    point = _ShapelyPoint(lon, lat)
    for entry in entries:
        minx, miny, maxx, maxy = entry.bounds
        if minx <= lon <= maxx and miny <= lat <= maxy:
            if entry.prepared.covers(point):
                return entry.basin, entry.sub_basin

    if tolerance_deg <= 0.0:
        return None

    best_dist = float("inf")
    best_match: tuple[str | None, str | None] | None = None
    for entry in entries:
        minx, miny, maxx, maxy = entry.bounds
        if (
            minx - tolerance_deg <= lon <= maxx + tolerance_deg
            and miny - tolerance_deg <= lat <= maxy + tolerance_deg
        ):
            dist = float(entry.geometry.distance(point))
            if dist <= tolerance_deg and dist < best_dist:
                best_dist = dist
                best_match = (entry.basin, entry.sub_basin)
    return best_match


def _match_point_pure(
    lon: float,
    lat: float,
    entries: list[_PurePolygonIndexEntry],
    tolerance_deg: float,
) -> tuple[str | None, str | None] | None:
    for entry in entries:
        minx, miny, maxx, maxy = entry.bounds
        if minx <= lon <= maxx and miny <= lat <= maxy:
            if _point_covered_by_pure_entry(lon, lat, entry):
                return entry.basin, entry.sub_basin

    if tolerance_deg <= 0.0:
        return None

    best_dist = float("inf")
    best_match: tuple[str | None, str | None] | None = None
    for entry in entries:
        minx, miny, maxx, maxy = entry.bounds
        if (
            minx - tolerance_deg <= lon <= maxx + tolerance_deg
            and miny - tolerance_deg <= lat <= maxy + tolerance_deg
        ):
            dist = _distance_to_pure_entry(lon, lat, entry)
            if dist <= tolerance_deg and dist < best_dist:
                best_dist = dist
                best_match = (entry.basin, entry.sub_basin)
    return best_match


def assign_basins_to_points(
    df: pd.DataFrame,
    features: list[dict[str, Any]],
    *,
    basin_registry: BasinRegistry | None = None,
    coastal_tolerance_deg: float = 0.05,
) -> pd.DataFrame:
    work = df.copy()
    if "basin" not in work.columns:
        work["basin"] = pd.Series([None] * len(work), index=work.index, dtype="object")
    if "sub_basin" not in work.columns:
        work["sub_basin"] = pd.Series([None] * len(work), index=work.index, dtype="object")
    if work.empty or not features:
        return work
    if "latitude" not in work.columns or "longitude" not in work.columns:
        return work

    registry = basin_registry if basin_registry is not None else get_basin_registry()
    tol = max(float(coastal_tolerance_deg), 0.0)

    if _HAS_SHAPELY:
        shapely_entries = _build_shapely_index(features, registry)
        if not shapely_entries:
            return work
        matcher: Callable[[float, float], tuple[str | None, str | None] | None] = (
            lambda lon, lat: _match_point_shapely(lon, lat, shapely_entries, tol)
        )
    else:
        pure_entries = _build_pure_index(features, registry)
        if not pure_entries:
            return work
        matcher = lambda lon, lat: _match_point_pure(lon, lat, pure_entries, tol)

    lat_vals = work["latitude"].tolist()
    lon_vals = work["longitude"].tolist()
    basin_vals = work["basin"].tolist()
    sub_vals = work["sub_basin"].tolist()

    for idx in range(len(work)):
        needs_basin = _is_missing_text(basin_vals[idx])
        needs_sub = _is_missing_text(sub_vals[idx])
        if not needs_basin and not needs_sub:
            continue
        lat = _to_finite_float(lat_vals[idx])
        lon = _to_finite_float(lon_vals[idx])
        if lat is None or lon is None:
            continue
        matched = matcher(lon, lat)
        if matched is None:
            continue
        matched_basin, matched_sub = matched
        if needs_basin and matched_basin is not None:
            basin_vals[idx] = matched_basin
        if needs_sub and matched_sub is not None:
            sub_vals[idx] = matched_sub

    work["basin"] = pd.Series(basin_vals, index=work.index, dtype="object")
    work["sub_basin"] = pd.Series(sub_vals, index=work.index, dtype="object")
    return work


def _state_feature_key(state: str | None) -> str | None:
    cleaned = _clean_text(state)
    if cleaned is None:
        return None
    canonical = resolve_state_bbox_key(cleaned)
    if canonical is not None:
        return canonical
    return cleaned.lower()


def _empty_coord_audit_frame() -> pd.DataFrame:
    float_cols = {"orig_latitude", "orig_longitude", "new_latitude", "new_longitude"}
    data: dict[str, pd.Series] = {}
    for col in COORD_AUDIT_COLUMNS:
        if col in float_cols:
            data[col] = pd.Series(dtype="float64")
        else:
            data[col] = pd.Series(dtype="object")
    return pd.DataFrame(data, columns=COORD_AUDIT_COLUMNS)


def _build_state_polygon_validator(
    state_features: list[dict[str, Any]],
    *,
    india_buffer_deg: float = INDIA_BUFFER_DEG,
    state_tolerance_deg: float = STATE_TOLERANCE_DEG,
) -> Callable[[float, float, str | None], str | None]:
    if _HAS_SHAPELY:
        raw_state_geoms: dict[str, list[Any]] = {}
        all_geoms: list[Any] = []
        for feature in state_features:
            geom_dict = feature.get("geometry")
            if not isinstance(geom_dict, dict):
                continue
            geom = _shapely_shape(geom_dict)
            if geom.is_empty:
                continue
            if not geom.is_valid:
                geom = _shapely_make_valid(geom)
            all_geoms.append(geom)
            props = feature.get("properties")
            props_dict = props if isinstance(props, dict) else {}
            raw_name = _extract_property(props_dict, "state", "st_nm", "name", "state_name")
            state_key = _state_feature_key(str(raw_name) if raw_name is not None else None)
            if state_key is not None:
                raw_state_geoms.setdefault(state_key, []).append(geom)

        if not all_geoms:
            return lambda lat, lon, state: None

        india_union = _shapely_unary_union(all_geoms)
        india_buffered = india_union.buffer(float(india_buffer_deg))
        india_prepared = _shapely_prep(india_buffered)
        ix0, iy0, ix1, iy1 = (float(v) for v in india_buffered.bounds)

        state_entries: dict[str, _ShapelyStateEntry] = {}
        for state_key, geoms in raw_state_geoms.items():
            merged = geoms[0] if len(geoms) == 1 else _shapely_unary_union(geoms)
            sx0, sy0, sx1, sy1 = (float(v) for v in merged.bounds)
            state_entries[state_key] = _ShapelyStateEntry(
                bounds=(sx0, sy0, sx1, sy1),
                geometry=merged,
                prepared=_shapely_prep(merged),
            )

        tol = max(float(state_tolerance_deg), 0.0)

        def validate_shapely(lat: float, lon: float, state: str | None) -> str | None:
            pt = _ShapelyPoint(lon, lat)
            if not (ix0 <= lon <= ix1 and iy0 <= lat <= iy1 and india_prepared.covers(pt)):
                return "nulled_out_of_india"
            state_key = _state_feature_key(state)
            if state_key is None:
                return None
            entry = state_entries.get(state_key)
            if entry is None:
                return None
            sx0, sy0, sx1, sy1 = entry.bounds
            if sx0 <= lon <= sx1 and sy0 <= lat <= sy1 and entry.prepared.covers(pt):
                return None
            if float(entry.geometry.distance(pt)) <= tol:
                return None
            return "nulled_wrong_state"

        return validate_shapely

    pure_all: list[_PureStateEntry] = []
    pure_by_state: dict[str, list[_PureStateEntry]] = {}
    for feature in state_features:
        geom_dict = feature.get("geometry")
        if not isinstance(geom_dict, dict):
            continue
        parts = _extract_pure_polygon_parts(geom_dict)
        if not parts:
            continue
        xs = [pt[0] for exterior, _ in parts for pt in exterior]
        ys = [pt[1] for exterior, _ in parts for pt in exterior]
        entry = _PureStateEntry(
            bounds=(min(xs), min(ys), max(xs), max(ys)),
            parts=parts,
        )
        pure_all.append(entry)
        props = feature.get("properties")
        props_dict = props if isinstance(props, dict) else {}
        raw_name = _extract_property(props_dict, "state", "st_nm", "name", "state_name")
        state_key = _state_feature_key(str(raw_name) if raw_name is not None else None)
        if state_key is not None:
            pure_by_state.setdefault(state_key, []).append(entry)

    if not pure_all:
        return lambda lat, lon, state: None

    india_tol = max(float(india_buffer_deg), 0.0)
    state_tol = max(float(state_tolerance_deg), 0.0)

    def _pure_matches(lon: float, lat: float, entries: list[_PureStateEntry], tol: float) -> bool:
        for entry in entries:
            minx, miny, maxx, maxy = entry.bounds
            if minx <= lon <= maxx and miny <= lat <= maxy:
                if _point_covered_by_pure_entry(lon, lat, entry):
                    return True
        for entry in entries:
            minx, miny, maxx, maxy = entry.bounds
            if (
                minx - tol <= lon <= maxx + tol
                and miny - tol <= lat <= maxy + tol
                and _distance_to_pure_entry(lon, lat, entry) <= tol
            ):
                return True
        return False

    def validate_pure(lat: float, lon: float, state: str | None) -> str | None:
        if not _pure_matches(lon, lat, pure_all, india_tol):
            return "nulled_out_of_india"
        state_key = _state_feature_key(state)
        if state_key is None:
            return None
        entries = pure_by_state.get(state_key)
        if not entries:
            return None
        if _pure_matches(lon, lat, entries, state_tol):
            return None
        return "nulled_wrong_state"

    return validate_pure


def _build_bbox_validator() -> Callable[[float, float, str | None], str | None]:
    min_lat, max_lat = INDIA_LAT_BOUNDS
    min_lon, max_lon = INDIA_LON_BOUNDS

    def validate_bbox_point(lat: float, lon: float, state: str | None) -> str | None:
        if not (min_lat <= lat <= max_lat and min_lon <= lon <= max_lon):
            return "nulled_out_of_india"
        state_key = resolve_state_bbox_key(state)
        if state_key is not None and not is_coord_in_state_bbox(lat, lon, state_key):
            return "nulled_wrong_state"
        return None

    return validate_bbox_point


def clean_catalog_coordinates(
    df: pd.DataFrame,
    *,
    state_features: list[dict[str, Any]] | None = None,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    work = df.copy()
    if work.empty or "latitude" not in work.columns or "longitude" not in work.columns:
        return work, _empty_coord_audit_frame()

    override_map = load_coord_overrides() if overrides is None else overrides
    validator = (
        _build_state_polygon_validator(state_features)
        if state_features
        else _build_bbox_validator()
    )

    has_dataset = "dataset" in work.columns
    has_basin = "basin" in work.columns
    has_sub_basin = "sub_basin" in work.columns

    lat_vals = work["latitude"].tolist()
    lon_vals = work["longitude"].tolist()
    basin_vals = work["basin"].tolist() if has_basin else None
    sub_vals = work["sub_basin"].tolist() if has_sub_basin else None
    dataset_vals = work["dataset"].tolist() if has_dataset else None
    code_vals = work["station_code"].tolist() if "station_code" in work.columns else [None] * len(work)
    name_vals = work["station_name"].tolist() if "station_name" in work.columns else [None] * len(work)
    agency_vals = work["agency"].tolist() if "agency" in work.columns else [None] * len(work)
    state_vals = work["state"].tolist() if "state" in work.columns else [None] * len(work)
    district_vals = work["district"].tolist() if "district" in work.columns else [None] * len(work)

    audit_rows: list[dict[str, Any]] = []

    for idx in range(len(work)):
        if dataset_vals is not None:
            ds = _clean_text(dataset_vals[idx])
            if ds is None or ds.lower() != "groundwater":
                continue

        orig_lat = _to_finite_float(lat_vals[idx])
        orig_lon = _to_finite_float(lon_vals[idx])
        station_code = _clean_text(code_vals[idx])
        state = _clean_text(state_vals[idx])
        override_entry = override_map.get(station_code) if station_code is not None else None

        if orig_lat is None or orig_lon is None:
            if override_entry is None or override_entry.get("action") != "override_coords":
                continue

        raw_lat = orig_lat if orig_lat is not None else float("nan")
        raw_lon = orig_lon if orig_lon is not None else float("nan")
        new_lat, new_lon, repair_action = repair_coordinate_pair(
            raw_lat,
            raw_lon,
            state,
            station_code=station_code,
            overrides=override_map,
        )

        if repair_action == "keep_coords":
            reason = (
                _clean_text(override_entry.get("reason"))
                if override_entry is not None
                else None
            ) or "Verified genuine coordinates (keep_coords override)"
            audit_rows.append(
                {
                    "station_code": station_code,
                    "station_name": _clean_text(name_vals[idx]),
                    "agency": _clean_text(agency_vals[idx]),
                    "state": state,
                    "district": _clean_text(district_vals[idx]),
                    "action": "keep_coords",
                    "orig_latitude": orig_lat,
                    "orig_longitude": orig_lon,
                    "new_latitude": orig_lat,
                    "new_longitude": orig_lon,
                    "reason": reason,
                }
            )
            continue

        if repair_action == "override_coords":
            lat_vals[idx] = new_lat
            lon_vals[idx] = new_lon
            if basin_vals is not None:
                basin_vals[idx] = None
            if sub_vals is not None:
                sub_vals[idx] = None
            reason = (
                _clean_text(override_entry.get("reason"))
                if override_entry is not None
                else None
            ) or "Manual coordinate override"
            audit_rows.append(
                {
                    "station_code": station_code,
                    "station_name": _clean_text(name_vals[idx]),
                    "agency": _clean_text(agency_vals[idx]),
                    "state": state,
                    "district": _clean_text(district_vals[idx]),
                    "action": "override_coords",
                    "orig_latitude": orig_lat,
                    "orig_longitude": orig_lon,
                    "new_latitude": new_lat,
                    "new_longitude": new_lon,
                    "reason": reason,
                }
            )
            continue

        cand_lat = new_lat if repair_action is not None else raw_lat
        cand_lon = new_lon if repair_action is not None else raw_lon

        if cand_lat == 0.0 and cand_lon == 0.0:
            null_action: str | None = "nulled_out_of_india"
        else:
            null_action = validator(cand_lat, cand_lon, state)

        if null_action is not None:
            lat_vals[idx] = float("nan")
            lon_vals[idx] = float("nan")
            if basin_vals is not None:
                basin_vals[idx] = None
            if sub_vals is not None:
                sub_vals[idx] = None
            if null_action == "nulled_out_of_india":
                reason = (
                    "Zero island (0, 0)"
                    if (orig_lat == 0.0 and orig_lon == 0.0)
                    else "Outside India boundary"
                )
            else:
                reason = f"Outside reported state {state}" if state else "Outside reported state"
            audit_rows.append(
                {
                    "station_code": station_code,
                    "station_name": _clean_text(name_vals[idx]),
                    "agency": _clean_text(agency_vals[idx]),
                    "state": state,
                    "district": _clean_text(district_vals[idx]),
                    "action": null_action,
                    "orig_latitude": orig_lat,
                    "orig_longitude": orig_lon,
                    "new_latitude": float("nan"),
                    "new_longitude": float("nan"),
                    "reason": reason,
                }
            )
        elif repair_action is not None:
            lat_vals[idx] = cand_lat
            lon_vals[idx] = cand_lon
            if basin_vals is not None:
                basin_vals[idx] = None
            if sub_vals is not None:
                sub_vals[idx] = None
            audit_rows.append(
                {
                    "station_code": station_code,
                    "station_name": _clean_text(name_vals[idx]),
                    "agency": _clean_text(agency_vals[idx]),
                    "state": state,
                    "district": _clean_text(district_vals[idx]),
                    "action": repair_action,
                    "orig_latitude": orig_lat,
                    "orig_longitude": orig_lon,
                    "new_latitude": cand_lat,
                    "new_longitude": cand_lon,
                    "reason": _REPAIR_REASONS.get(repair_action, repair_action),
                }
            )

    work["latitude"] = pd.Series(lat_vals, index=work.index, dtype="float64")
    work["longitude"] = pd.Series(lon_vals, index=work.index, dtype="float64")
    if basin_vals is not None:
        work["basin"] = pd.Series(basin_vals, index=work.index, dtype="object")
    if sub_vals is not None:
        work["sub_basin"] = pd.Series(sub_vals, index=work.index, dtype="object")

    if not audit_rows:
        return work, _empty_coord_audit_frame()
    audit_df = pd.DataFrame(audit_rows, columns=COORD_AUDIT_COLUMNS)
    for col in ("orig_latitude", "orig_longitude", "new_latitude", "new_longitude"):
        audit_df[col] = pd.to_numeric(audit_df[col], errors="coerce").astype("float64")
    return work, audit_df


def load_groundwater_checkpoints(checkpoint_dir: Path | str) -> pd.DataFrame:
    ckpt_path = Path(checkpoint_dir)
    if not ckpt_path.is_dir():
        raise FileNotFoundError(f"Checkpoint directory not found: {ckpt_path}")
    parquet_files = sorted(ckpt_path.glob("*.parquet"))
    if not parquet_files:
        return StationCatalog.empty_frame()

    tables: list[pa.Table] = []
    for path in parquet_files:
        table = pq.read_table(path)
        if table.num_rows > 0:
            tables.append(table)
    if not tables:
        return StationCatalog.empty_frame()
    try:
        combined_df = pa.concat_tables(tables, promote_options="default").to_pandas()
    except Exception:
        combined_df = pd.concat([tbl.to_pandas() for tbl in tables], ignore_index=True)
    return _dedupe_and_sort_catalog(combined_df)


def reservoir_catalog_rows(
    *,
    reservoir_registry: ReservoirRegistry | None = None,
    ffs_registry: FfsReservoirRegistry | None = None,
) -> pd.DataFrame:
    res_reg = reservoir_registry if reservoir_registry is not None else get_reservoir_registry()
    ffs_reg = ffs_registry if ffs_registry is not None else get_ffs_registry()

    rows: list[dict[str, Any]] = []
    for rec in res_reg.list_reservoirs():
        rows.append(
            {
                "dataset": "reservoir",
                "station_code": rec.reservoir_id,
                "station_name": rec.name,
                "agency": "CWC",
                "state": rec.state,
                "district": rec.district,
                "basin": rec.basin,
                "sub_basin": rec.sub_basin,
                "latitude": rec.latitude,
                "longitude": rec.longitude,
                "mode": None,
                "well_type": None,
                "well_depth_m": None,
                "aquifer_type": None,
                "station_status": None,
                "reservoir_id": rec.reservoir_id,
                "ffs_station_code": rec.ffs_station_code,
                "frl_m": rec.frl_m,
                "live_cap_bcm": rec.live_cap_bcm,
            }
        )

    for st in ffs_reg.list_stations():
        rows.append(
            {
                "dataset": "reservoir_operations",
                "station_code": st.station_code,
                "station_name": st.name,
                "agency": "CWC",
                "state": st.state,
                "district": st.district,
                "basin": st.basin,
                "sub_basin": None,
                "latitude": st.latitude,
                "longitude": st.longitude,
                "mode": None,
                "well_type": None,
                "well_depth_m": None,
                "aquifer_type": None,
                "station_status": None,
                "reservoir_id": st.reservoir_id,
                "ffs_station_code": st.station_code,
                "frl_m": st.frl_m,
                "live_cap_bcm": None,
            }
        )

    if not rows:
        return StationCatalog.empty_frame()
    return _normalize_catalog_frame(pd.DataFrame(rows, columns=CATALOG_COLUMNS))


def _resolve_target_districts(
    registry: LocationRegistry,
    states: list[str] | None,
    districts: list[str] | None,
) -> list[tuple[str, DistrictRecord]]:
    targets: list[tuple[str, DistrictRecord]] = []
    seen: set[tuple[str, str, tuple[int, ...]]] = set()

    def add_record(rec: DistrictRecord) -> None:
        key = (rec.state_code, rec.name, rec.ids)
        if key not in seen:
            seen.add(key)
            targets.append((rec.state, rec))

    if states is None and districts is None:
        for rec in registry.list_districts():
            add_record(rec)
        return targets

    if districts is None:
        assert states is not None
        for st_query in states:
            state_rec = registry.resolve_state(st_query)
            for rec in state_rec.districts:
                add_record(rec)
        return targets

    if states is None:
        for dt_query in districts:
            for rec in registry.resolve_district_variants(dt_query, state=None):
                add_record(rec)
        return targets

    resolved_states = [registry.resolve_state(st_query).state for st_query in states]
    if len(resolved_states) == 1:
        for dt_query in districts:
            for rec in registry.resolve_district_variants(dt_query, state=resolved_states[0]):
                add_record(rec)
        return targets

    for dt_query in districts:
        matched_any = False
        for state_name in resolved_states:
            try:
                variants = registry.resolve_district_variants(dt_query, state=state_name)
            except LocationNotFoundError:
                continue
            matched_any = True
            for rec in variants:
                add_record(rec)
        if not matched_any:
            raise LocationNotFoundError(
                f"Unknown district {dt_query!r} in states: {', '.join(resolved_states)}."
            )
    return targets


def _colliding_district_slugs(registry: LocationRegistry) -> set[tuple[str, str]]:
    counts = Counter((_slug(rec.state), _slug(rec.name)) for rec in registry.list_districts())
    return {pair for pair, count in counts.items() if count > 1}


def _district_slug(
    district_rec: DistrictRecord,
    colliding_slugs: set[tuple[str, str]],
) -> str:
    st_slug = _slug(district_rec.state)
    dt_slug = _slug(district_rec.name)
    if (st_slug, dt_slug) in colliding_slugs and district_rec.ids:
        return f"{dt_slug}_{district_rec.ids[0]}"
    return dt_slug


def _checkpoint_file_path(
    ckpt_dir: Path,
    state_name: str,
    district_rec: DistrictRecord,
    agency_name: str,
    colliding_slugs: set[tuple[str, str]],
) -> Path:
    st_slug = _slug(state_name)
    dt_slug = _district_slug(district_rec, colliding_slugs)
    ag_slug = _slug(agency_name)
    return ckpt_dir / f"{st_slug}__{dt_slug}__{ag_slug}.parquet"


def _agencies_cache_path(
    ckpt_dir: Path,
    state_name: str,
    district_rec: DistrictRecord,
    colliding_slugs: set[tuple[str, str]],
) -> Path:
    st_slug = _slug(state_name)
    dt_slug = _district_slug(district_rec, colliding_slugs)
    return ckpt_dir / f"{st_slug}__{dt_slug}__agencies.json"


def _map_groundwater_stations_to_catalog(
    stations_df: pd.DataFrame,
    *,
    state_name: str,
    district_name: str,
    agency_name: str,
) -> pd.DataFrame:
    if stations_df.empty:
        return StationCatalog.empty_frame()
    rows: list[dict[str, Any]] = []
    for rec in stations_df.to_dict(orient="records"):
        station_code = _clean_text(rec.get("station_code"))
        if station_code is None:
            continue
        rows.append(
            {
                "dataset": "groundwater",
                "station_code": station_code,
                "station_name": _clean_text(rec.get("station_name")),
                "agency": _clean_text(rec.get("agency")) or agency_name,
                "state": _clean_text(rec.get("state")) or state_name,
                "district": _clean_text(rec.get("district")) or district_name,
                "basin": None,
                "sub_basin": None,
                "latitude": _to_finite_float(rec.get("latitude")),
                "longitude": _to_finite_float(rec.get("longitude")),
                "mode": _clean_text(rec.get("mode")),
                "well_type": _clean_text(rec.get("well_type")),
                "well_depth_m": _to_finite_float(rec.get("well_depth_m")),
                "aquifer_type": _clean_text(rec.get("aquifer_type")),
                "station_status": _clean_text(rec.get("station_status")),
                "reservoir_id": None,
                "ffs_station_code": None,
                "frl_m": None,
                "live_cap_bcm": None,
            }
        )
    if not rows:
        return StationCatalog.empty_frame()
    return _normalize_catalog_frame(pd.DataFrame(rows, columns=CATALOG_COLUMNS))


def _dedupe_and_sort_catalog(df: pd.DataFrame) -> pd.DataFrame:
    normalized = _normalize_catalog_frame(df)
    if normalized.empty:
        return normalized
    has_coords = normalized["latitude"].notna() & normalized["longitude"].notna()
    has_sub = normalized["sub_basin"].notna()
    work = normalized.assign(
        _missing_coords=~has_coords,
        _missing_sub=~has_sub,
    )
    work = work.sort_values(
        ["dataset", "station_code", "agency", "_missing_coords", "_missing_sub"],
        kind="mergesort",
        na_position="last",
    )
    work = work.drop_duplicates(
        subset=["dataset", "station_code", "agency"],
        keep="first",
    )
    work = work.drop(columns=["_missing_coords", "_missing_sub"])
    work = work.sort_values(
        ["dataset", "state", "district", "station_code", "agency"],
        kind="mergesort",
        na_position="last",
    ).reset_index(drop=True)
    return work[CATALOG_COLUMNS]


def _page_size_ladder(page_size: int) -> tuple[int, ...]:
    size = int(page_size)
    if size < 1:
        raise ValueError("page_size must be >= 1")
    return (size, *(step for step in _PAGE_SIZE_FALLBACKS if step < size))


def _paginate_dataset_with_empty_retries(
    client: WrisClient,
    path: str,
    base_params: dict[str, Any],
    page_size: int,
    *,
    empty_retries: int = 2,
    empty_retry_delay: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    all_rows: list[dict[str, Any]] = []
    page = 0
    max_empty_retries = max(int(empty_retries), 0)
    base_delay = max(float(empty_retry_delay), 0.0)
    while True:
        params = dict(base_params)
        params["download"] = "false"
        params["page"] = str(page)
        params["size"] = str(page_size)
        rows: list[dict[str, Any]] = []
        for empty_attempt in range(max_empty_retries + 1):
            rows = client.post_dataset(path, params)
            if rows:
                break
            if empty_attempt < max_empty_retries and base_delay > 0.0:
                sleep_fn(base_delay * (empty_attempt + 1))
        if not rows:
            break
        all_rows.extend(rows)
        if len(rows) < page_size:
            break
        page += 1
    return all_rows


def _fetch_stations_with_page_fallback(
    client: WrisClient,
    path: str,
    base_params: dict[str, Any],
    page_size: int,
    *,
    empty_retries: int = 2,
    empty_retry_delay: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    log_lock: threading.Lock | None = None,
) -> list[dict[str, Any]]:
    ladder = _page_size_ladder(page_size)
    last_error: Exception | None = None
    for idx, size in enumerate(ladder):
        try:
            return _paginate_dataset_with_empty_retries(
                client,
                path,
                base_params,
                page_size=size,
                empty_retries=empty_retries,
                empty_retry_delay=empty_retry_delay,
                sleep_fn=sleep_fn,
            )
        except GeoBlockError:
            raise
        except (ApiError, requests.RequestException, TimeoutError, OSError) as exc:
            last_error = exc
            if idx + 1 < len(ladder):
                next_size = ladder[idx + 1]
                msg = (
                    f"[fallback] {base_params.get('stateName', '')} / "
                    f"{base_params.get('districtName', '')} / "
                    f"{base_params.get('agencyName', '')}: "
                    f"page_size={size} failed ({exc}); retrying with page_size={next_size}"
                )
                if log_lock is not None:
                    with log_lock:
                        print(msg, file=sys.stderr)
                else:
                    print(msg, file=sys.stderr)
                continue
            raise
    assert last_error is not None
    raise last_error


def _run_parallel_ordered(
    executor: concurrent.futures.ThreadPoolExecutor,
    fn: Callable[[Any], Any],
    items: Sequence[Any],
) -> list[Any]:
    results: list[Any] = [None] * len(items)
    future_to_idx = {
        executor.submit(fn, item): idx for idx, item in enumerate(items)
    }
    try:
        for future in concurrent.futures.as_completed(future_to_idx):
            idx = future_to_idx[future]
            results[idx] = future.result()
    except BaseException:
        for pending in future_to_idx:
            pending.cancel()
        raise
    return results


def harvest_groundwater_stations(
    *,
    states: Sequence[str] | str | None = None,
    districts: Sequence[str] | str | None = None,
    agencies: Sequence[str] | str = ("CGWB",),
    start: str = "2023-01-01",
    end: str = "2024-12-31",
    checkpoint_dir: Path | str | None = None,
    proxy: str | None = None,
    rate_limit: float = 2.0,
    page_size: int = 200000,
    workers: int = 3,
    empty_retries: int = 2,
    empty_retry_delay: float | None = None,
    client: WrisClient | None = None,
    registry: LocationRegistry | None = None,
) -> pd.DataFrame:
    page_size_int = int(page_size)
    if page_size_int < 1:
        raise ValueError("page_size must be >= 1")
    workers_int = int(workers)
    if workers_int < 1:
        raise ValueError("workers must be >= 1")
    empty_retries_int = max(int(empty_retries), 0)
    if empty_retry_delay is None:
        effective_empty_delay = 0.0 if client is not None else 1.0
    else:
        effective_empty_delay = max(float(empty_retry_delay), 0.0)

    loc_registry = registry if registry is not None else get_registry()
    state_list = _normalize_optional_list(states)
    district_list = _normalize_optional_list(districts)
    agency_list = _normalize_optional_list(agencies)
    if not agency_list:
        raise ValueError("agencies must contain at least one agency name or 'all'")

    start_ts = _parse_date(start, is_end=False)
    end_ts = _parse_date(end, is_end=True)
    if start_ts > end_ts:
        raise ValueError(
            f"start date ({start_ts.date()}) must be on or before end date ({end_ts.date()})"
        )
    start_iso = start_ts.strftime("%Y-%m-%d")
    end_iso = end_ts.strftime("%Y-%m-%d")

    targets = _resolve_target_districts(loc_registry, state_list, district_list)
    if not targets:
        return StationCatalog.empty_frame()

    spec = get_dataset("groundwater")
    assert spec.admin_path is not None
    admin_path = spec.admin_path
    adapter = GroundwaterAdapter()
    ckpt_dir = Path(checkpoint_dir) if checkpoint_dir is not None else None
    colliding_slugs = _colliding_district_slugs(loc_registry)

    needs_discovery = any(item.lower() == "all" for item in agency_list)
    static_extras = [item for item in agency_list if item.lower() != "all"]

    use_concurrent = client is None and workers_int > 1
    shared_limiter = TokenBucket(float(rate_limit))
    client_lock = threading.Lock()
    log_lock = threading.Lock()
    progress_lock = threading.Lock()
    owned_clients: list[WrisClient] = []
    thread_local = threading.local()
    completed_count = 0

    def get_client() -> WrisClient:
        if client is not None:
            return client
        existing = getattr(thread_local, "client", None)
        if existing is not None:
            return existing
        client_cfg = dataclasses.replace(get_config(), rate_limit=float(rate_limit))
        created = WrisClient(config=client_cfg, proxy=proxy)
        if hasattr(created, "_limiter"):
            created._limiter = shared_limiter
        thread_local.client = created
        with client_lock:
            owned_clients.append(created)
        return created

    def resolve_target_agencies(
        target: tuple[str, DistrictRecord],
    ) -> list[tuple[str, DistrictRecord, str]]:
        state_name, district_rec = target
        resolved_agencies: list[str]
        if needs_discovery:
            cache_json = (
                _agencies_cache_path(ckpt_dir, state_name, district_rec, colliding_slugs)
                if ckpt_dir is not None
                else None
            )
            discovered: list[str]
            if cache_json is not None and cache_json.is_file():
                loaded = json.loads(cache_json.read_text(encoding="utf-8"))
                discovered = [str(item).strip() for item in loaded if str(item).strip()]
            else:
                records = _fetch_district_agency_records(get_client(), spec, district_rec)
                discovered = sorted({name for _, name in records})
                if not discovered and spec.default_agency is not None:
                    discovered = [spec.default_agency]
                if cache_json is not None:
                    _atomic_write_text(cache_json, json.dumps(discovered))
            resolved_agencies = list(discovered)
            for extra in static_extras:
                if extra not in resolved_agencies:
                    resolved_agencies.append(extra)
        else:
            resolved_agencies = list(agency_list)
        return [(state_name, district_rec, agency_name) for agency_name in resolved_agencies]

    def run_task(
        task: tuple[str, DistrictRecord, str],
        total_tasks: int,
    ) -> pd.DataFrame:
        nonlocal completed_count
        state_name, district_rec, agency_name = task
        ckpt_path = (
            _checkpoint_file_path(
                ckpt_dir,
                state_name,
                district_rec,
                agency_name,
                colliding_slugs,
            )
            if ckpt_dir is not None
            else None
        )
        if ckpt_path is not None and ckpt_path.is_file():
            station_cat_df = _normalize_catalog_frame(pd.read_parquet(ckpt_path))
        else:
            base_params = {
                "stateName": state_name,
                "districtName": district_rec.name,
                "agencyName": agency_name,
                "startdate": start_iso,
                "enddate": end_iso,
            }
            try:
                raw_records = _fetch_stations_with_page_fallback(
                    get_client(),
                    admin_path,
                    base_params,
                    page_size_int,
                    empty_retries=empty_retries_int,
                    empty_retry_delay=effective_empty_delay,
                    log_lock=log_lock,
                )
            except GeoBlockError:
                raise
            except (ApiError, requests.RequestException, TimeoutError, OSError) as exc:
                with progress_lock:
                    completed_count += 1
                    current = completed_count
                    if ckpt_dir is not None:
                        ckpt_dir.mkdir(parents=True, exist_ok=True)
                        error_entry = {
                            "state": state_name,
                            "district": district_rec.name,
                            "agency": agency_name,
                            "error": str(exc),
                        }
                        with (ckpt_dir / "errors.jsonl").open("a", encoding="utf-8") as fh:
                            fh.write(json.dumps(error_entry) + "\n")
                with log_lock:
                    print(
                        f"[{current}/{total_tasks}] WARNING {state_name} / {district_rec.name} / {agency_name} failed: {exc}",
                        file=sys.stderr,
                    )
                return StationCatalog.empty_frame()
            norm_df = adapter.normalize_records(
                raw_records,
                start=start_ts,
                end=end_ts,
                mode="all",
                normalize_sign=True,
                include_elevation=True,
            )
            stations_df = stations_from_dataframe(norm_df)
            station_cat_df = _map_groundwater_stations_to_catalog(
                stations_df,
                state_name=state_name,
                district_name=district_rec.name,
                agency_name=agency_name,
            )
            if ckpt_path is not None:
                write_catalog_parquet(station_cat_df, ckpt_path)

        with progress_lock:
            completed_count += 1
            current = completed_count
        with log_lock:
            print(
                f"[{current}/{total_tasks}] {state_name} / {district_rec.name} / {agency_name} -> {len(station_cat_df)} stations",
                file=sys.stderr,
            )
        return station_cat_df

    frames: list[pd.DataFrame] = []
    try:
        tasks: list[tuple[str, DistrictRecord, str]] = []
        if use_concurrent:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers_int) as executor:
                if needs_discovery and len(targets) > 1:
                    for target_tasks in _run_parallel_ordered(
                        executor,
                        resolve_target_agencies,
                        targets,
                    ):
                        tasks.extend(target_tasks)
                else:
                    for target in targets:
                        tasks.extend(resolve_target_agencies(target))

                total_tasks = len(tasks)
                if total_tasks > 1:
                    ordered_frames = _run_parallel_ordered(
                        executor,
                        lambda task: run_task(task, total_tasks),
                        tasks,
                    )
                    frames = [df for df in ordered_frames if not df.empty]
                else:
                    for task in tasks:
                        station_cat_df = run_task(task, total_tasks)
                        if not station_cat_df.empty:
                            frames.append(station_cat_df)
        else:
            for target in targets:
                tasks.extend(resolve_target_agencies(target))
            total_tasks = len(tasks)
            for task in tasks:
                station_cat_df = run_task(task, total_tasks)
                if not station_cat_df.empty:
                    frames.append(station_cat_df)
    finally:
        for owned in owned_clients:
            owned.close()

    if not frames:
        return StationCatalog.empty_frame()
    return _dedupe_and_sort_catalog(pd.concat(frames, ignore_index=True))


def build_catalog_frame_with_audit(
    gw_df: pd.DataFrame | None = None,
    *,
    reservoir_df: pd.DataFrame | None = None,
    ffs_df: pd.DataFrame | None = None,
    polygon_features: list[dict[str, Any]] | None = None,
    basin_registry: BasinRegistry | None = None,
    coastal_tolerance_deg: float = 0.05,
    state_features: list[dict[str, Any]] | None = None,
    coord_overrides: dict[str, dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    default_res_all: pd.DataFrame | None = None
    if reservoir_df is None or ffs_df is None:
        default_res_all = reservoir_catalog_rows()

    if reservoir_df is None:
        assert default_res_all is not None
        res_part = default_res_all.loc[
            default_res_all["dataset"] == "reservoir"
        ].reset_index(drop=True)
    else:
        res_part = _normalize_catalog_frame(reservoir_df)

    if ffs_df is None:
        assert default_res_all is not None
        ffs_part = default_res_all.loc[
            default_res_all["dataset"] == "reservoir_operations"
        ].reset_index(drop=True)
    else:
        ffs_part = _normalize_catalog_frame(ffs_df)

    gw_part = (
        _normalize_catalog_frame(gw_df)
        if gw_df is not None
        else StationCatalog.empty_frame()
    )

    gw_part, audit_df = clean_catalog_coordinates(
        gw_part,
        state_features=state_features,
        overrides=coord_overrides,
    )

    if polygon_features:
        gw_part = assign_basins_to_points(
            gw_part,
            polygon_features,
            basin_registry=basin_registry,
            coastal_tolerance_deg=coastal_tolerance_deg,
        )
        ffs_part = assign_basins_to_points(
            ffs_part,
            polygon_features,
            basin_registry=basin_registry,
            coastal_tolerance_deg=coastal_tolerance_deg,
        )
        res_part = assign_basins_to_points(
            res_part,
            polygon_features,
            basin_registry=basin_registry,
            coastal_tolerance_deg=coastal_tolerance_deg,
        )

    non_empty = [part for part in (gw_part, res_part, ffs_part) if not part.empty]
    if not non_empty:
        return StationCatalog.empty_frame(), audit_df
    return _dedupe_and_sort_catalog(pd.concat(non_empty, ignore_index=True)), audit_df


def build_catalog_frame(
    gw_df: pd.DataFrame | None = None,
    *,
    reservoir_df: pd.DataFrame | None = None,
    ffs_df: pd.DataFrame | None = None,
    polygon_features: list[dict[str, Any]] | None = None,
    basin_registry: BasinRegistry | None = None,
    coastal_tolerance_deg: float = 0.05,
    state_features: list[dict[str, Any]] | None = None,
    coord_overrides: dict[str, dict[str, Any]] | None = None,
) -> pd.DataFrame:
    catalog_df, _ = build_catalog_frame_with_audit(
        gw_df,
        reservoir_df=reservoir_df,
        ffs_df=ffs_df,
        polygon_features=polygon_features,
        basin_registry=basin_registry,
        coastal_tolerance_deg=coastal_tolerance_deg,
        state_features=state_features,
        coord_overrides=coord_overrides,
    )
    return catalog_df


def _catalog_frame_to_table(df: pd.DataFrame) -> pa.Table:
    work = _normalize_catalog_frame(df)
    prepared: dict[str, Any] = {}
    for col in CATALOG_COLUMNS:
        if col in _CATALOG_FLOAT_COLUMNS:
            prepared[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
        else:
            prepared[col] = [
                None if (val is None or pd.isna(val)) else str(val)
                for val in work[col].tolist()
            ]
    return pa.Table.from_pandas(
        pd.DataFrame(prepared, columns=CATALOG_COLUMNS),
        schema=_CATALOG_ARROW_SCHEMA,
        preserve_index=False,
    )


def write_catalog_parquet(
    df: pd.DataFrame,
    out_path: Path | str,
    *,
    compression: str = "zstd",
) -> Path:
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    table = _catalog_frame_to_table(df)
    tmp_path = target.parent / f".{target.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        try:
            pq.write_table(table, tmp_path, compression=compression)
        except Exception:
            if compression == "snappy":
                raise
            pq.write_table(table, tmp_path, compression="snappy")
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return target


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be >= 1")
    return parsed


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build unified India-WRIS station catalog Parquet."
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output Parquet path for station_catalog.parquet.",
    )
    parser.add_argument(
        "--states",
        nargs="+",
        default=None,
        help="Optional state filter (space or comma separated).",
    )
    parser.add_argument(
        "--districts",
        nargs="+",
        default=None,
        help="Optional district filter (space or comma separated).",
    )
    parser.add_argument(
        "--agencies",
        nargs="+",
        default=["CGWB"],
        help="Agency name(s) or 'all' for dynamic discovery (default: CGWB).",
    )
    parser.add_argument(
        "--start",
        type=str,
        default="2023-01-01",
        help="Start date for groundwater station harvest (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--end",
        type=str,
        default="2024-12-31",
        help="End date for groundwater station harvest (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--polygons-cache",
        type=Path,
        default=None,
        help="Optional local GeoJSON cache path for WRIS sub-basin polygons.",
    )
    parser.add_argument(
        "--checkpoint-dir",
        type=Path,
        default=None,
        help="Optional checkpoint directory for resumable groundwater harvesting.",
    )
    parser.add_argument(
        "--proxy",
        type=str,
        default=None,
        help="Optional HTTP/SOCKS5 proxy URL.",
    )
    parser.add_argument(
        "--rate-limit",
        type=float,
        default=2.0,
        help="WRIS API rate limit in requests per second (default: 2.0).",
    )
    parser.add_argument(
        "--page-size",
        type=_positive_int,
        default=200000,
        help="WRIS dataset API page size for groundwater harvesting (default: 200000).",
    )
    parser.add_argument(
        "--workers",
        type=_positive_int,
        default=3,
        help="Number of concurrent worker threads for groundwater harvesting (default: 3).",
    )
    parser.add_argument(
        "--skip-groundwater",
        action="store_true",
        help="Skip groundwater harvesting and build reservoir/FFS entries only.",
    )
    parser.add_argument(
        "--skip-polygons",
        action="store_true",
        help="Skip fetching/applying sub-basin polygon assignment.",
    )
    parser.add_argument(
        "--states-geojson",
        type=Path,
        default=None,
        help="Optional local Survey of India states GeoJSON path for coordinate validation.",
    )
    parser.add_argument(
        "--overrides",
        type=Path,
        default=None,
        help="Optional coordinate overrides JSON path (defaults to bundled coord_overrides.json).",
    )
    parser.add_argument(
        "--coord-audit-out",
        type=Path,
        default=None,
        help="Optional CSV path to write coordinate hygiene audit rows.",
    )
    parser.add_argument(
        "--from-checkpoints",
        action="store_true",
        help="Rebuild groundwater catalog directly from cached Parquet checkpoints with zero network calls.",
    )
    return parser


def _write_coord_audit_csv(audit_df: pd.DataFrame, out_path: Path | str) -> Path:
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f".{target.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        audit_df.to_csv(tmp_path, index=False)
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)
    if args.from_checkpoints and not args.skip_groundwater and args.checkpoint_dir is None:
        parser.error("--from-checkpoints requires --checkpoint-dir")

    polygon_features: list[dict[str, Any]] | None = None
    if not args.skip_polygons:
        polygon_features = fetch_sub_basin_polygons(
            proxy=args.proxy,
            cache_path=args.polygons_cache,
        )

    state_features: list[dict[str, Any]] | None = None
    if args.states_geojson is not None:
        state_features = _read_cached_geojson_features(args.states_geojson)

    coord_overrides = load_coord_overrides(args.overrides)

    gw_df: pd.DataFrame | None = None
    if not args.skip_groundwater:
        if args.from_checkpoints:
            assert args.checkpoint_dir is not None
            gw_df = load_groundwater_checkpoints(args.checkpoint_dir)
        else:
            gw_df = harvest_groundwater_stations(
                states=args.states,
                districts=args.districts,
                agencies=args.agencies,
                start=args.start,
                end=args.end,
                checkpoint_dir=args.checkpoint_dir,
                proxy=args.proxy,
                rate_limit=args.rate_limit,
                page_size=args.page_size,
                workers=args.workers,
            )

    catalog_df, audit_df = build_catalog_frame_with_audit(
        gw_df,
        polygon_features=polygon_features,
        state_features=state_features,
        coord_overrides=coord_overrides,
    )
    written_path = write_catalog_parquet(catalog_df, args.out)
    audit_written: Path | None = None
    if args.coord_audit_out is not None:
        audit_written = _write_coord_audit_csv(audit_df, args.coord_audit_out)

    dataset_counts = (
        catalog_df["dataset"].value_counts(dropna=False).to_dict()
        if not catalog_df.empty
        else {}
    )
    audit_counts = (
        audit_df["action"].value_counts(dropna=False).to_dict()
        if not audit_df.empty
        else {}
    )
    summary: dict[str, Any] = {
        "out": str(written_path),
        "total_rows": int(len(catalog_df)),
        "dataset_counts": {str(k): int(v) for k, v in dataset_counts.items()},
        "with_basin": int(catalog_df["basin"].notna().sum()),
        "with_sub_basin": int(catalog_df["sub_basin"].notna().sum()),
        "with_coords": int(
            (catalog_df["latitude"].notna() & catalog_df["longitude"].notna()).sum()
        ),
        "coord_audit_counts": {str(k): int(v) for k, v in audit_counts.items()},
    }
    if audit_written is not None:
        summary["coord_audit_out"] = str(audit_written)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
