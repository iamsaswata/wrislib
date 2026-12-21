from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..config import validate_boundary_version
from ..core.cache import validate_cache_flags
from ..core.client import build_proxy_dict
from ..core.dates import (
    _parse_date,
    clip_date_range,
    is_date_only_input,
    parse_timestamps,
)
from ..core.spatial import (
    _apply_spatial_filters,
    validate_bbox,
    validate_geometry,
    validate_near,
)
from ..core.transforms import _SUPPORTED_EXPORT_FORMATS, export
from ..groundwater.catalog import normalize_agency_filter
from ._filters import (
    apply_agency_and_search_filters,
    apply_geography_filters,
    build_pyarrow_filters,
    extract_opaque_station_codes,
    resolve_gwq_boundary_filters,
)
from .catalog import GwqCatalog
from .constants import (
    GWQ_ALL_PARAMETERS,
    GWQ_FLOAT_METADATA_COLUMNS,
    GWQ_INT_METADATA_COLUMNS,
    GWQ_METADATA_COLUMNS,
    GWQ_METADATA_COLUMN_SET,
)
from .parameters import resolve_parameters
from .store import GwqDataStore


def _validate_near_and_radius(
    near: tuple[float, float] | tuple[float, float, float] | None,
    radius_km: float | None,
) -> tuple[float, float, float] | None:
    if near is None:
        if radius_km is not None:
            raise ValueError("radius_km= requires near= to be specified.")
        return None
    if isinstance(near, (str, bytes, bytearray, dict)) or not hasattr(near, "__len__"):
        raise TypeError("near must be a (lat, lon, radius_km) or (lat, lon) tuple.")
    if len(near) == 3:
        if radius_km is not None:
            raise ValueError(
                "Pass radius either as the 3rd element of near=(lat, lon, radius_km) "
                "or via radius_km= with near=(lat, lon), not both."
            )
        return validate_near(near)
    if len(near) == 2:
        if radius_km is None:
            raise ValueError(
                "near=(lat, lon) requires radius_km=, or pass a 3-tuple "
                "near=(lat, lon, radius_km)."
            )
        return validate_near((near[0], near[1], radius_km))
    raise ValueError(
        "near must be a 3-tuple (latitude, longitude, radius_km) or 2-tuple (latitude, longitude) with radius_km=."
    )


def _validate_export_args(
    out: str | Path | None,
    fmt: str | None,
) -> tuple[Path | None, str | None]:
    if out is None:
        if fmt is not None:
            raise ValueError("format= requires out= to be specified.")
        return None, None
    out_path = Path(out)
    resolved_fmt = (fmt if fmt is not None else out_path.suffix).strip().lower().lstrip(".")
    if resolved_fmt not in _SUPPORTED_EXPORT_FORMATS:
        raise ValueError(
            f"Unsupported export format {resolved_fmt!r}. "
            f"Supported: {sorted(_SUPPORTED_EXPORT_FORMATS)}."
        )
    return out_path, resolved_fmt


def _reject_nat(value: Any, label: str) -> None:
    if value is pd.NaT:
        raise ValueError(f"{label} date value cannot be NaT")
    if isinstance(value, (pd.Timestamp, datetime)) and pd.isna(value):
        raise ValueError(f"{label} date value cannot be NaT")


def _resolve_optional_date_bounds(
    start: str | int | date | datetime | pd.Timestamp | None,
    end: str | int | date | datetime | pd.Timestamp | None,
) -> tuple[pd.Timestamp | None, pd.Timestamp | None, bool | None]:
    if start is not None:
        _reject_nat(start, "start")
    if end is not None:
        _reject_nat(end, "end")
    start_ts = _parse_date(start, is_end=False) if start is not None else None
    end_ts = _parse_date(end, is_end=True) if end is not None else None
    if start_ts is not None and pd.isna(start_ts):
        raise ValueError("start date value cannot be NaT")
    if end_ts is not None and pd.isna(end_ts):
        raise ValueError("end date value cannot be NaT")
    end_inclusive_day = is_date_only_input(end) if end is not None else None
    if start_ts is not None and end_ts is not None:
        effective_end = (
            end_ts.normalize() + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
            if end_inclusive_day
            else end_ts
        )
        if start_ts > effective_end:
            if start_ts.date() == end_ts.date():
                raise ValueError(
                    f"start date ({start_ts}) must be on or before end date ({end_ts})"
                )
            raise ValueError(
                f"start date ({start_ts.date()}) must be on or before end date ({end_ts.date()})"
            )
    return start_ts, end_ts, end_inclusive_day


def _empty_gwq_frame(selected_params: list[str]) -> pd.DataFrame:
    cols = [*GWQ_METADATA_COLUMNS, *selected_params]
    data: dict[str, pd.Series] = {}
    for col in cols:
        if col == "datetime":
            data[col] = pd.Series(dtype="datetime64[ns]")
        elif col in GWQ_INT_METADATA_COLUMNS:
            data[col] = pd.Series(dtype="Int64")
        elif col in GWQ_FLOAT_METADATA_COLUMNS or col in selected_params:
            data[col] = pd.Series(dtype="float64")
        else:
            data[col] = pd.Series(dtype="object")
    return pd.DataFrame(data, columns=cols)


def _normalize_gwq_result(
    df: pd.DataFrame,
    selected_params: list[str],
) -> pd.DataFrame:
    cols = [*GWQ_METADATA_COLUMNS, *selected_params]
    if df.empty:
        return _empty_gwq_frame(selected_params)
    work = df[cols].copy()
    work["datetime"] = parse_timestamps(work["datetime"])
    for col in GWQ_FLOAT_METADATA_COLUMNS:
        work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
    for col in GWQ_INT_METADATA_COLUMNS:
        work[col] = pd.to_numeric(work[col], errors="coerce").astype("Int64")
    for col in GWQ_METADATA_COLUMNS:
        if col in ("datetime", *GWQ_FLOAT_METADATA_COLUMNS, *GWQ_INT_METADATA_COLUMNS):
            continue
        series = work[col]
        na_mask = series.isna()
        if col in ("station_code", "station_name"):
            work[col] = series.astype(str).astype("object").where(~na_mask, None)
        else:
            cleaned = series.astype(str).str.strip()
            work[col] = cleaned.astype("object").where(~(na_mask | (cleaned == "")), None)
    for col in selected_params:
        work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
    work = work.sort_values(
        ["station_code", "datetime", "objectid"],
        kind="mergesort",
        na_position="last",
    ).reset_index(drop=True)
    return work[cols]


def discover_gwq_stations(
    *,
    station: str | Iterable[str] | pd.DataFrame | None = None,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    agency: str | Iterable[str] | None = None,
    parameter: str | Iterable[str] | None = None,
    search: str | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    session: Any | None = None,
) -> pd.DataFrame:
    catalog = GwqCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
    return catalog.query(
        station=station,
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        agency=agency,
        parameter=parameter,
        search=search,
        near=near,
        bbox=bbox,
        geometry=geometry,
        boundary=boundary,
        boundary_url=boundary_url,
        cache=cache,
        cache_dir=cache_dir,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
        session=session,
    )


def discover_gwq_locations(
    level: str = "state",
    *,
    state: str | None = None,
    basin: str | None = None,
    search: str | None = None,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    session: Any | None = None,
) -> pd.DataFrame:
    catalog = GwqCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
    return catalog.locations_frame(
        level=level,
        state=state,
        basin=basin,
        search=search,
        boundary=boundary,
        boundary_url=boundary_url,
        cache=cache,
        cache_dir=cache_dir,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
        session=session,
    )


def fetch_gwq(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    agency: str | Iterable[str] | None = None,
    search: str | None = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    near: tuple[float, float] | tuple[float, float, float] | None = None,
    radius_km: float | None = None,
    parameters: str | Iterable[str] | None = None,
    drop_empty: bool = True,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    out: str | Path | None = None,
    format: str | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    data_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    session: Any | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    out_path, resolved_fmt = _validate_export_args(out, format)
    if boundary is not None:
        validate_boundary_version(boundary)
    if search is not None and not isinstance(search, str):
        raise TypeError(f"Unsupported search type: {type(search).__name__}")
    if not isinstance(drop_empty, bool):
        raise TypeError(f"drop_empty must be a bool, got {type(drop_empty).__name__}")

    pre_selected_params, is_all = resolve_parameters(parameters, GWQ_ALL_PARAMETERS)

    requested_codes = extract_opaque_station_codes(station)
    agency_items = normalize_agency_filter(agency)
    validated_near = _validate_near_and_radius(near, radius_km)
    validated_bbox = validate_bbox(bbox) if bbox is not None else None
    validated_geom = validate_geometry(geometry) if geometry is not None else None
    start_ts, end_ts, end_inclusive_day = _resolve_optional_date_bounds(start, end)

    resolved_states, district_pairs, resolved_basins, sub_basin_pairs = (
        resolve_gwq_boundary_filters(
            state=state,
            district=district,
            basin=basin,
            sub_basin=sub_basin,
            boundary=boundary,
            boundary_url=boundary_url,
            cache=cache,
            cache_dir=cache_dir,
            offline=offline,
            refresh=refresh,
            proxy=proxy,
        )
    )

    proxies = build_proxy_dict(proxy)
    data_store = GwqDataStore(cache_dir=cache_dir, data_url=data_url)
    source = data_store.resolve_source(
        cache=cache,
        offline=offline,
        refresh=refresh,
        proxies=proxies,
        session=session,
    )
    arrow_schema = data_store.read_arrow_schema(source)
    valid_params = [col for col in arrow_schema.names if col not in GWQ_METADATA_COLUMN_SET]
    valid_set = set(valid_params)
    if is_all:
        selected_params = valid_params
        present_params = valid_params
        absent_params: list[str] = []
    else:
        selected_params = pre_selected_params
        present_params = [col for col in selected_params if col in valid_set]
        absent_params = [col for col in selected_params if col not in valid_set]

    if drop_empty and not is_all and not present_params:
        result = _empty_gwq_frame(selected_params)
    else:
        pyarrow_filters = build_pyarrow_filters(
            arrow_schema,
            requested_codes=requested_codes,
            start_ts=start_ts,
            end_ts=end_ts,
            end_inclusive_day=end_inclusive_day,
        )
        cols_to_read = [*GWQ_METADATA_COLUMNS, *present_params]
        raw_df = data_store.read_projected(
            source,
            columns=cols_to_read,
            filters=pyarrow_filters,
        )
        if raw_df.empty:
            result = _empty_gwq_frame(selected_params)
        else:
            work = raw_df.copy()
            for col in absent_params:
                work[col] = np.nan
            work["datetime"] = parse_timestamps(work["datetime"])
            mask = pd.Series(True, index=work.index, dtype="bool")

            if requested_codes is not None:
                mask &= work["station_code"].isin(set(requested_codes))

            mask &= apply_geography_filters(
                work,
                states=resolved_states,
                district_pairs=district_pairs,
                basins=resolved_basins,
                sub_basin_pairs=sub_basin_pairs,
            )

            mask &= apply_agency_and_search_filters(
                work,
                agency_items=agency_items,
                search=search,
            )

            work = work.loc[mask]
            if start_ts is not None or end_ts is not None:
                work = clip_date_range(
                    work,
                    "datetime",
                    start_ts,
                    end_ts,
                    end_inclusive_day=end_inclusive_day,
                )

            if validated_near is not None or validated_bbox is not None or validated_geom is not None:
                work = _apply_spatial_filters(
                    work,
                    validated_near=validated_near,
                    validated_bbox=validated_bbox,
                    validated_geom=validated_geom,
                    include_distance=False,
                )

            if drop_empty and not is_all and not work.empty:
                non_empty = work[selected_params].notna().any(axis=1)
                work = work.loc[non_empty]

            result = _normalize_gwq_result(work, selected_params)

    result.attrs.update(
        {
            "dataset": "gwq",
            "parameters": list(selected_params),
            "is_all_parameters": is_all,
            "drop_empty": drop_empty,
            "n_rows": int(len(result)),
            "n_stations": int(result["station_code"].nunique(dropna=True))
            if not result.empty
            else 0,
        }
    )

    if out_path is not None:
        export(result, out_path, fmt=resolved_fmt)
    return result


__all__ = [
    "discover_gwq_locations",
    "discover_gwq_stations",
    "fetch_gwq",
]
