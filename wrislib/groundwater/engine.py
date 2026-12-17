from __future__ import annotations

import threading
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import get_config
from ..core.cache import ChunkCache, ist_today, validate_cache_flags
from ..core.client import ClientScope, WrisClient, build_proxy_dict
from ..core.dates import _resolve_date_bounds, is_date_only_input
from ..core.progress import ProgressBar
from ..core.spatial import validate_bbox, validate_geometry, validate_near
from ..core.transforms import _validate_out_path, export
from ..exceptions import DataNotAvailableError
from .adapter import (
    attach_catalog_metadata,
    empty_cache_frame,
    filter_cached_observations,
    normalize_station_records,
    validate_mode,
)
from .catalog import (
    GroundwaterCatalog,
    extract_station_codes,
    load_lookup_exceptions,
    resolve_api_station_code,
)

STATION_ENDPOINT: str = "/CommonDataSetMasterAPI/getCommonDataSetByStationCode"


def discover_groundwater_stations(
    *,
    station: str | Iterable[str] | pd.DataFrame | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
    search: str | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    catalog = GroundwaterCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
    return catalog.query(
        station=station,
        agency=agency,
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


def _resolve_targets(
    *,
    station: str | Iterable[str] | pd.DataFrame | None,
    near: tuple[float, float, float] | None,
    bbox: tuple[float, float, float, float] | None,
    geometry: Any,
    agency: str | Iterable[str] | None,
    normalized_mode: str,
    cache: bool,
    cache_dir: str | Path | None,
    catalog_url: str | Path | None,
    offline: bool,
    refresh: bool,
    proxy: str | None,
) -> tuple[list[str], pd.DataFrame | None]:
    proxies = build_proxy_dict(proxy)
    catalog = GroundwaterCatalog(cache_dir=cache_dir, catalog_url=catalog_url)

    if station is not None:
        station_codes = extract_station_codes(station)
        assert station_codes is not None
        has_extra_catalog_filter = (
            agency is not None or near is not None or bbox is not None or geometry is not None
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
            return station_codes, None

        if has_extra_catalog_filter:
            matched = catalog.query(
                df=full_catalog,
                station=station_codes,
                agency=agency,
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
            return ordered, matched

        matched_meta = catalog.query(
            df=full_catalog,
            station=station_codes,
            _normalized=True,
        )
        return station_codes, matched_meta

    matched = catalog.query(
        agency=agency,
        mode=normalized_mode,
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
    return station_codes, matched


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
        parts = ("station", code)
        if cache and chunk_cache is not None:
            missing_years: list[int] = []
            for year in years:
                if not refresh:
                    hit, cached_df = chunk_cache.read_fresh(
                        "groundwater", parts, year, allow_stale=offline
                    )
                    if hit:
                        if cached_df is not None and not cached_df.empty:
                            collected.append(cached_df)
                        continue
                if not offline:
                    missing_years.append(year)
            if missing_years:
                fetch_jobs.append((code, missing_years))
        else:
            fetch_jobs.append((code, list(years)))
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

    parts = ("station", code)
    slices: list[pd.DataFrame] = []
    for year in missing_years:
        if normalized.empty:
            year_df = empty_cache_frame()
        else:
            year_mask = normalized["datetime"].dt.year == year
            year_df = normalized.loc[year_mask].reset_index(drop=True)
            if year_df.empty:
                year_df = empty_cache_frame()
        chunk_cache.write("groundwater", parts, year, year_df)
        if not year_df.empty:
            slices.append(year_df)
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

        with ClientScope(client, proxy) as client_scope:
            base_client = client_scope.get()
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

            can_clone = isinstance(base_client, WrisClient) and base_client._owns_session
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

    filtered = filter_cached_observations(
        pd.concat(non_empty, ignore_index=True),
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
    result.attrs = {
        "dataset": "groundwater",
        "source": "indiawris.gov.in",
        "start": str(start_ts.date()),
        "end": str(end_ts.date()),
        "stations_requested": len(station_codes),
        "stations_fetched": fetch_jobs_count,
        "stations_cached": len(station_codes) - fetch_jobs_count,
    }
    if out_path is not None:
        export(result, out_path)
    return result


def fetch_groundwater(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
    include_elevation: bool = False,
    max_workers: int | None = None,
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

    if station is None and near is None and bbox is None and geometry is None:
        raise ValueError(
            "Specify at least one selector: station, near, bbox, or geometry."
        )
    validated_near = validate_near(near) if near is not None else None
    validated_bbox = validate_bbox(bbox) if bbox is not None else None
    validated_geom = validate_geometry(geometry) if geometry is not None else None

    cfg = get_config()
    workers_requested = int(max_workers) if max_workers is not None else cfg.max_workers
    if workers_requested < 1:
        raise ValueError("max_workers must be at least 1")

    start_ts, end_ts = _resolve_date_bounds(start, end)
    end_inclusive_day = is_date_only_input(end)
    station_codes, catalog_df = _resolve_targets(
        station=station,
        near=validated_near,
        bbox=validated_bbox,
        geometry=validated_geom,
        agency=agency,
        normalized_mode=normalized_mode,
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
        station_codes=station_codes,
        fetch_jobs_count=len(fetch_jobs),
        start_ts=start_ts,
        end_ts=end_ts,
        end_inclusive_day=end_inclusive_day,
        normalized_mode=normalized_mode,
        include_elevation=include_elevation,
        out_path=out_path,
    )
