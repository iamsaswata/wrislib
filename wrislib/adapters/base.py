from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import Any

import pandas as pd

from ..core.dates import IST, is_date_only_input, parse_timestamps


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


class BaseAdapter(ABC):
    @abstractmethod
    def normalize_records(
        self,
        records: list[dict[str, Any]],
        *,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
        **options: Any,
    ) -> pd.DataFrame:
        raise NotImplementedError

    @abstractmethod
    def normalize_station_records(
        self,
        records: list[dict[str, Any]],
        station_code: str,
        *,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
        **options: Any,
    ) -> pd.DataFrame:
        raise NotImplementedError

    @abstractmethod
    def empty_frame(self) -> pd.DataFrame:
        raise NotImplementedError


class GenericDatasetAdapter(BaseAdapter):
    def empty_frame(self) -> pd.DataFrame:
        return pd.DataFrame()

    def normalize_records(
        self,
        records: list[dict[str, Any]],
        *,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
        **options: Any,
    ) -> pd.DataFrame:
        if not records:
            return self.empty_frame()

        df = pd.DataFrame.from_records(records)

        if "datetime" in df.columns:
            df["datetime"] = parse_timestamps(df["datetime"])
        elif "dataTime" in df.columns:
            df = df.rename(columns={"dataTime": "datetime"})
            df["datetime"] = parse_timestamps(df["datetime"])
        elif "date" in df.columns:
            df = df.rename(columns={"date": "datetime"})
            df["datetime"] = parse_timestamps(df["datetime"])

        if "datetime" in df.columns:
            df = clip_date_range(df, "datetime", start, end)
            df = df.drop_duplicates(keep="last")
            df = df.sort_values("datetime", kind="mergesort").reset_index(drop=True)
        else:
            df = df.drop_duplicates(keep="last").reset_index(drop=True)

        return df

    def normalize_station_records(
        self,
        records: list[dict[str, Any]],
        station_code: str,
        *,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
        **options: Any,
    ) -> pd.DataFrame:
        if not records:
            return self.empty_frame()

        df = self.normalize_records(records, start=start, end=end, **options)
        if "station_code" not in df.columns:
            df.insert(0, "station_code", station_code)
        return df
