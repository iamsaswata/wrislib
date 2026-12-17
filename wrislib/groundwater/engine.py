from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import get_config, validate_boundary_version, validate_max_workers
from ..core.boundaries import BoundaryPlugin
from ..core.cache import ChunkCache, _slugify, ist_today, validate_cache_flags
from ..core.client import BaseHttpClient, ClientScope, WrisClient, build_proxy_dict
from ..core.dates import _resolve_date_bounds, is_date_only_input
from ..core.progress import ProgressBar
from ..core.spatial import validate_bbox, validate_geometry, validate_near
from ..core.transforms import _validate_out_path, export
from ..exceptions import DataNotAvailableError
from .adapter import (
    attach_catalog_metadata,
    backfill_missing_mode,
    empty_cache_frame,
    filter_cached_observations,
    normalize_station_records,
    validate_mode,
)
from .catalog import (
    GroundwaterCatalog,
    attach_boundary_columns,
    extract_station_codes,
    load_lookup_exceptions,
    normalize_agency_filter,
    resolve_api_station_code,
)

STATION_ENDPOINT: str = "/CommonDataSetMasterAPI/getCommonDataSetByStationCode"


def _query_boundary_stations(
    *,
    state: str | Iterable[str] | None,
    district: str | Iterable[str] | None,
    basin: str | Iterable[str] | None,
    sub_basin: str | Iterable[str] | None,
    boundary: str | None,
    boundary_url: str | Path | None,
    cache: bool,
    cache_dir: str | Path | None,
    offline: bool,
    refresh: bool,
    proxy: str | None,
) -> tuple[pd.DataFrame | None, list[str], str | None]:
    if not any(p is not None for p in (state, district, basin, sub_basin)):
        return None, [], None
    plugin = BoundaryPlugin(
        version=boundary,
        base_url=boundary_url,
        cache_dir=cache_dir,
    )
    boundary_df, boundary_cols = plugin.query_stations(
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        cache=cache,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
    )
    return boundary_df, boundary_cols, plugin.version


def discover_groundwater_stations(
    *,
    station: str | Iterable[str] | pd.DataFrame | None = None,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
    search: str | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    if boundary is not None:
        validate_boundary_version(boundary)
    requested_codes = extract_station_codes(station)
    normalized_agency = normalize_agency_filter(agency)
    catalog = GroundwaterCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
    boundary_df, boundary_cols, _ = _query_boundary_stations(
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        boundary=boundary,
        boundary_url=boundary_url,
        cache=cache,
        cache_dir=cache_dir,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
    )
    if boundary_df is None:
        return catalog.query(
            station=requested_codes,
            agency=normalized_agency,
            mode=mode,
            search=search,
            near=near,
            bbox=bbox,
            geometry=geometry,
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=build_proxy_dict(proxy),
        )

    boundary_codes = boundary_df["station_code"].tolist()
    if requested_codes is not None:
        boundary_set = set(boundary_codes)
        effective_codes = [code for code in requested_codes if code in boundary_set]
    else:
        effective_codes = boundary_codes

    if not effective_codes:
        empty = catalog.query(
            df=catalog.empty_frame(),
            agency=normalized_agency,
            mode=mode,
            search=search,
            near=near,
            bbox=bbox,
            geometry=geometry,
            _normalized=True,
        )
        return attach_boundary_columns(empty, boundary_df, boundary_cols)

    matched = catalog.query(
        station=effective_codes,
        agency=normalized_agency,
        mode=mode,
        search=search,
        near=near,
        bbox=bbox,
        geometry=geometry,
        cache=cache,
        offline=offline,
        refresh=refresh,
        proxies=build_proxy_dict(proxy),
    )
    return attach_boundary_columns(matched, boundary_df, boundary_cols)


def _fetch_span_bounds(
    missing_years: list[int],
    *,
    cache: bool,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> tuple[str, str]:
    if not cache:
        return start_ts.date().isoformat(), end_ts.date().isoformat()
    min_year = min(missing_years)
    max_year = max(missing_years)
    span_start = date(min_year, 1, 1)
    span_end = date(max_year, 12, 31)
    today = ist_today()
    if max_year == today.year and today >= span_start:
        span_end = min(span_end, today)
    return span_start.isoformat(), span_end.isoformat()


def _station_cache_key(station_code: str) -> str:
    digest = hashlib.sha256(station_code.encode("utf-8")).hexdigest()[:12]
    return f"{_slugify(station_code)}_{digest}"


def _cached_frame_matches_station(frame: pd.DataFrame, code: str) -> bool:
    if "station_code" not in frame.columns:
        return False
    codes = frame["station_code"]
    return bool(codes.notna().all() and codes.eq(code).all())


def _resolve_targets(
    *,
    requested_codes: list[str] | None,
    state: str | Iterable[str] | None,
    district: str | Iterable[str] | None,
    basin: str | Iterable[str] | None,
    sub_basin: str | Iterable[str] | None,
    near: tuple[float, float, float] | None,
    bbox: tuple[float, float, float, float] | None,
    geometry: Any,
    agency: str | Iterable[str] | None,
    boundary: str | None,
    boundary_url: str | Path | None,
    cache: bool,
    cache_dir: str | Path | None,
    catalog_url: str | Path | None,
    offline: bool,
    refresh: bool,
    proxy: str | None,
) -> tuple[list[str], pd.DataFrame | None, pd.DataFrame | None, list[str], str | None]:
    proxies = build_proxy_dict(proxy)
    normalized_agency = normalize_agency_filter(agency)
    catalog = GroundwaterCatalog(cache_dir=cache_dir, catalog_url=catalog_url)

    boundary_df, boundary_cols, boundary_version = _query_boundary_stations(
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        boundary=boundary,
        boundary_url=boundary_url,
        cache=cache,
        cache_dir=cache_dir,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
    )
    boundary_codes: list[str] | None = None
    if boundary_df is not None:
        if boundary_df.empty:
            raise DataNotAvailableError(
                "No groundwater stations matched the requested filters."
            )
        boundary_codes = boundary_df["station_code"].tolist()

    if requested_codes is not None:
        station_codes = requested_codes
        if boundary_codes is not None:
            boundary_set = set(boundary_codes)
            station_codes = [code for code in station_codes if code in boundary_set]
            if not station_codes:
                raise DataNotAvailableError(
                    "No groundwater stations matched the requested filters."
                )
        has_extra_catalog_filter = (
            normalized_agency is not None
            or near is not None
            or bbox is not None
            or geometry is not None
        )
        try:
            full_catalog = catalog._load_frame(
                cache=cache,
                offline=offline,
                refresh=refresh,
                proxies=proxies,
            )
        except Exception:
            if has_extra_catalog_filter:
                raise
            return station_codes, None, boundary_df, boundary_cols, boundary_version

        if has_extra_catalog_filter:
            matched = catalog.query(
                df=full_catalog,
                station=station_codes,
                agency=normalized_agency,
                near=near,
                bbox=bbox,
                geometry=geometry,
                _normalized=True,
            )
            if matched.empty:
                raise DataNotAvailableError(
                    "No groundwater stations matched the requested filters."
                )
            matched_set = set(matched["station_code"].dropna().astype(str).str.strip())
            ordered = [code for code in station_codes if code in matched_set]
            return ordered, matched, boundary_df, boundary_cols, boundary_version

        matched_meta = catalog.query(
            df=full_catalog,
            station=station_codes,
            _normalized=True,
        )
        return station_codes, matched_meta, boundary_df, boundary_cols, boundary_version

    matched = catalog.query(
        station=boundary_codes,
        agency=normalized_agency,
        mode="all",
        near=near,
        bbox=bbox,
        geometry=geometry,
        cache=cache,
        offline=offline,
        refresh=refresh,
        proxies=proxies,
    )
    if matched.empty:
        raise DataNotAvailableError("No groundwater stations matched the requested filters.")
    station_codes = extract_station_codes(matched)
    assert station_codes is not None
    return station_codes, matched, boundary_df, boundary_cols, boundary_version


def _extract_fallback_modes(catalog_df: pd.DataFrame | None) -> dict[str, str | None]:
    fallback_modes: dict[str, str | None] = {}
    if catalog_df is None or catalog_df.empty or "mode" not in catalog_df.columns:
        return fallback_modes
    for row in catalog_df.to_dict("records"):
        raw_code = row.get("station_code")
        if raw_code is None or pd.isna(raw_code):
            continue
        code = str(raw_code).strip()
        if code and code not in fallback_modes:
            raw_mode = row.get("mode")
            fallback_modes[code] = (
                None if (raw_mode is None or pd.isna(raw_mode)) else str(raw_mode)
            )
    return fallback_modes


def _format_missing_years(years: list[int]) -> str:
    if len(years) <= 3:
        return ", ".join(str(y) for y in years)
    return f"{years[0]}-{years[-1]} ({len(years)} years)"


def _raise_offline_missing(fetch_jobs: list[tuple[str, list[int]]]) -> None:
    missing_chunks = sum(len(yrs) for _, yrs in fetch_jobs)
    missing_stations = len(fetch_jobs)
    examples = [f"{code}: {_format_missing_years(yrs)}" for code, yrs in fetch_jobs[:3]]
    suffix = f", +{missing_stations - 3} more" if missing_stations > 3 else ""
    raise DataNotAvailableError(
        f"Offline mode: missing {missing_chunks} cached groundwater chunk(s) "
        f"across {missing_stations} station(s) ({'; '.join(examples)}{suffix}). "
        "Run with offline=False to download the missing data first."
    )


def _plan_station_fetches(
    station_codes: list[str],
    years: list[int],
    *,
    cache: bool,
    chunk_cache: ChunkCache | None,
    offline: bool,
    refresh: bool,
) -> tuple[list[pd.DataFrame], list[tuple[str, list[int]]]]:
    collected: list[pd.DataFrame] = []
    fetch_jobs: list[tuple[str, list[int]]] = []
    for code in station_codes:
        parts = ("station", _station_cache_key(code))
        if cache and chunk_cache is not None:
            missing_years: list[int] = []
            for year in years:
                if not refresh:
                    hit, cached_df = chunk_cache.read_fresh(
                        "groundwater", parts, year, allow_stale=offline
                    )
                    if hit:
                        if cached_df is None or cached_df.empty:
                            continue
                        if _cached_frame_matches_station(cached_df, code):
                            collected.append(cached_df)
                            continue
                missing_years.append(year)
            if missing_years:
                fetch_jobs.append((code, missing_years))
        else:
            fetch_jobs.append((code, list(years)))
    if offline and fetch_jobs:
        _raise_offline_missing(fetch_jobs)
    return collected, fetch_jobs


def _fetch_single_station(
    client: Any,
    *,
    code: str,
    api_code: str,
    missing_years: list[int],
    cache: bool,
    chunk_cache: ChunkCache | None,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    fallback_mode: str | None,
) -> list[pd.DataFrame]:
    fetch_start, fetch_end = _fetch_span_bounds(
        missing_years,
        cache=cache,
        start_ts=start_ts,
        end_ts=end_ts,
    )
    rows = client.post_master(
        STATION_ENDPOINT,
        {
            "station_code": api_code,
            "starttime": fetch_start,
            "endtime": fetch_end,
            "dataset": "GWATERLVL",
        },
    )
    normalized = normalize_station_records(
        rows,
        code,
        start=pd.Timestamp(fetch_start),
        end=pd.Timestamp(fetch_end),
        end_inclusive_day=True,
        mode="all",
        include_elevation=True,
        fallback_mode=fallback_mode,
    )
    if not cache or chunk_cache is None:
        return [normalized] if not normalized.empty else []

    parts = ("station", _station_cache_key(code))
    slices: list[pd.DataFrame] = []
    period_frames: list[tuple[int, pd.DataFrame]] = []
    empty_frame = empty_cache_frame()
    if normalized.empty:
        for year in missing_years:
            period_frames.append((year, empty_frame))
    else:
        grouped = {
            int(yr): grp.reset_index(drop=True)
            for yr, grp in normalized.groupby(normalized["datetime"].dt.year, sort=False)
        }
        for year in missing_years:
            year_df = grouped.get(year)
            if year_df is None or year_df.empty:
                period_frames.append((year, empty_frame))
            else:
                period_frames.append((year, year_df))
                slices.append(year_df)
    chunk_cache.write_many(
        "groundwater",
        parts,
        period_frames,
        write_empty_files=False,
        prune_months=False,
    )
    return slices


def _execute_fetch_jobs(
    fetch_jobs: list[tuple[str, list[int]]],
    *,
    collected: list[pd.DataFrame],
    total_stations: int,
    workers_requested: int,
    client: WrisClient | None,
    proxy: str | None,
    cache: bool,
    chunk_cache: ChunkCache | None,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    fallback_modes: dict[str, str | None],
    exceptions: dict[str, str],
    show_progress: bool,
) -> None:
    completed_count = total_stations - len(fetch_jobs)
    total_rows = sum(len(frame) for frame in collected)

    with ProgressBar(
        total=total_stations,
        label="groundwater",
        enabled=show_progress and bool(fetch_jobs),
    ) as pbar:
        if not fetch_jobs:
            return
        pbar.update(
            completed_count,
            detail="cached" if completed_count else "",
            rows=total_rows,
        )
        effective_workers = min(workers_requested, len(fetch_jobs))

        cache_ctx = (
            chunk_cache.batch() if (cache and chunk_cache is not None) else nullcontext()
        )
        with ClientScope(client, proxy) as client_scope, cache_ctx:
            base_client = client_scope.get()
            can_clone = isinstance(base_client, WrisClient) and base_client._owns_session
            if isinstance(base_client, BaseHttpClient) and not can_clone:
                effective_workers = 1
            if effective_workers == 1:
                for code, missing_years in fetch_jobs:
                    api_code = resolve_api_station_code(code, exceptions)
                    frames = _fetch_single_station(
                        base_client,
                        code=code,
                        api_code=api_code,
                        missing_years=missing_years,
                        cache=cache,
                        chunk_cache=chunk_cache,
                        start_ts=start_ts,
                        end_ts=end_ts,
                        fallback_mode=fallback_modes.get(code),
                    )
                    collected.extend(frames)
                    completed_count += 1
                    total_rows += sum(len(frame) for frame in frames)
                    pbar.update(completed_count, detail=code, rows=total_rows)
                return

            thread_local = threading.local()
            clones_lock = threading.Lock()
            clones: list[WrisClient] = []

            def _worker_client() -> Any:
                if not can_clone:
                    return base_client
                worker = getattr(thread_local, "client", None)
                if worker is None:
                    worker = base_client.clone()
                    thread_local.client = worker
                    with clones_lock:
                        clones.append(worker)
                return worker

            def _run_job(job: tuple[str, list[int]]) -> tuple[str, list[pd.DataFrame]]:
                code, missing_years = job
                api_code = resolve_api_station_code(code, exceptions)
                frames = _fetch_single_station(
                    _worker_client(),
                    code=code,
                    api_code=api_code,
                    missing_years=missing_years,
                    cache=cache,
                    chunk_cache=chunk_cache,
                    start_ts=start_ts,
                    end_ts=end_ts,
                    fallback_mode=fallback_modes.get(code),
                )
                return code, frames

            try:
                with ThreadPoolExecutor(max_workers=effective_workers) as executor:
                    futures = [executor.submit(_run_job, job) for job in fetch_jobs]
                    try:
                        for future in as_completed(futures):
                            code, frames = future.result()
                            collected.extend(frames)
                            completed_count += 1
                            total_rows += sum(len(frame) for frame in frames)
                            pbar.update(completed_count, detail=code, rows=total_rows)
                    except BaseException:
                        for future in futures:
                            future.cancel()
                        raise
            finally:
                for cloned in clones:
                    cloned.close()


def _assemble_groundwater_result(
    collected: list[pd.DataFrame],
    *,
    catalog_df: pd.DataFrame | None,
    boundary_df: pd.DataFrame | None,
    boundary_cols: list[str],
    boundary_version: str | None,
    station_codes: list[str],
    fetch_jobs_count: int,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    end_inclusive_day: bool | None,
    normalized_mode: str,
    include_elevation: bool,
    out_path: Path | None,
) -> pd.DataFrame:
    non_empty = [frame for frame in collected if not frame.empty]
    if not non_empty:
        raise DataNotAvailableError(
            f"No groundwater observations found for the requested stations and date range "
            f"{start_ts.date()} to {end_ts.date()}."
        )

    combined = backfill_missing_mode(pd.concat(non_empty, ignore_index=True), catalog_df)
    filtered = filter_cached_observations(
        combined,
        start=start_ts,
        end=end_ts,
        end_inclusive_day=end_inclusive_day,
        mode=normalized_mode,
        include_elevation=include_elevation,
    )
    if filtered.empty:
        raise DataNotAvailableError(
            f"No groundwater observations found for the requested stations and date range "
            f"{start_ts.date()} to {end_ts.date()}."
        )

    result = attach_catalog_metadata(filtered, catalog_df)
    result = attach_boundary_columns(result, boundary_df, boundary_cols)
    attrs: dict[str, Any] = {
        "dataset": "groundwater",
        "source": "indiawris.gov.in",
        "start": str(start_ts.date()),
        "end": str(end_ts.date()),
        "stations_requested": len(station_codes),
        "stations_fetched": fetch_jobs_count,
        "stations_cached": len(station_codes) - fetch_jobs_count,
    }
    if boundary_version is not None:
        attrs["boundary_version"] = boundary_version
    result.attrs = attrs
    if out_path is not None:
        export(result, out_path)
    return result


def fetch_groundwater(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
    include_elevation: bool = False,
    max_workers: int | None = None,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: WrisClient | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    normalized_mode = validate_mode(mode)
    out_path = _validate_out_path(out)
    if boundary is not None:
        validate_boundary_version(boundary)

    if (
        station is None
        and state is None
        and district is None
        and basin is None
        and sub_basin is None
        and near is None
        and bbox is None
        and geometry is None
    ):
        raise ValueError(
            "Specify at least one selector: station, state, district, basin, "
            "sub_basin, near, bbox, or geometry."
        )
    requested_codes = extract_station_codes(station)
    normalized_agency = normalize_agency_filter(agency)
    validated_near = validate_near(near) if near is not None else None
    validated_bbox = validate_bbox(bbox) if bbox is not None else None
    validated_geom = validate_geometry(geometry) if geometry is not None else None

    cfg = get_config()
    workers_requested = (
        validate_max_workers(max_workers)
        if max_workers is not None
        else validate_max_workers(cfg.max_workers)
    )

    start_ts, end_ts = _resolve_date_bounds(start, end)
    end_inclusive_day = is_date_only_input(end)
    (
        station_codes,
        catalog_df,
        boundary_df,
        boundary_cols,
        boundary_version,
    ) = _resolve_targets(
        requested_codes=requested_codes,
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        near=validated_near,
        bbox=validated_bbox,
        geometry=validated_geom,
        agency=normalized_agency,
        boundary=boundary,
        boundary_url=boundary_url,
        cache=cache,
        cache_dir=cache_dir,
        catalog_url=catalog_url,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
    )

    years = list(range(start_ts.year, end_ts.year + 1))
    chunk_cache = ChunkCache(cache_dir) if cache else None
    collected, fetch_jobs = _plan_station_fetches(
        station_codes,
        years,
        cache=cache,
        chunk_cache=chunk_cache,
        offline=offline,
        refresh=refresh,
    )
    _execute_fetch_jobs(
        fetch_jobs,
        collected=collected,
        total_stations=len(station_codes),
        workers_requested=workers_requested,
        client=client,
        proxy=proxy,
        cache=cache,
        chunk_cache=chunk_cache,
        start_ts=start_ts,
        end_ts=end_ts,
        fallback_modes=_extract_fallback_modes(catalog_df),
        exceptions=load_lookup_exceptions(),
        show_progress=cfg.progress if progress is None else bool(progress),
    )
    return _assemble_groundwater_result(
        collected,
        catalog_df=catalog_df,
        boundary_df=boundary_df,
        boundary_cols=boundary_cols,
        boundary_version=boundary_version,
        station_codes=station_codes,
        fetch_jobs_count=len(fetch_jobs),
        start_ts=start_ts,
        end_ts=end_ts,
        end_inclusive_day=end_inclusive_day,
        normalized_mode=normalized_mode,
        include_elevation=include_elevation,
        out_path=out_path,
    )
