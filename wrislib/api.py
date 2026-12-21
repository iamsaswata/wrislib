from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from ._api_dispatch import dispatch_locations, dispatch_stations
from .config import configure
from .core.agencies import get_agency_registry
from .core.cache import validate_cache_flags
from .core.client import WrisClient
from .core.datasets import get_dataset
from .core.spatial import filter_spatial
from .core.transforms import stations_from_dataframe
from .discharge.engine import fetch_discharge
from .discharge.nwdp import NwdpClient
from .groundwater.engine import fetch_groundwater
from .gwq.engine import fetch_gwq
from .gwq.parameters import fetch_parameters as fetch_gwq_parameters
from .reservoir.engine import fetch_reservoir
from .reservoir.operations import (
    FfsClient,
    fetch_reservoir_operations,
    get_ffs_registry,
)
from .reservoir.registry import get_reservoir_registry
from .swq.engine import fetch_swq
from .swq.parameters import fetch_parameters


def agencies(
    dataset: str,
    *,
    state: str | Iterable[str] | None = None,
    search: str | None = None,
) -> pd.DataFrame:
    return get_agency_registry().agencies_frame(
        dataset,
        state=state,
        search=search,
    )


def locations(
    dataset: str,
    level: str | None = None,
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
    if search is not None and not isinstance(search, str):
        raise TypeError(f"Unsupported search type: {type(search).__name__}")
    return dispatch_locations(
        dataset,
        level,
        state=state,
        basin=basin,
        search=search,
        boundary=boundary,
        boundary_url=boundary_url,
        cache=cache,
        cache_dir=cache_dir,
        catalog_url=catalog_url,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
    )


def reservoirs(
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    search: str | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    operations: bool = False,
) -> pd.DataFrame:
    if operations:
        if sub_basin is not None:
            raise ValueError(
                "sub_basin= is not supported when operations=True; use basin= or river= instead."
            )
        return get_ffs_registry().stations_frame(
            state=state,
            district=district,
            basin=basin,
            river=river,
            search=search,
            near=near,
            bbox=bbox,
            geometry=geometry,
        )
    if river is not None:
        raise ValueError("river= is only supported when operations=True.")
    return get_reservoir_registry().reservoirs_frame(
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        search=search,
        near=near,
        bbox=bbox,
        geometry=geometry,
    )


def stations(
    dataset: str = "groundwater",
    *,
    station: str | Iterable[str] | pd.DataFrame | None = None,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    search: str | None = None,
    agency: str | Iterable[str] | None = None,
    parameter: str | Iterable[str] | None = None,
    mode: str = "all",
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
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
    if search is not None and not isinstance(search, str):
        raise TypeError(f"Unsupported search type: {type(search).__name__}")
    return dispatch_stations(
        dataset,
        reservoirs_fn=reservoirs,
        station=station,
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        river=river,
        search=search,
        agency=agency,
        parameter=parameter,
        mode=mode,
        start=start,
        end=end,
        near=near,
        bbox=bbox,
        geometry=geometry,
        boundary=boundary,
        boundary_url=boundary_url,
        cache=cache,
        cache_dir=cache_dir,
        catalog_url=catalog_url,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
    )


stations.from_dataframe = stations_from_dataframe


def reservoir(
    name: str | Iterable[str] | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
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
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    return fetch_reservoir(
        name=name, state=state, district=district, basin=basin, sub_basin=sub_basin,
        near=near, bbox=bbox, geometry=geometry, start=start, end=end, freq=freq,
        source=source, agency=agency, cache=cache, cache_dir=cache_dir, offline=offline,
        refresh=refresh, proxy=proxy, bulletin_url=bulletin_url, progress=progress,
        out=out, client=client,
    )


def reservoir_operations(
    name: str | Iterable[str] | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    station_code: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    raw: bool = False,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: FfsClient | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    return fetch_reservoir_operations(
        name=name, state=state, district=district, basin=basin, river=river,
        station_code=station_code, near=near, bbox=bbox, geometry=geometry, start=start,
        end=end, raw=raw, cache=cache, cache_dir=cache_dir, offline=offline,
        refresh=refresh, proxy=proxy, progress=progress, out=out, client=client,
    )


def groundwater(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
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
    return fetch_groundwater(
        station=station, state=state, district=district, basin=basin, sub_basin=sub_basin,
        near=near, bbox=bbox, geometry=geometry, start=start, end=end, agency=agency,
        mode=mode, include_elevation=include_elevation, max_workers=max_workers,
        boundary=boundary, boundary_url=boundary_url, cache=cache, cache_dir=cache_dir,
        catalog_url=catalog_url, offline=offline, refresh=refresh, proxy=proxy,
        progress=progress, out=out, client=client,
    )


def discharge(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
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
    return fetch_discharge(
        station=station, state=state, district=district, basin=basin, sub_basin=sub_basin,
        river=river, near=near, bbox=bbox, geometry=geometry, start=start, end=end,
        agency=agency, mode=mode, max_workers=max_workers, boundary=boundary,
        boundary_url=boundary_url, cache=cache, cache_dir=cache_dir, catalog_url=catalog_url,
        offline=offline, refresh=refresh, proxy=proxy, progress=progress, out=out,
        client=client, nwdp_client=nwdp_client,
    )


def parameters(
    dataset: str = "swq",
    *,
    search: str | None = None,
    category: str | Iterable[str] | None = None,
    include_empty: bool | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    parameters_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
) -> pd.DataFrame:
    if not isinstance(dataset, str) or not dataset.strip():
        raise ValueError("Dataset name must be a non-empty string")
    try:
        spec = get_dataset(dataset)
    except ValueError:
        spec = None
    if spec is None or spec.name not in {"swq", "gwq"}:
        raise ValueError(
            "parameters() is only supported for water quality datasets "
            "('swq' / 'surface_water_quality' and 'gwq' / 'groundwater_quality'), "
            f"got {dataset!r}."
        )
    if include_empty is not None and not isinstance(include_empty, bool):
        raise TypeError(
            f"include_empty must be a bool, got {type(include_empty).__name__}"
        )
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    if spec.name == "gwq":
        return fetch_gwq_parameters(
            search=search, category=category,
            include_empty=False if include_empty is None else include_empty,
            cache=cache, cache_dir=cache_dir, parameters_url=parameters_url,
            offline=offline, refresh=refresh, proxy=proxy,
        )
    df = fetch_parameters(
        search=search, category=category, cache=cache, cache_dir=cache_dir,
        parameters_url=parameters_url, offline=offline, refresh=refresh, proxy=proxy,
    )
    if include_empty is False and not df.empty:
        return df.loc[df["n_rows"] > 0].reset_index(drop=True)
    return df


def swq(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    agency: str | Iterable[str] | None = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    near: tuple[float, float] | tuple[float, float, float] | None = None,
    radius_km: float | None = None,
    parameters: str | Iterable[str] | None = None,
    drop_empty: bool = True,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    out: str | Path | None = None,
    format: str | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    data_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    session: Any | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    return fetch_swq(
        station=station, state=state, district=district, basin=basin, sub_basin=sub_basin,
        agency=agency, start=start, end=end, bbox=bbox, geometry=geometry, near=near,
        radius_km=radius_km, parameters=parameters, drop_empty=drop_empty, boundary=boundary,
        boundary_url=boundary_url, out=out, format=format, cache=cache, cache_dir=cache_dir,
        data_url=data_url, offline=offline, refresh=refresh, proxy=proxy, session=session,
    )


def gwq(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    agency: str | Iterable[str] | None = None,
    search: str | None = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    near: tuple[float, float] | tuple[float, float, float] | None = None,
    radius_km: float | None = None,
    parameters: str | Iterable[str] | None = None,
    drop_empty: bool = True,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    out: str | Path | None = None,
    format: str | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    data_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    session: Any | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    return fetch_gwq(
        station=station, state=state, district=district, basin=basin, sub_basin=sub_basin,
        agency=agency, search=search, start=start, end=end, bbox=bbox, geometry=geometry,
        near=near, radius_km=radius_km, parameters=parameters, drop_empty=drop_empty,
        boundary=boundary, boundary_url=boundary_url, out=out, format=format, cache=cache,
        cache_dir=cache_dir, data_url=data_url, offline=offline, refresh=refresh,
        proxy=proxy, session=session,
    )


__all__ = [
    "agencies",
    "configure",
    "discharge",
    "filter_spatial",
    "groundwater",
    "gwq",
    "locations",
    "parameters",
    "reservoir",
    "reservoir_operations",
    "reservoirs",
    "stations",
    "stations_from_dataframe",
    "swq",
]
