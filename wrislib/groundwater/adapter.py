from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..core.dates import clip_date_range, parse_timestamps

GROUNDWATER_COLUMNS: list[str] = [
    "station_code",
    "station_name",
    "agency",
    "latitude",
    "longitude",
    "datetime",
    "depth_m",
    "raw_value",
    "unit",
    "datatype_code",
    "mode",
    "well_type",
    "well_depth_m",
    "aquifer_type",
]

CACHE_COLUMNS: list[str] = [
    "station_code",
    "datetime",
    "depth_m",
    "raw_value",
    "unit",
    "datatype_code",
    "mode",
    "is_elevation",
]

_FLOAT_COLUMNS: frozenset[str] = frozenset(
    {"latitude", "longitude", "depth_m", "raw_value", "well_depth_m"}
)
_CACHE_FLOAT_COLUMNS: frozenset[str] = frozenset({"depth_m", "raw_value"})
_CACHE_STRING_COLUMNS: tuple[str, ...] = (
    "station_code",
    "unit",
    "datatype_code",
    "mode",
)
_DEDUP_KEYS: list[str] = ["station_code", "datetime", "datatype_code"]
_SORT_KEYS: list[str] = ["station_code", "datetime", "datatype_code"]
_VALID_MODES: frozenset[str] = frozenset({"all", "manual", "telemetric"})
_ELEVATION_CODES: frozenset[str] = frozenset({"MSL", "MS4"})
_DECIMAL_SENTINELS: frozenset[float] = frozenset(
    {-99.9, -99.99, -999.0, -999.999, -9999.0, 999.0, 9999.0}
)
_NUMERIC_SENTINELS: frozenset[float] = _DECIMAL_SENTINELS | frozenset(
    float(np.float32(value)) for value in _DECIMAL_SENTINELS
)
_CATALOG_META_STRING_COLUMNS: tuple[str, ...] = (
    "station_name",
    "agency",
    "well_type",
    "aquifer_type",
)
_CATALOG_META_FLOAT_COLUMNS: tuple[str, ...] = (
    "latitude",
    "longitude",
    "well_depth_m",
)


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
    columns: dict[str, pd.Series] = {}
    for col in CACHE_COLUMNS:
        if col == "datetime":
            columns[col] = pd.Series(dtype="datetime64[ns]")
        elif col in _CACHE_FLOAT_COLUMNS:
            columns[col] = pd.Series(dtype="float64")
        elif col == "is_elevation":
            columns[col] = pd.Series(dtype="bool")
        else:
            columns[col] = pd.Series(dtype="object")
    return pd.DataFrame(columns, columns=CACHE_COLUMNS)


def empty_groundwater_frame() -> pd.DataFrame:
    columns: dict[str, pd.Series] = {}
    for col in GROUNDWATER_COLUMNS:
        if col == "datetime":
            columns[col] = pd.Series(dtype="datetime64[ns]")
        elif col in _FLOAT_COLUMNS:
            columns[col] = pd.Series(dtype="float64")
        else:
            columns[col] = pd.Series(dtype="object")
    return pd.DataFrame(columns, columns=GROUNDWATER_COLUMNS)


def _normalize_fallback_mode(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    if not text:
        return None
    lowered = text.lower()
    if lowered == "manual":
        return "Manual"
    if lowered == "telemetric":
        return "Telemetric"
    return text


def _normalized_codes(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.strip().str.upper()


def resolve_mode(
    datatype_codes: pd.Series,
    *,
    fallback_mode: str | None = None,
) -> pd.Series:
    if datatype_codes.empty:
        return pd.Series(dtype="object", index=datatype_codes.index)
    codes = _normalized_codes(datatype_codes)
    is_tele = (codes.str.startswith("GG") | (codes == "MS4")).to_numpy(dtype=bool, copy=False)
    is_manual = (codes.str.startswith("HG") | (codes == "MSL")).to_numpy(dtype=bool, copy=False)
    fallback = _normalize_fallback_mode(fallback_mode)
    fallback_arr = np.full(len(datatype_codes), fallback, dtype=object)
    resolved = np.where(is_tele, "Telemetric", np.where(is_manual, "Manual", fallback_arr))
    return pd.Series(resolved, index=datatype_codes.index, dtype="object")


def _clean_optional_str(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text if text else None


def _pick_raw_series(raw_df: pd.DataFrame, candidates: tuple[str, ...]) -> pd.Series:
    for col in candidates:
        if col in raw_df.columns:
            return raw_df[col]
    return pd.Series([None] * len(raw_df), index=raw_df.index, dtype="object")


def _compute_depth(
    raw_values: pd.Series,
    modes: pd.Series,
    elevation_mask: pd.Series,
) -> pd.Series:
    non_finite_mask = ~np.isfinite(raw_values.to_numpy(dtype="float64", copy=False))
    sentinel_mask = raw_values.isin(_NUMERIC_SENTINELS) | non_finite_mask
    tele_depth = ~elevation_mask & (modes == "Telemetric")
    depth = raw_values.where(~tele_depth, raw_values.abs())
    depth = depth.mask(depth == 0.0, 0.0)
    depth = depth.mask(elevation_mask | sentinel_mask, np.nan)
    return depth.astype("float64")


def _filter_and_sort_observations(
    df: pd.DataFrame,
    *,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
    end_inclusive_day: bool | None,
    normalized_mode: str,
    include_elevation: bool,
) -> pd.DataFrame:
    is_elevation = df["is_elevation"].fillna(False).astype("bool")
    keep_mask = pd.Series(True, index=df.index, dtype="bool")
    if not include_elevation:
        keep_mask &= ~is_elevation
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

    filtered = filtered.drop_duplicates(subset=_DEDUP_KEYS, keep="last")
    filtered = filtered.sort_values(_SORT_KEYS, kind="mergesort").reset_index(drop=True)
    filtered["is_elevation"] = filtered["is_elevation"].fillna(False).astype("bool")
    return filtered[CACHE_COLUMNS]


def normalize_station_records(
    records: list[dict[str, Any]],
    station_code: str,
    *,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    end_inclusive_day: bool | None = None,
    mode: str = "all",
    include_elevation: bool = False,
    fallback_mode: str | None = None,
) -> pd.DataFrame:
    normalized_mode = validate_mode(mode)
    if not records:
        return empty_cache_frame()

    raw_df = pd.DataFrame.from_records(records)
    canonical_code = str(station_code).strip()

    dt_series = parse_timestamps(_pick_raw_series(raw_df, ("dataTime", "datetime")))
    raw_values = pd.to_numeric(
        _pick_raw_series(raw_df, ("dataValue", "raw_value")),
        errors="coerce",
    ).astype("float64")
    units = pd.Series(
        [_clean_optional_str(v) for v in _pick_raw_series(raw_df, ("unitCode", "unit")).tolist()],
        index=raw_df.index,
        dtype="object",
    )
    dt_codes = pd.Series(
        [
            _clean_optional_str(v)
            for v in _pick_raw_series(raw_df, ("datatypeCode", "datatype_code")).tolist()
        ],
        index=raw_df.index,
        dtype="object",
    )
    descriptions = _pick_raw_series(raw_df, ("datatypeDescription", "description"))

    modes = resolve_mode(dt_codes, fallback_mode=fallback_mode)
    upper_codes = _normalized_codes(dt_codes)
    elevation_mask = (
        upper_codes.isin(_ELEVATION_CODES)
        | descriptions.fillna("").astype(str).str.lower().str.contains("amsl", regex=False)
    ).astype("bool")
    depth = _compute_depth(raw_values, modes, elevation_mask)

    df = pd.DataFrame(
        {
            "station_code": pd.Series([canonical_code] * len(raw_df), index=raw_df.index, dtype="object"),
            "datetime": dt_series,
            "depth_m": depth,
            "raw_value": raw_values,
            "unit": units,
            "datatype_code": dt_codes,
            "mode": modes,
            "is_elevation": elevation_mask,
        },
        index=raw_df.index,
    )

    return _filter_and_sort_observations(
        df,
        start=start,
        end=end,
        end_inclusive_day=end_inclusive_day,
        normalized_mode=normalized_mode,
        include_elevation=include_elevation,
    )


def filter_cached_observations(
    df: pd.DataFrame,
    *,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    end_inclusive_day: bool | None = None,
    mode: str = "all",
    include_elevation: bool = False,
) -> pd.DataFrame:
    normalized_mode = validate_mode(mode)
    if df is None or df.empty:
        return empty_cache_frame()

    work = df.copy()
    has_is_elevation = "is_elevation" in work.columns
    for col in CACHE_COLUMNS:
        if col not in work.columns:
            if col == "datetime":
                work[col] = pd.Series(pd.NaT, index=work.index, dtype="datetime64[ns]")
            elif col in _CACHE_FLOAT_COLUMNS:
                work[col] = pd.Series(np.nan, index=work.index, dtype="float64")
            elif col == "is_elevation":
                work[col] = pd.Series(False, index=work.index, dtype="bool")
            else:
                work[col] = pd.Series([None] * len(work), index=work.index, dtype="object")

    work["datetime"] = parse_timestamps(work["datetime"])
    work["depth_m"] = pd.to_numeric(work["depth_m"], errors="coerce").astype("float64")
    work["raw_value"] = pd.to_numeric(work["raw_value"], errors="coerce").astype("float64")
    for col in _CACHE_STRING_COLUMNS:
        series = work[col]
        na_mask = series.isna()
        work[col] = series.astype("object").where(~na_mask, None)
    if has_is_elevation:
        work["is_elevation"] = work["is_elevation"].fillna(False).astype("bool")
    else:
        work["is_elevation"] = _normalized_codes(work["datatype_code"]).isin(
            _ELEVATION_CODES
        ).astype("bool")

    return _filter_and_sort_observations(
        work,
        start=start,
        end=end,
        end_inclusive_day=end_inclusive_day,
        normalized_mode=normalized_mode,
        include_elevation=include_elevation,
    )


def backfill_missing_mode(
    obs_df: pd.DataFrame,
    catalog_df: pd.DataFrame | None,
) -> pd.DataFrame:
    if (
        obs_df is None
        or obs_df.empty
        or catalog_df is None
        or catalog_df.empty
        or "station_code" not in obs_df.columns
        or "station_code" not in catalog_df.columns
        or "mode" not in catalog_df.columns
    ):
        return obs_df

    mode_by_code: dict[str, str] = {}
    for row in catalog_df[["station_code", "mode"]].to_dict("records"):
        raw_code = row.get("station_code")
        if raw_code is None or pd.isna(raw_code):
            continue
        code = str(raw_code).strip()
        if not code or code in mode_by_code:
            continue
        norm_mode = _normalize_fallback_mode(row.get("mode"))
        if norm_mode is not None:
            mode_by_code[code] = norm_mode

    if not mode_by_code:
        return obs_df

    work = obs_df.copy()
    if "mode" not in work.columns:
        work["mode"] = pd.Series([None] * len(work), index=work.index, dtype="object")
    missing_mode = work["mode"].isna() | (work["mode"].astype(str).str.strip() == "")
    if not missing_mode.any():
        return work

    work["mode"] = work["mode"].astype("object")
    codes = work.loc[missing_mode, "station_code"].fillna("").astype(str).str.strip()
    mapped = codes.map(mode_by_code)
    work.loc[missing_mode, "mode"] = mapped.where(mapped.notna(), None)

    backfilled_tele = missing_mode & (work["mode"] == "Telemetric")
    if backfilled_tele.any() and "raw_value" in work.columns and "depth_m" in work.columns:
        raw_sub = pd.to_numeric(
            work.loc[backfilled_tele, "raw_value"], errors="coerce"
        ).astype("float64")
        if "is_elevation" in work.columns:
            elev_sub = work.loc[backfilled_tele, "is_elevation"].fillna(False).astype("bool")
        elif "datatype_code" in work.columns:
            elev_sub = (
                _normalized_codes(work.loc[backfilled_tele, "datatype_code"])
                .isin(_ELEVATION_CODES)
                .astype("bool")
            )
        else:
            elev_sub = pd.Series(False, index=raw_sub.index, dtype="bool")
        work["depth_m"] = pd.to_numeric(work["depth_m"], errors="coerce").astype("float64")
        work.loc[backfilled_tele, "depth_m"] = _compute_depth(
            raw_sub,
            work.loc[backfilled_tele, "mode"],
            elev_sub,
        )
    return work


def attach_catalog_metadata(
    obs_df: pd.DataFrame,
    catalog_df: pd.DataFrame | None,
) -> pd.DataFrame:
    if obs_df is None or obs_df.empty:
        return empty_groundwater_frame()

    obs_columns = [col for col in CACHE_COLUMNS if col != "is_elevation"]
    work = obs_df[obs_columns].copy().reset_index(drop=True)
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
            values.append(None if (raw_val is None or pd.isna(raw_val)) else str(raw_val))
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
            _normalize_fallback_mode(meta_by_code.get(code, {}).get("mode"))
            for code in codes
        ]
        work.loc[missing_mode, "mode"] = pd.Series(
            fallback_modes, index=work.index, dtype="object"
        ).loc[missing_mode]
        backfilled_tele = missing_mode & (work["mode"] == "Telemetric")
        if backfilled_tele.any():
            raw_sub = pd.to_numeric(
                work.loc[backfilled_tele, "raw_value"], errors="coerce"
            ).astype("float64")
            if "is_elevation" in obs_df.columns:
                elev_all = obs_df["is_elevation"].reset_index(drop=True).fillna(False).astype("bool")
                elev_sub = elev_all.loc[backfilled_tele]
            else:
                elev_sub = (
                    _normalized_codes(work.loc[backfilled_tele, "datatype_code"])
                    .isin(_ELEVATION_CODES)
                    .astype("bool")
                )
            work["depth_m"] = pd.to_numeric(work["depth_m"], errors="coerce").astype("float64")
            work.loc[backfilled_tele, "depth_m"] = _compute_depth(
                raw_sub,
                work.loc[backfilled_tele, "mode"],
                elev_sub,
            )

    work["datetime"] = parse_timestamps(work["datetime"])
    for col in _CACHE_STRING_COLUMNS:
        series = work[col]
        na_mask = series.isna()
        work[col] = series.astype("object").where(~na_mask, None)
    for col in _FLOAT_COLUMNS:
        work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
    return work[GROUNDWATER_COLUMNS].reset_index(drop=True)
