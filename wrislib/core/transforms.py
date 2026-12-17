from __future__ import annotations

import datetime
import json
import math
import sys
import warnings
from pathlib import Path
from typing import Any

import pandas as pd

from .dates import parse_timestamps
from .spatial import filter_spatial

SEASON_BY_MONTH: dict[int, str] = {
    1: "winter",
    2: "winter",
    3: "pre_monsoon",
    4: "pre_monsoon",
    5: "pre_monsoon",
    6: "monsoon",
    7: "monsoon",
    8: "monsoon",
    9: "monsoon",
    10: "post_monsoon",
    11: "post_monsoon",
    12: "post_monsoon",
}

SEASON_ORDER: tuple[str, ...] = (
    "winter",
    "pre_monsoon",
    "monsoon",
    "post_monsoon",
)
_SEASON_RANK: dict[str, int] = {name: idx for idx, name in enumerate(SEASON_ORDER)}

SEASONAL_METADATA_COLUMNS: tuple[str, ...] = (
    "station_code",
    "station_name",
    "reservoir_id",
    "reservoir_name",
    "ffs_station_code",
    "state",
    "district",
    "basin",
    "sub_basin",
    "river",
    "agency",
    "mode",
    "latitude",
    "longitude",
)

_SUPPORTED_EXPORT_FORMATS: frozenset[str] = frozenset(
    {"csv", "parquet", "json", "geojson"}
)
_SUPPORTED_OUT_EXTENSIONS: frozenset[str] = frozenset(
    {".parquet", ".csv", ".json", ".geojson"}
)


def _validate_out_path(out: str | Path | None) -> Path | None:
    if out is None:
        return None
    out_path = Path(out)
    ext = out_path.suffix.lower()
    if ext not in _SUPPORTED_OUT_EXTENSIONS:
        raise ValueError(
            f"Unsupported output extension {ext!r}. Supported: {sorted(_SUPPORTED_OUT_EXTENSIONS)}."
        )
    return out_path

_TIME_COL_CANDIDATES: tuple[str, ...] = ("datetime", "date")
_ID_COL_CANDIDATES: tuple[str, ...] = (
    "station_code",
    "ffs_station_code",
    "reservoir_id",
    "reservoir_name",
)
_STATION_METADATA_COLUMNS: tuple[str, ...] = (
    "station_code",
    "station_name",
    "ffs_station_code",
    "reservoir_id",
    "reservoir_name",
    "agency",
    "state",
    "district",
    "basin",
    "sub_basin",
    "river",
    "latitude",
    "longitude",
    "frl_m",
    "mwl_m",
    "live_cap_bcm",
    "well_type",
    "well_depth_m",
    "aquifer_type",
    "mode",
)


def _resolve_time_col(df: pd.DataFrame, col: str | None) -> str:
    if col is not None:
        return col
    for candidate in _TIME_COL_CANDIDATES:
        if candidate in df.columns:
            return candidate
    return _TIME_COL_CANDIDATES[0]


def _resolve_columns_col(df: pd.DataFrame, col: str | None) -> str:
    if col is not None:
        return col
    present = [candidate for candidate in _ID_COL_CANDIDATES if candidate in df.columns]
    if not present:
        return _ID_COL_CANDIDATES[0]
    if df.empty:
        return present[0]
    for candidate in present:
        if df[candidate].notna().all():
            if candidate == "reservoir_name" and "reservoir_id" in present:
                warnings.warn(
                    "reservoir_id contains missing values; to_wide() is pivoting on 'reservoir_name' instead.",
                    UserWarning,
                    stacklevel=3,
                )
            return candidate
    for candidate in present:
        if df[candidate].notna().any():
            if candidate == "reservoir_name" and "reservoir_id" in present:
                warnings.warn(
                    "reservoir_id contains missing values; to_wide() is pivoting on 'reservoir_name' instead.",
                    UserWarning,
                    stacklevel=3,
                )
            return candidate
    return present[0]


def to_wide(
    df: pd.DataFrame,
    *,
    value_col: str = "depth_m",
    index_col: str | None = None,
    columns_col: str | None = None,
    freq: str | None = None,
    agg: str = "mean",
) -> pd.DataFrame:
    resolved_index_col = _resolve_time_col(df, index_col)
    resolved_columns_col = _resolve_columns_col(df, columns_col)
    missing = [
        col
        for col in (resolved_index_col, resolved_columns_col, value_col)
        if col not in df.columns
    ]
    if missing:
        raise KeyError(f"Missing required column(s): {missing}")

    if df.empty:
        return pd.DataFrame(index=pd.DatetimeIndex([], name=resolved_index_col))

    selected_cols: list[str] = []
    for col in (
        resolved_index_col,
        resolved_columns_col,
        value_col,
        "datatype_code",
        "state",
    ):
        if col in df.columns and col not in selected_cols:
            selected_cols.append(col)

    work = df[selected_cols].copy().reset_index(drop=True)
    work[resolved_index_col] = parse_timestamps(work[resolved_index_col])
    work = work.dropna(subset=[resolved_index_col]).reset_index(drop=True)

    if work.empty:
        return pd.DataFrame(index=pd.DatetimeIndex([], name=resolved_index_col))

    if "datatype_code" in work.columns:
        dt_valid = work["datatype_code"].notna()
        if dt_valid.any():
            dt_subset = work.loc[dt_valid]
            dt_codes = dt_subset["datatype_code"].astype(str).str.strip()
            non_empty = dt_codes != ""
            dt_codes = dt_codes.loc[non_empty]
            dt_rows = dt_subset.loc[non_empty]
            if not dt_codes.empty:
                if freq is not None:
                    group_key: Any = dt_rows[resolved_columns_col]
                else:
                    group_key = [
                        dt_rows[resolved_columns_col],
                        dt_rows[resolved_index_col],
                    ]
                counts = dt_codes.groupby(group_key, observed=True).nunique()
                if (counts > 1).any():
                    colliding_keys = counts[counts > 1].index
                    if freq is not None:
                        colliding_mask = dt_rows[resolved_columns_col].isin(colliding_keys)
                    else:
                        pairs = pd.MultiIndex.from_arrays(
                            [
                                dt_rows[resolved_columns_col],
                                dt_rows[resolved_index_col],
                            ]
                        )
                        colliding_mask = pairs.isin(colliding_keys)
                    colliding_codes = sorted(dt_codes.loc[colliding_mask].unique().tolist())
                    warnings.warn(
                        f"Multiple datatype_code values ({', '.join(colliding_codes)}) collide per "
                        f"{resolved_columns_col}; to_wide() is aggregating them with agg={agg!r}.",
                        UserWarning,
                        stacklevel=2,
                    )

    if resolved_columns_col == "reservoir_name" and "state" in work.columns:
        state_valid = work["state"].notna()
        if state_valid.any():
            state_subset = work.loc[state_valid]
            states = state_subset["state"].astype(str).str.strip()
            non_empty = states != ""
            states = states.loc[non_empty]
            names = state_subset.loc[non_empty, "reservoir_name"]
            if not states.empty:
                state_counts = states.groupby(names, observed=True).nunique()
                colliding_names = sorted(
                    state_counts[state_counts > 1].index.astype(str).tolist()
                )
                if colliding_names:
                    preview = ", ".join(colliding_names[:5])
                    warnings.warn(
                        f"Duplicate reservoir_name across multiple states ({preview}); "
                        f"to_wide() is aggregating them with agg={agg!r}.",
                        UserWarning,
                        stacklevel=2,
                    )

    if freq is not None:
        resampled = (
            work.set_index(resolved_index_col)
            .groupby(resolved_columns_col, observed=True)[value_col]
            .resample(freq)
            .agg(agg)
        )
        if resampled.empty:
            return pd.DataFrame(index=pd.DatetimeIndex([], name=resolved_index_col))
        wide = resampled.unstack(level=0)
    else:
        wide = work.pivot_table(
            index=resolved_index_col,
            columns=resolved_columns_col,
            values=value_col,
            aggfunc=agg,
        )

    wide.index = pd.DatetimeIndex(wide.index, name=resolved_index_col)
    wide.columns.name = resolved_columns_col
    return wide.sort_index()


def seasonal_summary(
    df: pd.DataFrame,
    *,
    value_col: str = "depth_m",
    datetime_col: str | None = None,
    agg: str = "mean",
    pivot: bool = False,
) -> pd.DataFrame:
    resolved_datetime_col = _resolve_time_col(df, datetime_col)
    missing = [col for col in (resolved_datetime_col, value_col) if col not in df.columns]
    if missing:
        raise KeyError(f"Missing required column(s): {missing}")

    meta_cols = [col for col in SEASONAL_METADATA_COLUMNS if col in df.columns]

    if df.empty:
        if pivot:
            return pd.DataFrame(columns=list(meta_cols))
        return pd.DataFrame(columns=[*meta_cols, "year", "season", "value", "count"])

    work = df[[*meta_cols, resolved_datetime_col, value_col]].copy()
    work[resolved_datetime_col] = parse_timestamps(work[resolved_datetime_col])
    work = work.dropna(subset=[resolved_datetime_col])

    if work.empty:
        if pivot:
            return pd.DataFrame(columns=list(meta_cols))
        return pd.DataFrame(columns=[*meta_cols, "year", "season", "value", "count"])

    work["year"] = work[resolved_datetime_col].dt.year.astype("int64")
    work["season"] = work[resolved_datetime_col].dt.month.map(SEASON_BY_MONTH)

    group_cols = [*meta_cols, "year", "season"]
    grouped = work.groupby(group_cols, dropna=False, sort=False, observed=True)[value_col]
    tidy = grouped.agg(value=agg, count="count").reset_index()

    tidy["_season_rank"] = tidy["season"].map(_SEASON_RANK)
    sort_cols = ([meta_cols[0]] if meta_cols else []) + ["year", "_season_rank"]
    tidy = tidy.sort_values(sort_cols, kind="mergesort").drop(columns=["_season_rank"]).reset_index(drop=True)

    if not pivot:
        return tidy

    ordered_pairs = sorted(
        {(int(y), str(s)) for y, s in zip(tidy["year"], tidy["season"])},
        key=lambda item: (item[0], _SEASON_RANK[item[1]]),
    )
    ordered_periods = [f"{year}_{season}" for year, season in ordered_pairs]
    period_labels = tidy["year"].astype(int).astype(str) + "_" + tidy["season"].astype(str)

    if not meta_cols:
        row = dict(zip(period_labels, tidy["value"]))
        return pd.DataFrame([row], columns=ordered_periods)

    wide = (
        tidy.assign(_period=period_labels)
        .pivot(index=meta_cols, columns="_period", values="value")
        .reindex(columns=ordered_periods)
        .reset_index()
    )
    wide.columns.name = None
    return wide


def to_geodataframe(
    df: pd.DataFrame,
    *,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    crs: str = "EPSG:4326",
    drop_missing: bool = False,
) -> Any:
    try:
        import geopandas as gpd
        from shapely.geometry import Point
    except ImportError as exc:
        raise ImportError(
            "geopandas is required for to_geodataframe(). Install it with: pip install geopandas"
        ) from exc

    missing = [col for col in (lat_col, lon_col) if col not in df.columns]
    if missing:
        raise KeyError(f"Missing required coordinate column(s): {missing}")

    work = df.copy()
    lat = pd.to_numeric(work[lat_col], errors="coerce")
    lon = pd.to_numeric(work[lon_col], errors="coerce")
    valid = lat.notna() & lon.notna()

    if drop_missing:
        work = work.loc[valid].copy()
        lat = lat.loc[valid]
        lon = lon.loc[valid]
        geometry = gpd.points_from_xy(lon, lat)
    else:
        geometry = [
            Point(float(x), float(y)) if is_valid else None
            for x, y, is_valid in zip(lon, lat, valid)
        ]

    return gpd.GeoDataFrame(work, geometry=geometry, crs=crs)


def _to_json_scalar(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (pd.Timestamp, datetime.datetime, datetime.date)):
        if pd.isna(value):
            return None
        return value.isoformat()
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if hasattr(value, "item") and not isinstance(value, (bytes, bytearray)):
        scalar = value.item()
        if isinstance(scalar, float):
            return scalar if math.isfinite(scalar) else None
        return scalar
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _is_geodataframe(df: pd.DataFrame) -> bool:
    if type(df) is pd.DataFrame:
        return False
    gpd_mod = sys.modules.get("geopandas")
    if gpd_mod is None:
        return False
    return isinstance(df, gpd_mod.GeoDataFrame)


def _sanitize_geojson_coords(coords: Any) -> Any:
    if isinstance(coords, (list, tuple)):
        return [_sanitize_geojson_coords(item) for item in coords]
    if isinstance(coords, bool):
        raise ValueError("GeoJSON geometry contains non-numeric coordinate value.")
    if hasattr(coords, "item") and not isinstance(coords, (bytes, bytearray)):
        coords = coords.item()
    if isinstance(coords, (int, float)):
        val = float(coords)
        if not math.isfinite(val):
            raise ValueError("GeoJSON geometry contains non-finite coordinates.")
        return val
    raise ValueError(f"GeoJSON geometry contains unsupported coordinate value: {coords!r}.")


def _sanitize_geo_interface(iface: dict[str, Any]) -> dict[str, Any]:
    geom_type = iface.get("type")
    if geom_type == "GeometryCollection":
        geometries = iface.get("geometries", ())
        return {
            "type": "GeometryCollection",
            "geometries": [_sanitize_geo_interface(sub) for sub in geometries],
        }
    return {
        "type": geom_type,
        "coordinates": _sanitize_geojson_coords(iface["coordinates"]),
    }


def _serialize_geometry(geom: Any) -> dict[str, Any] | None:
    if geom is None or geom is pd.NA:
        return None
    if isinstance(geom, float) and math.isnan(geom):
        return None
    if getattr(geom, "is_empty", False):
        return None
    iface = getattr(geom, "__geo_interface__", None)
    if not isinstance(iface, dict):
        raise ValueError(
            f"Unsupported geometry object for GeoJSON export: {type(geom).__name__}."
        )
    return _sanitize_geo_interface(iface)


def _write_geodataframe_geojson(
    gdf: Any,
    out_path: Path,
    lat_col: str,
    lon_col: str,
) -> None:
    gpd_mod = sys.modules["geopandas"]
    geom_col = getattr(gdf, "_geometry_column_name", None)
    if not isinstance(geom_col, str) or geom_col not in gdf.columns:
        raise ValueError(
            "GeoDataFrame has no active geometry column set; call gdf.set_geometry(...) first."
        )

    crs = gdf.crs
    if crs is None:
        raise ValueError(
            "GeoDataFrame must have a CRS set before exporting to GeoJSON; call gdf.set_crs(...) first."
        )

    work = gdf if crs.equals("EPSG:4326") else gdf.to_crs("EPSG:4326")

    columns = list(work.columns)
    geom_idx = columns.index(geom_col)
    geom_dtype = gpd_mod.array.GeometryDtype
    prop_cols = [
        (idx, col)
        for idx, (col, dtype) in enumerate(zip(columns, work.dtypes))
        if col != geom_col and not isinstance(dtype, geom_dtype)
    ]
    has_lat_prop = any(col == lat_col for _, col in prop_cols)
    has_lon_prop = any(col == lon_col for _, col in prop_cols)

    features: list[dict[str, Any]] = []
    for row in work.itertuples(index=False, name=None):
        geometry = _serialize_geometry(row[geom_idx])
        properties = {col: _to_json_scalar(row[idx]) for idx, col in prop_cols}

        if geometry is None:
            if has_lon_prop:
                properties[lon_col] = None
            if has_lat_prop:
                properties[lat_col] = None
        elif geometry["type"] == "Point":
            coords = geometry["coordinates"]
            if has_lon_prop:
                properties[lon_col] = float(coords[0])
            if has_lat_prop:
                properties[lat_col] = float(coords[1])

        features.append(
            {
                "type": "Feature",
                "geometry": geometry,
                "properties": properties,
            }
        )

    payload = {
        "type": "FeatureCollection",
        "features": features,
    }
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, allow_nan=False)


def _write_geojson(
    df: pd.DataFrame,
    out_path: Path,
    lat_col: str,
    lon_col: str,
) -> None:
    if _is_geodataframe(df):
        _write_geodataframe_geojson(df, out_path, lat_col=lat_col, lon_col=lon_col)
        return

    if lat_col not in df.columns or lon_col not in df.columns:
        raise ValueError(f"GeoJSON export requires {lat_col!r} and {lon_col!r} columns.")

    features: list[dict[str, Any]] = []
    columns = list(df.columns)
    lat_idx = columns.index(lat_col)
    lon_idx = columns.index(lon_col)
    geom_col = getattr(df, "_geometry_column_name", None)
    excluded_cols = {"geometry"}
    if isinstance(geom_col, str):
        excluded_cols.add(geom_col)
    prop_cols = [(idx, col) for idx, col in enumerate(columns) if col not in excluded_cols]

    for row in df.itertuples(index=False, name=None):
        raw_lat = row[lat_idx]
        raw_lon = row[lon_idx]
        lat_val = _to_json_scalar(raw_lat)
        lon_val = _to_json_scalar(raw_lon)

        geometry: dict[str, Any] | None = None
        if (
            isinstance(lat_val, (int, float))
            and not isinstance(lat_val, bool)
            and isinstance(lon_val, (int, float))
            and not isinstance(lon_val, bool)
        ):
            lat_f = float(lat_val)
            lon_f = float(lon_val)
            if math.isfinite(lat_f) and math.isfinite(lon_f):
                geometry = {
                    "type": "Point",
                    "coordinates": [lon_f, lat_f],
                }

        properties = {col: _to_json_scalar(row[idx]) for idx, col in prop_cols}
        features.append(
            {
                "type": "Feature",
                "geometry": geometry,
                "properties": properties,
            }
        )

    payload = {
        "type": "FeatureCollection",
        "features": features,
    }
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, allow_nan=False)


def export(
    df: pd.DataFrame,
    path: str | Path,
    *,
    fmt: str | None = None,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
) -> Path:
    out_path = Path(path)
    resolved_fmt = (fmt if fmt is not None else out_path.suffix).strip().lower().lstrip(".")

    if resolved_fmt not in _SUPPORTED_EXPORT_FORMATS:
        raise ValueError(
            f"Unsupported export format {resolved_fmt!r}. Supported: {sorted(_SUPPORTED_EXPORT_FORMATS)}."
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    has_meaningful_index = (
        isinstance(df.index, (pd.DatetimeIndex, pd.MultiIndex))
        or df.index.name is not None
    )
    work = df.reset_index() if has_meaningful_index else df

    if resolved_fmt == "csv":
        work.to_csv(out_path, index=False)
    elif resolved_fmt == "parquet":
        work.to_parquet(out_path, index=False)
    elif resolved_fmt == "json":
        geom_col = getattr(work, "_geometry_column_name", None)
        if isinstance(geom_col, str) and geom_col in work.columns:
            json_df = pd.DataFrame(work.drop(columns=[geom_col]))
        elif type(work) is not pd.DataFrame:
            json_df = pd.DataFrame(work)
        else:
            json_df = work
        json_df.to_json(out_path, orient="records", date_format="iso", indent=2)
    elif resolved_fmt == "geojson":
        _write_geojson(work, out_path, lat_col=lat_col, lon_col=lon_col)

    return out_path


def stations_from_dataframe(
    df: pd.DataFrame,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
) -> pd.DataFrame:
    id_col: str | None = None
    for candidate in _ID_COL_CANDIDATES:
        if candidate in df.columns:
            if (
                not df.empty
                and candidate == "reservoir_id"
                and df[candidate].isna().all()
                and "reservoir_name" in df.columns
            ):
                continue
            id_col = candidate
            break
    if id_col is None:
        expected = ", ".join(repr(col) for col in _ID_COL_CANDIDATES)
        raise KeyError(
            f"Missing required station identifier column; expected one of: {expected}"
        )

    has_qc_flag = "qc_flag" in df.columns
    cols = [col for col in _STATION_METADATA_COLUMNS if col in df.columns]
    if df.empty:
        empty = df[cols].copy()
        empty["n_obs"] = pd.Series(dtype="int64")
        empty["first_date"] = pd.Series(dtype="datetime64[ns]")
        empty["last_date"] = pd.Series(dtype="datetime64[ns]")
        if has_qc_flag:
            empty["n_flagged"] = pd.Series(dtype="int64")
        if near is not None or bbox is not None or geometry is not None:
            return filter_spatial(empty, near=near, bbox=bbox, geometry=geometry)
        return empty

    work = df[cols].copy()
    if "latitude" in work.columns and "longitude" in work.columns:
        has_coords = (
            pd.to_numeric(work["latitude"], errors="coerce").notna()
            & pd.to_numeric(work["longitude"], errors="coerce").notna()
        )
        work = work.assign(_missing_coords=~has_coords)
        work = work.sort_values(
            [id_col, "_missing_coords"],
            kind="mergesort",
            na_position="last",
        )
        work = work.drop(columns=["_missing_coords"])

    subset = [id_col]
    if id_col == "reservoir_id" and "reservoir_name" in cols and work[id_col].isna().any():
        subset.append("reservoir_name")
    if "agency" in cols:
        subset.append("agency")
    unique_df = work.drop_duplicates(subset=subset, keep="first")

    stats_input = df[subset].copy()
    if "datetime" in df.columns:
        stats_input["_ts"] = parse_timestamps(df["datetime"])
    elif "date" in df.columns:
        stats_input["_ts"] = parse_timestamps(df["date"])
    else:
        stats_input["_ts"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")

    if has_qc_flag:
        qc = df["qc_flag"]
        flagged = qc.notna() & (qc.astype(str).str.strip() != "")
        stats_input["_flagged"] = flagged.astype("int64")
        stats = (
            stats_input.groupby(subset, dropna=False, sort=False)
            .agg(
                n_obs=("_flagged", "size"),
                first_date=("_ts", "min"),
                last_date=("_ts", "max"),
                n_flagged=("_flagged", "sum"),
            )
            .reset_index()
        )
    else:
        stats_input["_one"] = 1
        stats = (
            stats_input.groupby(subset, dropna=False, sort=False)
            .agg(
                n_obs=("_one", "size"),
                first_date=("_ts", "min"),
                last_date=("_ts", "max"),
            )
            .reset_index()
        )

    unique_df = unique_df.copy()
    for key_col in subset:
        if (
            unique_df[key_col].dtype == object
            or stats[key_col].dtype == object
            or unique_df[key_col].dtype != stats[key_col].dtype
        ):
            u_col = unique_df[key_col].astype("object")
            s_col = stats[key_col].astype("object")
            unique_df[key_col] = u_col.where(u_col.notna(), None)
            stats[key_col] = s_col.where(s_col.notna(), None)

    unique_df = unique_df.merge(stats, on=subset, how="left", sort=False)
    unique_df["n_obs"] = unique_df["n_obs"].astype("int64")
    unique_df["first_date"] = parse_timestamps(unique_df["first_date"])
    unique_df["last_date"] = parse_timestamps(unique_df["last_date"])
    if has_qc_flag:
        unique_df["n_flagged"] = unique_df["n_flagged"].astype("int64")

    unique_df = unique_df.sort_values(
        id_col,
        kind="mergesort",
        na_position="last",
    ).reset_index(drop=True)
    if near is not None or bbox is not None or geometry is not None:
        return filter_spatial(unique_df, near=near, bbox=bbox, geometry=geometry)
    return unique_df
