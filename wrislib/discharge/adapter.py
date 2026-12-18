from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..core.dates import clip_date_range, parse_timestamps
from ._parse import (
    CUSEC_TO_CUMECS,
    _NWDP_TIME_CANDIDATES,
    _NWDP_UNIT_CANDIDATES,
    _clean_optional_str,
    _compute_discharge_cumecs,
    _extract_unit_from_header,
    _find_column,
    _find_nwdp_value_column,
    _normalize_mode_label,
    _parse_nwdp_timestamps,
    _resolve_wris_mode,
)

DISCHARGE_COLUMNS: list[str] = [
    "station_code",
    "station_name",
    "agency",
    "river",
    "latitude",
    "longitude",
    "datetime",
    "discharge_cumecs",
    "raw_value",
    "raw_unit",
    "mode",
    "source",
]

CACHE_COLUMNS: list[str] = [
    "station_code",
    "datetime",
    "discharge_cumecs",
    "raw_value",
    "raw_unit",
    "mode",
    "source",
]

_FLOAT_COLUMNS: frozenset[str] = frozenset(
    {"latitude", "longitude", "discharge_cumecs", "raw_value"}
)
_CACHE_FLOAT_COLUMNS: frozenset[str] = frozenset({"discharge_cumecs", "raw_value"})
_CACHE_STRING_COLUMNS: tuple[str, ...] = (
    "station_code",
    "raw_unit",
    "mode",
    "source",
)
_CATALOG_META_STRING_COLUMNS: tuple[str, ...] = (
    "station_name",
    "agency",
    "river",
)
_CATALOG_META_FLOAT_COLUMNS: tuple[str, ...] = (
    "latitude",
    "longitude",
)
_VALID_MODES: frozenset[str] = frozenset({"all", "manual", "telemetric"})
_EXACT_DEDUP_COLS: list[str] = [
    "station_code",
    "datetime",
    "discharge_cumecs",
    "raw_value",
    "raw_unit",
    "mode",
    "source",
]
_SORT_KEYS: list[str] = ["station_code", "datetime", "mode", "source"]


def validate_mode(mode: str) -> str:
    if not isinstance(mode, str):
        raise ValueError(
            f"Invalid mode {mode!r}. Expected one of: 'all', 'manual', 'telemetric'."
        )
    normalized = mode.strip().lower()
    if normalized not in _VALID_MODES:
        raise ValueError(
            f"Invalid mode {mode!r}. Expected one of: 'all', 'manual', 'telemetric'."
        )
    return normalized


def empty_cache_frame() -> pd.DataFrame:
    cols: dict[str, pd.Series] = {}
    for col in CACHE_COLUMNS:
        if col == "datetime":
            cols[col] = pd.Series(dtype="datetime64[ns]")
        elif col in _CACHE_FLOAT_COLUMNS:
            cols[col] = pd.Series(dtype="float64")
        else:
            cols[col] = pd.Series(dtype="object")
    return pd.DataFrame(cols, columns=CACHE_COLUMNS)


def empty_discharge_frame() -> pd.DataFrame:
    cols: dict[str, pd.Series] = {}
    for col in DISCHARGE_COLUMNS:
        if col == "datetime":
            cols[col] = pd.Series(dtype="datetime64[ns]")
        elif col in _FLOAT_COLUMNS:
            cols[col] = pd.Series(dtype="float64")
        else:
            cols[col] = pd.Series(dtype="object")
    return pd.DataFrame(cols, columns=DISCHARGE_COLUMNS)


def _filter_and_sort_observations(
    df: pd.DataFrame,
    *,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
    end_inclusive_day: bool | None,
    normalized_mode: str,
) -> pd.DataFrame:
    keep_mask = df["datetime"].notna()
    if normalized_mode == "telemetric":
        keep_mask &= df["mode"].fillna("").astype(str).str.lower() == "telemetric"
    elif normalized_mode == "manual":
        keep_mask &= df["mode"].fillna("").astype(str).str.lower() == "manual"

    filtered = df.loc[keep_mask].copy()
    filtered = clip_date_range(
        filtered,
        "datetime",
        start,
        end,
        end_inclusive_day=end_inclusive_day,
    )
    if filtered.empty:
        return empty_cache_frame()

    filtered = filtered.drop_duplicates(subset=_EXACT_DEDUP_COLS, keep="first")
    filtered = filtered.sort_values(_SORT_KEYS, kind="mergesort").reset_index(drop=True)
    return filtered[CACHE_COLUMNS]


def normalize_nwdp_records(
    records: list[dict[str, Any]],
    station_code: str,
    *,
    mode: str = "Manual",
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    end_inclusive_day: bool | None = None,
    filter_mode: str = "all",
) -> pd.DataFrame:
    normalized_filter_mode = validate_mode(filter_mode)
    if not records:
        return empty_cache_frame()

    raw_df = pd.DataFrame.from_records(records)
    time_col = _find_column(raw_df, _NWDP_TIME_CANDIDATES)
    value_col = _find_nwdp_value_column(raw_df)
    if time_col is None or value_col is None:
        return empty_cache_frame()

    canonical_code = str(station_code).strip()
    dt_series = _parse_nwdp_timestamps(raw_df[time_col])
    raw_values = pd.to_numeric(raw_df[value_col], errors="coerce").astype("float64")

    unit_col = _find_column(raw_df, _NWDP_UNIT_CANDIDATES)
    header_unit = _extract_unit_from_header(value_col)
    if unit_col is not None:
        raw_units = pd.Series(
            [_clean_optional_str(v) or header_unit for v in raw_df[unit_col].tolist()],
            index=raw_df.index,
            dtype="object",
        )
    else:
        raw_units = pd.Series([header_unit] * len(raw_df), index=raw_df.index, dtype="object")

    discharge_cumecs = _compute_discharge_cumecs(raw_values, raw_units)
    mode_label = _normalize_mode_label(mode) or "Manual"

    df = pd.DataFrame(
        {
            "station_code": pd.Series(
                [canonical_code] * len(raw_df), index=raw_df.index, dtype="object"
            ),
            "datetime": dt_series,
            "discharge_cumecs": discharge_cumecs,
            "raw_value": raw_values,
            "raw_unit": raw_units,
            "mode": pd.Series([mode_label] * len(raw_df), index=raw_df.index, dtype="object"),
            "source": pd.Series(["nwdp"] * len(raw_df), index=raw_df.index, dtype="object"),
        },
        index=raw_df.index,
    )
    return _filter_and_sort_observations(
        df,
        start=start,
        end=end,
        end_inclusive_day=end_inclusive_day,
        normalized_mode=normalized_filter_mode,
    )


def normalize_wris_records(
    records: list[dict[str, Any]],
    station_code: str,
    *,
    fallback_mode: str | None = None,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    end_inclusive_day: bool | None = None,
    filter_mode: str = "all",
) -> pd.DataFrame:
    normalized_filter_mode = validate_mode(filter_mode)
    if not records:
        return empty_cache_frame()

    raw_df = pd.DataFrame.from_records(records)
    time_col = _find_column(raw_df, ("dataTime", "datetime"))
    val_col = _find_column(raw_df, ("dataValue", "raw_value"))
    if time_col is None or val_col is None:
        return empty_cache_frame()

    canonical_code = str(station_code).strip()
    dt_series = parse_timestamps(raw_df[time_col])
    raw_values = pd.to_numeric(raw_df[val_col], errors="coerce").astype("float64")

    unit_col = _find_column(raw_df, ("unitCode", "unit", "raw_unit"))
    if unit_col is not None:
        raw_units = pd.Series(
            [_clean_optional_str(v) or "m3/sec" for v in raw_df[unit_col].tolist()],
            index=raw_df.index,
            dtype="object",
        )
    else:
        raw_units = pd.Series(["m3/sec"] * len(raw_df), index=raw_df.index, dtype="object")

    dt_code_col = _find_column(raw_df, ("datatypeCode", "datatype_code"))
    if dt_code_col is not None:
        dt_codes = pd.Series(
            [_clean_optional_str(v) for v in raw_df[dt_code_col].tolist()],
            index=raw_df.index,
            dtype="object",
        )
    else:
        dt_codes = pd.Series([None] * len(raw_df), index=raw_df.index, dtype="object")

    modes = _resolve_wris_mode(dt_codes, fallback_mode=fallback_mode)
    discharge_cumecs = _compute_discharge_cumecs(raw_values, raw_units)

    df = pd.DataFrame(
        {
            "station_code": pd.Series(
                [canonical_code] * len(raw_df), index=raw_df.index, dtype="object"
            ),
            "datetime": dt_series,
            "discharge_cumecs": discharge_cumecs,
            "raw_value": raw_values,
            "raw_unit": raw_units,
            "mode": modes,
            "source": pd.Series(["wris"] * len(raw_df), index=raw_df.index, dtype="object"),
        },
        index=raw_df.index,
    )
    return _filter_and_sort_observations(
        df,
        start=start,
        end=end,
        end_inclusive_day=end_inclusive_day,
        normalized_mode=normalized_filter_mode,
    )


def filter_cached_observations(
    df: pd.DataFrame,
    *,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    end_inclusive_day: bool | None = None,
    mode: str = "all",
) -> pd.DataFrame:
    normalized_mode = validate_mode(mode)
    if df is None or df.empty:
        return empty_cache_frame()

    work = df.copy()
    for col in CACHE_COLUMNS:
        if col not in work.columns:
            if col == "datetime":
                work[col] = pd.Series(pd.NaT, index=work.index, dtype="datetime64[ns]")
            elif col in _CACHE_FLOAT_COLUMNS:
                work[col] = pd.Series(np.nan, index=work.index, dtype="float64")
            else:
                work[col] = pd.Series([None] * len(work), index=work.index, dtype="object")

    work["datetime"] = parse_timestamps(work["datetime"])
    work["discharge_cumecs"] = pd.to_numeric(
        work["discharge_cumecs"], errors="coerce"
    ).astype("float64")
    work["raw_value"] = pd.to_numeric(work["raw_value"], errors="coerce").astype("float64")
    for col in _CACHE_STRING_COLUMNS:
        series = work[col]
        na_mask = series.isna()
        work[col] = series.astype("object").where(~na_mask, None)

    return _filter_and_sort_observations(
        work,
        start=start,
        end=end,
        end_inclusive_day=end_inclusive_day,
        normalized_mode=normalized_mode,
    )


def attach_catalog_metadata(
    obs_df: pd.DataFrame,
    catalog_df: pd.DataFrame | None,
) -> pd.DataFrame:
    if obs_df is None or obs_df.empty:
        return empty_discharge_frame()

    work = obs_df[CACHE_COLUMNS].copy().reset_index(drop=True)
    meta_by_code: dict[str, dict[str, Any]] = {}
    if catalog_df is not None and not catalog_df.empty and "station_code" in catalog_df.columns:
        for row in catalog_df.to_dict("records"):
            raw_code = row.get("station_code")
            if raw_code is None or pd.isna(raw_code):
                continue
            code = str(raw_code).strip()
            if code and code not in meta_by_code:
                meta_by_code[code] = row

    codes = work["station_code"].fillna("").astype(str).str.strip().tolist()
    for col in _CATALOG_META_STRING_COLUMNS:
        values: list[str | None] = []
        for code in codes:
            entry = meta_by_code.get(code)
            raw_val = entry.get(col) if entry is not None else None
            values.append(_clean_optional_str(raw_val))
        work[col] = pd.Series(values, index=work.index, dtype="object")

    for col in _CATALOG_META_FLOAT_COLUMNS:
        nums: list[float] = []
        for code in codes:
            entry = meta_by_code.get(code)
            raw_val = entry.get(col) if entry is not None else None
            if raw_val is None or pd.isna(raw_val):
                nums.append(float("nan"))
            else:
                try:
                    nums.append(float(raw_val))
                except (TypeError, ValueError):
                    nums.append(float("nan"))
        work[col] = pd.Series(nums, index=work.index, dtype="float64")

    missing_mode = work["mode"].isna() | (work["mode"].astype(str).str.strip() == "")
    if missing_mode.any() and meta_by_code:
        fallback_modes = [
            _normalize_mode_label(meta_by_code.get(code, {}).get("mode")) for code in codes
        ]
        work.loc[missing_mode, "mode"] = pd.Series(
            fallback_modes, index=work.index, dtype="object"
        ).loc[missing_mode]

    work["datetime"] = parse_timestamps(work["datetime"])
    for col in _CACHE_STRING_COLUMNS:
        series = work[col]
        na_mask = series.isna()
        work[col] = series.astype("object").where(~na_mask, None)
    for col in _FLOAT_COLUMNS:
        work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
    return work[DISCHARGE_COLUMNS].reset_index(drop=True)


__all__ = [
    "CACHE_COLUMNS",
    "CUSEC_TO_CUMECS",
    "DISCHARGE_COLUMNS",
    "attach_catalog_metadata",
    "empty_cache_frame",
    "empty_discharge_frame",
    "filter_cached_observations",
    "normalize_nwdp_records",
    "normalize_wris_records",
    "validate_mode",
]
