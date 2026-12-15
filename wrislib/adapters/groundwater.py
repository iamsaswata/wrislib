from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from ..core.dates import parse_timestamps
from ..core.spatial import (
    INDIA_LAT_BOUNDS,
    INDIA_LON_BOUNDS,
    is_coord_in_state_bbox,
    load_coord_overrides,
    repair_coordinate_pair,
    resolve_state_bbox_key,
)
from .base import BaseAdapter, clip_date_range

GROUNDWATER_COLUMNS: list[str] = [
    "station_code",
    "station_name",
    "datetime",
    "depth_m",
    "raw_value",
    "unit",
    "mode",
    "datatype_code",
    "description",
    "agency",
    "state",
    "district",
    "tehsil",
    "block",
    "village",
    "latitude",
    "longitude",
    "well_type",
    "well_depth_m",
    "aquifer_type",
    "station_status",
    "qc_flag",
]

_DATASET_FIELD_MAP: dict[str, str] = {
    "stationCode": "station_code",
    "stationName": "station_name",
    "dataTime": "datetime",
    "dataValue": "raw_value",
    "unit": "unit",
    "dataAcquisitionMode": "mode",
    "datatypeCode": "datatype_code",
    "description": "description",
    "agencyName": "agency",
    "state": "state",
    "district": "district",
    "tehsil": "tehsil",
    "block": "block",
    "village": "village",
    "latitude": "latitude",
    "longitude": "longitude",
    "wellType": "well_type",
    "wellDepth": "well_depth_m",
    "wellAquiferType": "aquifer_type",
    "stationStatus": "station_status",
}

_STATION_FIELD_MAP: dict[str, str] = {
    "dataTime": "datetime",
    "dataValue": "raw_value",
    "unitCode": "unit",
    "datatypeCode": "datatype_code",
    "datatypeDescription": "description",
}

_SENTINEL_COLUMNS: tuple[str, ...] = (
    "tehsil",
    "block",
    "village",
    "well_type",
    "aquifer_type",
)
_ELEVATION_CODES: frozenset[str] = frozenset({"MSL", "MS4"})
_TEXT_SENTINELS: frozenset[str] = frozenset(
    {"", "-", "na", "n/a", "null", "none", "not available", "not_available"}
)
_DECIMAL_SENTINELS: frozenset[float] = frozenset(
    {-99.9, -99.99, -999.0, -999.999, -9999.0, 999.0, 9999.0}
)
_NUMERIC_SENTINELS = _DECIMAL_SENTINELS | frozenset(
    float(np.float32(value)) for value in _DECIMAL_SENTINELS
)
_INDIA_LAT_BOUNDS: tuple[float, float] = INDIA_LAT_BOUNDS
_INDIA_LON_BOUNDS: tuple[float, float] = INDIA_LON_BOUNDS
_NUMERIC_COLUMNS: tuple[str, ...] = (
    "raw_value",
    "latitude",
    "longitude",
    "well_depth_m",
)
_DEDUP_KEYS: list[str] = ["station_code", "datetime", "agency", "datatype_code"]
_SORT_KEYS: list[str] = ["station_code", "datetime"]
_VALID_MODES: frozenset[str] = frozenset({"all", "manual", "telemetric"})
_FLATLINE_MIN_RUN: int = 28
_FLATLINE_MAX_GAP: pd.Timedelta = pd.Timedelta(hours=48)
_WELL_DEPTH_TOLERANCE_M: float = 0.5
_EXTREME_DEPTH_LIMIT_M: float = 500.0


def _validate_mode(mode: str) -> str:
    if not isinstance(mode, str):
        raise ValueError(f"Invalid mode {mode!r}. Expected one of: 'all', 'manual', 'telemetric'.")
    normalized = mode.strip().lower()
    if normalized not in _VALID_MODES:
        raise ValueError(f"Invalid mode {mode!r}. Expected one of: 'all', 'manual', 'telemetric'.")
    return normalized


def _clean_sentinel_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.lower() in _TEXT_SENTINELS:
            return None
        return stripped
    if pd.isna(value):
        return None
    return value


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


def _normalized_code(df: pd.DataFrame) -> pd.Series:
    if "datatype_code" not in df.columns:
        return pd.Series([""] * len(df), index=df.index, dtype="object")
    return df["datatype_code"].fillna("").astype(str).str.strip().str.upper()


def resolve_groundwater_mode(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype="object", index=df.index)
    codes = _normalized_code(df)
    is_tele = (codes.str.startswith("GG") | (codes == "MS4")).to_numpy(dtype=bool, copy=False)
    is_manual = (codes.str.startswith("HG") | (codes == "MSL")).to_numpy(dtype=bool, copy=False)
    if "mode" in df.columns:
        fallback = np.array(
            [_normalize_fallback_mode(v) for v in df["mode"].tolist()],
            dtype=object,
        )
    else:
        fallback = np.full(len(df), None, dtype=object)
    resolved = np.where(is_tele, "Telemetric", np.where(is_manual, "Manual", fallback))
    return pd.Series(resolved, index=df.index, dtype="object")


def _same_mode_values(left: list[Any], right: list[Any]) -> bool:
    for current, expected in zip(left, right):
        if current is None:
            if expected is not None:
                return False
        elif pd.isna(current):
            return False
        elif expected is None or current != expected:
            return False
    return True


def repair_cached_modes(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame
    resolved = resolve_groundwater_mode(frame)
    if "mode" in frame.columns and _same_mode_values(frame["mode"].tolist(), resolved.tolist()):
        return frame
    repaired = frame.copy()
    repaired["mode"] = resolved
    return repaired


def _canonical_mode_col(df: pd.DataFrame) -> pd.Series:
    return resolve_groundwater_mode(df).fillna("").astype(str).str.strip().str.lower()


def _is_telemetric_depth_mask(df: pd.DataFrame) -> pd.Series:
    return ~_is_non_depth_mask(df) & (_canonical_mode_col(df) == "telemetric")


def _is_manual_depth_mask(df: pd.DataFrame) -> pd.Series:
    return ~_is_non_depth_mask(df) & (_canonical_mode_col(df) == "manual")


def _is_ggz_mask(df: pd.DataFrame) -> pd.Series:
    return _is_telemetric_depth_mask(df)


def _is_non_depth_mask(df: pd.DataFrame) -> pd.Series:
    codes = _normalized_code(df)
    descriptions = df["description"].fillna("").astype(str).str.lower()
    return codes.isin(_ELEVATION_CODES) | descriptions.str.contains("amsl", regex=False)


def _is_sentinel_value_mask(df: pd.DataFrame) -> pd.Series:
    raw = pd.to_numeric(df["raw_value"], errors="coerce").astype("float64")
    return raw.isin(_NUMERIC_SENTINELS)


def _zero_island_mask(df: pd.DataFrame) -> pd.Series:
    lat = pd.to_numeric(df["latitude"], errors="coerce").astype("float64")
    lon = pd.to_numeric(df["longitude"], errors="coerce").astype("float64")
    return (lat == 0.0) & (lon == 0.0)


def _repair_frame_coordinates(
    df: pd.DataFrame,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> pd.DataFrame:
    if df.empty:
        return df
    override_map = load_coord_overrides() if overrides is None else overrides
    lat_arr = df["latitude"].to_numpy(dtype="float64", copy=True)
    lon_arr = df["longitude"].to_numpy(dtype="float64", copy=True)
    codes = df["station_code"].tolist()
    states = df["state"].tolist()
    cache: dict[tuple[Any, Any, float | None, float | None], tuple[float, float, str | None]] = {}
    changed = False
    for idx in range(len(df)):
        lat_v = float(lat_arr[idx])
        lon_v = float(lon_arr[idx])
        raw_code = codes[idx]
        code_str = raw_code.strip() if isinstance(raw_code, str) else ""
        has_override = bool(code_str) and code_str in override_map
        if not has_override:
            if not (math.isfinite(lat_v) and math.isfinite(lon_v)):
                continue
            if lat_v == 0.0 and lon_v == 0.0:
                continue
        raw_state = states[idx]
        state_str = raw_state if isinstance(raw_state, str) else None
        key = (
            code_str,
            state_str,
            lat_v if math.isfinite(lat_v) else None,
            lon_v if math.isfinite(lon_v) else None,
        )
        cached = cache.get(key)
        if cached is None:
            cached = repair_coordinate_pair(
                lat_v,
                lon_v,
                state_str,
                station_code=code_str or None,
                overrides=override_map,
            )
            cache[key] = cached
        new_lat, new_lon, action = cached
        if action in (
            "swapped",
            "decimal_restored",
            "leading_digit_restored",
            "override_coords",
        ):
            lat_arr[idx] = new_lat
            lon_arr[idx] = new_lon
            changed = True
    if changed:
        df["latitude"] = pd.Series(lat_arr, index=df.index, dtype="float64")
        df["longitude"] = pd.Series(lon_arr, index=df.index, dtype="float64")
    return df


def _invalid_coords_mask(df: pd.DataFrame) -> pd.Series:
    lat = pd.to_numeric(df["latitude"], errors="coerce").astype("float64")
    lon = pd.to_numeric(df["longitude"], errors="coerce").astype("float64")
    min_lat, max_lat = _INDIA_LAT_BOUNDS
    min_lon, max_lon = _INDIA_LON_BOUNDS
    zero_island = (lat == 0.0) & (lon == 0.0)
    bad_lat = lat.notna() & ((lat < min_lat) | (lat > max_lat))
    bad_lon = lon.notna() & ((lon < min_lon) | (lon > max_lon))
    base_invalid = zero_island | bad_lat | bad_lon
    candidates = lat.notna() & lon.notna() & ~base_invalid
    if not candidates.any() or "state" not in df.columns:
        return base_invalid

    overrides = load_coord_overrides()
    keep_codes = {
        code
        for code, entry in overrides.items()
        if entry.get("action") == "keep_coords"
    }
    wrong_state = np.zeros(len(df), dtype=bool)
    lat_arr = lat.to_numpy(dtype="float64", copy=False)
    lon_arr = lon.to_numpy(dtype="float64", copy=False)
    cand_arr = candidates.to_numpy(dtype=bool, copy=False)
    states = df["state"].tolist()
    codes = (
        df["station_code"].tolist()
        if "station_code" in df.columns
        else [None] * len(df)
    )
    check_cache: dict[tuple[str, str | None, float, float], bool] = {}
    for idx in range(len(df)):
        if not cand_arr[idx]:
            continue
        raw_state = states[idx]
        if not isinstance(raw_state, str) or not raw_state.strip():
            continue
        raw_code = codes[idx]
        code_str = raw_code.strip() if isinstance(raw_code, str) else ""
        if code_str and code_str in keep_codes:
            continue
        lat_v = float(lat_arr[idx])
        lon_v = float(lon_arr[idx])
        key = (code_str, raw_state, lat_v, lon_v)
        flagged = check_cache.get(key)
        if flagged is None:
            state_key = resolve_state_bbox_key(raw_state)
            flagged = state_key is not None and not is_coord_in_state_bbox(
                lat_v,
                lon_v,
                state_key,
            )
            check_cache[key] = flagged
        if flagged:
            wrong_state[idx] = True

    return base_invalid | pd.Series(wrong_state, index=df.index, dtype="bool")


def _existing_invalid_coords_mask(df: pd.DataFrame) -> pd.Series:
    if "qc_flag" not in df.columns:
        return pd.Series(False, index=df.index, dtype="bool")
    return df["qc_flag"].fillna("").astype(str).str.contains("INVALID_COORDS", regex=False)


def _is_telemetric_mask(df: pd.DataFrame, *, include_elevation: bool) -> pd.Series:
    if include_elevation:
        return _canonical_mode_col(df) == "telemetric"
    return _is_telemetric_depth_mask(df)


def _is_manual_mask(df: pd.DataFrame, *, include_elevation: bool) -> pd.Series:
    if include_elevation:
        return _canonical_mode_col(df) == "manual"
    return _is_manual_depth_mask(df)


def _filter_groundwater_rows(
    df: pd.DataFrame,
    *,
    mode: str,
    include_elevation: bool,
) -> pd.DataFrame:
    non_depth = _is_non_depth_mask(df)
    if include_elevation:
        mask = pd.Series(True, index=df.index, dtype="bool")
    else:
        mask = ~non_depth

    if mode == "telemetric":
        mask = mask & _is_telemetric_mask(df, include_elevation=include_elevation)
    elif mode == "manual":
        mask = mask & _is_manual_mask(df, include_elevation=include_elevation)

    return df.loc[mask].copy()


def _compute_depth(df: pd.DataFrame, normalize_sign: bool) -> pd.Series:
    raw = pd.to_numeric(df["raw_value"], errors="coerce").astype("float64")
    excluded = _is_non_depth_mask(df) | _is_sentinel_value_mask(df)
    depth = raw.copy()
    if normalize_sign:
        tele_depth = _is_telemetric_mask(df, include_elevation=False)
        depth = depth.where(~tele_depth, raw.abs())
        depth = depth.mask(depth == 0.0, 0.0)
    return depth.mask(excluded, np.nan)


def _compute_flatline_mask(df: pd.DataFrame) -> pd.Series:
    flatline = pd.Series(False, index=df.index, dtype="bool")
    is_tele = _is_telemetric_mask(df, include_elevation=False)
    if not is_tele.any():
        return flatline

    pos = np.flatnonzero(is_tele.to_numpy(dtype=bool, copy=False))
    tele_rows = df.iloc[pos]
    if "agency" in tele_rows.columns:
        agency_col = tele_rows["agency"].fillna("").astype(str)
    else:
        agency_col = pd.Series("", index=tele_rows.index, dtype="object")

    tele = pd.DataFrame(
        {
            "agency": agency_col.to_numpy(),
            "station_code": tele_rows["station_code"].fillna("").astype(str).to_numpy(),
            "datatype_code": _normalized_code(tele_rows).to_numpy(),
            "datetime": parse_timestamps(tele_rows["datetime"]).to_numpy(),
            "depth_m": pd.to_numeric(tele_rows["depth_m"], errors="coerce").to_numpy(dtype="float64"),
        },
        index=pos,
    )
    tele = tele.sort_values(
        ["agency", "station_code", "datatype_code", "datetime"],
        kind="mergesort",
    )
    agencies = tele["agency"]
    stations = tele["station_code"]
    codes = tele["datatype_code"]
    times = tele["datetime"]
    prev_times = times.shift()
    depths = tele["depth_m"]
    run_breaks = (
        (agencies != agencies.shift())
        | (stations != stations.shift())
        | (codes != codes.shift())
        | times.isna()
        | prev_times.isna()
        | ((times - prev_times) > _FLATLINE_MAX_GAP)
        | (depths != depths.shift())
    )
    run_ids = run_breaks.cumsum()
    run_sizes = depths.groupby(run_ids).transform("size")
    tele_flat = depths.notna() & times.notna() & (run_sizes >= _FLATLINE_MIN_RUN)
    result = np.zeros(len(df), dtype=bool)
    result[tele.index.to_numpy()] = tele_flat.to_numpy(dtype=bool)
    return pd.Series(result, index=df.index, dtype="bool")


def _strip_flatline_flag(value: Any) -> list[str]:
    if value is None or pd.isna(value):
        return []
    text = str(value).strip()
    if not text:
        return []
    return [
        token.strip()
        for token in text.split(",")
        if token.strip() and token.strip() != "FLATLINE"
    ]


def recompute_flatline_flags(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame
    non_depth_mask = _is_non_depth_mask(frame)
    sentinel_mask = _is_sentinel_value_mask(frame)
    flatline_mask = ~non_depth_mask & ~sentinel_mask & _compute_flatline_mask(frame)

    existing = (
        frame["qc_flag"].tolist()
        if "qc_flag" in frame.columns
        else [None] * len(frame)
    )
    updated: list[str | None] = []
    for raw_flag, is_flatline in zip(existing, flatline_mask.tolist()):
        if raw_flag is None:
            updated.append("FLATLINE" if is_flatline else None)
            continue
        tokens = _strip_flatline_flag(raw_flag)
        if (
            is_flatline
            and "NON_DEPTH_DATATYPE" not in tokens
            and "SENTINEL_VALUE" not in tokens
        ):
            tokens.append("FLATLINE")
        updated.append(",".join(tokens) if tokens else None)

    work = frame.copy()
    work["qc_flag"] = pd.Series(updated, index=work.index, dtype="object")
    return work


def _rounded_well_depth_limit(depth: pd.Series, well_depth: pd.Series) -> pd.Series:
    limit = well_depth + _WELL_DEPTH_TOLERANCE_M
    projected = limit.astype("float32").astype("float64")
    return well_depth.gt(0) & projected.gt(limit) & depth.abs().eq(projected)


def repair_cached_well_depth_flags(frame: pd.DataFrame) -> pd.DataFrame:
    rounded = _rounded_well_depth_limit(frame["depth_m"], frame["well_depth_m"])
    if not rounded.any():
        return frame
    flags = frame.loc[rounded, "qc_flag"].fillna("")
    affected = flags[flags.str.contains("EXCEEDS_WELL_DEPTH", regex=False)]
    if affected.empty:
        return frame
    repaired = frame.copy()
    repaired.loc[affected.index, "qc_flag"] = affected.map(
        lambda value: ",".join(flag for flag in value.split(",") if flag != "EXCEEDS_WELL_DEPTH") or None
    )
    return repaired


def _compute_qc_flags(
    df: pd.DataFrame,
    invalid_coords_mask: pd.Series | None = None,
) -> pd.Series:
    depth = df["depth_m"]
    well_depth = df["well_depth_m"]
    non_depth_mask = _is_non_depth_mask(df)
    sentinel_mask = ~non_depth_mask & _is_sentinel_value_mask(df)

    missing_mask = ~non_depth_mask & ~sentinel_mask & depth.isna()
    coords_mask = _invalid_coords_mask(df) | _existing_invalid_coords_mask(df)
    if invalid_coords_mask is not None:
        coords_mask = coords_mask | invalid_coords_mask.reindex(df.index, fill_value=False).astype("bool")
    coords_mask = ~non_depth_mask & coords_mask

    valid_depth_mask = ~non_depth_mask & ~sentinel_mask & depth.notna()
    negative_mask = valid_depth_mask & (depth < 0.0)
    exceeds_mask = (
        valid_depth_mask
        & well_depth.notna()
        & (well_depth > 0.0)
        & (depth.abs() > (well_depth + _WELL_DEPTH_TOLERANCE_M))
        & ~_rounded_well_depth_limit(depth, well_depth)
    )
    extreme_mask = valid_depth_mask & (depth.abs() > _EXTREME_DEPTH_LIMIT_M)
    flatline_mask = ~non_depth_mask & ~sentinel_mask & _compute_flatline_mask(df)

    flags: list[str | None] = []
    for (
        is_non_depth,
        is_sentinel,
        is_missing,
        is_invalid_coords,
        is_negative,
        is_exceeds,
        is_extreme,
        is_flatline,
    ) in zip(
        non_depth_mask,
        sentinel_mask,
        missing_mask,
        coords_mask,
        negative_mask,
        exceeds_mask,
        extreme_mask,
        flatline_mask,
    ):
        if is_non_depth:
            flags.append("NON_DEPTH_DATATYPE")
            continue
        row_flags: list[str] = []
        if is_sentinel:
            row_flags.append("SENTINEL_VALUE")
        if is_missing:
            row_flags.append("MISSING_VALUE")
        if is_invalid_coords:
            row_flags.append("INVALID_COORDS")
        if is_negative:
            row_flags.append("NEGATIVE_DEPTH")
        if is_exceeds:
            row_flags.append("EXCEEDS_WELL_DEPTH")
        if is_extreme:
            row_flags.append("EXTREME_DEPTH")
        if is_flatline:
            row_flags.append("FLATLINE")
        flags.append(",".join(row_flags) if row_flags else None)

    return pd.Series(flags, index=df.index, dtype="object")


def repair_cached_sentinels(frame: pd.DataFrame) -> pd.DataFrame:
    candidates = _is_sentinel_value_mask(frame)
    if not candidates.any():
        return frame
    mask = candidates & ~_is_non_depth_mask(frame) & (
        frame["depth_m"].notna()
        | ~frame["qc_flag"].fillna("").astype(str).str.contains("SENTINEL_VALUE", regex=False)
    )
    if not mask.any():
        return frame
    repaired = frame.copy()
    repaired.loc[mask, "depth_m"] = np.nan
    flags = _compute_qc_flags(repaired.loc[mask].reset_index(drop=True))
    repaired.loc[mask, "qc_flag"] = flags.to_numpy()
    return repaired


class GroundwaterAdapter(BaseAdapter):
    def empty_frame(self) -> pd.DataFrame:
        columns: dict[str, pd.Series] = {}
        for col in GROUNDWATER_COLUMNS:
            if col == "datetime":
                columns[col] = pd.Series(dtype="datetime64[ns]")
            elif col in ("depth_m", "raw_value", "latitude", "longitude", "well_depth_m"):
                columns[col] = pd.Series(dtype="float64")
            else:
                columns[col] = pd.Series(dtype="object")
        return pd.DataFrame(columns)

    def _finalize_frame(
        self,
        df: pd.DataFrame,
        *,
        start: pd.Timestamp | None,
        end: pd.Timestamp | None,
        normalize_sign: bool,
        normalized_mode: str,
        include_elevation: bool,
    ) -> pd.DataFrame:
        for col in _SENTINEL_COLUMNS:
            df[col] = pd.Series(
                [_clean_sentinel_value(v) for v in df[col]],
                index=df.index,
                dtype="object",
            )

        for col in _NUMERIC_COLUMNS:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
        df["well_depth_m"] = df["well_depth_m"].mask(df["well_depth_m"] <= 0.0, np.nan)

        df["datetime"] = parse_timestamps(df["datetime"])
        df["mode"] = resolve_groundwater_mode(df)
        df["depth_m"] = _compute_depth(df, normalize_sign=normalize_sign)
        df = _filter_groundwater_rows(
            df,
            mode=normalized_mode,
            include_elevation=include_elevation,
        )
        df = clip_date_range(df, "datetime", start, end)

        if df.empty:
            return self.empty_frame()

        df = df.drop_duplicates(subset=_DEDUP_KEYS, keep="last")
        df = df.sort_values(_SORT_KEYS, kind="mergesort").reset_index(drop=True)

        df = _repair_frame_coordinates(df)
        invalid_coords = _invalid_coords_mask(df)
        zero_island = _zero_island_mask(df)
        if zero_island.any():
            df.loc[zero_island, ["latitude", "longitude"]] = np.nan

        df["qc_flag"] = _compute_qc_flags(df, invalid_coords_mask=invalid_coords)

        return df[GROUNDWATER_COLUMNS]

    def normalize_records(
        self,
        records: list[dict[str, Any]],
        *,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
        normalize_sign: bool = True,
        mode: str = "all",
        include_elevation: bool = False,
        **options: Any,
    ) -> pd.DataFrame:
        normalized_mode = _validate_mode(mode)
        if not records:
            return self.empty_frame()

        raw_df = pd.DataFrame.from_records(records)
        mapped: dict[str, pd.Series] = {}
        for src_key, dst_col in _DATASET_FIELD_MAP.items():
            if src_key in raw_df.columns:
                mapped[dst_col] = raw_df[src_key]
            else:
                mapped[dst_col] = pd.Series([None] * len(raw_df), index=raw_df.index, dtype="object")

        df = pd.DataFrame(mapped, index=raw_df.index)
        return self._finalize_frame(
            df,
            start=start,
            end=end,
            normalize_sign=normalize_sign,
            normalized_mode=normalized_mode,
            include_elevation=include_elevation,
        )

    def normalize_station_records(
        self,
        records: list[dict[str, Any]],
        station_code: str,
        *,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
        normalize_sign: bool = True,
        mode: str = "all",
        include_elevation: bool = False,
        **options: Any,
    ) -> pd.DataFrame:
        normalized_mode = _validate_mode(mode)
        if not records:
            return self.empty_frame()

        raw_df = pd.DataFrame.from_records(records)
        mapped: dict[str, pd.Series] = {}
        for col in GROUNDWATER_COLUMNS:
            if col not in ("depth_m", "qc_flag"):
                mapped[col] = pd.Series([None] * len(raw_df), index=raw_df.index, dtype="object")

        mapped["station_code"] = pd.Series([station_code] * len(raw_df), index=raw_df.index, dtype="object")
        for src_key, dst_col in _STATION_FIELD_MAP.items():
            if src_key in raw_df.columns:
                mapped[dst_col] = raw_df[src_key]

        df = pd.DataFrame(mapped, index=raw_df.index)
        return self._finalize_frame(
            df,
            start=start,
            end=end,
            normalize_sign=normalize_sign,
            normalized_mode=normalized_mode,
            include_elevation=include_elevation,
        )
