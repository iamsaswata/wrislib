from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd

from ..core.dates import parse_timestamps

CUSEC_TO_CUMECS: float = 0.028316846592

_DECIMAL_SENTINELS: frozenset[float] = frozenset(
    {
        -100000000.0,
        -99999.99,
        -9999.0,
        -999.999,
        -999.99,
        -999.0,
        -99.99,
        -99.9,
    }
)
_NUMERIC_SENTINELS: frozenset[float] = _DECIMAL_SENTINELS | frozenset(
    float(np.float32(val)) for val in _DECIMAL_SENTINELS
)

_CUSEC_TOKENS: frozenset[str] = frozenset(
    {
        "cusec",
        "cusecs",
        "cfs",
        "ft3/s",
        "ft3/sec",
        "ft^3/s",
        "ft^3/sec",
        "cuft/s",
        "cuft/sec",
        "cu.ft/s",
        "cu.ft/sec",
    }
)
_UNIT_PAREN_RE = re.compile(r"\(([^()]+)\)\s*$")
_DMY_DATETIME_RE = re.compile(
    r"^\d{1,2}[-/]\d{1,2}[-/]\d{4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?$"
)
_NWDP_TIME_CANDIDATES: tuple[str, ...] = (
    "Data Acquisition Time",
    "Monitoring Date",
    "Date",
    "dataTime",
    "datetime",
)
_NWDP_VALUE_CANDIDATES: tuple[str, ...] = (
    "Manual Daily River Water Discharge (m3/sec)",
    "Telemetry Hourly River Water Discharge (m3/sec)",
    "Discharge (M3/s)",
    "Water Discharge",
    "Total_discharge (m3/sec)",
    "dataValue",
    "raw_value",
)
_NWDP_UNIT_CANDIDATES: tuple[str, ...] = ("unitCode", "Unit", "unit", "raw_unit")


def _clean_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
    text = str(value).strip()
    return text if text else None


def _normalize_mode_label(value: Any) -> str | None:
    text = _clean_optional_str(value)
    if text is None:
        return None
    low = text.lower()
    if low.startswith("tele"):
        return "Telemetric"
    if low.startswith("man"):
        return "Manual"
    return text


def _unit_scale_factor(unit: str | None) -> float:
    if unit is None:
        return 1.0
    compact = re.sub(r"\s+", "", unit.strip().lower())
    if compact in _CUSEC_TOKENS or "cusec" in compact or compact == "cfs":
        return CUSEC_TO_CUMECS
    return 1.0


def _extract_unit_from_header(column_name: str | None) -> str:
    if not column_name:
        return "m3/sec"
    match = _UNIT_PAREN_RE.search(column_name.strip())
    if match:
        unit = match.group(1).strip()
        if unit:
            return unit
    return "m3/sec"


def _compute_discharge_cumecs(
    raw_values: pd.Series,
    raw_units: pd.Series,
) -> pd.Series:
    raw_arr = raw_values.to_numpy(dtype="float64", copy=False)
    non_finite = ~np.isfinite(raw_arr)
    sentinel_mask = raw_values.isin(_NUMERIC_SENTINELS) | non_finite
    factors = np.array(
        [_unit_scale_factor(u) for u in raw_units.tolist()],
        dtype="float64",
    )
    converted = raw_arr * factors
    result = pd.Series(converted, index=raw_values.index, dtype="float64")
    result = result.mask(result == 0.0, 0.0)
    result = result.mask(sentinel_mask, np.nan)
    return result.astype("float64")


def _parse_nwdp_timestamps(series: pd.Series) -> pd.Series:
    if series.empty:
        return pd.Series(dtype="datetime64[ns]", index=series.index)
    cleaned = series.map(lambda v: None if _clean_optional_str(v) is None else str(v).strip())
    if cleaned.isna().all():
        return pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    dmy_mask = cleaned.notna() & cleaned.astype(str).str.match(_DMY_DATETIME_RE)
    parsed = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    if dmy_mask.any():
        parsed.loc[dmy_mask] = pd.to_datetime(
            cleaned.loc[dmy_mask],
            dayfirst=True,
            format="mixed",
            errors="coerce",
        )
    rest_mask = cleaned.notna() & ~dmy_mask
    if rest_mask.any():
        parsed.loc[rest_mask] = parse_timestamps(cleaned.loc[rest_mask])
    return parsed


def _find_column(raw_df: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
    for col in candidates:
        if col in raw_df.columns:
            return col
    lowered = {str(col).strip().lower(): col for col in raw_df.columns}
    for col in candidates:
        hit = lowered.get(col.lower())
        if hit is not None:
            return hit
    return None


def _find_nwdp_value_column(raw_df: pd.DataFrame) -> str | None:
    direct = _find_column(raw_df, _NWDP_VALUE_CANDIDATES)
    if direct is not None:
        return direct
    for col in raw_df.columns:
        low = str(col).strip().lower()
        if "discharge" in low and "unit" not in low:
            return str(col)
    return None


def _resolve_wris_mode(
    datatype_codes: pd.Series,
    *,
    fallback_mode: str | None = None,
) -> pd.Series:
    if datatype_codes.empty:
        return pd.Series(dtype="object", index=datatype_codes.index)
    codes = datatype_codes.fillna("").astype(str).str.strip().str.upper()
    is_tele = (codes.str.startswith("IQ") | codes.str.startswith("IC")).to_numpy(
        dtype=bool, copy=False
    )
    is_manual = (
        codes.str.startswith("HQ") | codes.isin({"QOB", "QCO"})
    ).to_numpy(dtype=bool, copy=False)
    fallback = _normalize_mode_label(fallback_mode)
    fallback_arr = np.full(len(datatype_codes), fallback, dtype=object)
    resolved = np.where(is_tele, "Telemetric", np.where(is_manual, "Manual", fallback_arr))
    return pd.Series(resolved, index=datatype_codes.index, dtype="object")
