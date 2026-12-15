from __future__ import annotations

import calendar
import os
import re
import uuid
import warnings
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from types import TracebackType
from typing import Any

import numpy as np
import pandas as pd
import requests
import pyarrow as pa
import pyarrow.parquet as pq

from ..config import get_config, resolve_proxy
from ..core.cache import (
    ChunkCache,
    commit_refreshed_chunk,
    ist_today,
    validate_cache_flags,
    warn_offline_incomplete_periods,
)
from ..core.catalog import StationCatalog
from ..core.client import RETRY_DELAYS, WrisClient
from ..core.datasets import DatasetSpec, get_dataset
from ..core.inputs import normalize_str_or_iterable
from ..core.locations import DistrictRecord, LocationRegistry, StateRecord, get_registry
from ..core.progress import ProgressBar
from ..core.groundwater_progress import GroundwaterProgress, notice
from ..core.spatial import filter_spatial
from ..core.transforms import export
from ..exceptions import (
    AmbiguousLocationError,
    ApiError,
    DataNotAvailableError,
    LocationNotFoundError,
)
from . import get_adapter
from .base import BaseAdapter, clip_date_range
from .groundwater import (
    GROUNDWATER_COLUMNS,
    GroundwaterAdapter,
    recompute_flatline_flags,
    repair_cached_modes,
    repair_cached_sentinels,
    repair_cached_well_depth_flags,
    _DEDUP_KEYS as _GW_DEDUP_KEYS,
    _SORT_KEYS as _GW_SORT_KEYS,
    _compute_depth as _gw_compute_depth,
    _compute_qc_flags as _gw_compute_qc_flags,
    _filter_groundwater_rows as _gw_filter_rows,
    _invalid_coords_mask as _gw_invalid_coords_mask,
    _repair_frame_coordinates as _gw_repair_coordinates,
    _validate_mode as _gw_validate_mode,
    _zero_island_mask as _gw_zero_island_mask,
)

_YEAR_RE = re.compile(r"^\d{4}$")
_YEAR_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
_USER_WARNING_STACKLEVEL = 3
_GW_FLOAT_COLUMNS: frozenset[str] = frozenset(
    {"depth_m", "raw_value", "latitude", "longitude", "well_depth_m"}
)
_STATION_DISCOVERY_COLUMNS: list[str] = [
    "station_code",
    "station_name",
    "agency",
    "state",
    "district",
    "district_id",
    "telemetric",
]
_STATION_ID_CANDIDATES: tuple[str, ...] = (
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
    "tehsil",
    "block",
    "village",
    "latitude",
    "longitude",
    "frl_m",
    "mwl_m",
    "live_cap_bcm",
    "well_type",
    "well_depth_m",
    "aquifer_type",
    "station_status",
    "mode",
)
_SUPPORTED_OUT_EXTENSIONS: frozenset[str] = frozenset(
    {".parquet", ".csv", ".json", ".geojson"}
)
_STATION_TEXT_META_COLUMNS: tuple[str, ...] = (
    "station_name",
    "agency",
    "state",
    "district",
    "tehsil",
    "block",
    "village",
    "well_type",
    "aquifer_type",
    "station_status",
    "mode",
)
_STATION_FLOAT_META_COLUMNS: tuple[str, ...] = (
    "latitude",
    "longitude",
    "well_depth_m",
)
_STATION_ALL_META_COLUMNS: tuple[str, ...] = (
    *_STATION_TEXT_META_COLUMNS,
    *_STATION_FLOAT_META_COLUMNS,
    "basin",
    "sub_basin",
)


def _groundwater_arrow_schema(extra_columns: Sequence[str] = ()) -> pa.Schema:
    fields: list[pa.Field] = []
    float_cols = _GW_FLOAT_COLUMNS | {"distance_km"}
    for col in (*GROUNDWATER_COLUMNS, *extra_columns):
        if col == "datetime":
            fields.append(pa.field(col, pa.timestamp("ns")))
        elif col in float_cols:
            fields.append(pa.field(col, pa.float64()))
        else:
            fields.append(pa.field(col, pa.string()))
    return pa.schema(fields)


def _build_proxy_dict(proxy: str | None) -> dict[str, str] | None:
    resolved = resolve_proxy(proxy)
    if resolved is None:
        return None
    return {"http": resolved, "https": resolved}


def _groundwater_empty_with_extra(
    adapter: BaseAdapter,
    extra_columns: Sequence[str],
) -> pd.DataFrame:
    empty = adapter.empty_frame()
    for col in extra_columns:
        if col == "distance_km":
            empty[col] = pd.Series(dtype="float64")
        else:
            empty[col] = pd.Series(dtype="object")
    return empty


def _resolve_catalog_district_agencies(
    spec: DatasetSpec,
    present_agencies: set[str],
    agency: str | Iterable[str] | None,
) -> list[str]:
    if agency is None:
        if spec.default_agency is not None:
            return [spec.default_agency]
        raise ValueError(
            f"Dataset {spec.name!r} has no default agency. Provide agency='...' or agency='all'."
        )
    if _agency_requires_discovery(agency):
        if present_agencies:
            return sorted(present_agencies)
        if spec.default_agency is not None:
            return [spec.default_agency]
        return []
    requested = _resolve_static_agencies(spec, agency)
    if not present_agencies:
        return requested
    present_by_lower = {name.lower(): name for name in present_agencies}
    matched = [
        present_by_lower[item.lower()]
        for item in requested
        if item.lower() in present_by_lower
    ]
    return matched if matched else requested


def _extract_catalog_routing_info(
    matched: pd.DataFrame,
    *,
    include_distance: bool,
) -> tuple[
    set[str],
    dict[tuple[str, str], set[str]],
    dict[str, str | None],
    dict[str, str | None],
    dict[str, float] | None,
]:
    matched_codes: set[str] = set()
    district_agencies: dict[tuple[str, str], set[str]] = {}
    basin_map: dict[str, str | None] = {}
    sub_basin_map: dict[str, str | None] = {}
    distance_map: dict[str, float] | None = {} if include_distance else None

    for row in matched.to_dict("records"):
        raw_code = row.get("station_code")
        if raw_code is None or pd.isna(raw_code):
            continue
        code = str(raw_code).strip()
        if not code:
            continue
        matched_codes.add(code)

        raw_basin = row.get("basin")
        basin_val = (
            None if raw_basin is None or pd.isna(raw_basin) else str(raw_basin).strip() or None
        )
        raw_sub = row.get("sub_basin")
        sub_val = (
            None if raw_sub is None or pd.isna(raw_sub) else str(raw_sub).strip() or None
        )
        basin_map.setdefault(code, basin_val)
        sub_basin_map.setdefault(code, sub_val)

        if distance_map is not None:
            raw_dist = row.get("distance_km")
            if raw_dist is not None and not pd.isna(raw_dist):
                distance_map.setdefault(code, float(raw_dist))

        raw_state = row.get("state")
        raw_dist_name = row.get("district")
        st = "" if raw_state is None or pd.isna(raw_state) else str(raw_state).strip()
        dt = "" if raw_dist_name is None or pd.isna(raw_dist_name) else str(raw_dist_name).strip()
        if st and dt:
            key = (st, dt)
            district_agencies.setdefault(key, set())
            raw_ag = row.get("agency")
            if raw_ag is not None and not pd.isna(raw_ag):
                ag = str(raw_ag).strip()
                if ag:
                    district_agencies[key].add(ag)

    return matched_codes, district_agencies, basin_map, sub_basin_map, distance_map


def _enrich_catalog_chunk(
    df: pd.DataFrame,
    *,
    matched_codes: set[str],
    basin_map: dict[str, str | None],
    sub_basin_map: dict[str, str | None],
    distance_map: dict[str, float] | None,
) -> pd.DataFrame:
    if df.empty:
        return df
    codes = df["station_code"].fillna("").astype(str).str.strip()
    clipped = df.loc[codes.isin(matched_codes)].copy()
    if clipped.empty:
        return clipped
    clipped_codes = clipped["station_code"].fillna("").astype(str).str.strip()
    clipped["basin"] = clipped_codes.map(basin_map)
    clipped["sub_basin"] = clipped_codes.map(sub_basin_map)
    if distance_map is not None:
        clipped["distance_km"] = clipped_codes.map(distance_map).astype("float64")
    return clipped.reset_index(drop=True)


def _load_station_catalog_metadata(
    station_codes: Sequence[str],
    *,
    cache_dir: str | Path | None,
    catalog_url: str | Path | None,
    cache: bool = True,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
) -> dict[str, dict[str, Any]]:
    target_codes = {code.strip() for code in station_codes if code and code.strip()}
    if not target_codes:
        return {}
    catalog = StationCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
    try:
        cat_df = catalog.load(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=_build_proxy_dict(proxy),
        )
    except Exception:
        return {}
    if cat_df.empty:
        return {}
    gw_df = catalog.query(df=cat_df, dataset="groundwater")
    if gw_df.empty:
        return {}
    code_series = gw_df["station_code"].fillna("").astype(str).str.strip()
    matched = gw_df.loc[code_series.isin(target_codes)]
    if matched.empty:
        return {}
    meta_by_code: dict[str, dict[str, Any]] = {}
    for row in matched.to_dict("records"):
        raw_code = row.get("station_code")
        if raw_code is None or pd.isna(raw_code):
            continue
        code = str(raw_code).strip()
        if not code or code in meta_by_code:
            continue
        entry: dict[str, Any] = {}
        for col in _STATION_ALL_META_COLUMNS:
            if col in row:
                val = row[col]
                if val is not None and not pd.isna(val):
                    entry[col] = val
        meta_by_code[code] = entry
    return meta_by_code


def _enrich_station_chunk(
    df: pd.DataFrame,
    meta: dict[str, Any],
    *,
    normalize_sign: bool = True,
) -> pd.DataFrame:
    if df.empty or not meta:
        return df
    work = repair_cached_modes(df)
    mode_repaired = work is not df
    if not mode_repaired:
        work = df.copy()
    enriched = False
    for col in _STATION_TEXT_META_COLUMNS:
        val = meta.get(col)
        if val is None or pd.isna(val):
            continue
        text = str(val).strip()
        if not text:
            continue
        missing_mask = work[col].isna() | (work[col].astype(str).str.strip() == "")
        if missing_mask.any():
            work.loc[missing_mask, col] = text
            enriched = True
    for col in _STATION_FLOAT_META_COLUMNS:
        val = meta.get(col)
        if val is None or pd.isna(val):
            continue
        num = float(val)
        if col == "well_depth_m" and num <= 0.0:
            continue
        missing_mask = pd.to_numeric(work[col], errors="coerce").isna()
        if missing_mask.any():
            work.loc[missing_mask, col] = num
            enriched = True
    if not enriched:
        return work[GROUNDWATER_COLUMNS] if mode_repaired else df
    work["depth_m"] = _gw_compute_depth(work, normalize_sign=normalize_sign)
    work = _gw_repair_coordinates(work)
    invalid_coords = _gw_invalid_coords_mask(work)
    zero_island = _gw_zero_island_mask(work)
    if zero_island.any():
        work.loc[zero_island, ["latitude", "longitude"]] = np.nan
    work["qc_flag"] = _gw_compute_qc_flags(work, invalid_coords_mask=invalid_coords)
    return work[GROUNDWATER_COLUMNS]


def _parse_date(
    value: str | int | date | datetime | pd.Timestamp,
    *,
    is_end: bool = False,
) -> pd.Timestamp:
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
        return value.tz_localize(None) if value.tzinfo is not None else value
    if isinstance(value, datetime):
        ts = pd.Timestamp(value)
        return ts.tz_localize(None) if ts.tzinfo is not None else ts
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
        return ts.tz_localize(None) if ts.tzinfo is not None else ts
    raise TypeError(f"Unsupported date type: {type(value).__name__}")


def _resolve_date_bounds(
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    start_ts = _parse_date(start, is_end=False)
    end_ts = pd.Timestamp(ist_today()) if end is None else _parse_date(end, is_end=True)
    if start_ts > end_ts:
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
    if start > end:
        raise ValueError(
            f"start date ({start.date()}) must be on or before end date ({end.date()})"
        )
    chunks: list[tuple[int | str, pd.Timestamp, pd.Timestamp]] = []
    for year in range(start.year, end.year + 1):
        cal_start = pd.Timestamp(year=year, month=1, day=1)
        cal_end = pd.Timestamp(year=year, month=12, day=31)
        req_start = max(start, cal_start)
        req_end = min(end, cal_end)
        if not cache_enabled or cache is None:
            chunks.append((year, req_start, req_end))
            continue
        req_months = list(range(req_start.month, req_end.month + 1))
        is_short = (req_end - req_start).days <= 62
        admin = dataset == "groundwater" and parts[:1] == ("admin",)
        use_months = False
        if is_short:
            if refresh:
                use_months = True
            else:
                annual_exists = cache.has(dataset, parts, year, allow_stale=True)
                annual_legacy = (
                    admin
                    and annual_exists
                    and not cache.groundwater_admin_current(parts, year)
                )
                annual_provisional = (
                    admin
                    and annual_exists
                    and cache.groundwater_admin_provisional(parts, year)
                )
                newer_monthly = cache.has_newer_monthly(
                    dataset, parts, year, months=req_months
                )
                if newer_monthly:
                    use_months = True
                elif annual_legacy:
                    use_months = False
                elif annual_exists and not annual_provisional:
                    if offline:
                        use_months = False
                    else:
                        covers_all = all(
                            cache.annual_covers_month_freshly(dataset, parts, year, m)
                            for m in req_months
                        )
                        use_months = not covers_all
                elif annual_exists and annual_provisional:
                    use_months = not offline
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
                month_end = pd.Timestamp(year=year, month=month, day=last_day)
                chunks.append((f"{year:04d}-{month:02d}", month_start, month_end))
        else:
            chunks.append((year, cal_start, cal_end))
    return chunks


def _groundwater_day(row: dict[str, Any]) -> str:
    value = row.get("dataTime")
    if isinstance(value, str) and len(value) >= 10 and value[4] == "-" and value[7] == "-":
        return value[:10]
    timestamp = pd.to_datetime(value, errors="coerce")
    return "" if pd.isna(timestamp) else timestamp.date().isoformat()


def _groundwater_observation_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return row.get("stationCode"), row.get("dataTime"), row.get("agencyName"), row.get("datatypeCode")


def _fetch_groundwater_range(
    client: WrisClient,
    path: str,
    params: dict[str, Any],
    sizes: list[int],
    *,
    provisional: list[tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    first, last = params["startdate"], params["enddate"]
    budget = getattr(getattr(client, "_config", None), "max_retries", 0)
    retries = min(2, budget) if isinstance(budget, int) else 0
    attempts = 0
    for index, size in enumerate(sizes):
        request = dict(params, download="false", page="0", size=str(size))
        try:
            while True:
                rows = client.post_dataset(path, request)
                if len(rows) >= size:
                    break
                clipped = [row for row in rows if first <= _groundwater_day(row) <= last]
                if clipped:
                    return clipped
                if attempts >= retries:
                    if provisional is not None:
                        provisional.append((first, last))
                    return []
                attempts += 1
                delay = RETRY_DELAYS[min(attempts - 1, len(RETRY_DELAYS) - 1)]
                notice(f"No observations for {first} to {last} | Retrying {attempts}/{retries}")
                sleep_fn = getattr(client, "_sleep", None)
                if callable(sleep_fn):
                    sleep_fn(delay)
        except ApiError as exc:
            if (
                400 <= (exc.status_code or 0) < 500
                or isinstance(exc.__cause__, requests.exceptions.ConnectionError)
                or index + 1 == len(sizes)
            ):
                raise
            notice(f"Retrying with {sizes[index + 1]:,} rows per page")
            continue
        start, end = date.fromisoformat(first), date.fromisoformat(last)
        if start >= end:
            raise ApiError(
                f"Groundwater response for {first} reached the {size:,}-row page limit. "
                "Cannot verify completeness for a single day. Increase page_size or narrow the query."
            )
        expected = {
            _groundwater_observation_key(row)
            for row in rows
            if first <= _groundwater_day(row) <= last
        }
        del rows
        middle = start + timedelta(days=(end - start).days // 2)
        following = middle + timedelta(days=1)
        notice(f"Full page | Splitting {first} to {last} at {following}")
        left = _fetch_groundwater_range(
            client, path, dict(params, enddate=middle.isoformat()), sizes, provisional=provisional
        )
        right = _fetch_groundwater_range(
            client, path, dict(params, startdate=following.isoformat()), sizes, provisional=provisional
        )
        for child in (left, right):
            for row in child:
                expected.discard(_groundwater_observation_key(row))
        if expected:
            raise ApiError(
                f"Groundwater responses for {first} to {last} lost {len(expected):,} "
                "previously observed records after splitting. Data may have changed. "
                "Retry the query to avoid incomplete results."
            )
        return left + right
    raise ValueError("A page size is required")


def _paginate_dataset(
    client: WrisClient,
    path: str,
    base_params: dict[str, Any],
    page_size: int,
    *,
    provisional: list[tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    sizes: list[int] = [page_size]
    if page_size > 1000:
        for step in (10000, 1000):
            if step < page_size and step not in sizes:
                sizes.append(step)

    if (
        path == get_dataset("groundwater").admin_path
        and base_params.get("startdate")
        and base_params.get("enddate")
    ):
        return _fetch_groundwater_range(client, path, base_params, sizes, provisional=provisional)

    for idx, current_size in enumerate(sizes):
        try:
            all_rows: list[dict[str, Any]] = []
            page = 0
            while True:
                params = dict(base_params)
                params["download"] = "false"
                params["page"] = str(page)
                params["size"] = str(current_size)
                rows = client.post_dataset(path, params)
                if not rows:
                    break
                all_rows.extend(rows)
                if len(rows) < current_size:
                    break
                page += 1
            return all_rows
        except ApiError as exc:
            if (
                400 <= (exc.status_code or 0) < 500
                or isinstance(exc.__cause__, requests.exceptions.ConnectionError)
                or idx == len(sizes) - 1
            ):
                raise
            notice(f"Retrying with {sizes[idx + 1]:,} rows per page")
    return []


def _fetch_district_agency_records(
    client: WrisClient,
    spec: DatasetSpec,
    district_rec: DistrictRecord,
) -> list[tuple[str, str]]:
    if spec.code is None:
        return []
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for did in district_rec.ids:
        rows = client.post_master(
            "/masterAgency/AgencyListInAnyCase",
            {
                "district_id": str(did),
                "datasetcode": spec.code,
                "localriverid": 0,
                "tributaryid": 0,
            },
        )
        for row in rows:
            raw_name = row.get("agencyname") or row.get("agencyName") or row.get("agency_name")
            raw_id = row.get("agencyid") if row.get("agencyid") is not None else row.get("agencyId")
            if raw_name is None:
                continue
            name = str(raw_name).strip()
            if not name:
                continue
            agency_id = "" if raw_id is None else str(raw_id).strip()
            key = (agency_id, name)
            if key not in seen:
                seen.add(key)
                found.append(key)
    return found


def _resolve_agencies(
    client: WrisClient,
    spec: DatasetSpec,
    district_rec: DistrictRecord,
    agency: str | Iterable[str] | None,
) -> tuple[list[str], bool]:
    items = normalize_str_or_iterable(agency, "agency")
    if items is None:
        if spec.default_agency is not None:
            return [spec.default_agency], False
        raise ValueError(
            f"Dataset {spec.name!r} has no default agency. Provide agency='...' or agency='all'."
        )
    used_default = False
    expanded: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item.lower() == "all":
            if spec.code is None:
                if spec.default_agency is not None:
                    discovered = [spec.default_agency]
                else:
                    raise ValueError(
                        f"Dataset {spec.name!r} does not support agency='all'. Specify agency explicitly."
                    )
            else:
                records = _fetch_district_agency_records(client, spec, district_rec)
                names = sorted({name for _, name in records})
                if names:
                    discovered = names
                elif spec.default_agency is not None:
                    used_default = True
                    discovered = [spec.default_agency]
                else:
                    discovered = []
            for resolved in discovered:
                if resolved not in seen:
                    seen.add(resolved)
                    expanded.append(resolved)
        elif item not in seen:
            seen.add(item)
            expanded.append(item)
    return expanded, used_default


def _resolve_static_agencies(
    spec: DatasetSpec,
    agency: str | Iterable[str] | None,
) -> list[str]:
    items = normalize_str_or_iterable(agency, "agency")
    if items is None:
        if spec.default_agency is not None:
            return [spec.default_agency]
        raise ValueError(
            f"Dataset {spec.name!r} has no default agency. Specify agency explicitly."
        )
    if len(items) == 1 and items[0].lower() == "all":
        if spec.default_agency is not None:
            return [spec.default_agency]
        raise ValueError(
            f"Dataset {spec.name!r} requires an explicit agency name for this query."
        )
    return items


def _agency_requires_discovery(agency: str | Iterable[str] | None) -> bool:
    items = normalize_str_or_iterable(agency, "agency")
    if items is None:
        return False
    return any(item.lower() == "all" for item in items)


class _ClientScope:
    def __init__(
        self,
        external_client: WrisClient | None,
        proxy: str | None,
    ) -> None:
        self._client: WrisClient | None = external_client
        self._proxy: str | None = proxy
        self._owned: bool = False

    def get(self) -> WrisClient:
        if self._client is None:
            self._client = WrisClient(proxy=self._proxy)
            self._owned = True
        return self._client

    def __enter__(self) -> _ClientScope:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._owned and self._client is not None:
            self._client.close()


def _infer_non_null_schema(table: pa.Table) -> pa.Schema:
    fields: list[pa.Field] = []
    for field in table.schema:
        if pa.types.is_null(field.type):
            fields.append(pa.field(field.name, pa.string(), nullable=True))
        else:
            fields.append(field)
    return pa.schema(fields)


def _align_table_to_schema(table: pa.Table, target_schema: pa.Schema) -> pa.Table:
    arrays: list[pa.Array | pa.ChunkedArray] = []
    num_rows = table.num_rows
    for field in target_schema:
        if field.name in table.column_names:
            col = table[field.name]
            if col.type != field.type:
                col = col.cast(field.type, safe=False)
            arrays.append(col)
        else:
            arrays.append(pa.nulls(num_rows, type=field.type))
    return pa.Table.from_arrays(arrays, schema=target_schema)


class _StreamingParquetSink:
    def __init__(self, target: Path, fixed_schema: pa.Schema | None = None) -> None:
        self.target: Path = target
        self._fixed_schema: pa.Schema | None = fixed_schema
        self._tmp_path: Path = target.parent / f"{target.name}.{uuid.uuid4().hex[:8]}.tmp"
        self._writer: pq.ParquetWriter | None = None
        self._writer_schema: pa.Schema | None = fixed_schema

    def _df_to_table(self, df: pd.DataFrame) -> pa.Table:
        if self._fixed_schema is not None:
            work = df.copy()
            for field in self._fixed_schema:
                col = field.name
                if col not in work.columns:
                    work[col] = None
                if pa.types.is_timestamp(field.type):
                    work[col] = pd.to_datetime(work[col], errors="coerce").astype("datetime64[ns]")
                elif pa.types.is_floating(field.type):
                    work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
                elif pa.types.is_string(field.type):
                    work[col] = [None if pd.isna(v) else str(v) for v in work[col]]
            return pa.Table.from_pandas(work, schema=self._fixed_schema, preserve_index=False)
        raw_table = pa.Table.from_pandas(df, preserve_index=False)
        if self._writer_schema is None:
            self._writer_schema = _infer_non_null_schema(raw_table)
        return _align_table_to_schema(raw_table, self._writer_schema)

    def write(self, df: pd.DataFrame) -> None:
        if df.empty:
            return
        self.target.parent.mkdir(parents=True, exist_ok=True)
        table = self._df_to_table(df)
        if self._writer is None:
            self._writer_schema = table.schema
            self._writer = pq.ParquetWriter(self._tmp_path, table.schema)
        self._writer.write_table(table)

    def finalize(self, empty_df: pd.DataFrame) -> Path:
        self.target.parent.mkdir(parents=True, exist_ok=True)
        if self._writer is not None:
            self._writer.close()
            self._writer = None
        else:
            if self._fixed_schema is not None:
                empty_table = pa.Table.from_pandas(
                    empty_df,
                    schema=self._fixed_schema,
                    preserve_index=False,
                )
            elif len(empty_df.columns) == 0:
                empty_table = pa.table({})
            else:
                empty_table = pa.Table.from_pandas(empty_df, preserve_index=False)
            pq.write_table(empty_table, self._tmp_path)
        os.replace(self._tmp_path, self.target)
        return self.target

    def abort(self) -> None:
        if self._writer is not None:
            try:
                self._writer.close()
            finally:
                self._writer = None
        if self._tmp_path.exists():
            self._tmp_path.unlink(missing_ok=True)


def _apply_groundwater_read_filters(
    df: pd.DataFrame,
    adapter: GroundwaterAdapter,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    mode: str = "all",
    normalize_sign: bool = True,
    include_elevation: bool = False,
) -> pd.DataFrame:
    if df.empty:
        return adapter.empty_frame()
    work = df.copy()
    for col in GROUNDWATER_COLUMNS:
        if col not in work.columns:
            work[col] = None
    work["datetime"] = pd.to_datetime(work["datetime"], errors="coerce")
    work = repair_cached_modes(work)
    normalized_mode = _gw_validate_mode(mode)
    work = _gw_filter_rows(work, mode=normalized_mode, include_elevation=include_elevation)
    work = clip_date_range(work, "datetime", start, end)
    if work.empty:
        return adapter.empty_frame()
    if not normalize_sign:
        work["depth_m"] = _gw_compute_depth(work, normalize_sign=False)
        work = work.sort_values(_GW_SORT_KEYS, kind="mergesort").reset_index(drop=True)
        work["qc_flag"] = _gw_compute_qc_flags(work)
    else:
        work = repair_cached_sentinels(work)
        work = repair_cached_well_depth_flags(work)
    return work[GROUNDWATER_COLUMNS].reset_index(drop=True)


def _apply_chunk_filters(
    df: pd.DataFrame,
    adapter: BaseAdapter,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    options: dict[str, Any],
) -> pd.DataFrame:
    if df.empty:
        return adapter.empty_frame()
    if isinstance(adapter, GroundwaterAdapter):
        return _apply_groundwater_read_filters(
            df,
            adapter,
            start=start,
            end=end,
            mode=options.get("mode", "all"),
            normalize_sign=bool(options.get("normalize_sign", True)),
            include_elevation=bool(options.get("include_elevation", False)),
        )
    work = df.copy()
    if "datetime" in work.columns:
        work["datetime"] = pd.to_datetime(work["datetime"], errors="coerce")
        work = clip_date_range(work, "datetime", start, end)
    return work.reset_index(drop=True)


def _combine_chunks(
    chunks: list[pd.DataFrame],
    adapter: BaseAdapter,
    *,
    extra_columns: Sequence[str] = (),
) -> pd.DataFrame:
    non_empty = [chunk for chunk in chunks if not chunk.empty]
    if not non_empty:
        if extra_columns and isinstance(adapter, GroundwaterAdapter):
            return _groundwater_empty_with_extra(adapter, extra_columns)
        return adapter.empty_frame()
    combined = pd.concat(non_empty, ignore_index=True)
    if isinstance(adapter, GroundwaterAdapter):
        combined = combined.drop_duplicates(subset=_GW_DEDUP_KEYS, keep="last")
        combined = combined.sort_values(_GW_SORT_KEYS, kind="mergesort").reset_index(drop=True)
        return combined[[*GROUNDWATER_COLUMNS, *extra_columns]]
    if "datetime" in combined.columns:
        combined = combined.drop_duplicates(keep="last")
        combined = combined.sort_values("datetime", kind="mergesort").reset_index(drop=True)
        return combined
    return combined.drop_duplicates(keep="last").reset_index(drop=True)


def _resolve_admin_targets(
    spec: DatasetSpec,
    registry: LocationRegistry,
    state: str | Iterable[str] | None,
    district: str | Iterable[str] | None,
) -> list[tuple[str, str, DistrictRecord]]:
    state_queries = normalize_str_or_iterable(state, "state")
    district_queries = normalize_str_or_iterable(district, "district")

    if state_queries is not None:
        for st in state_queries:
            if st == "0":
                raise ValueError(
                    f"Dataset {spec.name!r} does not support wildcard state='0'."
                )
    if district_queries is not None:
        for dt in district_queries:
            if dt == "0":
                raise ValueError(
                    f"Dataset {spec.name!r} does not support wildcard district='0'."
                )

    targets: list[tuple[str, str, DistrictRecord]] = []
    seen: set[tuple[str, str, tuple[int, ...]]] = set()

    if district_queries is not None:
        if state_queries is None:
            for query in district_queries:
                variants = registry.resolve_district_variants(query, state=None)
                for rec in variants:
                    identity = (rec.state_code, rec.name, rec.ids)
                    if identity not in seen:
                        seen.add(identity)
                        targets.append((rec.state, rec.name, rec))
            return targets

        unique_states: list[StateRecord] = []
        seen_state_codes: set[str] = set()
        for st in state_queries:
            st_rec = registry.resolve_state(st)
            if st_rec.state_code not in seen_state_codes:
                seen_state_codes.add(st_rec.state_code)
                unique_states.append(st_rec)

        if len(unique_states) == 1:
            only_state = unique_states[0].state
            for query in district_queries:
                variants = registry.resolve_district_variants(query, state=only_state)
                for rec in variants:
                    identity = (rec.state_code, rec.name, rec.ids)
                    if identity not in seen:
                        seen.add(identity)
                        targets.append((rec.state, rec.name, rec))
            return targets

        states_label = ", ".join(s.state for s in unique_states)
        for query in district_queries:
            hits_by_state: dict[str, list[DistrictRecord]] = {}
            for st_rec in unique_states:
                try:
                    variants = registry.resolve_district_variants(query, state=st_rec.state)
                except LocationNotFoundError:
                    continue
                hits_by_state[st_rec.state] = variants
            if not hits_by_state:
                raise LocationNotFoundError(
                    f"Unknown district {query!r} in states: {states_label}."
                )
            if len(hits_by_state) > 1:
                matched_states = ", ".join(sorted(hits_by_state.keys()))
                raise AmbiguousLocationError(
                    f"District {query!r} is ambiguous across states: {matched_states}. Specify a single state."
                )
            only_variants = next(iter(hits_by_state.values()))
            for rec in only_variants:
                identity = (rec.state_code, rec.name, rec.ids)
                if identity not in seen:
                    seen.add(identity)
                    targets.append((rec.state, rec.name, rec))
        return targets

    assert state_queries is not None
    for st in state_queries:
        for rec in registry.list_districts(st):
            identity = (rec.state_code, rec.name, rec.ids)
            if identity not in seen:
                seen.add(identity)
                targets.append((rec.state, rec.name, rec))
    return targets


def _resolve_station_codes(station: str | Iterable[str]) -> list[str]:
    codes = normalize_str_or_iterable(station, "station")
    assert codes is not None
    return codes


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


def stations_from_dataframe(
    df: pd.DataFrame,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> pd.DataFrame:
    id_col: str | None = None
    for candidate in _STATION_ID_CANDIDATES:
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
        expected = ", ".join(repr(col) for col in _STATION_ID_CANDIDATES)
        raise KeyError(
            f"Missing required station identifier column; expected one of: {expected}"
        )
    cols = [col for col in _STATION_METADATA_COLUMNS if col in df.columns]
    if df.empty:
        empty = df[cols].copy()
        empty["n_obs"] = pd.Series(dtype="int64")
        empty["first_date"] = pd.Series(dtype="datetime64[ns]")
        empty["last_date"] = pd.Series(dtype="datetime64[ns]")
        empty["n_flagged"] = pd.Series(dtype="int64")
        if near is not None or bbox is not None:
            return filter_spatial(empty, near=near, bbox=bbox)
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
        stats_input["_ts"] = pd.to_datetime(df["datetime"], errors="coerce").astype("datetime64[ns]")
    elif "date" in df.columns:
        stats_input["_ts"] = pd.to_datetime(df["date"], errors="coerce").astype("datetime64[ns]")
    else:
        stats_input["_ts"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")

    if "qc_flag" in df.columns:
        qc = df["qc_flag"]
        flagged = qc.notna() & (qc.astype(str).str.strip() != "")
    else:
        flagged = pd.Series(False, index=df.index, dtype="bool")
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
    unique_df = unique_df.merge(stats, on=subset, how="left", sort=False)
    unique_df["n_obs"] = unique_df["n_obs"].astype("int64")
    unique_df["first_date"] = pd.to_datetime(unique_df["first_date"], errors="coerce").astype("datetime64[ns]")
    unique_df["last_date"] = pd.to_datetime(unique_df["last_date"], errors="coerce").astype("datetime64[ns]")
    unique_df["n_flagged"] = unique_df["n_flagged"].astype("int64")

    unique_df = unique_df.sort_values(
        id_col,
        kind="mergesort",
        na_position="last",
    ).reset_index(drop=True)
    if near is not None or bbox is not None:
        return filter_spatial(unique_df, near=near, bbox=bbox)
    return unique_df


def fetch(
    dataset: str,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    station: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    agency: str | Iterable[str] | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: WrisClient | None = None,
    registry: LocationRegistry | None = None,
    **adapter_options: Any,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    spec = get_dataset(dataset)
    if spec.name == "reservoir":
        raise ValueError(
            "Use wris.reservoir(...) for reservoir data, or wris.reservoir_operations(...) for hourly FFS operational data."
        )
    if spec.name == "reservoir_operations":
        raise ValueError(
            "Use wris.reservoir_operations(...) for hourly CWC FFS reservoir operational data."
        )
    adapter = get_adapter(spec.name)
    out_path = _validate_out_path(out)

    requested_mode = "all"
    if isinstance(adapter, GroundwaterAdapter):
        requested_mode = _gw_validate_mode(adapter_options.get("mode", "all"))

    start_ts, end_ts = _resolve_date_bounds(start, end)

    has_station = station is not None
    has_admin = state is not None or district is not None
    has_basin = basin is not None or sub_basin is not None
    has_spatial = near is not None or bbox is not None
    if not (has_station or has_admin or has_basin or has_spatial):
        raise ValueError(
            "Provide one query scope: station=..., state=.../district=..., basin=.../sub_basin=..., or near=.../bbox=..."
        )
    if has_station and (has_admin or has_basin or has_spatial):
        raise ValueError(
            "Query scopes are mutually exclusive: station cannot be combined with state, district, basin, sub_basin, near, or bbox."
        )

    use_gw_catalog = spec.name == "groundwater" and (has_basin or has_spatial)
    if not use_gw_catalog:
        if has_spatial:
            raise ValueError(
                f"Dataset {spec.name!r} does not support near/bbox routing in fetch()."
            )
        mode_count = int(has_station) + int(has_admin) + int(has_basin)
        if mode_count > 1:
            raise ValueError(
                "Query scopes are mutually exclusive: choose only one of station, admin (state/district), or basin (basin/sub_basin)."
            )

    state_items = normalize_str_or_iterable(state, "state")
    district_items = normalize_str_or_iterable(district, "district")
    station_items = normalize_str_or_iterable(station, "station")
    agency_items = normalize_str_or_iterable(agency, "agency")

    cfg = get_config()
    page_size = cfg.page_size
    show_progress = cfg.progress if progress is None else bool(progress)
    chunk_cache = ChunkCache(cache_dir=cache_dir) if cache else None
    loc_registry = registry if registry is not None else get_registry()
    cache_norm_options: dict[str, Any] = (
        {"normalize_sign": True, "mode": "all", "include_elevation": True}
        if isinstance(adapter, GroundwaterAdapter)
        else {}
    )

    station_meta_by_code: dict[str, dict[str, Any]] = {}
    if has_station and isinstance(adapter, GroundwaterAdapter) and station_items is not None:
        station_meta_by_code = _load_station_catalog_metadata(
            station_items,
            cache_dir=cache_dir,
            catalog_url=catalog_url,
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxy=proxy,
        )

    catalog_extra_columns: list[str] = []
    if use_gw_catalog:
        catalog_extra_columns = ["basin", "sub_basin"]
        if near is not None:
            catalog_extra_columns.append("distance_km")
    elif station_meta_by_code:
        catalog_extra_columns = ["basin", "sub_basin"]

    fixed_schema = (
        _groundwater_arrow_schema(extra_columns=catalog_extra_columns)
        if isinstance(adapter, GroundwaterAdapter)
        else None
    )
    parquet_sink = (
        _StreamingParquetSink(out_path, fixed_schema=fixed_schema)
        if out_path is not None and out_path.suffix.lower() == ".parquet"
        else None
    )

    stream_chunks = parquet_sink is not None and not isinstance(adapter, GroundwaterAdapter)
    collected_chunks: list[pd.DataFrame] = []
    report = None
    uncertain_periods: list[str] = []
    chunks_total = 0
    chunks_cached = 0
    chunks_fetched = 0
    completed = 0
    total_rows = 0
    catalog_stations_matched: int | None = None

    obs_key_cols = list(_GW_DEDUP_KEYS) if isinstance(adapter, GroundwaterAdapter) else []
    incomplete_periods: list[str] = []

    try:
        with _ClientScope(client, proxy) as client_scope:
            if has_station:
                if not spec.supports_station_code or spec.code is None:
                    raise ValueError(
                        f"Dataset {spec.name!r} does not support station-code queries."
                    )
                assert station_items is not None
                codes = station_items
                station_plan: list[
                    tuple[str, tuple[str, ...], list[tuple[int | str, pd.Timestamp, pd.Timestamp]]]
                ] = []
                for code in codes:
                    cache_parts = ("station", code)
                    target_chunks = _date_chunks(
                        start_ts,
                        end_ts,
                        cache_enabled=cache,
                        cache=chunk_cache,
                        dataset=spec.name,
                        parts=cache_parts,
                        offline=offline,
                        refresh=refresh,
                    )
                    station_plan.append((code, cache_parts, target_chunks))
                chunks_total = sum(len(target_chunks) for _, _, target_chunks in station_plan)
                with ProgressBar(total=chunks_total, label=spec.name, enabled=show_progress) as bar:
                    for code, cache_parts, target_chunks in station_plan:
                        for period, c_start, c_end in target_chunks:
                            req_start = max(start_ts, c_start)
                            req_end = min(end_ts, c_end)
                            st_meta = station_meta_by_code.get(code.strip())
                            if (
                                not refresh
                                and chunk_cache is not None
                                and chunk_cache.has_for_window(
                                    spec.name,
                                    cache_parts,
                                    period,
                                    req_start,
                                    req_end,
                                    allow_stale=offline,
                                )
                            ):
                                cached_df = chunk_cache.read_reconciled_period(
                                    spec.name, cache_parts, period, "datetime"
                                )
                                raw_chunk = cached_df if cached_df is not None else adapter.empty_frame()
                                if offline:
                                    backing = chunk_cache.effective_chunk_period(
                                        spec.name, cache_parts, period
                                    )
                                    if chunk_cache.is_incomplete_period(
                                        spec.name, cache_parts, backing, window_end=req_end
                                    ):
                                        incomplete_periods.append(f"{code} {period}")
                                chunks_cached += 1
                            else:
                                if offline:
                                    raise DataNotAvailableError(
                                        f"Offline mode: cached chunk missing for dataset={spec.name!r}, "
                                        f"station={code!r}, period={period}."
                                    )

                                def _fetch_station_once(
                                    code: str = code,
                                    c_start: pd.Timestamp = c_start,
                                    c_end: pd.Timestamp = c_end,
                                    st_meta: dict[str, Any] | None = st_meta,
                                ) -> tuple[pd.DataFrame, bool]:
                                    records = client_scope.get().post_master(
                                        "/CommonDataSetMasterAPI/getCommonDataSetByStationCode",
                                        {
                                            "station_code": code,
                                            "starttime": c_start.strftime("%Y-%m-%d"),
                                            "endtime": c_end.strftime("%Y-%m-%d"),
                                            "dataset": spec.code,
                                        },
                                    )
                                    chunk_df = adapter.normalize_station_records(
                                        records,
                                        code,
                                        start=c_start,
                                        end=c_end,
                                        **cache_norm_options,
                                    )
                                    if isinstance(adapter, GroundwaterAdapter) and st_meta:
                                        chunk_df = _enrich_station_chunk(
                                            chunk_df,
                                            st_meta,
                                            normalize_sign=True,
                                        )
                                    return chunk_df, False

                                if chunk_cache is not None:
                                    raw_chunk, _ = commit_refreshed_chunk(
                                        chunk_cache,
                                        spec.name,
                                        cache_parts,
                                        period,
                                        date_col="datetime",
                                        key_cols=obs_key_cols,
                                        fetch_once=_fetch_station_once,
                                        write_fn=lambda df, _p, cp=cache_parts, per=period: chunk_cache.write(
                                            spec.name, cp, per, df
                                        ),
                                        refresh=refresh,
                                        sleep_fn=getattr(client_scope.get(), "_sleep", None),
                                        retry_delay=RETRY_DELAYS[0],
                                        label=f"{code} {period}",
                                        warning_stacklevel=_USER_WARNING_STACKLEVEL,
                                    )
                                else:
                                    raw_chunk, _ = _fetch_station_once()
                                chunks_fetched += 1
                            if isinstance(adapter, GroundwaterAdapter) and st_meta:
                                raw_chunk = _enrich_station_chunk(
                                    raw_chunk,
                                    st_meta,
                                    normalize_sign=True,
                                )
                            filtered = _apply_chunk_filters(
                                raw_chunk,
                                adapter,
                                start=start_ts,
                                end=end_ts,
                                options=adapter_options,
                            )
                            if catalog_extra_columns and not filtered.empty:
                                filtered = filtered.copy()
                                filtered["basin"] = st_meta.get("basin") if st_meta else None
                                filtered["sub_basin"] = st_meta.get("sub_basin") if st_meta else None
                            if not filtered.empty:
                                if stream_chunks:
                                    parquet_sink.write(filtered)
                                collected_chunks.append(filtered)
                                total_rows += len(filtered)
                            completed += 1
                            bar.update(completed, detail=f"{code} {period}", rows=total_rows)
                if offline:
                    warn_offline_incomplete_periods(
                        incomplete_periods,
                        dataset_label=spec.name,
                        stacklevel=_USER_WARNING_STACKLEVEL,
                    )

            elif has_admin or use_gw_catalog:
                if spec.admin_path is None:
                    raise ValueError(f"Dataset {spec.name!r} does not support admin queries.")
                admin_plan: list[
                    tuple[
                        str,
                        str,
                        str,
                        tuple[str, ...],
                        list[tuple[int | str, pd.Timestamp, pd.Timestamp]],
                    ]
                ] = []
                matched_codes: set[str] | None = None
                basin_map: dict[str, str | None] = {}
                sub_basin_map: dict[str, str | None] = {}
                distance_map: dict[str, float] | None = None

                if use_gw_catalog:
                    basin_items = normalize_str_or_iterable(basin, "basin")
                    sub_basin_items = normalize_str_or_iterable(sub_basin, "sub_basin")
                    if state_items is not None or district_items is not None:
                        _resolve_admin_targets(spec, loc_registry, state_items, district_items)
                    catalog_agency = spec.default_agency if agency_items is None else agency_items
                    catalog = StationCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
                    matched = catalog.query(
                        dataset="groundwater",
                        state=state_items,
                        district=district_items,
                        basin=basin_items,
                        sub_basin=sub_basin_items,
                        agency=catalog_agency,
                        near=near,
                        bbox=bbox,
                        cache=cache,
                        offline=offline,
                        refresh=refresh,
                        proxies=_build_proxy_dict(proxy),
                    )
                    if matched.empty:
                        advice = "Check the area and agency."
                        if near is not None:
                            advice = "Check near=(latitude, longitude, radius_km) or try a larger radius."
                        if catalog_agency == spec.default_agency or catalog_agency == [spec.default_agency]:
                            advice += " The default agency is CGWB. Try agency='all' to include state agencies."
                        raise DataNotAvailableError(
                            f"No groundwater stations matched your catalog filters. {advice}"
                        )
                    (
                        matched_codes,
                        district_agencies,
                        basin_map,
                        sub_basin_map,
                        distance_map,
                    ) = _extract_catalog_routing_info(
                        matched,
                        include_distance=near is not None,
                    )
                    if not matched_codes or not district_agencies:
                        raise DataNotAvailableError(
                            "The matching wells lack station codes or district and agency details needed for a download."
                        )
                    catalog_stations_matched = len(matched_codes)
                    for state_name, district_name in sorted(district_agencies.keys()):
                        agencies = _resolve_catalog_district_agencies(
                            spec,
                            district_agencies[(state_name, district_name)],
                            agency_items,
                        )
                        for agency_name in agencies:
                            cache_parts = ("admin", state_name, district_name, agency_name)
                            target_chunks = _date_chunks(
                                start_ts,
                                end_ts,
                                cache_enabled=cache,
                                cache=chunk_cache,
                                dataset=spec.name,
                                parts=cache_parts,
                                offline=offline,
                                refresh=refresh,
                            )
                            admin_plan.append(
                                (state_name, district_name, agency_name, cache_parts, target_chunks)
                            )
                else:
                    targets = _resolve_admin_targets(
                        spec,
                        loc_registry,
                        state_items,
                        district_items,
                    )
                    if offline and _agency_requires_discovery(agency_items):
                        raise DataNotAvailableError(
                            "For state and district queries, agency='all' needs an internet connection. "
                            "To use saved data offline, specify the agency names you downloaded."
                        )
                    missing_lists = []
                    for state_name, district_name, district_rec in targets:
                        if _agency_requires_discovery(agency_items):
                            agencies, used_default = _resolve_agencies(
                                client_scope.get(), spec, district_rec, agency_items
                            )
                            if used_default:
                                missing_lists.append(f"{district_name} ({state_name})")
                        else:
                            agencies = _resolve_static_agencies(spec, agency_items)
                        for agency_name in agencies:
                            cache_parts = ("admin", state_name, district_name, agency_name)
                            target_chunks = _date_chunks(
                                start_ts,
                                end_ts,
                                cache_enabled=cache,
                                cache=chunk_cache,
                                dataset=spec.name,
                                parts=cache_parts,
                                offline=offline,
                                refresh=refresh,
                            )
                            admin_plan.append(
                                (state_name, district_name, agency_name, cache_parts, target_chunks)
                            )

                    if missing_lists and spec.name == "groundwater":
                        examples = ", ".join(missing_lists[:3])
                        extra = f" and {len(missing_lists) - 3} more" if len(missing_lists) > 3 else ""
                        warnings.warn(
                            f"India-WRIS listed no agencies for {examples}{extra}. "
                            f"Using {spec.default_agency} for agency='all' there. "
                            "Other agencies may be missing. Specify their names if you know them.",
                            UserWarning,
                            stacklevel=_USER_WARNING_STACKLEVEL,
                        )

                chunks_total = sum(len(target_chunks) for _, _, _, _, target_chunks in admin_plan)
                groundwater_admin = isinstance(adapter, GroundwaterAdapter)
                legacy_periods: list[str] = []
                refresh_announced = False
                if show_progress and groundwater_admin:
                    report = GroundwaterProgress(admin_plan, start_ts, end_ts, offline)
                with report or ProgressBar(total=chunks_total, label=spec.name, enabled=show_progress) as bar:
                    for state_name, district_name, agency_name, cache_parts, target_chunks in admin_plan:
                        for period, c_start, c_end in target_chunks:
                            if report:
                                report.begin(period, district_name, agency_name)
                            req_start = max(start_ts, c_start)
                            req_end = min(end_ts, c_end)
                            backing_period = (
                                chunk_cache.effective_chunk_period(spec.name, cache_parts, period)
                                if chunk_cache is not None
                                else period
                            )
                            cached = (
                                not refresh
                                and chunk_cache is not None
                                and chunk_cache.has_for_window(
                                    spec.name,
                                    cache_parts,
                                    period,
                                    req_start,
                                    req_end,
                                    allow_stale=offline,
                                )
                            )
                            if (
                                groundwater_admin
                                and chunk_cache is not None
                                and (
                                    cached
                                    or (
                                        report
                                        and not offline
                                        and not refresh_announced
                                        and chunk_cache.chunk_path(
                                            spec.name, cache_parts, period
                                        ).is_file()
                                    )
                                )
                                and not chunk_cache.groundwater_admin_current(
                                    cache_parts, backing_period
                                )
                            ):
                                if offline:
                                    legacy_periods.append(f"{district_name}/{agency_name} {period}")
                                else:
                                    if report and not refresh_announced:
                                        report.status(
                                            "Refreshing older downloads that may be missing readings"
                                        )
                                        refresh_announced = True
                                    cached = False
                            label = f"{district_name}/{agency_name} {period}"
                            was_provisional = (
                                groundwater_admin
                                and chunk_cache is not None
                                and chunk_cache.has(
                                    spec.name, cache_parts, backing_period, allow_stale=True
                                )
                                and chunk_cache.groundwater_admin_provisional(
                                    cache_parts, backing_period
                                )
                            )
                            recheck_due = (
                                was_provisional
                                and cached
                                and not offline
                                and chunk_cache is not None
                                and chunk_cache.groundwater_admin_recheck_due(
                                    cache_parts, backing_period
                                )
                            )
                            prev_rechecks = (
                                chunk_cache.groundwater_admin_provisional_rechecks(
                                    cache_parts, backing_period
                                )
                                if recheck_due and chunk_cache is not None
                                else 0
                            )
                            provisional = was_provisional
                            if recheck_due:
                                cached = False
                            if cached:
                                assert chunk_cache is not None
                                cached_df = chunk_cache.read_reconciled_period(
                                    spec.name, cache_parts, period, "datetime"
                                )
                                raw_chunk = (
                                    cached_df if cached_df is not None else adapter.empty_frame()
                                )
                                if offline and chunk_cache.is_incomplete_period(
                                    spec.name, cache_parts, backing_period, window_end=req_end
                                ):
                                    incomplete_periods.append(label)
                                chunks_cached += 1
                            else:
                                if offline:
                                    raise DataNotAvailableError(
                                        f"Offline mode: cached chunk missing for dataset={spec.name!r}, "
                                        f"state={state_name!r}, district={district_name!r}, "
                                        f"agency={agency_name!r}, period={period}."
                                    )
                                base_params = {
                                    "stateName": state_name,
                                    "districtName": district_name,
                                    "agencyName": agency_name,
                                    "startdate": c_start.strftime("%Y-%m-%d"),
                                    "enddate": c_end.strftime("%Y-%m-%d"),
                                }

                                def _fetch_admin_once(
                                    base_params: dict[str, Any] = base_params,
                                    c_start: pd.Timestamp = c_start,
                                    c_end: pd.Timestamp = c_end,
                                ) -> tuple[pd.DataFrame, bool]:
                                    unresolved: list[tuple[str, str]] = []
                                    records = _paginate_dataset(
                                        client_scope.get(),
                                        spec.admin_path,
                                        base_params,
                                        page_size,
                                        provisional=unresolved,
                                    )
                                    chunk_df = adapter.normalize_records(
                                        records,
                                        start=c_start,
                                        end=c_end,
                                        **cache_norm_options,
                                    )
                                    is_prov = groundwater_admin and (
                                        bool(unresolved) or chunk_df.empty
                                    )
                                    return chunk_df, is_prov

                                if chunk_cache is not None:
                                    has_direct_period = chunk_cache.has(
                                        spec.name, cache_parts, period, allow_stale=True
                                    )
                                    has_direct_rows = (
                                        has_direct_period
                                        and not chunk_cache.groundwater_admin_empty(
                                            cache_parts, period
                                        )
                                    )
                                    is_legacy_migration = (
                                        groundwater_admin
                                        and has_direct_rows
                                        and not chunk_cache.groundwater_admin_current(
                                            cache_parts, period
                                        )
                                    )
                                    period_was_provisional = (
                                        groundwater_admin
                                        and has_direct_period
                                        and chunk_cache.groundwater_admin_provisional(
                                            cache_parts, period
                                        )
                                    )
                                    strict_loss = is_legacy_migration or (
                                        period_was_provisional and has_direct_rows
                                    )

                                    def _write_admin(
                                        df: pd.DataFrame,
                                        is_prov: bool,
                                        cp: tuple[str, ...] = cache_parts,
                                        per: int | str = period,
                                        pr: int = prev_rechecks,
                                        rd: bool = recheck_due,
                                    ) -> None:
                                        next_rechecks = pr + 1 if is_prov and rd else 0
                                        chunk_cache.write(
                                            spec.name,
                                            cp,
                                            per,
                                            df,
                                            groundwater_date_split=groundwater_admin,
                                            groundwater_provisional=is_prov,
                                            provisional_rechecks=next_rechecks,
                                            allow_observation_loss=refresh,
                                        )

                                    def _write_admin_unit(
                                        _gid: str | None,
                                        unit_per: int | str,
                                        df: pd.DataFrame,
                                        cp: tuple[str, ...] = cache_parts,
                                    ) -> None:
                                        chunk_cache.write(
                                            spec.name,
                                            cp,
                                            unit_per,
                                            df,
                                            groundwater_date_split=groundwater_admin,
                                            groundwater_provisional=False,
                                        )

                                    raw_chunk, provisional = commit_refreshed_chunk(
                                        chunk_cache,
                                        spec.name,
                                        cache_parts,
                                        period,
                                        date_col="datetime",
                                        key_cols=obs_key_cols,
                                        fetch_once=_fetch_admin_once,
                                        write_fn=_write_admin,
                                        refresh=refresh,
                                        was_provisional=period_was_provisional,
                                        strict_loss_error=strict_loss,
                                        sleep_fn=getattr(client_scope.get(), "_sleep", None),
                                        retry_delay=RETRY_DELAYS[0],
                                        label=label,
                                        warning_stacklevel=_USER_WARNING_STACKLEVEL,
                                        write_unit_fn=_write_admin_unit,
                                    )
                                    if provisional and chunk_cache.has(
                                        spec.name, cache_parts, period, allow_stale=True
                                    ):
                                        provisional = chunk_cache.groundwater_admin_provisional(
                                            cache_parts, period
                                        )
                                else:
                                    raw_chunk, provisional = _fetch_admin_once()
                                chunks_fetched += 1
                            if provisional:
                                uncertain_periods.append(label)
                            filtered = _apply_chunk_filters(
                                raw_chunk,
                                adapter,
                                start=start_ts,
                                end=end_ts,
                                options=adapter_options,
                            )
                            if matched_codes is not None:
                                filtered = _enrich_catalog_chunk(
                                    filtered,
                                    matched_codes=matched_codes,
                                    basin_map=basin_map,
                                    sub_basin_map=sub_basin_map,
                                    distance_map=distance_map,
                                )
                            if not filtered.empty:
                                if stream_chunks:
                                    parquet_sink.write(filtered)
                                collected_chunks.append(filtered)
                                total_rows += len(filtered)
                            completed += 1
                            bar.update(
                                completed,
                                detail=f"{district_name}/{agency_name} {period}",
                                rows=total_rows,
                            )

                legacy = set(legacy_periods)
                pending = [period for period in uncertain_periods if period not in legacy]
                if pending:
                    examples = ", ".join(pending[:3])
                    extra = f" and {len(pending) - 3} more" if len(pending) > 3 else ""
                    advice = (
                        "Run online with cache=False to check now."
                        if offline else
                        "Repeat the query to check again." if chunk_cache is None else
                        "Run again with cache=False to check now, or repeat the query after an hour."
                    )
                    warnings.warn(
                        f"Groundwater results may be incomplete for {examples}{extra}. "
                        f"India-WRIS returned no readings for at least one time range. {advice}",
                        UserWarning,
                        stacklevel=_USER_WARNING_STACKLEVEL,
                    )
                if legacy_periods:
                    examples = ", ".join(legacy_periods[:3])
                    extra = f" and {len(legacy_periods) - 3} more" if len(legacy_periods) > 3 else ""
                    count = f" ({len(legacy_periods)} downloads)" if len(legacy_periods) > 1 else ""
                    warnings.warn(
                        f"Older downloads may be missing groundwater readings for {examples}{extra}{count}. "
                        "Run again with offline=False to refresh.",
                        UserWarning,
                        stacklevel=_USER_WARNING_STACKLEVEL,
                    )
                if offline:
                    warn_offline_incomplete_periods(
                        [p for p in incomplete_periods if p not in legacy],
                        dataset_label=spec.name,
                        stacklevel=_USER_WARNING_STACKLEVEL,
                    )

            else:
                if spec.basin_path is None:
                    raise ValueError(
                        f"Dataset {spec.name!r} does not support basin queries (admin-only on India-WRIS)."
                    )
                if basin is None:
                    raise ValueError(
                        f"Dataset {spec.name!r} requires both basin and sub_basin."
                    )
                if not isinstance(basin, str):
                    raise TypeError(f"Unsupported basin type: {type(basin).__name__}")
                basin_val = basin.strip()
                if not basin_val:
                    raise ValueError("basin must be a non-empty string")
                if basin_val == "0":
                    raise ValueError(
                        f"Dataset {spec.name!r} does not support wildcard basin='0'."
                    )
                if sub_basin is None:
                    raise ValueError(
                        f"Dataset {spec.name!r} requires both basin and sub_basin."
                    )
                if not isinstance(sub_basin, str):
                    raise TypeError(f"Unsupported sub_basin type: {type(sub_basin).__name__}")
                sub_basin_val = sub_basin.strip()
                if not sub_basin_val:
                    raise ValueError("sub_basin must be a non-empty string")
                if sub_basin_val == "0":
                    raise ValueError(
                        f"Dataset {spec.name!r} does not support wildcard sub_basin='0'."
                    )
                agencies = _resolve_static_agencies(spec, agency_items)
                basin_plan: list[
                    tuple[str, tuple[str, ...], list[tuple[int | str, pd.Timestamp, pd.Timestamp]]]
                ] = []
                for agency_name in agencies:
                    cache_parts = ("basin", basin_val, sub_basin_val, agency_name)
                    target_chunks = _date_chunks(
                        start_ts,
                        end_ts,
                        cache_enabled=cache,
                        cache=chunk_cache,
                        dataset=spec.name,
                        parts=cache_parts,
                        offline=offline,
                        refresh=refresh,
                    )
                    basin_plan.append((agency_name, cache_parts, target_chunks))
                chunks_total = sum(len(target_chunks) for _, _, target_chunks in basin_plan)
                with ProgressBar(total=chunks_total, label=spec.name, enabled=show_progress) as bar:
                    for agency_name, cache_parts, target_chunks in basin_plan:
                        for period, c_start, c_end in target_chunks:
                            req_start = max(start_ts, c_start)
                            req_end = min(end_ts, c_end)
                            if (
                                not refresh
                                and chunk_cache is not None
                                and chunk_cache.has_for_window(
                                    spec.name,
                                    cache_parts,
                                    period,
                                    req_start,
                                    req_end,
                                    allow_stale=offline,
                                )
                            ):
                                cached_df = chunk_cache.read_reconciled_period(
                                    spec.name, cache_parts, period, "datetime"
                                )
                                raw_chunk = cached_df if cached_df is not None else adapter.empty_frame()
                                if offline:
                                    backing = chunk_cache.effective_chunk_period(
                                        spec.name, cache_parts, period
                                    )
                                    if chunk_cache.is_incomplete_period(
                                        spec.name, cache_parts, backing, window_end=req_end
                                    ):
                                        incomplete_periods.append(
                                            f"{basin_val}/{sub_basin_val}/{agency_name} {period}"
                                        )
                                chunks_cached += 1
                            else:
                                if offline:
                                    raise DataNotAvailableError(
                                        f"Offline mode: cached chunk missing for dataset={spec.name!r}, "
                                        f"basin={basin_val!r}, sub_basin={sub_basin_val!r}, "
                                        f"agency={agency_name!r}, period={period}."
                                    )
                                base_params = {
                                    "basinName": basin_val,
                                    "tributaryName": sub_basin_val,
                                    "agencyName": agency_name,
                                    "startdate": c_start.strftime("%Y-%m-%d"),
                                    "enddate": c_end.strftime("%Y-%m-%d"),
                                }

                                def _fetch_basin_once(
                                    base_params: dict[str, Any] = base_params,
                                    c_start: pd.Timestamp = c_start,
                                    c_end: pd.Timestamp = c_end,
                                ) -> tuple[pd.DataFrame, bool]:
                                    records = _paginate_dataset(
                                        client_scope.get(),
                                        spec.basin_path,
                                        base_params,
                                        page_size,
                                    )
                                    return (
                                        adapter.normalize_records(
                                            records,
                                            start=c_start,
                                            end=c_end,
                                            **cache_norm_options,
                                        ),
                                        False,
                                    )

                                if chunk_cache is not None:
                                    raw_chunk, _ = commit_refreshed_chunk(
                                        chunk_cache,
                                        spec.name,
                                        cache_parts,
                                        period,
                                        date_col="datetime",
                                        key_cols=obs_key_cols,
                                        fetch_once=_fetch_basin_once,
                                        write_fn=lambda df, _p, cp=cache_parts, per=period: chunk_cache.write(
                                            spec.name, cp, per, df
                                        ),
                                        refresh=refresh,
                                        sleep_fn=getattr(client_scope.get(), "_sleep", None),
                                        retry_delay=RETRY_DELAYS[0],
                                        label=f"{basin_val}/{sub_basin_val}/{agency_name} {period}",
                                        warning_stacklevel=_USER_WARNING_STACKLEVEL,
                                    )
                                else:
                                    raw_chunk, _ = _fetch_basin_once()
                                chunks_fetched += 1
                            filtered = _apply_chunk_filters(
                                raw_chunk,
                                adapter,
                                start=start_ts,
                                end=end_ts,
                                options=adapter_options,
                            )
                            if not filtered.empty:
                                if stream_chunks:
                                    parquet_sink.write(filtered)
                                collected_chunks.append(filtered)
                                total_rows += len(filtered)
                            completed += 1
                            bar.update(
                                completed,
                                detail=f"{basin_val}/{sub_basin_val}/{agency_name} {period}",
                                rows=total_rows,
                            )
                if offline:
                    warn_offline_incomplete_periods(
                        incomplete_periods,
                        dataset_label=spec.name,
                        stacklevel=_USER_WARNING_STACKLEVEL,
                    )

        result = _combine_chunks(
            collected_chunks,
            adapter,
            extra_columns=catalog_extra_columns,
        )
        if isinstance(adapter, GroundwaterAdapter) and not result.empty:
            result = recompute_flatline_flags(result)
        if (
            isinstance(adapter, GroundwaterAdapter)
            and requested_mode == "all"
            and not result.empty
            and "mode" in result.columns
        ):
            present_modes = set(result["mode"].dropna().astype(str).str.strip().str.lower())
            if "manual" in present_modes and "telemetric" in present_modes:
                warnings.warn(
                    "Groundwater result mixes Manual (quarterly) and Telemetric (6-hourly) rows; "
                    "pass mode='manual' or mode='telemetric' for a uniform time series.",
                    UserWarning,
                    stacklevel=_USER_WARNING_STACKLEVEL,
                )
        empty_for_sink = (
            _groundwater_empty_with_extra(adapter, catalog_extra_columns)
            if catalog_extra_columns and isinstance(adapter, GroundwaterAdapter)
            else adapter.empty_frame()
        )
        if parquet_sink is not None:
            if not stream_chunks:
                batch_size = 65536
                for start_row in range(0, len(result), batch_size):
                    parquet_sink.write(result.iloc[start_row:start_row + batch_size])
            parquet_sink.finalize(empty_for_sink)
        elif out_path is not None:
            export(result, out_path)
    except Exception:
        if parquet_sink is not None:
            parquet_sink.abort()
        raise

    attrs: dict[str, Any] = {
        "dataset": spec.name,
        "source": "indiawris.gov.in",
        "start": str(start_ts.date()),
        "end": str(end_ts.date()),
        "chunks_total": chunks_total,
        "chunks_cached": chunks_cached,
        "chunks_fetched": chunks_fetched,
    }
    if catalog_stations_matched is not None:
        attrs["catalog_stations_matched"] = catalog_stations_matched
    if uncertain_periods:
        attrs["unconfirmed_periods"] = tuple(uncertain_periods)
    result.attrs = attrs
    if report:
        report.finish(result)
    return result


def _match_requested_agencies(
    available: list[tuple[str, str]],
    spec: DatasetSpec,
    agency: str | Iterable[str] | None,
) -> list[tuple[str, str]]:
    items = normalize_str_or_iterable(agency, "agency")
    if items is None:
        if spec.default_agency is None:
            return available
        target = spec.default_agency.strip().lower()
        return [(aid, name) for aid, name in available if name.lower() == target]
    if any(item.lower() == "all" for item in items):
        return available
    targets = {item.lower() for item in items}
    return [
        (aid, name)
        for aid, name in available
        if name.lower() in targets or (aid and aid.lower() in targets)
    ]


def discover_stations(
    dataset: str = "groundwater",
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    search: str | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    client: WrisClient | None = None,
    registry: LocationRegistry | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    spec = get_dataset(dataset)
    normalized_mode = _gw_validate_mode(mode)
    state_items = normalize_str_or_iterable(state, "state")
    district_items = normalize_str_or_iterable(district, "district")
    basin_items = normalize_str_or_iterable(basin, "basin")
    sub_basin_items = normalize_str_or_iterable(sub_basin, "sub_basin")
    agency_items = normalize_str_or_iterable(agency, "agency")
    if spec.name == "groundwater":
        if start is not None or end is not None:
            warnings.warn(
                "Groundwater station searches ignore start and end. "
                "Listed wells may have no readings for those dates. "
                "Use wris.groundwater() with your dates to check observations.",
                UserWarning,
                stacklevel=_USER_WARNING_STACKLEVEL,
            )
        if state_items is not None or district_items is not None:
            loc_registry = registry if registry is not None else get_registry()
            _resolve_admin_targets(spec, loc_registry, state_items, district_items)
        catalog = StationCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
        return catalog.query(
            dataset="groundwater",
            state=state_items,
            district=district_items,
            basin=basin_items,
            sub_basin=sub_basin_items,
            agency=agency_items,
            mode=normalized_mode,
            search=search,
            near=near,
            bbox=bbox,
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=_build_proxy_dict(proxy),
        )

    if start is not None:
        data_df = fetch(
            spec.name,
            state=state_items,
            district=district_items,
            start=start,
            end=end,
            agency=agency_items,
            mode=normalized_mode,
            cache=cache,
            cache_dir=cache_dir,
            offline=offline,
            refresh=refresh,
            proxy=proxy,
            client=client,
            registry=registry,
        )
        result = stations_from_dataframe(data_df, near=near, bbox=bbox)
        if search is not None and search.strip() and not result.empty:
            needle = search.strip().lower()
            search_mask = pd.Series(False, index=result.index, dtype="bool")
            for col in ("station_code", "station_name", "district"):
                if col in result.columns:
                    search_mask |= (
                        result[col].fillna("").astype(str).str.lower().str.contains(needle, regex=False)
                    )
            return result.loc[search_mask].reset_index(drop=True)
        return result

    if spec.code is None:
        raise ValueError(
            f"Dataset {spec.name!r} does not have a WRIS dataset code for station discovery."
        )
    if state_items is None and district_items is None:
        raise ValueError("Provide state=... or district=... to discover stations.")
    if offline:
        raise DataNotAvailableError(
            f"Offline station discovery for dataset={spec.name!r} requires start=... "
            "to derive stations from cached observations."
        )

    loc_registry = registry if registry is not None else get_registry()
    targets = _resolve_admin_targets(spec, loc_registry, state_items, district_items)
    district_records = [rec for _, _, rec in targets]

    rows: list[dict[str, Any]] = []
    has_coords = False

    with _ClientScope(client, proxy) as client_scope:
        wris_client = client_scope.get()
        for district_rec in district_records:
            for did in district_rec.ids:
                raw_agencies = wris_client.post_master(
                    "/masterAgency/AgencyListInAnyCase",
                    {
                        "district_id": str(did),
                        "datasetcode": spec.code,
                        "localriverid": 0,
                        "tributaryid": 0,
                    },
                )
                available: list[tuple[str, str]] = []
                for entry in raw_agencies:
                    ag_name = str(
                        entry.get("agencyname")
                        or entry.get("agencyName")
                        or entry.get("agency_name")
                        or ""
                    ).strip()
                    ag_id_raw = (
                        entry.get("agencyid")
                        if entry.get("agencyid") is not None
                        else entry.get("agencyId")
                    )
                    if ag_name and ag_id_raw is not None:
                        available.append((str(ag_id_raw).strip(), ag_name))
                matched_agencies = _match_requested_agencies(available, spec, agency_items)
                for agency_id, agency_name in matched_agencies:
                    station_rows = wris_client.post_master(
                        "/masterStationDS/stationDSList",
                        {
                            "district_id": str(did),
                            "agencyid": agency_id,
                            "datasetcode": spec.code,
                            "telemetric": "All",
                        },
                    )
                    for item in station_rows:
                        tele_raw = item.get("telemetric")
                        if isinstance(tele_raw, str):
                            is_telemetric = tele_raw.strip().lower() in {"true", "1", "yes"}
                        else:
                            is_telemetric = bool(tele_raw)
                        if normalized_mode == "telemetric" and not is_telemetric:
                            continue
                        if normalized_mode == "manual" and is_telemetric:
                            continue
                        code = item.get("stationcode") or item.get("stationCode")
                        name = item.get("stationname") or item.get("stationName")
                        if code is None:
                            continue
                        record: dict[str, Any] = {
                            "station_code": str(code).strip(),
                            "station_name": None if name is None else str(name).strip(),
                            "agency": agency_name,
                            "state": district_rec.state,
                            "district": district_rec.name,
                            "district_id": int(did),
                            "telemetric": is_telemetric,
                        }
                        if "latitude" in item and "longitude" in item:
                            record["latitude"] = item.get("latitude")
                            record["longitude"] = item.get("longitude")
                            has_coords = True
                        rows.append(record)

    columns = (
        [*_STATION_DISCOVERY_COLUMNS, "latitude", "longitude"]
        if has_coords
        else list(_STATION_DISCOVERY_COLUMNS)
    )
    if not rows:
        result = pd.DataFrame(columns=columns)
    else:
        result = pd.DataFrame(rows, columns=columns)
        result = result.drop_duplicates(
            subset=["station_code", "agency", "district_id"],
            keep="first",
        )
        result = result.sort_values(
            ["state", "district", "station_code"],
            kind="mergesort",
        ).reset_index(drop=True)

    if search is not None and search.strip() and not result.empty:
        needle = search.strip().lower()
        search_mask = pd.Series(False, index=result.index, dtype="bool")
        for col in ("station_code", "station_name", "district"):
            if col in result.columns:
                search_mask |= (
                    result[col].fillna("").astype(str).str.lower().str.contains(needle, regex=False)
                )
        result = result.loc[search_mask].reset_index(drop=True)

    if near is not None or bbox is not None:
        if "latitude" in result.columns and "longitude" in result.columns:
            return filter_spatial(result, near=near, bbox=bbox)
        raise ValueError(
            "Spatial filtering (near/bbox) requires station coordinates. "
            "Pass start=... to resolve station coordinates from observations or use stations_from_dataframe(df)."
        )
    return result
