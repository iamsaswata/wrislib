from __future__ import annotations

import re
import warnings
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pandas as pd

IST: timezone = timezone(timedelta(hours=5, minutes=30))
_AMBIGUOUS_NUMERIC_DATE_RE = re.compile(r"^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}(?:\b|$)")


def is_date_only_input(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, int) and not isinstance(value, bool):
        return True
    if isinstance(value, date) and not isinstance(value, datetime):
        return True
    if isinstance(value, str):
        return ":" not in value
    return False


def _to_naive_ist(value: Any) -> pd.Timestamp:
    if value is None or value is pd.NaT:
        return pd.NaT
    try:
        ts = value if isinstance(value, pd.Timestamp) else pd.Timestamp(value)
    except (ValueError, TypeError):
        return pd.NaT
    if pd.isna(ts):
        return pd.NaT
    if ts.tzinfo is not None:
        return ts.tz_convert(IST).tz_localize(None)
    return ts


def _parse_fallback_scalar(value: Any) -> pd.Timestamp:
    if value is None or value is pd.NaT:
        return pd.NaT
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return _to_naive_ist(value)
    if isinstance(value, str):
        text = value.strip()
        if not text or _AMBIGUOUS_NUMERIC_DATE_RE.match(text):
            return pd.NaT
        return _to_naive_ist(text)
    return pd.NaT


def parse_timestamps(values: pd.Series | pd.Index | Sequence[Any]) -> pd.Series:
    series = values if isinstance(values, pd.Series) else pd.Series(values)
    if series.empty:
        return pd.Series(dtype="datetime64[ns]", index=series.index)
    if pd.api.types.is_datetime64_any_dtype(series):
        if getattr(series.dt, "tz", None) is not None:
            return series.dt.tz_convert(IST).dt.tz_localize(None).astype("datetime64[ns]")
        return series.astype("datetime64[ns]")

    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="In a future version of pandas, parsing datetimes with mixed time zones",
            category=FutureWarning,
        )
        try:
            parsed = pd.to_datetime(series, format="ISO8601", errors="coerce")
        except ValueError:
            return pd.Series(
                [_parse_fallback_scalar(v) for v in series],
                index=series.index,
                dtype="datetime64[ns]",
            )

    if isinstance(parsed.dtype, pd.DatetimeTZDtype):
        parsed = parsed.dt.tz_convert(IST).dt.tz_localize(None).astype("datetime64[ns]")
    elif parsed.dtype == "object":
        parsed = pd.Series(
            [_to_naive_ist(v) for v in parsed],
            index=series.index,
            dtype="datetime64[ns]",
        )
    else:
        parsed = parsed.astype("datetime64[ns]")

    missing = parsed.isna() & series.notna()
    if missing.any():
        recovered = pd.Series(
            [_parse_fallback_scalar(v) for v in series.loc[missing]],
            index=series.index[missing],
            dtype="datetime64[ns]",
        )
        parsed = parsed.fillna(recovered)

    return parsed
