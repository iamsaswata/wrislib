from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import get_config, validate_boundary_version, validate_max_workers
from ..core.boundaries import (
    ADMIN_BOUNDARY_COLUMNS,
    BASIN_BOUNDARY_COLUMNS,
    BoundaryPlugin,
)
from ..core.cache import ChunkCache, validate_cache_flags
from ..core.client import WrisClient, build_proxy_dict
from ..core.dates import _resolve_date_bounds, is_date_only_input
from ..core.inputs import normalize_str_or_iterable
from ..core.spatial import validate_bbox, validate_geometry, validate_near
from ..core.transforms import _validate_out_path
from ..exceptions import DataNotAvailableError
from ..groundwater.catalog import extract_station_codes, normalize_agency_filter
from ._runner import (
    assemble_discharge_result,
    build_routing_map,
    execute_fetch_jobs,
    plan_station_fetches,
)
from .adapter import validate_mode
from .catalog import DischargeCatalog, load_discharge_lookup_exceptions
from .nwdp import NwdpClient

_DISCHARGE_LOCATION_LEVELS: tuple[str, ...] = (
    "state",
    "district",
    "basin",
    "sub_basin",
    "river",
)


def _resolve_boundary_filters(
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
) -> tuple[
    list[str] | None,
    list[tuple[str, str]] | None,
    list[str] | None,
    list[tuple[str, str]] | None,
    list[str],
    str | None,
]:
    state_items = normalize_str_or_iterable(state, "state")
    district_items = normalize_str_or_iterable(district, "district")
    basin_items = normalize_str_or_iterable(basin, "basin")
    sub_basin_items = normalize_str_or_iterable(sub_basin, "sub_basin")
    if (
        state_items is None
        and district_items is None
        and basin_items is None
        and sub_basin_items is None
    ):
        return None, None, None, None, [], None

    plugin = BoundaryPlugin(
        version=boundary,
        base_url=boundary_url,
        cache_dir=cache_dir,
    )
    opts = dict(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
    resolved_states = (
        [plugin.resolve_state(item, **opts) for item in state_items]
        if state_items is not None
        else None
    )
    resolved_districts = (
        [plugin.resolve_district(item, states=resolved_states, **opts) for item in district_items]
        if district_items is not None
        else None
    )
    resolved_basins = (
        [plugin.resolve_basin(item, **opts) for item in basin_items]
        if basin_items is not None
        else None
    )
    resolved_sub_basins = (
        [plugin.resolve_sub_basin(item, basins=resolved_basins, **opts) for item in sub_basin_items]
        if sub_basin_items is not None
        else None
    )

    boundary_cols: list[str] = []
    if state_items is not None or district_items is not None:
        boundary_cols.extend(ADMIN_BOUNDARY_COLUMNS)
    if basin_items is not None or sub_basin_items is not None:
        boundary_cols.extend(BASIN_BOUNDARY_COLUMNS)
    return (
        resolved_states,
        resolved_districts,
        resolved_basins,
        resolved_sub_basins,
        boundary_cols,
        plugin.version,
    )


def discover_discharge_stations(
    *,
    station: str | Iterable[str] | pd.DataFrame | None = None,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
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
    states, districts, basins, sub_basins, _, _ = _resolve_boundary_filters(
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
    catalog = DischargeCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
    return catalog.query(
        station=requested_codes,
        states=states,
        districts=districts,
        basins=basins,
        sub_basins=sub_basins,
        river=river,
        agency=normalized_agency,
        mode=mode,
        search=search,
        near=near,
        bbox=bbox,
        geometry=geometry,
        include_routing=False,
        cache=cache,
        offline=offline,
        refresh=refresh,
        proxies=build_proxy_dict(proxy),
    )


def discover_discharge_locations(
    level: str,
    *,
    state: str | None = None,
    basin: str | None = None,
    search: str | None = None,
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
    normalized_level = level.strip().lower() if isinstance(level, str) else ""
    if normalized_level not in _DISCHARGE_LOCATION_LEVELS:
        allowed = ", ".join(_DISCHARGE_LOCATION_LEVELS)
        raise ValueError(f"Invalid level {level!r}. Choose one of: {allowed}.")
    if normalized_level != "river":
        plugin = BoundaryPlugin(
            version=boundary,
            base_url=boundary_url,
            cache_dir=cache_dir,
        )
        return plugin.locations_frame(
            level=normalized_level,
            state=state,
            basin=basin,
            search=search,
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxy=proxy,
        )

    if state is not None and not isinstance(state, str):
        raise TypeError(f"Unsupported state type: {type(state).__name__}")
    if basin is not None and not isinstance(basin, str):
        raise TypeError(f"Unsupported basin type: {type(basin).__name__}")
    resolved_state = state
    resolved_basin = basin
    if state is not None or basin is not None:
        plugin = BoundaryPlugin(
            version=boundary,
            base_url=boundary_url,
            cache_dir=cache_dir,
        )
        opts = dict(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
        if state is not None:
            resolved_state = plugin.resolve_state(state, **opts)
        if basin is not None:
            resolved_basin = plugin.resolve_basin(basin, **opts)
    catalog = DischargeCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
    return catalog.locations_frame(
        level="river",
        state=resolved_state,
        basin=resolved_basin,
        search=search,
        cache=cache,
        offline=offline,
        refresh=refresh,
        proxies=build_proxy_dict(proxy),
    )


def _resolve_targets(
    *,
    requested_codes: list[str] | None,
    state: str | Iterable[str] | None,
    district: str | Iterable[str] | None,
    basin: str | Iterable[str] | None,
    sub_basin: str | Iterable[str] | None,
    river: str | Iterable[str] | None,
    near: tuple[float, float, float] | None,
    bbox: tuple[float, float, float, float] | None,
    geometry: Any,
    agency: list[str] | None,
    normalized_mode: str,
    boundary: str | None,
    boundary_url: str | Path | None,
    cache: bool,
    cache_dir: str | Path | None,
    catalog_url: str | Path | None,
    offline: bool,
    refresh: bool,
    proxy: str | None,
) -> tuple[list[str], pd.DataFrame | None, list[str], str | None]:
    proxies = build_proxy_dict(proxy)
    catalog = DischargeCatalog(cache_dir=cache_dir, catalog_url=catalog_url)
    states, districts, basins, sub_basins, boundary_cols, boundary_version = (
        _resolve_boundary_filters(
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
    )

    if requested_codes is not None:
        has_extra_filter = any(
            x is not None
            for x in (states, districts, basins, sub_basins, river, agency, near, bbox, geometry)
        )
        try:
            full_catalog = catalog._load_frame(
                cache=cache,
                offline=offline,
                refresh=refresh,
                proxies=proxies,
            )
        except Exception:
            if has_extra_filter or any(
                code.upper().startswith("NWDP-") for code in requested_codes
            ):
                raise
            return requested_codes, None, boundary_cols, boundary_version

        if has_extra_filter:
            matched = catalog.query(
                df=full_catalog,
                station=requested_codes,
                states=states,
                districts=districts,
                basins=basins,
                sub_basins=sub_basins,
                river=river,
                agency=agency,
                mode="all",
                near=near,
                bbox=bbox,
                geometry=geometry,
                include_routing=True,
                _normalized=True,
            )
            if matched.empty:
                raise DataNotAvailableError("No discharge stations matched the requested filters.")
            matched_set = set(matched["station_code"].dropna().astype(str).str.strip())
            ordered = [code for code in requested_codes if code in matched_set]
            return ordered, matched, boundary_cols, boundary_version

        matched_meta = catalog.query(
            df=full_catalog,
            station=requested_codes,
            include_routing=True,
            _normalized=True,
        )
        return requested_codes, matched_meta, boundary_cols, boundary_version

    matched = catalog.query(
        states=states,
        districts=districts,
        basins=basins,
        sub_basins=sub_basins,
        river=river,
        agency=agency,
        mode="all",
        near=near,
        bbox=bbox,
        geometry=geometry,
        include_routing=True,
        cache=cache,
        offline=offline,
        refresh=refresh,
        proxies=proxies,
    )
    if normalized_mode != "all" and not matched.empty:
        is_nwdp = matched["nwdp_package"].notna() & (
            matched["nwdp_package"].astype(str).str.strip() != ""
        )
        mode_ok = (
            matched["mode"].fillna("").astype(str).str.strip().str.lower()
            == normalized_mode
        )
        matched = matched.loc[~is_nwdp | mode_ok].reset_index(drop=True)
    if matched.empty:
        raise DataNotAvailableError("No discharge stations matched the requested filters.")
    station_codes = extract_station_codes(matched)
    assert station_codes is not None
    return station_codes, matched, boundary_cols, boundary_version


def fetch_discharge(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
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
    nwdp_client: NwdpClient | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    normalized_mode = validate_mode(mode)
    out_path = _validate_out_path(out)
    if boundary is not None:
        validate_boundary_version(boundary)
    if not any(
        x is not None
        for x in (station, state, district, basin, sub_basin, river, near, bbox, geometry)
    ):
        raise ValueError(
            "Specify at least one selector: station, state, district, basin, "
            "sub_basin, river, near, bbox, or geometry."
        )
    requested_codes = extract_station_codes(station)
    normalized_agency = normalize_agency_filter(agency)
    validated_near = validate_near(near) if near is not None else None
    validated_bbox = validate_bbox(bbox) if bbox is not None else None
    validated_geom = validate_geometry(geometry) if geometry is not None else None

    cfg = get_config()
    workers_requested = validate_max_workers(
        cfg.max_workers if max_workers is None else max_workers
    )
    start_ts, end_ts = _resolve_date_bounds(start, end)
    end_inclusive_day = is_date_only_input(end)

    station_codes, catalog_df, boundary_cols, boundary_version = _resolve_targets(
        requested_codes=requested_codes,
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        river=river,
        near=validated_near,
        bbox=validated_bbox,
        geometry=validated_geom,
        agency=normalized_agency,
        normalized_mode=normalized_mode,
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
    collected, fetch_jobs = plan_station_fetches(
        station_codes,
        years,
        cache=cache,
        chunk_cache=chunk_cache,
        offline=offline,
        refresh=refresh,
    )
    execute_fetch_jobs(
        fetch_jobs,
        collected=collected,
        total_stations=len(station_codes),
        workers_requested=workers_requested,
        routing_by_code=build_routing_map(catalog_df),
        client=client,
        nwdp_client=nwdp_client,
        proxy=proxy,
        cache=cache,
        cache_dir=cache_dir,
        chunk_cache=chunk_cache,
        start_ts=start_ts,
        end_ts=end_ts,
        refresh=refresh,
        exceptions=load_discharge_lookup_exceptions(),
        show_progress=cfg.progress if progress is None else bool(progress),
    )

    return assemble_discharge_result(
        collected,
        catalog_df=catalog_df,
        boundary_cols=boundary_cols,
        boundary_version=boundary_version,
        station_codes=station_codes,
        fetch_jobs_count=len(fetch_jobs),
        start_ts=start_ts,
        end_ts=end_ts,
        end_inclusive_day=end_inclusive_day,
        normalized_mode=normalized_mode,
        out_path=out_path,
    )
