from __future__ import annotations

import warnings
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .config import configure
from .core.agencies import get_agency_registry
from .core.boundaries import BoundaryPlugin
from .core.cache import validate_cache_flags
from .core.client import WrisClient
from .core.datasets import get_dataset
from .core.spatial import filter_spatial
from .core.transforms import stations_from_dataframe
from .exceptions import DataNotAvailableError
from .groundwater.engine import (
    discover_groundwater_stations,
    fetch_groundwater,
)
from .reservoir.engine import fetch_reservoir
from .reservoir.operations import (
    FfsClient,
    fetch_reservoir_operations,
    get_ffs_registry,
)
from .reservoir.registry import get_reservoir_registry


def _resolve_location_level(
    level: str | None,
    *,
    state: str | None,
    basin: str | None,
    basin_child: str,
) -> str:
    if level is not None:
        return level
    if state is not None and basin is not None:
        raise ValueError("Specify level= when passing both state= and basin=.")
    if state is not None:
        return "district"
    if basin is not None:
        return basin_child
    return "state"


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
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    if search is not None and not isinstance(search, str):
        raise TypeError(f"Unsupported search type: {type(search).__name__}")
    spec = get_dataset(dataset)
    if spec.name == "reservoir_operations":
        resolved_level = _resolve_location_level(
            level,
            state=state,
            basin=basin,
            basin_child="river",
        )
        return get_ffs_registry().locations_frame(
            level=resolved_level,
            state=state,
            basin=basin,
            search=search,
        )
    if spec.name == "groundwater":
        resolved_level = _resolve_location_level(
            level,
            state=state,
            basin=basin,
            basin_child="sub_basin",
        )
        plugin = BoundaryPlugin(
            version=boundary,
            base_url=boundary_url,
            cache_dir=cache_dir,
        )
        return plugin.locations_frame(
            level=resolved_level,
            state=state,
            basin=basin,
            search=search,
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxy=proxy,
        )
    if spec.name == "reservoir":
        resolved_level = _resolve_location_level(
            level,
            state=state,
            basin=basin,
            basin_child="sub_basin",
        )
        return get_reservoir_registry().locations_frame(
            level=resolved_level,
            state=state,
            basin=basin,
            search=search,
        )
    raise DataNotAvailableError(
        f"Bundled location directory is not yet available for dataset {spec.name!r}."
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
    search: str | None = None,
    agency: str | Iterable[str] | None = None,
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
    spec = get_dataset(dataset)
    if spec.name in {"reservoir", "reservoir_operations"}:
        unsupported: list[str] = []
        if station is not None:
            unsupported.append("station")
        if agency is not None:
            unsupported.append("agency")
        if not isinstance(mode, str) or mode.strip().lower() != "all":
            unsupported.append("mode")
        if spec.name == "reservoir_operations" and sub_basin is not None:
            unsupported.append("sub_basin")
        if boundary is not None:
            unsupported.append("boundary")
        if boundary_url is not None:
            unsupported.append("boundary_url")
        if unsupported:
            names_str = ", ".join(unsupported)
            raise ValueError(f"{spec.name} station searches do not support: {names_str}.")
        if start is not None or end is not None:
            fn_name = (
                "wris.reservoir()"
                if spec.name == "reservoir"
                else "wris.reservoir_operations()"
            )
            warnings.warn(
                f"{spec.name} station searches ignore start and end because stations are "
                "loaded from the bundled reservoir catalog. "
                f"Use {fn_name} with your dates to check observations.",
                UserWarning,
                stacklevel=2,
            )
        if spec.name == "reservoir":
            return reservoirs(
                state=state,
                district=district,
                basin=basin,
                sub_basin=sub_basin,
                search=search,
                near=near,
                bbox=bbox,
                geometry=geometry,
            )
        return reservoirs(
            state=state,
            district=district,
            basin=basin,
            search=search,
            near=near,
            bbox=bbox,
            geometry=geometry,
            operations=True,
        )
    if spec.name == "groundwater":
        if start is not None or end is not None:
            raise ValueError(
                "Groundwater station searches do not accept start or end; "
                "use wris.groundwater() with dates to fetch observations."
            )
        return discover_groundwater_stations(
            station=station,
            state=state,
            district=district,
            basin=basin,
            sub_basin=sub_basin,
            agency=agency,
            mode=mode,
            search=search,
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
    raise DataNotAvailableError(
        f"Station discovery is not yet available for dataset {spec.name!r}."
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
        name=name,
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        near=near,
        bbox=bbox,
        geometry=geometry,
        start=start,
        end=end,
        freq=freq,
        source=source,
        agency=agency,
        cache=cache,
        cache_dir=cache_dir,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
        bulletin_url=bulletin_url,
        progress=progress,
        out=out,
        client=client,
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
        name=name,
        state=state,
        district=district,
        basin=basin,
        river=river,
        station_code=station_code,
        near=near,
        bbox=bbox,
        geometry=geometry,
        start=start,
        end=end,
        raw=raw,
        cache=cache,
        cache_dir=cache_dir,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
        progress=progress,
        out=out,
        client=client,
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
        station=station,
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        near=near,
        bbox=bbox,
        geometry=geometry,
        start=start,
        end=end,
        agency=agency,
        mode=mode,
        include_elevation=include_elevation,
        max_workers=max_workers,
        boundary=boundary,
        boundary_url=boundary_url,
        cache=cache,
        cache_dir=cache_dir,
        catalog_url=catalog_url,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
        progress=progress,
        out=out,
        client=client,
    )


__all__ = [
    "agencies",
    "configure",
    "filter_spatial",
    "groundwater",
    "locations",
    "reservoir",
    "reservoir_operations",
    "reservoirs",
    "stations",
    "stations_from_dataframe",
]
