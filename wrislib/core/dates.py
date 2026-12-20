from __future__ import annotations

import calendar
import re
import warnings
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import pandas as pd

if TYPE_CHECKING:
    from .cache import ChunkCache

IST: timezone = timezone(timedelta(hours=5, minutes=30))
_AMBIGUOUS_NUMERIC_DATE_RE = re.compile(r"^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}(?:\b|$)")
_YEAR_RE = re.compile(r"^\d{4}$")
_YEAR_MONTH_RE = re.compile(r"^\d{4}-\d{1,2}$")
_ISO_DATE_RE = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}$")
_COMPACT_DATE_RE = re.compile(r"^\d{8}$")


def is_date_only_input(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, int) and not isinstance(value, bool):
        return True
    if isinstance(value, date) and not isinstance(value, datetime):
        return True
    if isinstance(value, str):
        cleaned = value.strip()
        return bool(
            _YEAR_RE.match(cleaned)
            or _YEAR_MONTH_RE.match(cleaned)
            or _ISO_DATE_RE.match(cleaned)
            or _COMPACT_DATE_RE.match(cleaned)
        )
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


def _coerce_timestamp(value: Any, target_tz: Any) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if target_tz is None and ts.tzinfo is not None:
        return ts.tz_convert(IST).tz_localize(None)
    if target_tz is not None and ts.tzinfo is None:
        return ts.tz_localize(target_tz)
    if target_tz is not None and ts.tzinfo is not None:
        return ts.tz_convert(target_tz)
    return ts


def clip_date_range(
    df: pd.DataFrame,
    datetime_col: str,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
    *,
    end_inclusive_day: bool | None = None,
) -> pd.DataFrame:
    if df.empty or datetime_col not in df.columns:
        return df
    if start is None and end is None:
        return df

    dt_series = df[datetime_col]
    target_tz = getattr(dt_series.dt, "tz", None)
    mask = pd.Series(True, index=df.index)

    if start is not None:
        start_ts = _coerce_timestamp(start, target_tz)
        mask &= dt_series >= start_ts

    if end is not None:
        end_ts = _coerce_timestamp(end, target_tz)
        if end_inclusive_day is None:
            if isinstance(end, (str, int)) or (
                isinstance(end, date) and not isinstance(end, datetime)
            ):
                inclusive_day = is_date_only_input(end)
            else:
                inclusive_day = end_ts == end_ts.normalize()
        else:
            inclusive_day = end_inclusive_day
        if inclusive_day:
            mask &= dt_series < (end_ts.normalize() + pd.Timedelta(days=1))
        else:
            mask &= dt_series <= end_ts

    return df.loc[mask].copy()


def _parse_date(
    value: str | int | date | datetime | pd.Timestamp,
    *,
    is_end: bool = False,
) -> pd.Timestamp:
    if value is pd.NaT or (isinstance(value, (pd.Timestamp, datetime)) and pd.isna(value)):
        raise ValueError("Date value cannot be NaT")
    if isinstance(value, bool):
        raise TypeError("Date value cannot be a boolean")
    if isinstance(value, int):
        if value < 1 or value > 9999:
            raise ValueError(f"Year out of valid range: {value}")
        if is_end:
            return pd.Timestamp(year=value, month=12, day=31)
        return pd.Timestamp(year=value, month=1, day=1)
    if isinstance(value, pd.Timestamp):
        if pd.isna(value):
            raise ValueError("Date value cannot be NaT")
        return value.tz_convert(IST).tz_localize(None) if value.tzinfo is not None else value
    if isinstance(value, datetime):
        ts = pd.Timestamp(value)
        return ts.tz_convert(IST).tz_localize(None) if ts.tzinfo is not None else ts
    if isinstance(value, date):
        return pd.Timestamp(year=value.year, month=value.month, day=value.day)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Date string cannot be empty")
        if _YEAR_RE.match(cleaned):
            year = int(cleaned)
            if is_end:
                return pd.Timestamp(year=year, month=12, day=31)
            return pd.Timestamp(year=year, month=1, day=1)
        if _YEAR_MONTH_RE.match(cleaned):
            year_str, month_str = cleaned.split("-")
            year = int(year_str)
            month = int(month_str)
            if month < 1 or month > 12:
                raise ValueError(f"Invalid month in date {value!r}")
            day = calendar.monthrange(year, month)[1] if is_end else 1
            return pd.Timestamp(year=year, month=month, day=day)
        try:
            ts = pd.Timestamp(cleaned)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Invalid date value {value!r}") from exc
        if pd.isna(ts):
            raise ValueError(f"Invalid date value {value!r}")
        return ts.tz_convert(IST).tz_localize(None) if ts.tzinfo is not None else ts
    raise TypeError(f"Unsupported date type: {type(value).__name__}")


def _resolve_date_bounds(
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    from .cache import ist_today

    start_ts = _parse_date(start, is_end=False)
    end_ts = pd.Timestamp(ist_today()) if end is None else _parse_date(end, is_end=True)
    effective_end = (
        end_ts.normalize() + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
        if is_date_only_input(end)
        else end_ts
    )
    if start_ts > effective_end:
        raise ValueError(
            f"start date ({start_ts.date()}) must be on or before end date ({end_ts.date()})"
        )
    return start_ts, end_ts


def _date_chunks(
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    cache_enabled: bool,
    cache: ChunkCache | None,
    dataset: str,
    parts: tuple[str, ...],
    offline: bool,
    refresh: bool = False,
) -> list[tuple[int | str, pd.Timestamp, pd.Timestamp]]:
    effective_end = (
        end + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
        if end == end.normalize()
        else end
    )
    if start > effective_end:
        raise ValueError(
            f"start date ({start.date()}) must be on or before end date ({end.date()})"
        )
    chunks: list[tuple[int | str, pd.Timestamp, pd.Timestamp]] = []
    for year in range(start.year, end.year + 1):
        cal_start = pd.Timestamp(year=year, month=1, day=1)
        cal_end = pd.Timestamp(
            year=year,
            month=12,
            day=31,
            hour=23,
            minute=59,
            second=59,
            microsecond=999999,
        )
        req_start = max(start, cal_start)
        req_end = min(effective_end, cal_end)
        if req_end < req_start:
            req_end = req_start
        if not cache_enabled or cache is None:
            chunk_end = min(end, cal_end) if end >= req_start else req_end
            chunks.append((year, req_start, chunk_end))
            continue
        req_months = list(range(req_start.month, req_end.month + 1))
        is_short = (req_end.normalize() - req_start.normalize()).days <= 62
        use_months = False
        if is_short:
            if refresh:
                use_months = True
            else:
                annual_exists = cache.has(dataset, parts, year, allow_stale=True)
                newer_monthly = cache.has_newer_monthly(
                    dataset, parts, year, months=req_months
                )
                if newer_monthly:
                    use_months = True
                elif annual_exists:
                    if offline:
                        use_months = False
                    else:
                        covers_all = all(
                            cache.annual_covers_month_freshly(dataset, parts, year, m)
                            for m in req_months
                        )
                        use_months = not covers_all
                else:
                    use_months = True
        elif offline and not cache.has(dataset, parts, year, allow_stale=True):
            if all(
                cache.has(dataset, parts, f"{year:04d}-{m:02d}", allow_stale=True)
                for m in req_months
            ):
                use_months = True
        if use_months:
            for month in req_months:
                last_day = calendar.monthrange(year, month)[1]
                month_start = pd.Timestamp(year=year, month=month, day=1)
                month_end = pd.Timestamp(
                    year=year,
                    month=month,
                    day=last_day,
                    hour=23,
                    minute=59,
                    second=59,
                    microsecond=999999,
                )
                chunks.append((f"{year:04d}-{month:02d}", month_start, month_end))
        else:
            chunks.append((year, cal_start, cal_end))
    return chunks
