from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd

from ..core.dates import clip_date_range, parse_timestamps
from .registry import (
    ReservoirRecord,
    ReservoirRegistry,
    get_reservoir_registry,
)

RESERVOIR_COLUMNS: list[str] = [
    "reservoir_id",
    "reservoir_name",
    "date",
    "level_m",
    "storage_bcm",
    "storage_pct",
    "live_cap_bcm",
    "frl_m",
    "last_year_storage_bcm",
    "normal_10yr_storage_bcm",
    "agency",
    "state",
    "district",
    "basin",
    "sub_basin",
    "latitude",
    "longitude",
    "source",
    "cadence",
    "raw_name",
    "qc_flag",
]

_FLOAT_COLUMNS: tuple[str, ...] = (
    "level_m",
    "storage_bcm",
    "storage_pct",
    "live_cap_bcm",
    "frl_m",
    "last_year_storage_bcm",
    "normal_10yr_storage_bcm",
    "latitude",
    "longitude",
)

_DEDUP_KEYS: list[str] = [
    "reservoir_id",
    "reservoir_name",
    "state",
    "district",
    "date",
    "agency",
    "source",
]
_SORT_KEYS: list[str] = ["reservoir_id", "reservoir_name", "state", "district", "date"]

_STATE_SPELLING_FIXES: dict[str, str] = {
    "gujrat": "Gujarat",
    "chattisgarh": "Chhattisgarh",
    "orissa": "Odisha",
    "uttaranchal": "Uttarakhand",
}

_TEXT_SENTINELS: frozenset[str] = frozenset(
    {"", "-", "na", "n/a", "null", "none", "not available", "not_available"}
)

_TRAILING_BASIN_RE = re.compile(r"\s+basin$", re.IGNORECASE)
_DOT_DATE_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")
_STORAGE_CURVE_STEP_START = pd.Timestamp("2025-05-01")
_CAPACITY_TOLERANCE_FACTOR: float = 1.05
_LEVEL_TOLERANCE_M: float = 0.5
_LEVEL_FLOOR_RATIO: float = 0.5
_MIN_FRL_FOR_FLOOR_M: float = 50.0


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.lower() in _TEXT_SENTINELS:
            return None
        return cleaned
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    cleaned = str(value).strip()
    if cleaned.lower() in _TEXT_SENTINELS:
        return None
    return cleaned


def _clean_state(value: Any) -> str | None:
    cleaned = _clean_text(value)
    if cleaned is None:
        return None
    return _STATE_SPELLING_FIXES.get(cleaned.lower(), cleaned)


def _clean_basin(value: Any) -> str | None:
    cleaned = _clean_text(value)
    if cleaned is None:
        return None
    stripped = _TRAILING_BASIN_RE.sub("", cleaned).strip()
    if stripped.lower() == "brahamaputra":
        return "Brahmaputra"
    if stripped.lower() == "subernarekha":
        return "Subarnarekha"
    return stripped or None


def _to_float(value: Any) -> float:
    if value is None:
        return float("nan")
    if isinstance(value, bool):
        return float("nan")
    if isinstance(value, (int, float)):
        val = float(value)
        return val if math.isfinite(val) else float("nan")
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.lower() in _TEXT_SENTINELS:
            return float("nan")
        try:
            val = float(cleaned)
            return val if math.isfinite(val) else float("nan")
        except ValueError:
            return float("nan")
    try:
        if pd.isna(value):
            return float("nan")
        val = float(value)
        return val if math.isfinite(val) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _parse_dates_series(series: pd.Series) -> pd.Series:
    if series.empty:
        return pd.Series(dtype="datetime64[ns]")
    if pd.api.types.is_datetime64_any_dtype(series):
        return parse_timestamps(series).dt.normalize()

    as_str = series.astype("object")
    sample = next((v for v in as_str if isinstance(v, str) and v.strip()), None)
    if isinstance(sample, str) and _DOT_DATE_RE.match(sample.strip()):
        dt = pd.to_datetime(as_str, format="%d.%m.%Y", errors="coerce")
        missing = dt.isna() & series.notna()
        if missing.any():
            dt = dt.fillna(parse_timestamps(series.loc[missing]))
    else:
        dt = parse_timestamps(series)
        missing = dt.isna() & series.notna()
        if missing.any():
            fallback = pd.to_datetime(
                series.loc[missing], format="%d.%m.%Y", errors="coerce"
            )
            dt = dt.fillna(fallback)
    return dt.dt.normalize()


def _first_present(row: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
    return None


def _compute_storage_pct(
    storage_bcm: pd.Series,
    live_cap_bcm: pd.Series,
    existing_pct: pd.Series | None = None,
) -> pd.Series:
    valid = storage_bcm.notna() & live_cap_bcm.notna() & (live_cap_bcm > 0.0)
    computed = pd.Series(np.nan, index=storage_bcm.index, dtype="float64")
    if valid.any():
        computed.loc[valid] = np.round(
            100.0 * storage_bcm.loc[valid] / live_cap_bcm.loc[valid], 2
        )
    if existing_pct is not None:
        existing = pd.to_numeric(existing_pct, errors="coerce").astype("float64")
        return existing.where(existing.notna(), computed)
    return computed


def _compute_qc_flags(
    df: pd.DataFrame,
    dsl_m: pd.Series,
    storage_curve_step: pd.Series,
) -> pd.Series:
    level = df["level_m"]
    storage = df["storage_bcm"]
    live_cap = df["live_cap_bcm"]
    frl = df["frl_m"]
    dates = df["date"]
    sources = df["source"].fillna("").astype(str).str.strip().str.lower()

    missing_mask = level.isna() & storage.isna()
    negative_storage_mask = storage.notna() & (storage < 0.0)
    exceeds_cap_mask = (
        storage.notna()
        & live_cap.notna()
        & (live_cap > 0.0)
        & (storage > (live_cap * _CAPACITY_TOLERANCE_FACTOR))
    )
    exceeds_frl_mask = (
        level.notna()
        & frl.notna()
        & (frl > 0.0)
        & (level > (frl + _LEVEL_TOLERANCE_M))
    )
    has_valid_dsl = (
        dsl_m.notna()
        & (dsl_m > 0.0)
        & (frl.isna() | (dsl_m < frl))
    )
    below_dsl_mask = (
        level.notna()
        & has_valid_dsl
        & (level < (dsl_m - _LEVEL_TOLERANCE_M))
    )
    implausible_level_mask = (
        level.notna()
        & frl.notna()
        & (frl > 0.0)
        & (~has_valid_dsl)
        & (
            (level <= 0.0)
            | ((frl >= _MIN_FRL_FOR_FLOOR_M) & (level < (frl * _LEVEL_FLOOR_RATIO)))
        )
    )
    step_mask = (
        storage_curve_step.fillna(False).astype("bool")
        & dates.notna()
        & (dates >= _STORAGE_CURVE_STEP_START)
        & sources.isin({"rsms_bulletin", "cwc_bulletin", "wris"})
    )

    flags: list[str | None] = []
    for (
        is_missing,
        is_neg,
        is_exc_cap,
        is_exc_frl,
        is_below_dsl,
        is_implausible,
        is_step,
    ) in zip(
        missing_mask,
        negative_storage_mask,
        exceeds_cap_mask,
        exceeds_frl_mask,
        below_dsl_mask,
        implausible_level_mask,
        step_mask,
    ):
        row_flags: list[str] = []
        if is_missing:
            row_flags.append("MISSING_VALUE")
        if is_neg:
            row_flags.append("NEGATIVE_STORAGE")
        if is_exc_cap:
            row_flags.append("EXCEEDS_CAPACITY")
        if is_exc_frl:
            row_flags.append("EXCEEDS_FRL")
        if is_below_dsl:
            row_flags.append("BELOW_DSL")
        if is_implausible:
            row_flags.append("IMPLAUSIBLE_LEVEL")
        if is_step:
            row_flags.append("STORAGE_CURVE_STEP")
        flags.append(",".join(row_flags) if row_flags else None)

    return pd.Series(flags, index=df.index, dtype="object")


def _lookup_registry_for_wris(
    registry: ReservoirRegistry,
    raw_name: str | None,
    state: str | None,
    row_agency: str,
) -> ReservoirRecord | None:
    if not raw_name or row_agency.strip().upper() != "CWC":
        return None
    record = registry.resolve_by_wris_name(raw_name)
    if record is not None:
        return record
    return registry.resolve_by_rsms_name(raw_name, state=state)


def _lookup_registry_for_bulletin(
    registry: ReservoirRegistry,
    reservoir_id: str | None,
    raw_name: str | None,
    reservoir_name: str | None,
    state: str | None,
) -> ReservoirRecord | None:
    if reservoir_id:
        record = registry.get_by_id(reservoir_id)
        if record is not None:
            return record
    for candidate in (raw_name, reservoir_name):
        if not candidate:
            continue
        record = registry.resolve_by_rsms_name(candidate, state=state)
        if record is not None:
            return record
        record = registry.resolve_by_wris_name(candidate)
        if record is not None:
            return record
    return None


def _pick_column(df: pd.DataFrame, candidates: tuple[str, ...]) -> pd.Series:
    for col in candidates:
        if col in df.columns:
            return df[col]
    return pd.Series([None] * len(df), index=df.index, dtype="object")


class ReservoirAdapter:
    def empty_frame(self) -> pd.DataFrame:
        columns: dict[str, pd.Series] = {}
        for col in RESERVOIR_COLUMNS:
            if col == "date":
                columns[col] = pd.Series(dtype="datetime64[ns]")
            elif col in _FLOAT_COLUMNS:
                columns[col] = pd.Series(dtype="float64")
            else:
                columns[col] = pd.Series(dtype="object")
        return pd.DataFrame(columns)

    def _finalize_frame(
        self,
        df: pd.DataFrame,
        *,
        dsl_m: pd.Series,
        storage_curve_step: pd.Series,
        start: pd.Timestamp | None,
        end: pd.Timestamp | None,
    ) -> pd.DataFrame:
        if df.empty:
            return self.empty_frame()

        df = df.copy()
        df["date"] = _parse_dates_series(df["date"])
        for col in _FLOAT_COLUMNS:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")

        df["_dsl_m"] = pd.to_numeric(dsl_m, errors="coerce").astype("float64")
        df["_storage_curve_step"] = storage_curve_step.fillna(False).astype("bool")

        df = clip_date_range(df, "date", start, end)
        if df.empty:
            return self.empty_frame()

        df = df.drop_duplicates(subset=_DEDUP_KEYS, keep="last")
        df = df.sort_values(_SORT_KEYS, kind="mergesort", na_position="last").reset_index(
            drop=True
        )

        df["qc_flag"] = _compute_qc_flags(
            df,
            dsl_m=df["_dsl_m"],
            storage_curve_step=df["_storage_curve_step"],
        )
        return df[RESERVOIR_COLUMNS]

    def normalize_wris_records(
        self,
        records: list[dict[str, Any]],
        *,
        registry: ReservoirRegistry | None = None,
        agency: str = "CWC",
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
    ) -> pd.DataFrame:
        if not records:
            return self.empty_frame()

        active_registry = registry if registry is not None else get_reservoir_registry()
        default_agency = agency.strip() if isinstance(agency, str) and agency.strip() else "CWC"

        normalized_rows: list[dict[str, Any]] = []
        dsl_values: list[float] = []
        curve_step_values: list[bool] = []

        for raw in records:
            raw_name = _clean_text(
                _first_present(raw, ("Reservoir Name", "reservoirName", "reservoir_name", "name"))
            )
            row_agency = (
                _clean_text(_first_present(raw, ("Agency Name", "agencyName", "agency")))
                or default_agency
            )
            upstream_state = _clean_state(
                _first_present(raw, ("Parent", "stateName", "state"))
            )
            upstream_district = _clean_text(
                _first_present(raw, ("Child", "districtName", "district"))
            )
            upstream_basin = _clean_basin(
                _first_present(raw, ("basinName", "basin"))
            )
            upstream_sub_basin = _clean_text(
                _first_present(raw, ("subBasinName", "sub_basin"))
            )
            raw_date = _first_present(raw, ("Date", "date", "dataTime"))
            upstream_frl = _to_float(_first_present(raw, ("FRL", "frl", "frl_m")))
            upstream_live_cap = _to_float(
                _first_present(raw, ("Live Cap FRL", "liveCapFrl", "live_cap_bcm"))
            )
            level_m = _to_float(
                _first_present(raw, ("Level", "level", "reservoirLevel", "level_m"))
            )
            storage_bcm = _to_float(
                _first_present(
                    raw,
                    (
                        "Current Live Storage",
                        "currentLiveStorage_BMC",
                        "storage_bcm",
                        "dataValue",
                    ),
                )
            )
            upstream_lat = _to_float(_first_present(raw, ("latitude", "Latitude")))
            upstream_lon = _to_float(_first_present(raw, ("longitude", "Longitude")))

            rec = _lookup_registry_for_wris(
                active_registry,
                raw_name=raw_name,
                state=upstream_state,
                row_agency=row_agency,
            )

            if rec is not None:
                reservoir_id: str | None = rec.reservoir_id
                reservoir_name: str | None = rec.name
                state = rec.state
                district = rec.district if rec.district is not None else upstream_district
                basin: str | None = rec.basin
                sub_basin = rec.sub_basin if rec.sub_basin is not None else upstream_sub_basin
                latitude = rec.latitude if rec.latitude is not None else upstream_lat
                longitude = rec.longitude if rec.longitude is not None else upstream_lon
                frl_m = rec.frl_m if rec.frl_m is not None else upstream_frl
                live_cap_bcm = (
                    rec.live_cap_bcm if rec.live_cap_bcm is not None else upstream_live_cap
                )
                dsl_val = rec.dsl_m if rec.dsl_m is not None else float("nan")
                is_step = rec.storage_curve_step
            else:
                reservoir_id = _clean_text(_first_present(raw, ("reservoir_id",)))
                reservoir_name = raw_name
                state = upstream_state
                district = upstream_district
                basin = upstream_basin
                sub_basin = upstream_sub_basin
                latitude = upstream_lat
                longitude = upstream_lon
                frl_m = upstream_frl
                live_cap_bcm = upstream_live_cap
                dsl_val = float("nan")
                is_step = False

            normalized_rows.append(
                {
                    "reservoir_id": reservoir_id,
                    "reservoir_name": reservoir_name,
                    "date": raw_date,
                    "level_m": level_m,
                    "storage_bcm": storage_bcm,
                    "storage_pct": float("nan"),
                    "live_cap_bcm": live_cap_bcm,
                    "frl_m": frl_m,
                    "last_year_storage_bcm": float("nan"),
                    "normal_10yr_storage_bcm": float("nan"),
                    "agency": row_agency,
                    "state": state,
                    "district": district,
                    "basin": basin,
                    "sub_basin": sub_basin,
                    "latitude": latitude,
                    "longitude": longitude,
                    "source": "wris",
                    "cadence": "daily",
                    "raw_name": raw_name,
                    "qc_flag": None,
                }
            )
            dsl_values.append(dsl_val)
            curve_step_values.append(is_step)

        df = pd.DataFrame(normalized_rows, columns=RESERVOIR_COLUMNS)
        df["storage_bcm"] = pd.to_numeric(df["storage_bcm"], errors="coerce").astype("float64")
        df["live_cap_bcm"] = pd.to_numeric(df["live_cap_bcm"], errors="coerce").astype("float64")
        df["storage_pct"] = _compute_storage_pct(df["storage_bcm"], df["live_cap_bcm"])

        return self._finalize_frame(
            df,
            dsl_m=pd.Series(dsl_values, index=df.index, dtype="float64"),
            storage_curve_step=pd.Series(curve_step_values, index=df.index, dtype="bool"),
            start=start,
            end=end,
        )

    def normalize_bulletin_frame(
        self,
        df: pd.DataFrame,
        *,
        registry: ReservoirRegistry | None = None,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
    ) -> pd.DataFrame:
        if df is None or df.empty:
            return self.empty_frame()

        active_registry = registry if registry is not None else get_reservoir_registry()
        work = df.reset_index(drop=True)

        col_reservoir_id = _pick_column(work, ("reservoir_id", "nrld_id"))
        col_reservoir_name = _pick_column(work, ("reservoir_name", "name"))
        col_raw_name = _pick_column(
            work, ("raw_name", "rsms_name", "reservoir_name", "name")
        )
        col_date = _pick_column(work, ("date", "bulletin_date", "latest_date"))
        col_level = _pick_column(work, ("level_m", "current_level_m", "level"))
        col_storage = _pick_column(work, ("storage_bcm", "current_storage_bcm", "storage"))
        col_pct = _pick_column(work, ("storage_pct", "current_storage_pct"))
        col_live_cap = _pick_column(work, ("live_cap_bcm", "live_cap_frl"))
        col_frl = _pick_column(work, ("frl_m", "frl"))
        col_last_yr = _pick_column(work, ("last_year_storage_bcm", "last_year_storage"))
        col_normal = _pick_column(
            work, ("normal_10yr_storage_bcm", "normal_storage_bcm", "normal_storage")
        )
        col_agency = _pick_column(work, ("agency",))
        col_state = _pick_column(work, ("state",))
        col_district = _pick_column(work, ("district",))
        col_basin = _pick_column(work, ("basin",))
        col_sub_basin = _pick_column(work, ("sub_basin",))
        col_lat = _pick_column(work, ("latitude",))
        col_lon = _pick_column(work, ("longitude",))
        col_source = _pick_column(work, ("source",))
        col_cadence = _pick_column(work, ("cadence",))

        rows: list[dict[str, Any]] = []
        dsl_values: list[float] = []
        curve_step_values: list[bool] = []

        for idx in range(len(work)):
            rid = _clean_text(col_reservoir_id.iat[idx])
            rname = _clean_text(col_reservoir_name.iat[idx])
            raw_name = _clean_text(col_raw_name.iat[idx]) or rname
            st = _clean_state(col_state.iat[idx])
            dist = _clean_text(col_district.iat[idx])
            bsn = _clean_basin(col_basin.iat[idx])
            sub_bsn = _clean_text(col_sub_basin.iat[idx])
            lat = _to_float(col_lat.iat[idx])
            lon = _to_float(col_lon.iat[idx])
            frl = _to_float(col_frl.iat[idx])
            live_cap = _to_float(col_live_cap.iat[idx])
            agency_val = _clean_text(col_agency.iat[idx]) or "CWC"
            source_val = _clean_text(col_source.iat[idx]) or "rsms_bulletin"
            cadence_val = _clean_text(col_cadence.iat[idx]) or "weekly"

            rec = _lookup_registry_for_bulletin(
                active_registry,
                reservoir_id=rid,
                raw_name=raw_name,
                reservoir_name=rname,
                state=st,
            )

            if rec is not None:
                rid = rec.reservoir_id
                rname = rec.name
                st = rec.state
                dist = rec.district if rec.district is not None else dist
                bsn = rec.basin
                sub_bsn = rec.sub_basin if rec.sub_basin is not None else sub_bsn
                if rec.latitude is not None:
                    lat = rec.latitude
                if rec.longitude is not None:
                    lon = rec.longitude
                if rec.frl_m is not None:
                    frl = rec.frl_m
                if rec.live_cap_bcm is not None:
                    live_cap = rec.live_cap_bcm
                dsl_val = rec.dsl_m if rec.dsl_m is not None else float("nan")
                is_step = rec.storage_curve_step
            else:
                dsl_val = float("nan")
                is_step = False

            rows.append(
                {
                    "reservoir_id": rid,
                    "reservoir_name": rname or raw_name,
                    "date": col_date.iat[idx],
                    "level_m": _to_float(col_level.iat[idx]),
                    "storage_bcm": _to_float(col_storage.iat[idx]),
                    "storage_pct": _to_float(col_pct.iat[idx]),
                    "live_cap_bcm": live_cap,
                    "frl_m": frl,
                    "last_year_storage_bcm": _to_float(col_last_yr.iat[idx]),
                    "normal_10yr_storage_bcm": _to_float(col_normal.iat[idx]),
                    "agency": agency_val,
                    "state": st,
                    "district": dist,
                    "basin": bsn,
                    "sub_basin": sub_bsn,
                    "latitude": lat,
                    "longitude": lon,
                    "source": source_val,
                    "cadence": cadence_val,
                    "raw_name": raw_name,
                    "qc_flag": None,
                }
            )
            dsl_values.append(dsl_val)
            curve_step_values.append(is_step)

        out = pd.DataFrame(rows, columns=RESERVOIR_COLUMNS)
        out["storage_bcm"] = pd.to_numeric(out["storage_bcm"], errors="coerce").astype("float64")
        out["live_cap_bcm"] = pd.to_numeric(out["live_cap_bcm"], errors="coerce").astype("float64")
        out["storage_pct"] = _compute_storage_pct(
            out["storage_bcm"],
            out["live_cap_bcm"],
            existing_pct=out["storage_pct"],
        )

        return self._finalize_frame(
            out,
            dsl_m=pd.Series(dsl_values, index=out.index, dtype="float64"),
            storage_curve_step=pd.Series(curve_step_values, index=out.index, dtype="bool"),
            start=start,
            end=end,
        )
