from __future__ import annotations

import warnings
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from .adapters.engine import (
    discover_stations,
    fetch,
    stations_from_dataframe,
)
from .config import configure
from .core.agencies import get_agency_registry
from .core.basins import get_basin_registry
from .core.cache import validate_cache_flags
from .core.client import WrisClient
from .core.datasets import get_dataset
from .core.locations import get_registry
from .core.spatial import filter_spatial
from .exceptions import DataNotAvailableError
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
) -> pd.DataFrame:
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
        normalized_level = resolved_level.strip().lower() if isinstance(resolved_level, str) else ""
        if normalized_level in {"basin", "sub_basin"}:
            return get_basin_registry().locations_frame(
                level=resolved_level,
                basin=basin,
                search=search,
            )
        return get_registry().locations_frame(level=resolved_level, state=state, search=search)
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
    operations: bool = False,
) -> pd.DataFrame:
    if operations:
        return get_ffs_registry().stations_frame(
            state=state,
            district=district,
            basin=basin,
            river=river,
            search=search,
            near=near,
            bbox=bbox,
        )
    return get_reservoir_registry().reservoirs_frame(
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        search=search,
        near=near,
        bbox=bbox,
    )


def stations(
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
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    spec = get_dataset(dataset)
    if spec.name in {"reservoir", "reservoir_operations"}:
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
            )
        return reservoirs(
            state=state,
            district=district,
            basin=basin,
            search=search,
            near=near,
            bbox=bbox,
            operations=True,
        )
    return discover_stations(
        dataset=dataset,
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        search=search,
        agency=agency,
        mode=mode,
        start=start,
        end=end,
        near=near,
        bbox=bbox,
        cache=cache,
        cache_dir=cache_dir,
        catalog_url=catalog_url,
        offline=offline,
        refresh=refresh,
        proxy=proxy,
        client=client,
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
    agency: str | Iterable[str] | None = "CGWB",
    mode: str = "all",
    normalize_sign: bool = True,
    include_elevation: bool = False,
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
    return fetch(
        "groundwater",
        state=state,
        district=district,
        basin=basin,
        sub_basin=sub_basin,
        station=station,
        near=near,
        bbox=bbox,
        start=start,
        end=end,
        agency=agency,
        mode=mode,
        normalize_sign=normalize_sign,
        include_elevation=include_elevation,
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
    "fetch",
    "filter_spatial",
    "groundwater",
    "locations",
    "reservoir",
    "reservoir_operations",
    "reservoirs",
    "stations",
    "stations_from_dataframe",
]
