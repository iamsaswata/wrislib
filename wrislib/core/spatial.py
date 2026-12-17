from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.errors import GEOSException
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

EARTH_RADIUS_KM: float = 6371.0088


def _extract_numeric_tuple(
    value: Any,
    *,
    length: int,
    name: str,
    format_desc: str,
) -> tuple[float, ...]:
    if isinstance(value, (str, bytes, bytearray, dict)) or not hasattr(value, "__len__"):
        raise TypeError(f"{name} must be a {length}-tuple of {format_desc}")
    if len(value) != length:
        raise ValueError(f"{name} must be a {length}-tuple of {format_desc}")
    result: list[float] = []
    for item in value:
        if isinstance(item, (bool, np.bool_, str, bytes, bytearray, dict)):
            raise TypeError(f"{name} values must be real numbers, not {type(item).__name__}")
        result.append(float(item))
    return tuple(result)


def validate_near(near: tuple[float, float, float]) -> tuple[float, float, float]:
    lat, lon, radius_km = _extract_numeric_tuple(
        near,
        length=3,
        name="near",
        format_desc="(latitude, longitude, radius_km)",
    )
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
    min_lon, min_lat, max_lon, max_lat = _extract_numeric_tuple(
        bbox,
        length=4,
        name="bbox",
        format_desc="(min_lon, min_lat, max_lon, max_lat)",
    )
    if not all(math.isfinite(v) for v in (min_lon, min_lat, max_lon, max_lat)):
        raise ValueError("bbox values must be finite numbers")
    if min_lon < -180.0 or min_lon > 180.0 or max_lon < -180.0 or max_lon > 180.0:
        raise ValueError(
            f"bbox longitude out of range [-180, 180]: ({min_lon}, {max_lon})"
        )
    if min_lat < -90.0 or min_lat > 90.0 or max_lat < -90.0 or max_lat > 90.0:
        raise ValueError(
            f"bbox latitude out of range [-90, 90]: ({min_lat}, {max_lat})"
        )
    if min_lon > max_lon:
        raise ValueError(f"bbox min_lon ({min_lon}) must be <= max_lon ({max_lon})")
    if min_lat > max_lat:
        raise ValueError(f"bbox min_lat ({min_lat}) must be <= max_lat ({max_lat})")
    return min_lon, min_lat, max_lon, max_lat


def _repair_geometry(geom: BaseGeometry) -> BaseGeometry:
    try:
        return shapely.make_valid(geom) if not geom.is_valid else geom
    except GEOSException as exc:
        raise ValueError(f"Invalid geometry: {exc}") from exc


def _reproject_geoseries(series: gpd.GeoSeries) -> gpd.GeoSeries:
    if series.crs is not None and not series.crs.equals("EPSG:4326"):
        return series.to_crs("EPSG:4326")
    return series


def _union_geoseries(series: gpd.GeoSeries) -> BaseGeometry:
    reprojected = _reproject_geoseries(series)
    geoms = [
        repaired
        for geom in reprojected.tolist()
        if isinstance(geom, BaseGeometry)
        and not geom.is_empty
        and not (repaired := _repair_geometry(geom)).is_empty
    ]
    if not geoms:
        raise ValueError("geometry cannot be empty")
    try:
        merged = unary_union(geoms)
    except GEOSException as exc:
        raise ValueError(f"Invalid geometry: {exc}") from exc
    if merged is None or merged.is_empty:
        raise ValueError("geometry cannot be empty")
    merged = _repair_geometry(merged)
    if merged is None or merged.is_empty:
        raise ValueError("geometry cannot be empty")
    return merged


def validate_geometry(geometry: Any) -> BaseGeometry:
    if isinstance(geometry, BaseGeometry):
        if geometry.is_empty:
            raise ValueError("geometry cannot be empty")
        repaired = _repair_geometry(geometry)
        if repaired is None or repaired.is_empty:
            raise ValueError("geometry cannot be empty")
        return repaired
    if isinstance(geometry, gpd.GeoDataFrame):
        if geometry.empty:
            raise ValueError("geometry cannot be empty")
        try:
            active_geom = geometry.geometry
        except AttributeError as exc:
            raise ValueError(
                "GeoDataFrame has no active geometry column set; call gdf.set_geometry(...) first."
            ) from exc
        return _union_geoseries(active_geom)
    if isinstance(geometry, gpd.GeoSeries):
        if geometry.empty:
            raise ValueError("geometry cannot be empty")
        return _union_geoseries(geometry)
    if isinstance(geometry, (str, Path)):
        text = str(geometry).strip()
        if not text:
            raise ValueError("geometry path cannot be empty")
        path = Path(text).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Geometry file not found: {path}")
        gdf = gpd.read_file(path)
        if gdf.empty:
            raise ValueError(f"Geometry file contains no features: {path}")
        try:
            active_geom = gdf.geometry
        except AttributeError as exc:
            raise ValueError(
                "GeoDataFrame has no active geometry column set; call gdf.set_geometry(...) first."
            ) from exc
        return _union_geoseries(active_geom)
    raise TypeError(
        f"Unsupported geometry type: {type(geometry).__name__}. "
        "Expected a shapely geometry, GeoSeries, GeoDataFrame, or vector file path."
    )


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


def _apply_spatial_filters(
    df: pd.DataFrame,
    *,
    validated_near: tuple[float, float, float] | None = None,
    validated_bbox: tuple[float, float, float, float] | None = None,
    validated_geom: BaseGeometry | None = None,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    include_distance: bool = True,
) -> pd.DataFrame:
    if validated_near is None and validated_bbox is None and validated_geom is None:
        return df.copy().reset_index(drop=True)
    missing = [col for col in (lat_col, lon_col) if col not in df.columns]
    if missing:
        raise KeyError(f"Missing required coordinate column(s): {missing}")
    if df.empty:
        out = df.copy().reset_index(drop=True)
        if validated_near is not None and include_distance and "distance_km" not in out.columns:
            out["distance_km"] = pd.Series(dtype="float64")
        return out
    work = df.copy()
    lat = pd.to_numeric(work[lat_col], errors="coerce")
    lon = pd.to_numeric(work[lon_col], errors="coerce")
    mask = lat.notna() & lon.notna()
    if validated_bbox is not None:
        min_lon, min_lat, max_lon, max_lat = validated_bbox
        mask &= (lon >= min_lon) & (lon <= max_lon) & (lat >= min_lat) & (lat <= max_lat)
    if validated_geom is not None:
        minx, miny, maxx, maxy = validated_geom.bounds
        cand_mask = mask & (lon >= minx) & (lon <= maxx) & (lat >= miny) & (lat <= maxy)
        geom_hit = np.zeros(len(work), dtype=bool)
        cand_idx = np.flatnonzero(cand_mask.to_numpy(dtype=bool, copy=False))
        if len(cand_idx) > 0:
            shapely.prepare(validated_geom)
            pts = shapely.points(
                lon.to_numpy(dtype="float64")[cand_idx],
                lat.to_numpy(dtype="float64")[cand_idx],
            )
            geom_hit[cand_idx] = shapely.covers(validated_geom, pts)
        mask &= pd.Series(geom_hit, index=work.index, dtype="bool")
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
        if include_distance:
            result["distance_km"] = dist_series.loc[mask]
            return result.sort_values("distance_km", kind="mergesort").reset_index(drop=True)
        order = np.argsort(dist_series.loc[mask].to_numpy(dtype="float64"), kind="mergesort")
        return result.iloc[order].reset_index(drop=True)
    return work.loc[mask].copy().reset_index(drop=True)


def filter_spatial(
    df: pd.DataFrame,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    include_distance: bool = True,
) -> pd.DataFrame:
    validated_near = validate_near(near) if near is not None else None
    validated_bbox = validate_bbox(bbox) if bbox is not None else None
    validated_geom = validate_geometry(geometry) if geometry is not None else None
    return _apply_spatial_filters(
        df,
        validated_near=validated_near,
        validated_bbox=validated_bbox,
        validated_geom=validated_geom,
        lat_col=lat_col,
        lon_col=lon_col,
        include_distance=include_distance,
    )


__all__ = [
    "EARTH_RADIUS_KM",
    "filter_spatial",
    "haversine_km",
    "validate_bbox",
    "validate_geometry",
    "validate_near",
]
