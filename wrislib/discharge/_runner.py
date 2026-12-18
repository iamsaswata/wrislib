from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import resolve_proxy
from ..core.cache import ChunkCache
from ..core.client import WrisClient
from ..core.progress import ProgressBar
from ..core.transforms import export
from ..exceptions import ApiError, DataNotAvailableError, GeoBlockError
from ..groundwater.catalog import attach_boundary_columns
from ..groundwater.engine import (
    STATION_ENDPOINT,
    _cached_frame_matches_station,
    _fetch_span_bounds,
    _format_missing_years,
    _station_cache_key,
)
from .adapter import (
    attach_catalog_metadata,
    empty_cache_frame,
    filter_cached_observations,
    normalize_nwdp_records,
    normalize_wris_records,
)
from .catalog import resolve_wris_discharge_code
from .nwdp import NwdpClient


def build_routing_map(catalog_df: pd.DataFrame | None) -> dict[str, dict[str, Any]]:
    routing: dict[str, dict[str, Any]] = {}
    if catalog_df is None or catalog_df.empty or "station_code" not in catalog_df.columns:
        return routing
    for row in catalog_df.to_dict("records"):
        raw_code = row.get("station_code")
        if raw_code is None or pd.isna(raw_code):
            continue
        code = str(raw_code).strip()
        if code and code not in routing:
            routing[code] = row
    return routing


def _raise_offline_missing(fetch_jobs: list[tuple[str, list[int]]]) -> None:
    missing_chunks = sum(len(yrs) for _, yrs in fetch_jobs)
    missing_stations = len(fetch_jobs)
    examples = [f"{code}: {_format_missing_years(yrs)}" for code, yrs in fetch_jobs[:3]]
    suffix = f", +{missing_stations - 3} more" if missing_stations > 3 else ""
    raise DataNotAvailableError(
        f"Offline mode: missing {missing_chunks} cached river_discharge chunk(s) "
        f"across {missing_stations} station(s) ({'; '.join(examples)}{suffix}). "
        "Run with offline=False to download the missing data first."
    )


def plan_station_fetches(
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
                        "river_discharge", parts, year, allow_stale=offline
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


def _state_hints_from_route(route: dict[str, Any]) -> tuple[str, ...]:
    hints: list[str] = []
    for candidate in (route.get("nwdp_state_hint"), route.get("state")):
        if candidate and str(candidate).strip():
            cleaned = str(candidate).strip()
            if cleaned not in hints:
                hints.append(cleaned)
    return tuple(hints)


def _fetch_single_station(
    *,
    code: str,
    missing_years: list[int],
    route: dict[str, Any] | None,
    get_nwdp: Callable[[], Any],
    get_wris: Callable[[], Any],
    allow_wris_fallback: bool,
    cache: bool,
    chunk_cache: ChunkCache | None,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    refresh: bool,
    exceptions: dict[str, str],
) -> list[pd.DataFrame]:
    fetch_start, fetch_end = _fetch_span_bounds(
        missing_years, cache=cache, start_ts=start_ts, end_ts=end_ts
    )
    min_yr, max_yr = min(missing_years), max(missing_years)
    nwdp_pkg = route.get("nwdp_package") if route else None
    nwdp_stn = route.get("nwdp_station") if route else None
    nwdp_field = route.get("nwdp_filter_field") if route else None
    wris_code = route.get("wris_station_code") if route else None
    fallback_mode = route.get("mode") if route else None

    def _wris_bounds(target_years: list[int]) -> tuple[str, str]:
        if cache:
            return _fetch_span_bounds(
                target_years, cache=True, start_ts=start_ts, end_ts=end_ts
            )
        lo = max(start_ts.date(), date(min(target_years), 1, 1))
        hi = min(end_ts.date(), date(max(target_years), 12, 31))
        return lo.isoformat(), hi.isoformat()

    def _fetch_wris(raw_code: str, target_years: list[int]) -> pd.DataFrame:
        w_start, w_end = _wris_bounds(target_years)
        api_code = resolve_wris_discharge_code(raw_code, exceptions)
        rows = get_wris().post_master(
            STATION_ENDPOINT,
            {
                "station_code": api_code,
                "starttime": w_start,
                "endtime": w_end,
                "dataset": "DISCHARG",
            },
        )
        return normalize_wris_records(
            rows,
            code,
            fallback_mode=fallback_mode,
            start=pd.Timestamp(w_start),
            end=pd.Timestamp(w_end),
            end_inclusive_day=True,
            filter_mode="all",
        )

    skipped_cache_years: set[int] = set()
    if nwdp_pkg and nwdp_stn and nwdp_field:
        assert route is not None
        try:
            nwdp = get_nwdp()
            resources = nwdp.select_resources(
                nwdp_pkg,
                start_year=min_yr,
                end_year=max_yr,
                state_hints=_state_hints_from_route(route),
                cache=cache,
                refresh=refresh,
                offline=False,
            )
            all_records: list[dict[str, Any]] = []
            for res in resources:
                all_records.extend(
                    nwdp.fetch_station_records(
                        res, filter_field=nwdp_field, filter_value=nwdp_stn
                    )
                )
            normalized = normalize_nwdp_records(
                all_records,
                code,
                mode=fallback_mode or "Manual",
                start=pd.Timestamp(fetch_start),
                end=pd.Timestamp(fetch_end),
                end_inclusive_day=True,
                filter_mode="all",
            )
        except ApiError:
            if not wris_code:
                raise
            normalized = _fetch_wris(wris_code, missing_years)
        else:
            nwdp_years = (
                {int(yr) for yr in normalized["datetime"].dt.year.unique()}
                if not normalized.empty
                else set()
            )
            nwdp_missing_years = [yr for yr in missing_years if yr not in nwdp_years]
            if nwdp_missing_years and wris_code and allow_wris_fallback:
                try:
                    wris_df = _fetch_wris(wris_code, nwdp_missing_years)
                except GeoBlockError:
                    skipped_cache_years.update(nwdp_missing_years)
                else:
                    if not wris_df.empty:
                        wanted = set(nwdp_missing_years)
                        wris_df = wris_df.loc[wris_df["datetime"].dt.year.isin(wanted)]
                    if not wris_df.empty:
                        normalized = (
                            wris_df
                            if normalized.empty
                            else pd.concat([normalized, wris_df], ignore_index=True)
                        )
    else:
        if code.upper().startswith("NWDP-") and not wris_code:
            raise DataNotAvailableError(
                f"NWDP station {code!r} is missing from the discharge catalog "
                "and cannot be queried on WRIS."
            )
        normalized = _fetch_wris(wris_code or code, missing_years)

    if not cache or chunk_cache is None:
        return [normalized] if not normalized.empty else []

    parts = ("station", _station_cache_key(code))
    slices: list[pd.DataFrame] = []
    period_frames: list[tuple[int, pd.DataFrame]] = []
    empty_frame = empty_cache_frame()
    grouped = (
        {
            int(yr): grp.reset_index(drop=True)
            for yr, grp in normalized.groupby(normalized["datetime"].dt.year, sort=False)
        }
        if not normalized.empty
        else {}
    )
    for year in missing_years:
        year_df = grouped.get(year)
        if year_df is not None and not year_df.empty:
            period_frames.append((year, year_df))
            slices.append(year_df)
        elif year not in skipped_cache_years:
            period_frames.append((year, empty_frame))
    if period_frames:
        chunk_cache.write_many(
            "river_discharge",
            parts,
            period_frames,
            write_empty_files=False,
            prune_months=False,
        )
    return slices


def execute_fetch_jobs(
    fetch_jobs: list[tuple[str, list[int]]],
    *,
    collected: list[pd.DataFrame],
    total_stations: int,
    workers_requested: int,
    routing_by_code: dict[str, dict[str, Any]],
    client: WrisClient | None,
    nwdp_client: NwdpClient | None,
    proxy: str | None,
    cache: bool,
    cache_dir: str | Path | None,
    chunk_cache: ChunkCache | None,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    refresh: bool,
    exceptions: dict[str, str],
    show_progress: bool,
) -> None:
    completed_count = total_stations - len(fetch_jobs)
    total_rows = sum(len(frame) for frame in collected)
    with ProgressBar(
        total=total_stations,
        label="discharge",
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
        can_clone_nwdp = nwdp_client is None or (
            isinstance(nwdp_client, NwdpClient) and nwdp_client._owns_session
        )
        can_clone_wris = client is None or (
            isinstance(client, WrisClient) and client._owns_session
        )
        if not can_clone_nwdp or not can_clone_wris:
            effective_workers = 1

        created_nwdp: list[NwdpClient] = []
        created_wris: list[WrisClient] = []
        clients_lock = threading.Lock()
        thread_local = threading.local()

        def _get_nwdp() -> Any:
            if effective_workers == 1:
                if nwdp_client is not None:
                    return nwdp_client
                if not created_nwdp:
                    created_nwdp.append(NwdpClient(proxy=proxy, cache_dir=cache_dir))
                return created_nwdp[0]
            worker = getattr(thread_local, "nwdp", None)
            if worker is None:
                worker = (
                    nwdp_client.clone()
                    if nwdp_client is not None
                    else NwdpClient(proxy=proxy, cache_dir=cache_dir)
                )
                thread_local.nwdp = worker
                with clients_lock:
                    created_nwdp.append(worker)
            return worker

        def _get_wris() -> Any:
            if effective_workers == 1:
                if client is not None:
                    return client
                if not created_wris:
                    created_wris.append(WrisClient(proxy=proxy))
                return created_wris[0]
            worker = getattr(thread_local, "wris", None)
            if worker is None:
                worker = client.clone() if client is not None else WrisClient(proxy=proxy)
                thread_local.wris = worker
                with clients_lock:
                    created_wris.append(worker)
            return worker

        allow_wris_fallback = (resolve_proxy(proxy) is not None) or (client is not None)
        cache_ctx = (
            chunk_cache.batch() if (cache and chunk_cache is not None) else nullcontext()
        )
        try:
            refresh_failed_pkgs: set[str] = set()
            prefreshed_packages = False
            if refresh:
                distinct_pkgs = sorted(
                    {
                        str(route["nwdp_package"])
                        for code, _ in fetch_jobs
                        for route in (routing_by_code.get(code),)
                        if route and route.get("nwdp_package")
                    }
                )
                if distinct_pkgs:
                    prefresh_client = nwdp_client if nwdp_client is not None else _get_nwdp()
                    if hasattr(prefresh_client, "get_package_resources"):
                        prefreshed_packages = True
                        for pkg in distinct_pkgs:
                            try:
                                prefresh_client.get_package_resources(
                                    pkg, cache=cache, refresh=True, offline=False
                                )
                            except ApiError:
                                refresh_failed_pkgs.add(pkg)

            def _run_job(job: tuple[str, list[int]]) -> tuple[str, list[pd.DataFrame]]:
                code, missing_years = job
                route = routing_by_code.get(code)
                pkg = route.get("nwdp_package") if route else None
                station_refresh = (
                    (pkg in refresh_failed_pkgs) if prefreshed_packages else refresh
                )
                frames = _fetch_single_station(
                    code=code,
                    missing_years=missing_years,
                    route=route,
                    get_nwdp=_get_nwdp,
                    get_wris=_get_wris,
                    allow_wris_fallback=allow_wris_fallback,
                    cache=cache,
                    chunk_cache=chunk_cache,
                    start_ts=start_ts,
                    end_ts=end_ts,
                    refresh=station_refresh,
                    exceptions=exceptions,
                )
                return code, frames

            with cache_ctx:
                if effective_workers == 1:
                    for job in fetch_jobs:
                        code, frames = _run_job(job)
                        collected.extend(frames)
                        completed_count += 1
                        total_rows += sum(len(frame) for frame in frames)
                        pbar.update(completed_count, detail=code, rows=total_rows)
                    return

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
            for item in created_nwdp:
                item.close()
            for item in created_wris:
                item.close()


def assemble_discharge_result(
    collected: list[pd.DataFrame],
    *,
    catalog_df: pd.DataFrame | None,
    boundary_cols: list[str],
    boundary_version: str | None,
    station_codes: list[str],
    fetch_jobs_count: int,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    end_inclusive_day: bool | None,
    normalized_mode: str,
    out_path: Path | None,
) -> pd.DataFrame:
    non_empty = [frame for frame in collected if not frame.empty]
    if not non_empty:
        raise DataNotAvailableError(
            f"No discharge observations found for the requested stations and date range "
            f"{start_ts.date()} to {end_ts.date()}."
        )
    combined = pd.concat(non_empty, ignore_index=True)
    filtered = filter_cached_observations(
        combined,
        start=start_ts,
        end=end_ts,
        end_inclusive_day=end_inclusive_day,
        mode=normalized_mode,
    )
    if filtered.empty:
        raise DataNotAvailableError(
            f"No discharge observations found for the requested stations and date range "
            f"{start_ts.date()} to {end_ts.date()}."
        )

    result = attach_catalog_metadata(filtered, catalog_df)
    result = attach_boundary_columns(result, catalog_df, boundary_cols)
    sources = sorted({str(s) for s in result["source"].dropna().unique() if str(s).strip()})
    attrs: dict[str, Any] = {
        "dataset": "river_discharge",
        "sources": sources,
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
