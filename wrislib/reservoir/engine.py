from __future__ import annotations

import calendar
import hashlib
import re
import warnings
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from ..adapters.base import clip_date_range
from ..adapters.engine import (
    _ClientScope,
    _date_chunks,
    _resolve_date_bounds,
    _validate_out_path,
)
from ..config import get_config, resolve_proxy
from ..core.basins import get_basin_registry
from ..core.cache import (
    ChunkCache,
    check_observation_loss,
    commit_refreshed_chunk,
    validate_cache_flags,
    warn_offline_incomplete_periods,
)
from ..core.client import RETRY_DELAYS, WrisClient
from ..core.inputs import normalize_str_or_iterable
from ..core.locations import get_registry
from ..core.progress import ProgressBar
from ..core.spatial import filter_spatial, validate_bbox, validate_near
from ..core.transforms import export
from ..exceptions import AmbiguousLocationError, DataNotAvailableError, LocationNotFoundError
from .adapter import RESERVOIR_COLUMNS, ReservoirAdapter, _DEDUP_KEYS as _RESERVOIR_DEDUP_KEYS
from .bulletins import BulletinStore
from .registry import (
    ReservoirRecord,
    ReservoirRegistry,
    get_reservoir_registry,
)

WRIS_EARLIEST_DATE = pd.Timestamp("1991-01-01")
WRIS_BLACKOUT_START = pd.Timestamp("2024-05-27")
WRIS_BLACKOUT_END = pd.Timestamp("2025-05-26")
WRIS_ABSOLUTE_END = pd.Timestamp("2025-07-11")
BULLETIN_START = pd.Timestamp("2024-05-24")

_VALID_FREQS: frozenset[str] = frozenset({"weekly", "daily"})
_VALID_SOURCES: frozenset[str] = frozenset({"auto", "wris", "bulletin"})
_SOURCE_PRIORITY: dict[str, int] = {
    "rsms_bulletin": 1,
    "cwc_bulletin": 2,
    "wris": 3,
}
_WRIS_EMPTY_500_MARKERS: tuple[str, ...] = ("not in index",)
_INDIVIDUAL_RESERVOIR_THRESHOLD: int = 10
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
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _validate_freq(freq: str) -> str:
    if not isinstance(freq, str):
        raise TypeError(f"freq must be a string, got {type(freq).__name__}")
    normalized = freq.strip().lower()
    if normalized not in _VALID_FREQS:
        allowed = ", ".join(sorted(_VALID_FREQS))
        raise ValueError(f"Invalid freq {freq!r}. Choose one of: {allowed}.")
    return normalized


def _validate_source(source: str) -> str:
    if not isinstance(source, str):
        raise TypeError(f"source must be a string, got {type(source).__name__}")
    normalized = source.strip().lower()
    if normalized not in _VALID_SOURCES:
        allowed = ", ".join(sorted(_VALID_SOURCES))
        raise ValueError(f"Invalid source {source!r}. Choose one of: {allowed}.")
    return normalized


def _validate_agency(agency: str) -> str:
    if not isinstance(agency, str) or not agency.strip():
        raise ValueError("agency must be a non-empty string")
    return agency.strip()


def _build_proxy_dict(proxy: str | None) -> dict[str, str] | None:
    resolved = resolve_proxy(proxy)
    if resolved is None:
        return None
    return {"http": resolved, "https": resolved}


def _slug_part(text: str) -> str:
    cleaned = _SLUG_RE.sub("_", text.strip().lower()).strip("_")
    return cleaned or "all"


def _build_agency_scope_slug(
    *,
    wris_names: Sequence[str] | None = None,
    state: str | None = None,
    district: str | None = None,
) -> str:
    if wris_names is not None:
        cleaned = sorted(str(n).strip().lower() for n in wris_names if str(n).strip())
        if len(cleaned) == 1:
            return f"res_{_slug_part(cleaned[0])}"
        digest = hashlib.sha1("|".join(cleaned).encode("utf-8")).hexdigest()[:12]
        return f"res_multi_{len(cleaned)}_{digest}"
    if state and district:
        return f"{_slug_part(state)}__{_slug_part(district)}"
    if state:
        return f"state_{_slug_part(state)}"
    if district:
        return f"district_{_slug_part(district)}"
    return "all"


def _ensure_reservoir_schema(df: pd.DataFrame) -> pd.DataFrame:
    adapter = ReservoirAdapter()
    if df is None or df.empty:
        return adapter.empty_frame()
    work = df.copy()
    for col in RESERVOIR_COLUMNS:
        if col not in work.columns:
            if col == "date":
                work[col] = pd.Series(pd.NaT, index=work.index, dtype="datetime64[ns]")
            elif col in _FLOAT_COLUMNS:
                work[col] = pd.Series(float("nan"), index=work.index, dtype="float64")
            else:
                work[col] = pd.Series([None] * len(work), index=work.index, dtype="object")
    work["date"] = pd.to_datetime(work["date"], errors="coerce")
    if getattr(work["date"].dt, "tz", None) is not None:
        work["date"] = work["date"].dt.tz_localize(None)
    work["date"] = work["date"].dt.normalize()
    for col in _FLOAT_COLUMNS:
        work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
    return work[RESERVOIR_COLUMNS]


def _fetch_wris_resdnlddata(
    client: WrisClient,
    *,
    agency: str,
    start_str: str,
    end_str: str,
    wris_names: Sequence[str] | None = None,
    state: str | None = None,
    district: str | None = None,
) -> list[dict[str, Any]]:
    if wris_names is None:
        reservoir_val = "All"
        parent_val = state.strip() if state else ""
        child_val = district.strip() if district else ""
    else:
        cleaned = [str(n).strip() for n in wris_names if str(n).strip()]
        if not cleaned:
            return []
        reservoir_val = '"' + ",".join(f"'{n}'" for n in cleaned) + '"'
        parent_val = ""
        child_val = ""

    body = {
        "stnVal": {
            "Reporttype": "Level & Storage Timeseries",
            "View": "Admin",
            "Agencyname": agency,
            "Reservoir": reservoir_val,
            "Timestep": "Daily",
            "Parent": parent_val,
            "Child": child_val,
            "Startdate": start_str,
            "Enddate": end_str,
        }
    }
    payload = client.post_raw_json(
        "/resdnlddata",
        json_body=body,
        empty_on_500_markers=_WRIS_EMPTY_500_MARKERS,
    )
    if payload is None:
        return []
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [row for row in data if isinstance(row, dict)]
    return []


def _harmonize_wris_to_weekly(df: pd.DataFrame) -> pd.DataFrame:
    adapter = ReservoirAdapter()
    if df is None or df.empty:
        return adapter.empty_frame()

    work = _ensure_reservoir_schema(df)
    work = work.dropna(subset=["date"])
    if work.empty:
        return adapter.empty_frame()

    has_obs = work["level_m"].notna() | work["storage_bcm"].notna()
    work = work.loc[has_obs].copy()
    if work.empty:
        return adapter.empty_frame()

    days_to_thu = (3 - work["date"].dt.day_of_week) % 7
    work["_week_thu"] = work["date"] + pd.to_timedelta(days_to_thu, unit="D")
    work = work.sort_values(
        ["reservoir_id", "reservoir_name", "agency", "_week_thu", "date"],
        kind="mergesort",
        na_position="last",
    )
    work = work.drop_duplicates(
        subset=["reservoir_id", "reservoir_name", "agency", "_week_thu"],
        keep="last",
    )
    work["date"] = work["_week_thu"]
    work["cadence"] = "weekly"
    work = work.drop(columns=["_week_thu"])
    work = work.sort_values(
        ["reservoir_id", "reservoir_name", "date"],
        kind="mergesort",
        na_position="last",
    ).reset_index(drop=True)
    return work[RESERVOIR_COLUMNS]


def _extract_bulletin_max_date(raw_bulletin: pd.DataFrame) -> pd.Timestamp | None:
    if raw_bulletin is None or raw_bulletin.empty:
        return None
    for col in ("date", "bulletin_date", "latest_date"):
        if col in raw_bulletin.columns:
            parsed = pd.to_datetime(raw_bulletin[col], errors="coerce").dropna()
            if not parsed.empty:
                max_dt = parsed.max()
                if getattr(max_dt, "tzinfo", None) is not None:
                    max_dt = max_dt.tz_localize(None)
                return max_dt.normalize()
    return None


def _has_wris_date_overlap(
    wris_targets: list[ReservoirRecord],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> bool:
    dated = [
        (pd.Timestamp(rec.wris_min_date), pd.Timestamp(rec.wris_max_date))
        for rec in wris_targets
        if rec.wris_min_date is not None and rec.wris_max_date is not None
    ]
    if not dated:
        return True
    return any(min_dt <= end_ts and start_ts <= max_dt for min_dt, max_dt in dated)


def _build_daily_out_of_range_message(
    wris_targets: list[ReservoirRecord],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> str:
    min_dates = [
        pd.Timestamp(rec.wris_min_date)
        for rec in wris_targets
        if rec.wris_min_date is not None
    ]
    max_dates = [
        pd.Timestamp(rec.wris_max_date)
        for rec in wris_targets
        if rec.wris_max_date is not None
    ]
    if min_dates and max_dates:
        return (
            f"No CWC daily reservoir data available for requested range "
            f"{start_ts.date()}..{end_ts.date()} "
            f"(available India-WRIS range for selected reservoir(s): "
            f"{min(min_dates).date()}..{max(max_dates).date()})."
        )
    return (
        f"No CWC daily reservoir data available for requested range "
        f"{start_ts.date()}..{end_ts.date()}."
    )


def _stitch_frames(frames: list[pd.DataFrame]) -> pd.DataFrame:
    adapter = ReservoirAdapter()
    non_empty = [
        _ensure_reservoir_schema(frame)
        for frame in frames
        if frame is not None and not frame.empty
    ]
    if not non_empty:
        return adapter.empty_frame()

    combined = pd.concat(non_empty, ignore_index=True)
    combined["_source_prio"] = (
        combined["source"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.lower()
        .map(lambda s: _SOURCE_PRIORITY.get(s, 99))
    )
    combined["_missing_data"] = (
        combined["level_m"].isna() & combined["storage_bcm"].isna()
    )
    combined = combined.sort_values(
        [
            "reservoir_id",
            "reservoir_name",
            "date",
            "agency",
            "_source_prio",
            "_missing_data",
        ],
        kind="mergesort",
        na_position="last",
    )
    combined = combined.drop_duplicates(
        subset=["reservoir_id", "reservoir_name", "date", "agency"],
        keep="first",
    )
    combined = combined.drop(columns=["_source_prio", "_missing_data"])
    combined = combined.sort_values(
        ["reservoir_id", "reservoir_name", "date"],
        kind="mergesort",
        na_position="last",
    ).reset_index(drop=True)
    return combined[RESERVOIR_COLUMNS]


def _filter_cwc_records_spatial(
    records: list[ReservoirRecord],
    *,
    near: tuple[float, float, float] | None,
    bbox: tuple[float, float, float, float] | None,
) -> tuple[list[ReservoirRecord], dict[str, float] | None]:
    if near is None and bbox is None:
        return records, None
    if not records:
        return [], ({} if near is not None else None)
    coords_df = pd.DataFrame(
        [
            {
                "reservoir_id": rec.reservoir_id,
                "latitude": rec.latitude,
                "longitude": rec.longitude,
            }
            for rec in records
        ]
    )
    matched_df = filter_spatial(coords_df, near=near, bbox=bbox)
    by_id = {rec.reservoir_id: rec for rec in records}
    filtered_records = [by_id[rid] for rid in matched_df["reservoir_id"].tolist()]
    distance_map: dict[str, float] | None = None
    if near is not None:
        distance_map = {
            str(rid): float(dist)
            for rid, dist in zip(
                matched_df["reservoir_id"].tolist(),
                matched_df["distance_km"].tolist(),
            )
        }
    return filtered_records, distance_map


def _attach_reservoir_distance(
    df: pd.DataFrame,
    distance_map: dict[str, float] | None,
) -> pd.DataFrame:
    if distance_map is None:
        return df
    out = df.copy()
    if out.empty:
        out["distance_km"] = pd.Series(dtype="float64")
        return out[[*RESERVOIR_COLUMNS, "distance_km"]]
    out["distance_km"] = out["reservoir_id"].map(distance_map).astype("float64")
    return out[[*RESERVOIR_COLUMNS, "distance_km"]]


def _resolve_cwc_targets(
    registry: ReservoirRegistry,
    *,
    names: list[str] | None,
    states: list[str] | None,
    districts: list[str] | None,
    basins: list[str] | None,
    sub_basins: list[str] | None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> tuple[list[ReservoirRecord], dict[str, float] | None]:
    all_records = registry.list_reservoirs()
    allowed_ids = {rec.reservoir_id for rec in all_records}

    if states is not None:
        state_ids: set[str] = set()
        for st in states:
            for rec in registry.list_reservoirs(state=st):
                state_ids.add(rec.reservoir_id)
        allowed_ids &= state_ids

    if basins is not None:
        basin_ids: set[str] = set()
        for bsn in basins:
            for rec in registry.list_reservoirs(basin=bsn):
                basin_ids.add(rec.reservoir_id)
        allowed_ids &= basin_ids

    if districts is not None:
        district_ids: set[str] = set()
        loc_registry = get_registry()
        for dist in districts:
            dist_records = registry.list_reservoirs(district=dist)
            if not dist_records:
                try:
                    loc_registry.resolve_district(dist)
                except AmbiguousLocationError:
                    pass
            for rec in dist_records:
                district_ids.add(rec.reservoir_id)
        allowed_ids &= district_ids

    if sub_basins is not None:
        sub_basin_ids: set[str] = set()
        basin_registry = get_basin_registry()
        for sb in sub_basins:
            sb_records = registry.list_reservoirs(sub_basin=sb)
            if not sb_records:
                try:
                    basin_registry.resolve_sub_basin(sb)
                except AmbiguousLocationError:
                    pass
            for rec in sb_records:
                sub_basin_ids.add(rec.reservoir_id)
        allowed_ids &= sub_basin_ids

    pool = [rec for rec in all_records if rec.reservoir_id in allowed_ids]
    if names is None:
        return _filter_cwc_records_spatial(pool, near=near, bbox=bbox)

    resolved: list[ReservoirRecord] = []
    seen_ids: set[str] = set()
    single_state = states[0] if states is not None and len(states) == 1 else None
    single_basin = basins[0] if basins is not None and len(basins) == 1 else None
    multi_filter = (
        (states is not None and len(states) > 1)
        or (basins is not None and len(basins) > 1)
    )

    for query in names:
        if not multi_filter:
            try:
                rec = registry.resolve_reservoir(
                    query,
                    state=single_state,
                    basin=single_basin,
                )
            except LocationNotFoundError:
                if single_state is None and single_basin is None:
                    raise
                try:
                    registry.resolve_reservoir(query)
                except AmbiguousLocationError:
                    pass
                continue
            if rec.reservoir_id in allowed_ids and rec.reservoir_id not in seen_ids:
                seen_ids.add(rec.reservoir_id)
                resolved.append(rec)
        else:
            state_opts: list[str | None] = list(states) if states is not None else [None]
            basin_opts: list[str | None] = list(basins) if basins is not None else [None]
            hits: dict[str, ReservoirRecord] = {}
            for st_opt in state_opts:
                for bsn_opt in basin_opts:
                    try:
                        rec = registry.resolve_reservoir(
                            query,
                            state=st_opt,
                            basin=bsn_opt,
                        )
                    except LocationNotFoundError:
                        continue
                    if rec.reservoir_id in allowed_ids:
                        hits[rec.reservoir_id] = rec
            if not hits:
                try:
                    registry.resolve_reservoir(query)
                except AmbiguousLocationError:
                    pass
                continue
            if len(hits) > 1:
                hit_names = ", ".join(r.name for r in hits.values())
                raise AmbiguousLocationError(
                    f"Reservoir {query!r} is ambiguous: {hit_names}. Specify state or reservoir_id."
                )
            rec = next(iter(hits.values()))
            if rec.reservoir_id not in seen_ids:
                seen_ids.add(rec.reservoir_id)
                resolved.append(rec)

    return _filter_cwc_records_spatial(resolved, near=near, bbox=bbox)


def _resolve_optional_state_name(state: str) -> str:
    try:
        return get_registry().resolve_state(state).state
    except LocationNotFoundError:
        return state


def _count_reservoirs(df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    return int(df[["reservoir_id", "reservoir_name"]].drop_duplicates().shape[0])


def _extract_sources(df: pd.DataFrame) -> list[str]:
    if df.empty or "source" not in df.columns:
        return []
    return sorted(
        {str(val).strip() for val in df["source"].dropna().tolist() if str(val).strip()}
    )


def _filter_dam_rows(
    df: pd.DataFrame | None,
    reservoir_id: str,
    adapter: ReservoirAdapter,
) -> pd.DataFrame:
    if df is None or df.empty:
        return adapter.empty_frame()
    return df.loc[df["reservoir_id"] == reservoir_id].reset_index(drop=True)


def _effective_reservoir_ts(
    chunk_cache: ChunkCache,
    parts: tuple[str, ...],
    period: int | str,
) -> datetime | None:
    backing = chunk_cache.effective_chunk_period("reservoir", parts, period)
    return chunk_cache.written_at("reservoir", parts, backing)


def _parse_reservoir_period(period: int | str) -> tuple[int, int | None]:
    if isinstance(period, int):
        return period, None
    parts = period.strip().split("-")
    year = int(parts[0])
    month = int(parts[1]) if len(parts) > 1 else None
    return year, month


def _list_cached_cwc_dam_ids(chunk_cache: ChunkCache) -> list[str]:
    cwc_dir = chunk_cache.cache_dir / "reservoir" / "wris_cwc"
    if not cwc_dir.is_dir():
        return []
    return sorted(
        entry.name
        for entry in cwc_dir.iterdir()
        if entry.is_dir() and entry.name != "all"
    )


def _has_scope_cache_for_period(
    chunk_cache: ChunkCache,
    parts: tuple[str, ...],
    period: int | str,
) -> bool:
    year, month = _parse_reservoir_period(period)
    if month is not None:
        return chunk_cache.has(
            "reservoir", parts, period, allow_stale=True
        ) or chunk_cache.has("reservoir", parts, year, allow_stale=True)
    return chunk_cache.has("reservoir", parts, year, allow_stale=True) or bool(
        chunk_cache.list_monthly_periods("reservoir", parts, year)
    )


def _overlay_other_scope_months(
    chunk_cache: ChunkCache,
    base_df: pd.DataFrame,
    *,
    base_parts: tuple[str, ...],
    other_parts: tuple[str, ...],
    year: int,
    reservoir_id: str,
    adapter: ReservoirAdapter,
    offline: bool,
    req_end: pd.Timestamp | None = None,
) -> tuple[pd.DataFrame, bool]:
    all_parts = ("wris_cwc", "all")
    overlays: list[tuple[int, pd.DataFrame]] = []
    any_incomplete = False
    for m_period in chunk_cache.list_monthly_periods("reservoir", other_parts, year):
        other_ts = chunk_cache.written_at("reservoir", other_parts, m_period)
        base_ts = _effective_reservoir_ts(chunk_cache, base_parts, m_period)
        if other_ts is None or (base_ts is not None and other_ts <= base_ts):
            continue
        other_df = chunk_cache.read("reservoir", other_parts, m_period)
        if other_df is None:
            continue
        if other_parts == all_parts:
            other_df = _filter_dam_rows(other_df, reservoir_id, adapter)
        month_num = int(m_period.split("-")[1])
        overlays.append((month_num, other_df))
        if offline and chunk_cache.is_incomplete_period(
            "reservoir", other_parts, m_period, window_end=req_end
        ):
            any_incomplete = True
    if not overlays:
        return base_df, False
    overlay_months = {m_num for m_num, _ in overlays}
    if not base_df.empty and "date" in base_df.columns:
        dt_series = pd.to_datetime(base_df["date"], errors="coerce")
        in_overlay = (dt_series.dt.year == year) & dt_series.dt.month.isin(overlay_months)
        kept = base_df.loc[~in_overlay]
    else:
        kept = base_df
    frames = [kept, *(m_df for _, m_df in overlays)]
    non_empty = [frame for frame in frames if not frame.empty]
    if not non_empty:
        return adapter.empty_frame(), any_incomplete
    if len(non_empty) == 1:
        return non_empty[0].reset_index(drop=True), any_incomplete
    return pd.concat(non_empty, ignore_index=True), any_incomplete


def _read_cwc_per_dam_cached(
    chunk_cache: ChunkCache,
    *,
    reservoir_id: str,
    dam_parts: tuple[str, ...],
    all_parts: tuple[str, ...],
    period: int | str,
    req_start: pd.Timestamp,
    req_end: pd.Timestamp,
    offline: bool,
    adapter: ReservoirAdapter,
    include_partial_months: bool = False,
) -> tuple[pd.DataFrame | None, bool]:
    dam_hit = chunk_cache.has_for_window(
        "reservoir", dam_parts, period, req_start, req_end, allow_stale=offline
    )
    all_hit = chunk_cache.has_for_window(
        "reservoir", all_parts, period, req_start, req_end, allow_stale=offline
    )
    if not dam_hit and not all_hit:
        if include_partial_months and isinstance(period, int):
            dam_months = chunk_cache.list_monthly_periods("reservoir", dam_parts, period)
            all_months = chunk_cache.list_monthly_periods("reservoir", all_parts, period)
            if not dam_months and not all_months:
                return None, False
            reconciled = chunk_cache.read_reconciled_period(
                "reservoir", dam_parts, period, "date"
            )
            chunk_df = reconciled if reconciled is not None else adapter.empty_frame()
            chunk_df, _ = _overlay_other_scope_months(
                chunk_cache,
                chunk_df,
                base_parts=dam_parts,
                other_parts=all_parts,
                year=period,
                reservoir_id=reservoir_id,
                adapter=adapter,
                offline=False,
                req_end=req_end,
            )
            return chunk_df, False
        return None, False
    if dam_hit and all_hit:
        dam_ts = _effective_reservoir_ts(chunk_cache, dam_parts, period)
        all_ts = _effective_reservoir_ts(chunk_cache, all_parts, period)
        if all_ts is not None and (dam_ts is None or all_ts > dam_ts):
            chosen_parts = all_parts
            other_parts = dam_parts
        else:
            chosen_parts = dam_parts
            other_parts = all_parts
    elif dam_hit:
        chosen_parts = dam_parts
        other_parts = all_parts
    else:
        chosen_parts = all_parts
        other_parts = dam_parts

    reconciled = chunk_cache.read_reconciled_period("reservoir", chosen_parts, period, "date")
    if chosen_parts == all_parts:
        chunk_df = _filter_dam_rows(reconciled, reservoir_id, adapter)
    else:
        chunk_df = reconciled if reconciled is not None else adapter.empty_frame()

    backing = chunk_cache.effective_chunk_period("reservoir", chosen_parts, period)
    is_incomplete = offline and chunk_cache.is_incomplete_period(
        "reservoir", chosen_parts, backing, window_end=req_end
    )

    if isinstance(period, int):
        chunk_df, overlay_incomplete = _overlay_other_scope_months(
            chunk_cache,
            chunk_df,
            base_parts=chosen_parts,
            other_parts=other_parts,
            year=period,
            reservoir_id=reservoir_id,
            adapter=adapter,
            offline=offline,
            req_end=req_end,
        )
        is_incomplete = is_incomplete or overlay_incomplete
    return chunk_df, is_incomplete


def _read_cwc_all_reconciled(
    chunk_cache: ChunkCache,
    *,
    all_parts: tuple[str, ...],
    period: int | str,
    req_end: pd.Timestamp | None,
    offline: bool,
    adapter: ReservoirAdapter,
    target_ids: set[str] | None = None,
    cached_dam_ids: list[str] | None = None,
) -> tuple[pd.DataFrame | None, bool]:
    base_df = chunk_cache.read_reconciled_period("reservoir", all_parts, period, "date")
    is_incomplete = False
    if offline and base_df is not None:
        backing = chunk_cache.effective_chunk_period("reservoir", all_parts, period)
        if chunk_cache.is_incomplete_period(
            "reservoir", all_parts, backing, window_end=req_end
        ):
            is_incomplete = True

    dam_ids = (
        cached_dam_ids
        if cached_dam_ids is not None
        else _list_cached_cwc_dam_ids(chunk_cache)
    )
    if not dam_ids:
        return base_df, is_incomplete

    if target_ids is not None:
        target_slugs = {_slug_part(tid) for tid in target_ids}
        candidate_dam_ids = [dam_id for dam_id in dam_ids if dam_id in target_slugs]
        if not candidate_dam_ids:
            return base_df, is_incomplete
    else:
        candidate_dam_ids = dam_ids

    year, month = _parse_reservoir_period(period)
    full_dam_replacements: set[str] = set()
    month_dam_replacements: dict[str, set[int]] = {}
    overlay_frames: list[pd.DataFrame] = []
    any_dam_found = False

    if month is not None:
        all_ts = _effective_reservoir_ts(chunk_cache, all_parts, period)
        for dam_id in candidate_dam_ids:
            dam_parts = ("wris_cwc", dam_id)
            if not (
                chunk_cache.has("reservoir", dam_parts, period, allow_stale=True)
                or chunk_cache.has("reservoir", dam_parts, year, allow_stale=True)
            ):
                continue
            dam_backing = chunk_cache.effective_chunk_period("reservoir", dam_parts, period)
            dam_ts = chunk_cache.written_at("reservoir", dam_parts, dam_backing)
            if dam_ts is None or (all_ts is not None and dam_ts <= all_ts):
                continue
            dam_df = chunk_cache.read_reconciled_period("reservoir", dam_parts, period, "date")
            if dam_df is None:
                continue
            any_dam_found = True
            full_dam_replacements.add(dam_id)
            if not dam_df.empty:
                overlay_frames.append(dam_df)
            if offline and chunk_cache.is_incomplete_period(
                "reservoir", dam_parts, dam_backing, window_end=req_end
            ):
                is_incomplete = True
    else:
        all_annual_ts = chunk_cache.written_at("reservoir", all_parts, year)
        all_newer_months: dict[int, datetime] = {}
        for m_period in chunk_cache.list_monthly_periods("reservoir", all_parts, year):
            m_ts = chunk_cache.written_at("reservoir", all_parts, m_period)
            if m_ts is not None and (all_annual_ts is None or m_ts > all_annual_ts):
                all_newer_months[int(m_period.split("-")[1])] = m_ts

        for dam_id in candidate_dam_ids:
            dam_parts = ("wris_cwc", dam_id)
            has_dam_annual = chunk_cache.has("reservoir", dam_parts, year, allow_stale=True)
            dam_monthly_periods = chunk_cache.list_monthly_periods("reservoir", dam_parts, year)
            if not has_dam_annual and not dam_monthly_periods:
                continue

            dam_annual_ts = (
                chunk_cache.written_at("reservoir", dam_parts, year) if has_dam_annual else None
            )
            use_dam_annual = dam_annual_ts is not None and (
                all_annual_ts is None or dam_annual_ts > all_annual_ts
            )
            protected_all_months: set[int] = (
                {m_num for m_num, m_ts in all_newer_months.items() if m_ts >= dam_annual_ts}
                if use_dam_annual and dam_annual_ts is not None
                else set()
            )
            if len(protected_all_months) == 12:
                use_dam_annual = False

            winning_dam_months: list[tuple[int, str]] = []
            for m_period in dam_monthly_periods:
                m_num = int(m_period.split("-")[1])
                dam_m_ts = chunk_cache.written_at("reservoir", dam_parts, m_period)
                if dam_m_ts is None:
                    continue
                all_m_ts = all_newer_months.get(m_num, all_annual_ts)
                if all_m_ts is not None and dam_m_ts <= all_m_ts:
                    continue
                if use_dam_annual and dam_annual_ts is not None and dam_m_ts <= dam_annual_ts:
                    continue
                winning_dam_months.append((m_num, m_period))

            if not use_dam_annual and not winning_dam_months:
                continue

            winning_month_nums = {m_num for m_num, _ in winning_dam_months}
            dam_replaced_full = False
            dam_replaced_months: set[int] = set()
            dam_read_any = False

            if use_dam_annual:
                dam_annual_df = chunk_cache.read("reservoir", dam_parts, year)
                if dam_annual_df is not None:
                    dam_read_any = True
                    excluded_months = protected_all_months | winning_month_nums
                    if (
                        excluded_months
                        and not dam_annual_df.empty
                        and "date" in dam_annual_df.columns
                    ):
                        dt_series = pd.to_datetime(dam_annual_df["date"], errors="coerce")
                        drop_m = (dt_series.dt.year == year) & dt_series.dt.month.isin(
                            excluded_months
                        )
                        dam_annual_df = dam_annual_df.loc[~drop_m]
                    if not dam_annual_df.empty:
                        overlay_frames.append(dam_annual_df)
                    if not protected_all_months:
                        dam_replaced_full = True
                    else:
                        dam_replaced_months |= set(range(1, 13)) - protected_all_months
                    if offline and chunk_cache.is_incomplete_period(
                        "reservoir", dam_parts, year, window_end=req_end
                    ):
                        is_incomplete = True

            for m_num, m_period in winning_dam_months:
                dam_m_df = chunk_cache.read("reservoir", dam_parts, m_period)
                if dam_m_df is not None:
                    dam_read_any = True
                    if not dam_m_df.empty:
                        overlay_frames.append(dam_m_df)
                    dam_replaced_months.add(m_num)
                    if offline and chunk_cache.is_incomplete_period(
                        "reservoir", dam_parts, m_period, window_end=req_end
                    ):
                        is_incomplete = True

            if dam_read_any:
                any_dam_found = True
                if dam_replaced_full:
                    full_dam_replacements.add(dam_id)
                elif dam_replaced_months:
                    month_dam_replacements.setdefault(dam_id, set()).update(dam_replaced_months)

    if not any_dam_found:
        return base_df, is_incomplete

    kept_frames: list[pd.DataFrame] = []
    if base_df is not None and not base_df.empty:
        if "reservoir_id" in base_df.columns:
            slug_to_ids: dict[str, set[str]] = {}
            for rid in base_df["reservoir_id"].dropna().unique().tolist():
                rid_str = str(rid)
                slug_to_ids.setdefault(_slug_part(rid_str), set()).add(rid_str)

            drop_mask = pd.Series(False, index=base_df.index)
            if full_dam_replacements:
                full_ids: set[str] = set()
                for dam_slug in full_dam_replacements:
                    full_ids.update(slug_to_ids.get(dam_slug, ()))
                if full_ids:
                    drop_mask |= base_df["reservoir_id"].isin(full_ids)

            if month_dam_replacements and "date" in base_df.columns:
                dt_series = pd.to_datetime(base_df["date"], errors="coerce")
                in_year = dt_series.dt.year == year
                for dam_slug, months_to_replace in month_dam_replacements.items():
                    dam_canon_ids = slug_to_ids.get(dam_slug)
                    if dam_canon_ids:
                        drop_mask |= (
                            base_df["reservoir_id"].isin(dam_canon_ids)
                            & in_year
                            & dt_series.dt.month.isin(months_to_replace)
                        )

            kept_base = base_df.loc[~drop_mask]
        else:
            kept_base = base_df
        if not kept_base.empty:
            kept_frames.append(kept_base)

    non_empty = [*kept_frames, *(frame for frame in overlay_frames if not frame.empty)]
    if not non_empty:
        return adapter.empty_frame(), is_incomplete
    if len(non_empty) == 1:
        combined = non_empty[0].copy()
    else:
        combined = pd.concat(non_empty, ignore_index=True)

    if all(col in combined.columns for col in _RESERVOIR_DEDUP_KEYS):
        combined = combined.drop_duplicates(subset=_RESERVOIR_DEDUP_KEYS, keep="last")
    return combined.reset_index(drop=True), is_incomplete


def _merge_protected_cwc_all_refresh(
    prev_df: pd.DataFrame,
    fresh_df: pd.DataFrame,
    *,
    has_all_full: bool,
    period: int | str,
    chunk_cache: ChunkCache,
) -> pd.DataFrame:
    if fresh_df.empty:
        return prev_df
    if prev_df.empty:
        return fresh_df
    if "reservoir_id" not in prev_df.columns or "reservoir_id" not in fresh_df.columns:
        return prev_df

    if has_all_full:
        prev_ids = {str(rid) for rid in prev_df["reservoir_id"].dropna().tolist()}
        extra_fresh = fresh_df.loc[~fresh_df["reservoir_id"].isin(prev_ids)]
        if extra_fresh.empty:
            return prev_df
        combined = pd.concat([prev_df, extra_fresh], ignore_index=True)
    else:
        protected_full_ids: set[str] = set()
        protected_dam_months: dict[str, set[int]] = {}
        kept_prev_parts: list[pd.DataFrame] = []
        is_annual = isinstance(period, int)
        for rid, prev_group in prev_df.groupby("reservoir_id", dropna=True):
            rid_str = str(rid)
            fresh_group = fresh_df.loc[fresh_df["reservoir_id"] == rid_str]
            missing_dam, _ = check_observation_loss(
                prev_group, fresh_group, list(_RESERVOIR_DEDUP_KEYS)
            )
            if missing_dam == 0:
                continue
            dam_has_annual = is_annual and chunk_cache.has(
                "reservoir", ("wris_cwc", rid_str), period, allow_stale=True
            )
            if not is_annual or dam_has_annual or "date" not in prev_group.columns:
                protected_full_ids.add(rid_str)
                kept_prev_parts.append(prev_group)
            else:
                dt_prev = pd.to_datetime(prev_group["date"], errors="coerce")
                months = {
                    int(m)
                    for m in dt_prev.loc[dt_prev.dt.year == period]
                    .dt.month.dropna()
                    .unique()
                    .tolist()
                }
                if months:
                    protected_dam_months[rid_str] = months
                    kept_prev_parts.append(prev_group)
                else:
                    protected_full_ids.add(rid_str)
                    kept_prev_parts.append(prev_group)

        if not kept_prev_parts:
            return prev_df

        drop_fresh = pd.Series(False, index=fresh_df.index)
        if protected_full_ids:
            drop_fresh |= fresh_df["reservoir_id"].isin(protected_full_ids)
        if protected_dam_months and is_annual and "date" in fresh_df.columns:
            dt_fresh = pd.to_datetime(fresh_df["date"], errors="coerce")
            in_year = dt_fresh.dt.year == period
            for rid_str, months in protected_dam_months.items():
                drop_fresh |= (
                    (fresh_df["reservoir_id"] == rid_str)
                    & in_year
                    & dt_fresh.dt.month.isin(months)
                )
        kept_fresh = fresh_df.loc[~drop_fresh]
        parts_list = [frame for frame in (*kept_prev_parts, kept_fresh) if not frame.empty]
        if not parts_list:
            return prev_df
        combined = (
            parts_list[0].copy()
            if len(parts_list) == 1
            else pd.concat(parts_list, ignore_index=True)
        )

    if all(col in combined.columns for col in _RESERVOIR_DEDUP_KEYS):
        combined = combined.drop_duplicates(subset=_RESERVOIR_DEDUP_KEYS, keep="first")
    return combined.reset_index(drop=True)


def _merge_protected_dam_monthly_refresh(
    prev_df: pd.DataFrame,
    fresh_df: pd.DataFrame,
    year: int,
) -> pd.DataFrame:
    if fresh_df.empty or prev_df.empty or "date" not in prev_df.columns or "date" not in fresh_df.columns:
        return prev_df
    dt_prev = pd.to_datetime(prev_df["date"], errors="coerce")
    protected_months = {
        int(m)
        for m in dt_prev.loc[dt_prev.dt.year == year].dt.month.dropna().unique().tolist()
    }
    if not protected_months:
        return prev_df
    dt_fresh = pd.to_datetime(fresh_df["date"], errors="coerce")
    in_protected = (dt_fresh.dt.year == year) & dt_fresh.dt.month.isin(protected_months)
    extra_fresh = fresh_df.loc[~in_protected]
    if extra_fresh.empty:
        return prev_df
    combined = pd.concat([prev_df, extra_fresh], ignore_index=True)
    if all(col in combined.columns for col in _RESERVOIR_DEDUP_KEYS):
        combined = combined.drop_duplicates(subset=_RESERVOIR_DEDUP_KEYS, keep="first")
    return combined.reset_index(drop=True)


def _fetch_cwc_wris_chunks(
    *,
    wris_targets: list[ReservoirRecord],
    target_ids: set[str],
    is_pan_india: bool,
    use_per_dam: bool,
    start_ts: pd.Timestamp,
    wris_end: pd.Timestamp,
    cache: bool,
    chunk_cache: ChunkCache | None,
    offline: bool,
    refresh: bool,
    client_scope: _ClientScope,
    adapter: ReservoirAdapter,
    registry: ReservoirRegistry,
    show_progress: bool,
) -> tuple[list[pd.DataFrame], int, int]:
    frames: list[pd.DataFrame] = []
    chunks_cached = 0
    chunks_fetched = 0
    incomplete_periods: list[str] = []
    all_parts = ("wris_cwc", "all")

    if use_per_dam:
        per_dam_plan: list[
            tuple[
                ReservoirRecord,
                tuple[str, ...],
                list[tuple[int | str, pd.Timestamp, pd.Timestamp]],
            ]
        ] = []
        for rec in wris_targets:
            cache_parts = ("wris_cwc", rec.reservoir_id)
            target_chunks = _date_chunks(
                start_ts,
                wris_end,
                cache_enabled=cache,
                cache=chunk_cache,
                dataset="reservoir",
                parts=cache_parts,
                offline=offline,
                refresh=refresh,
            )
            if offline and chunk_cache is not None:
                expanded: list[tuple[int | str, pd.Timestamp, pd.Timestamp]] = []
                for period, c_start, c_end in target_chunks:
                    if (
                        isinstance(period, int)
                        and not chunk_cache.has("reservoir", cache_parts, period, allow_stale=True)
                        and not chunk_cache.has("reservoir", all_parts, period, allow_stale=True)
                    ):
                        req_s = max(start_ts, c_start)
                        req_e = min(wris_end, c_end)
                        req_months = list(range(req_s.month, req_e.month + 1))
                        if all(
                            chunk_cache.has(
                                "reservoir", cache_parts, f"{period:04d}-{m:02d}", allow_stale=True
                            )
                            or chunk_cache.has(
                                "reservoir", all_parts, f"{period:04d}-{m:02d}", allow_stale=True
                            )
                            for m in req_months
                        ):
                            for month in req_months:
                                last_day = calendar.monthrange(period, month)[1]
                                expanded.append(
                                    (
                                        f"{period:04d}-{month:02d}",
                                        pd.Timestamp(year=period, month=month, day=1),
                                        pd.Timestamp(year=period, month=month, day=last_day),
                                    )
                                )
                            continue
                    expanded.append((period, c_start, c_end))
                target_chunks = expanded
            per_dam_plan.append((rec, cache_parts, target_chunks))

        chunks_total = sum(len(tc) for _, _, tc in per_dam_plan)
        completed = 0
        total_rows = 0
        with ProgressBar(total=chunks_total, label="reservoir", enabled=show_progress) as bar:
            for rec, cache_parts, target_chunks in per_dam_plan:
                for period, c_start, c_end in target_chunks:
                    req_start = max(start_ts, c_start)
                    req_end = min(wris_end, c_end)
                    cached_df: pd.DataFrame | None = None
                    is_incomplete = False
                    if not refresh and chunk_cache is not None:
                        cached_df, is_incomplete = _read_cwc_per_dam_cached(
                            chunk_cache,
                            reservoir_id=rec.reservoir_id,
                            dam_parts=cache_parts,
                            all_parts=all_parts,
                            period=period,
                            req_start=req_start,
                            req_end=req_end,
                            offline=offline,
                            adapter=adapter,
                        )
                    if cached_df is not None:
                        chunk_df = cached_df
                        if is_incomplete:
                            incomplete_periods.append(f"{rec.reservoir_id} {period}")
                        chunks_cached += 1
                    else:
                        if offline:
                            raise DataNotAvailableError(
                                f"Offline mode: cached chunk missing for reservoir="
                                f"{rec.reservoir_id!r}, period={period}."
                            )
                        assert rec.wris_name is not None

                        def _fetch_dam_once(
                            wris_name: str = rec.wris_name,
                            c_start: pd.Timestamp = c_start,
                            c_end: pd.Timestamp = c_end,
                        ) -> tuple[pd.DataFrame, bool]:
                            records = _fetch_wris_resdnlddata(
                                client_scope.get(),
                                agency="CWC",
                                start_str=c_start.strftime("%Y-%m-%d"),
                                end_str=c_end.strftime("%Y-%m-%d"),
                                wris_names=[wris_name],
                            )
                            return (
                                adapter.normalize_wris_records(
                                    records,
                                    registry=registry,
                                    agency="CWC",
                                    start=c_start,
                                    end=c_end,
                                ),
                                False,
                            )

                        if chunk_cache is not None:
                            if not _has_scope_cache_for_period(chunk_cache, all_parts, period):
                                chunk_df, _ = commit_refreshed_chunk(
                                    chunk_cache,
                                    "reservoir",
                                    cache_parts,
                                    period,
                                    date_col="date",
                                    key_cols=list(_RESERVOIR_DEDUP_KEYS),
                                    fetch_once=_fetch_dam_once,
                                    write_fn=lambda df, _p, cp=cache_parts, per=period: chunk_cache.write(
                                        "reservoir", cp, per, df
                                    ),
                                    refresh=refresh,
                                    sleep_fn=getattr(client_scope.get(), "_sleep", None),
                                    retry_delay=RETRY_DELAYS[0],
                                    label=f"{rec.reservoir_id} {period}",
                                    warning_stacklevel=3,
                                    window_start=req_start,
                                    window_end=req_end,
                                )
                            else:
                                prev_df, _ = _read_cwc_per_dam_cached(
                                    chunk_cache,
                                    reservoir_id=rec.reservoir_id,
                                    dam_parts=cache_parts,
                                    all_parts=all_parts,
                                    period=period,
                                    req_start=req_start,
                                    req_end=req_end,
                                    offline=True,
                                    adapter=adapter,
                                    include_partial_months=True,
                                )
                                last_dam_fetched: list[pd.DataFrame] = []
                                dam_written = [False]

                                def _tracked_dam_fetch(
                                    fn: Any = _fetch_dam_once,
                                    holder: list[pd.DataFrame] = last_dam_fetched,
                                ) -> tuple[pd.DataFrame, bool]:
                                    fetched, is_prov = fn()
                                    holder[:] = [fetched]
                                    return fetched, is_prov

                                def _tracked_dam_write(
                                    df: pd.DataFrame,
                                    _p: bool,
                                    cp: tuple[str, ...] = cache_parts,
                                    per: int | str = period,
                                    flag: list[bool] = dam_written,
                                ) -> None:
                                    chunk_cache.write("reservoir", cp, per, df)
                                    flag[0] = True

                                chunk_df, _ = commit_refreshed_chunk(
                                    chunk_cache,
                                    "reservoir",
                                    cache_parts,
                                    period,
                                    date_col="date",
                                    key_cols=list(_RESERVOIR_DEDUP_KEYS),
                                    fetch_once=_tracked_dam_fetch,
                                    write_fn=_tracked_dam_write,
                                    refresh=refresh,
                                    previous_df=prev_df,
                                    use_provided_previous=True,
                                    sleep_fn=getattr(client_scope.get(), "_sleep", None),
                                    retry_delay=RETRY_DELAYS[0],
                                    label=f"{rec.reservoir_id} {period}",
                                    warning_stacklevel=3,
                                    window_start=req_start,
                                    window_end=req_end,
                                )
                                if (
                                    not dam_written[0]
                                    and last_dam_fetched
                                    and isinstance(period, int)
                                    and not chunk_cache.has(
                                        "reservoir", cache_parts, period, allow_stale=True
                                    )
                                    and not chunk_cache.has(
                                        "reservoir", all_parts, period, allow_stale=True
                                    )
                                ):
                                    chunk_df = _merge_protected_dam_monthly_refresh(
                                        chunk_df,
                                        last_dam_fetched[0],
                                        period,
                                    )
                        else:
                            chunk_df, _ = _fetch_dam_once()
                        chunks_fetched += 1

                    if not chunk_df.empty:
                        frames.append(chunk_df)
                        total_rows += len(chunk_df)
                    completed += 1
                    bar.update(
                        completed,
                        detail=f"{rec.reservoir_id} {period}",
                        rows=total_rows,
                    )
        if offline:
            warn_offline_incomplete_periods(
                incomplete_periods,
                dataset_label="reservoir",
                stacklevel=3,
            )
        return frames, chunks_cached, chunks_fetched

    target_chunks = _date_chunks(
        start_ts,
        wris_end,
        cache_enabled=cache,
        cache=chunk_cache,
        dataset="reservoir",
        parts=all_parts,
        offline=offline,
        refresh=refresh,
    )
    chunks_total = len(target_chunks)
    completed = 0
    total_rows = 0
    cached_dam_ids = _list_cached_cwc_dam_ids(chunk_cache) if chunk_cache is not None else []
    with ProgressBar(total=chunks_total, label="reservoir", enabled=show_progress) as bar:
        for period, c_start, c_end in target_chunks:
            req_start = max(start_ts, c_start)
            req_end = min(wris_end, c_end)
            if (
                not refresh
                and chunk_cache is not None
                and chunk_cache.has_for_window(
                    "reservoir",
                    all_parts,
                    period,
                    req_start,
                    req_end,
                    allow_stale=offline,
                )
            ):
                cached_df, is_incomplete = _read_cwc_all_reconciled(
                    chunk_cache,
                    all_parts=all_parts,
                    period=period,
                    req_end=req_end,
                    offline=offline,
                    adapter=adapter,
                    target_ids=None if is_pan_india else target_ids,
                    cached_dam_ids=cached_dam_ids,
                )
                chunk_df = cached_df if cached_df is not None else adapter.empty_frame()
                if is_incomplete:
                    incomplete_periods.append(f"CWC/all {period}")
                chunks_cached += 1
            else:
                if offline:
                    raise DataNotAvailableError(
                        f"Offline mode: cached chunk missing for CWC pan-India WRIS period={period}."
                    )

                def _fetch_all_once(
                    c_start: pd.Timestamp = c_start,
                    c_end: pd.Timestamp = c_end,
                ) -> tuple[pd.DataFrame, bool]:
                    records = _fetch_wris_resdnlddata(
                        client_scope.get(),
                        agency="CWC",
                        start_str=c_start.strftime("%Y-%m-%d"),
                        end_str=c_end.strftime("%Y-%m-%d"),
                        wris_names=None,
                    )
                    return (
                        adapter.normalize_wris_records(
                            records,
                            registry=registry,
                            agency="CWC",
                            start=c_start,
                            end=c_end,
                        ),
                        False,
                    )

                if chunk_cache is not None:
                    has_per_dam_for_period = any(
                        _has_scope_cache_for_period(chunk_cache, ("wris_cwc", dam_id), period)
                        for dam_id in cached_dam_ids
                    )
                    if not has_per_dam_for_period:
                        chunk_df, _ = commit_refreshed_chunk(
                            chunk_cache,
                            "reservoir",
                            all_parts,
                            period,
                            date_col="date",
                            key_cols=list(_RESERVOIR_DEDUP_KEYS),
                            fetch_once=_fetch_all_once,
                            write_fn=lambda df, _p, per=period: chunk_cache.write(
                                "reservoir", all_parts, per, df
                            ),
                            refresh=refresh,
                            sleep_fn=getattr(client_scope.get(), "_sleep", None),
                            retry_delay=RETRY_DELAYS[0],
                            label=f"CWC/all {period}",
                            warning_stacklevel=3,
                            window_start=req_start,
                            window_end=req_end,
                        )
                    else:
                        prev_df, _ = _read_cwc_all_reconciled(
                            chunk_cache,
                            all_parts=all_parts,
                            period=period,
                            req_end=req_end,
                            offline=False,
                            adapter=adapter,
                            target_ids=None,
                            cached_dam_ids=cached_dam_ids,
                        )
                        last_all_fetched: list[pd.DataFrame] = []
                        all_written = [False]

                        def _tracked_all_fetch(
                            fn: Any = _fetch_all_once,
                            holder: list[pd.DataFrame] = last_all_fetched,
                        ) -> tuple[pd.DataFrame, bool]:
                            fetched, is_prov = fn()
                            holder[:] = [fetched]
                            return fetched, is_prov

                        def _tracked_all_write(
                            df: pd.DataFrame,
                            _p: bool,
                            per: int | str = period,
                            flag: list[bool] = all_written,
                        ) -> None:
                            chunk_cache.write("reservoir", all_parts, per, df)
                            flag[0] = True

                        chunk_df, _ = commit_refreshed_chunk(
                            chunk_cache,
                            "reservoir",
                            all_parts,
                            period,
                            date_col="date",
                            key_cols=list(_RESERVOIR_DEDUP_KEYS),
                            fetch_once=_tracked_all_fetch,
                            write_fn=_tracked_all_write,
                            refresh=refresh,
                            previous_df=prev_df,
                            use_provided_previous=True,
                            sleep_fn=getattr(client_scope.get(), "_sleep", None),
                            retry_delay=RETRY_DELAYS[0],
                            label=f"CWC/all {period}",
                            warning_stacklevel=3,
                            window_start=req_start,
                            window_end=req_end,
                        )
                        if not all_written[0] and last_all_fetched:
                            p_year, p_month = _parse_reservoir_period(period)
                            has_all_full = (
                                chunk_cache.has("reservoir", all_parts, p_year, allow_stale=True)
                                if p_month is None
                                else (
                                    chunk_cache.has(
                                        "reservoir", all_parts, period, allow_stale=True
                                    )
                                    or chunk_cache.has(
                                        "reservoir", all_parts, p_year, allow_stale=True
                                    )
                                )
                            )
                            chunk_df = _merge_protected_cwc_all_refresh(
                                chunk_df,
                                last_all_fetched[0],
                                has_all_full=has_all_full,
                                period=period,
                                chunk_cache=chunk_cache,
                            )
                else:
                    chunk_df, _ = _fetch_all_once()
                chunks_fetched += 1

            if not chunk_df.empty and not is_pan_india:
                chunk_df = chunk_df.loc[
                    chunk_df["reservoir_id"].isin(target_ids)
                ].reset_index(drop=True)
            if not chunk_df.empty:
                frames.append(chunk_df)
                total_rows += len(chunk_df)
            completed += 1
            bar.update(completed, detail=f"CWC/all {period}", rows=total_rows)

    if offline:
        warn_offline_incomplete_periods(
            incomplete_periods,
            dataset_label="reservoir",
            stacklevel=3,
        )
    return frames, chunks_cached, chunks_fetched


def _fetch_non_cwc_wris(
    *,
    agency: str,
    names: list[str] | None,
    states: list[str] | None,
    districts: list[str] | None,
    basins: list[str] | None,
    sub_basins: list[str] | None,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    freq_norm: str,
    source_norm: str,
    cache: bool,
    chunk_cache: ChunkCache | None,
    offline: bool,
    refresh: bool,
    client_scope: _ClientScope,
    adapter: ReservoirAdapter,
    registry: ReservoirRegistry,
    show_progress: bool,
) -> tuple[pd.DataFrame, int, int]:
    if source_norm == "bulletin":
        return adapter.empty_frame(), 0, 0

    scopes: list[tuple[Sequence[str] | None, str | None, str | None, str]] = []
    if names is not None:
        slug = _build_agency_scope_slug(wris_names=names)
        scopes.append((names, None, None, slug))
    elif states is not None or districts is not None:
        resolved_states = (
            [_resolve_optional_state_name(st) for st in states]
            if states is not None
            else [None]
        )
        district_opts: list[str | None] = (
            list(districts) if districts is not None else [None]
        )
        for st in resolved_states:
            for dist in district_opts:
                slug = _build_agency_scope_slug(state=st, district=dist)
                scopes.append((None, st, dist, slug))
    else:
        scopes.append((None, None, None, "all"))

    plan: list[
        tuple[
            Sequence[str] | None,
            str | None,
            str | None,
            tuple[str, ...],
            list[tuple[int | str, pd.Timestamp, pd.Timestamp]],
        ]
    ] = []
    for wris_names, st, dist, slug in scopes:
        cache_parts = ("wris_agency", agency, slug)
        target_chunks = _date_chunks(
            start_ts,
            end_ts,
            cache_enabled=cache,
            cache=chunk_cache,
            dataset="reservoir",
            parts=cache_parts,
            offline=offline,
            refresh=refresh,
        )
        plan.append((wris_names, st, dist, cache_parts, target_chunks))

    chunks_total = sum(len(tc) for _, _, _, _, tc in plan)
    chunks_cached = 0
    chunks_fetched = 0
    completed = 0
    total_rows = 0
    frames: list[pd.DataFrame] = []
    incomplete_periods: list[str] = []

    with ProgressBar(total=chunks_total, label="reservoir", enabled=show_progress) as bar:
        for wris_names, st, dist, cache_parts, target_chunks in plan:
            for period, c_start, c_end in target_chunks:
                req_start = max(start_ts, c_start)
                req_end = min(end_ts, c_end)
                if (
                    not refresh
                    and chunk_cache is not None
                    and chunk_cache.has_for_window(
                        "reservoir",
                        cache_parts,
                        period,
                        req_start,
                        req_end,
                        allow_stale=offline,
                    )
                ):
                    cached_df = chunk_cache.read_reconciled_period(
                        "reservoir", cache_parts, period, "date"
                    )
                    chunk_df = (
                        cached_df if cached_df is not None else adapter.empty_frame()
                    )
                    if offline:
                        backing = chunk_cache.effective_chunk_period(
                            "reservoir", cache_parts, period
                        )
                        if chunk_cache.is_incomplete_period(
                            "reservoir", cache_parts, backing, window_end=req_end
                        ):
                            incomplete_periods.append(f"{agency} {period}")
                    chunks_cached += 1
                else:
                    if offline:
                        raise DataNotAvailableError(
                            f"Offline mode: cached chunk missing for agency={agency!r}, period={period}."
                        )

                    def _fetch_agency_once(
                        c_start: pd.Timestamp = c_start,
                        c_end: pd.Timestamp = c_end,
                        wris_names: Sequence[str] | None = wris_names,
                        st: str | None = st,
                        dist: str | None = dist,
                    ) -> tuple[pd.DataFrame, bool]:
                        records = _fetch_wris_resdnlddata(
                            client_scope.get(),
                            agency=agency,
                            start_str=c_start.strftime("%Y-%m-%d"),
                            end_str=c_end.strftime("%Y-%m-%d"),
                            wris_names=wris_names,
                            state=st,
                            district=dist,
                        )
                        return (
                            adapter.normalize_wris_records(
                                records,
                                registry=registry,
                                agency=agency,
                                start=c_start,
                                end=c_end,
                            ),
                            False,
                        )

                    if chunk_cache is not None:
                        chunk_df, _ = commit_refreshed_chunk(
                            chunk_cache,
                            "reservoir",
                            cache_parts,
                            period,
                            date_col="date",
                            key_cols=list(_RESERVOIR_DEDUP_KEYS),
                            fetch_once=_fetch_agency_once,
                            write_fn=lambda df, _p, cp=cache_parts, per=period: chunk_cache.write(
                                "reservoir", cp, per, df
                            ),
                            refresh=refresh,
                            sleep_fn=getattr(client_scope.get(), "_sleep", None),
                            retry_delay=RETRY_DELAYS[0],
                            label=f"{agency} {period}",
                            warning_stacklevel=3,
                            window_start=req_start,
                            window_end=req_end,
                        )
                    else:
                        chunk_df, _ = _fetch_agency_once()
                    chunks_fetched += 1

                if not chunk_df.empty:
                    frames.append(chunk_df)
                    total_rows += len(chunk_df)
                completed += 1
                bar.update(completed, detail=f"{agency} {period}", rows=total_rows)

    if offline:
        warn_offline_incomplete_periods(
            incomplete_periods,
            dataset_label="reservoir",
            stacklevel=3,
        )

    combined = _stitch_frames(frames)
    if combined.empty:
        return adapter.empty_frame(), chunks_cached, chunks_fetched

    if basins is not None:
        target_basins = {b.strip().lower() for b in basins}
        combined = combined.loc[
            combined["basin"].fillna("").astype(str).str.strip().str.lower().isin(target_basins)
        ].reset_index(drop=True)
    if sub_basins is not None:
        target_sub_basins = {sb.strip().lower() for sb in sub_basins}
        combined = combined.loc[
            combined["sub_basin"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.lower()
            .isin(target_sub_basins)
        ].reset_index(drop=True)

    if combined.empty:
        return adapter.empty_frame(), chunks_cached, chunks_fetched

    if freq_norm == "daily":
        result = clip_date_range(combined, "date", start_ts, end_ts).reset_index(drop=True)
    else:
        weekly = _harmonize_wris_to_weekly(combined)
        result = clip_date_range(weekly, "date", start_ts, end_ts).reset_index(drop=True)

    return result, chunks_cached, chunks_fetched


def fetch_reservoir(
    name: str | Iterable[str] | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    freq: str = "weekly",
    source: str = "auto",
    agency: str = "CWC",
    cache: bool = True,
    cache_dir: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    bulletin_url: str | Path | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: WrisClient | None = None,
    registry: ReservoirRegistry | None = None,
    bulletin_store: BulletinStore | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    freq_norm = _validate_freq(freq)
    source_norm = _validate_source(source)
    agency_clean = _validate_agency(agency)
    out_path = _validate_out_path(out)
    validated_near = validate_near(near) if near is not None else None
    validated_bbox = validate_bbox(bbox) if bbox is not None else None

    names = normalize_str_or_iterable(name, "name")
    states = normalize_str_or_iterable(state, "state")
    districts = normalize_str_or_iterable(district, "district")
    basins = normalize_str_or_iterable(basin, "basin")
    sub_basins = normalize_str_or_iterable(sub_basin, "sub_basin")

    is_cwc = agency_clean.upper() == "CWC"
    res_registry = registry if registry is not None else get_reservoir_registry()
    adapter = ReservoirAdapter()
    store_proxies = _build_proxy_dict(proxy)

    if start is None:
        if end is not None:
            raise ValueError("Provide start= when passing end=.")
        if not is_cwc:
            raise ValueError("Provide start= for non-CWC agencies.")
        if freq_norm == "daily" or source_norm == "wris":
            raise ValueError("Provide start= when using freq='daily' or source='wris'.")
        has_filters = any(
            item is not None
            for item in (
                names,
                states,
                districts,
                basins,
                sub_basins,
                validated_near,
                validated_bbox,
            )
        )
        target_records, distance_map = _resolve_cwc_targets(
            res_registry,
            names=names,
            states=states,
            districts=districts,
            basins=basins,
            sub_basins=sub_basins,
            near=validated_near,
            bbox=validated_bbox,
        )
        if has_filters and not target_records:
            raise DataNotAvailableError(
                "No CWC reservoirs match the requested filters."
            )
        target_ids = {rec.reservoir_id for rec in target_records}

        store = (
            bulletin_store
            if bulletin_store is not None
            else BulletinStore(cache_dir=cache_dir, bulletin_url=bulletin_url)
        )
        raw_bulletin = store.load(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=store_proxies,
        )
        normalized = adapter.normalize_bulletin_frame(raw_bulletin, registry=res_registry)
        if normalized.empty:
            result = adapter.empty_frame()
        else:
            max_date = normalized["date"].max()
            latest_df = normalized.loc[normalized["date"] == max_date].copy()
            if has_filters:
                latest_df = latest_df.loc[latest_df["reservoir_id"].isin(target_ids)]
            result = _stitch_frames([latest_df])
        result = _attach_reservoir_distance(result, distance_map)

        if out_path is not None:
            export(result, out_path)

        snap_date = str(result["date"].max().date()) if not result.empty else None
        result.attrs = {
            "dataset": "reservoir",
            "agency": "CWC",
            "freq": "weekly",
            "sources": _extract_sources(result),
            "start": snap_date,
            "end": snap_date,
            "reservoir_count": _count_reservoirs(result),
            "chunks_cached": 0,
            "chunks_fetched": 0,
        }
        return result

    start_ts, end_ts = _resolve_date_bounds(start, end)
    cfg = get_config()
    show_progress = cfg.progress if progress is None else bool(progress)
    chunk_cache = ChunkCache(cache_dir=cache_dir) if cache else None
    chunks_cached = 0
    chunks_fetched = 0

    if not is_cwc:
        if (
            validated_near is not None
            or validated_bbox is not None
            or basins is not None
            or sub_basins is not None
        ):
            warnings.warn(
                f"India-WRIS non-CWC reservoir records ({agency_clean}) typically lack "
                "coordinate and basin metadata; near/bbox/basin filters may return empty results.",
                UserWarning,
                stacklevel=2,
            )
        with _ClientScope(client, proxy) as client_scope:
            result, chunks_cached, chunks_fetched = _fetch_non_cwc_wris(
                agency=agency_clean,
                names=names,
                states=states,
                districts=districts,
                basins=basins,
                sub_basins=sub_basins,
                start_ts=start_ts,
                end_ts=end_ts,
                freq_norm=freq_norm,
                source_norm=source_norm,
                cache=cache,
                chunk_cache=chunk_cache,
                offline=offline,
                refresh=refresh,
                client_scope=client_scope,
                adapter=adapter,
                registry=res_registry,
                show_progress=show_progress,
            )
        if validated_near is not None or validated_bbox is not None:
            result = filter_spatial(result, near=validated_near, bbox=validated_bbox)
    else:
        has_filters = any(
            item is not None
            for item in (
                names,
                states,
                districts,
                basins,
                sub_basins,
                validated_near,
                validated_bbox,
            )
        )
        is_pan_india = not has_filters
        target_records, distance_map = _resolve_cwc_targets(
            res_registry,
            names=names,
            states=states,
            districts=districts,
            basins=basins,
            sub_basins=sub_basins,
            near=validated_near,
            bbox=validated_bbox,
        )
        if not target_records:
            raise DataNotAvailableError(
                "No CWC reservoirs match the requested filters."
            )
        target_ids = {rec.reservoir_id for rec in target_records}
        wris_targets = [rec for rec in target_records if rec.wris_name is not None]

        if freq_norm == "daily":
            if source_norm == "bulletin":
                raise ValueError(
                    "freq='daily' is not available from weekly CWC bulletins; "
                    "use source='auto' or source='wris', or set freq='weekly'."
                )
            if not wris_targets:
                raise DataNotAvailableError(
                    "Daily India-WRIS history is not available for the selected "
                    "reservoir(s) (they are only in CWC RSMS weekly bulletins). "
                    "Use freq='weekly'."
                )
            if start_ts > WRIS_ABSOLUTE_END:
                raise DataNotAvailableError(
                    f"CWC daily reservoir data on India-WRIS ends on "
                    f"{WRIS_ABSOLUTE_END.date()} "
                    f"(requested {start_ts.date()}..{end_ts.date()}). "
                    "Use freq='weekly' for continuous CWC storage, or "
                    "wris.reservoir_operations() for hourly/sub-daily operational data."
                )
            if end_ts < WRIS_EARLIEST_DATE:
                raise DataNotAvailableError(
                    f"No CWC reservoir data available before "
                    f"{WRIS_EARLIEST_DATE.date()} "
                    f"(requested {start_ts.date()}..{end_ts.date()})."
                )
        else:
            if source_norm == "wris" and start_ts > WRIS_ABSOLUTE_END:
                raise DataNotAvailableError(
                    f"India-WRIS CWC reservoir data ends on "
                    f"{WRIS_ABSOLUTE_END.date()} "
                    f"(requested {start_ts.date()}..{end_ts.date()}). "
                    "Use source='auto' or source='bulletin'."
                )
            if source_norm == "bulletin" and end_ts < BULLETIN_START:
                raise DataNotAvailableError(
                    f"CWC weekly bulletin data starts on {BULLETIN_START.date()} "
                    f"(requested {start_ts.date()}..{end_ts.date()}). "
                    "Use source='auto' or source='wris'."
                )
            if end_ts < WRIS_EARLIEST_DATE:
                raise DataNotAvailableError(
                    f"No CWC reservoir data available before "
                    f"{WRIS_EARLIEST_DATE.date()} "
                    f"(requested {start_ts.date()}..{end_ts.date()})."
                )

        run_wris = (
            source_norm in ("auto", "wris")
            and start_ts <= WRIS_ABSOLUTE_END
            and len(wris_targets) > 0
        )
        run_bulletin = (
            freq_norm != "daily"
            and source_norm in ("auto", "bulletin")
            and end_ts >= BULLETIN_START
        )

        wris_daily_frames: list[pd.DataFrame] = []
        if run_wris:
            wris_end = min(end_ts, WRIS_ABSOLUTE_END)
            use_per_dam = (
                names is not None
                and len(wris_targets) <= _INDIVIDUAL_RESERVOIR_THRESHOLD
            )
            with _ClientScope(client, proxy) as client_scope:
                wris_daily_frames, chunks_cached, chunks_fetched = _fetch_cwc_wris_chunks(
                    wris_targets=wris_targets,
                    target_ids=target_ids,
                    is_pan_india=is_pan_india,
                    use_per_dam=use_per_dam,
                    start_ts=start_ts,
                    wris_end=wris_end,
                    cache=cache,
                    chunk_cache=chunk_cache,
                    offline=offline,
                    refresh=refresh,
                    client_scope=client_scope,
                    adapter=adapter,
                    registry=res_registry,
                    show_progress=show_progress,
                )

        bulletin_df = adapter.empty_frame()
        bulletin_max_date: pd.Timestamp | None = None
        if run_bulletin:
            store = (
                bulletin_store
                if bulletin_store is not None
                else BulletinStore(cache_dir=cache_dir, bulletin_url=bulletin_url)
            )
            raw_bulletin = store.load(
                cache=cache,
                offline=offline,
                refresh=refresh,
                proxies=store_proxies,
            )
            bulletin_max_date = _extract_bulletin_max_date(raw_bulletin)
            bulletin_df = adapter.normalize_bulletin_frame(
                raw_bulletin,
                registry=res_registry,
                start=start_ts,
                end=end_ts,
            )
            if not bulletin_df.empty and not is_pan_india:
                bulletin_df = bulletin_df.loc[
                    bulletin_df["reservoir_id"].isin(target_ids)
                ].reset_index(drop=True)

        if freq_norm == "daily":
            combined_daily = _stitch_frames(wris_daily_frames)
            daily_clip_end = min(end_ts, WRIS_ABSOLUTE_END)
            result = clip_date_range(
                combined_daily, "date", start_ts, daily_clip_end
            ).reset_index(drop=True)
            if result.empty:
                if start_ts >= WRIS_BLACKOUT_START and end_ts <= WRIS_BLACKOUT_END:
                    raise DataNotAvailableError(
                        "CWC daily reservoir data on India-WRIS has a known blackout "
                        "from 2024-05-27 to 2025-05-26. Use freq='weekly' (which bridges "
                        "this period via official CWC weekly bulletins) or "
                        "wris.reservoir_operations()."
                    )
                if not _has_wris_date_overlap(wris_targets, start_ts, end_ts):
                    raise DataNotAvailableError(
                        _build_daily_out_of_range_message(wris_targets, start_ts, end_ts)
                    )
            if start_ts <= WRIS_BLACKOUT_END and end_ts >= WRIS_BLACKOUT_START:
                warnings.warn(
                    f"CWC daily reservoir data on India-WRIS has a 2024-05..2025-05 blackout "
                    f"({WRIS_BLACKOUT_START.date()} to {WRIS_BLACKOUT_END.date()}); "
                    "use freq='weekly' for continuous coverage.",
                    UserWarning,
                    stacklevel=2,
                )
            if end_ts > WRIS_ABSOLUTE_END:
                warnings.warn(
                    f"CWC daily reservoir data on India-WRIS ends on "
                    f"{WRIS_ABSOLUTE_END.date()}; results are truncated from "
                    f"{end_ts.date()} to {WRIS_ABSOLUTE_END.date()}. "
                    "Use freq='weekly' for continuous CWC data or "
                    "wris.reservoir_operations() for live operational data.",
                    UserWarning,
                    stacklevel=2,
                )
        else:
            wris_weekly = _harmonize_wris_to_weekly(_stitch_frames(wris_daily_frames))
            stitched_weekly = _stitch_frames([wris_weekly, bulletin_df])
            result = clip_date_range(
                stitched_weekly, "date", start_ts, end_ts
            ).reset_index(drop=True)
            if result.empty:
                if bulletin_max_date is not None and start_ts > bulletin_max_date:
                    raise DataNotAvailableError(
                        f"No CWC reservoir data available for requested range "
                        f"{start_ts.date()}..{end_ts.date()} "
                        f"(latest available weekly bulletin is {bulletin_max_date.date()})."
                    )
                if bulletin_max_date is None and start_ts > WRIS_ABSOLUTE_END:
                    raise DataNotAvailableError(
                        f"No CWC reservoir data available for requested range "
                        f"{start_ts.date()}..{end_ts.date()} "
                        f"(India-WRIS data ends on {WRIS_ABSOLUTE_END.date()} "
                        "and weekly bulletin has no records)."
                    )
        result = _attach_reservoir_distance(result, distance_map)

    if out_path is not None:
        export(result, out_path)

    result.attrs = {
        "dataset": "reservoir",
        "agency": "CWC" if is_cwc else agency_clean,
        "freq": freq_norm,
        "sources": _extract_sources(result),
        "start": str(start_ts.date()),
        "end": str(end_ts.date()),
        "reservoir_count": _count_reservoirs(result),
        "chunks_cached": chunks_cached,
        "chunks_fetched": chunks_fetched,
    }
    return result


__all__ = [
    "BULLETIN_START",
    "WRIS_ABSOLUTE_END",
    "WRIS_BLACKOUT_END",
    "WRIS_BLACKOUT_START",
    "WRIS_EARLIEST_DATE",
    "fetch_reservoir",
]
