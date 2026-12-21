from __future__ import annotations

import warnings
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .core.boundaries import BoundaryPlugin
from .core.datasets import get_dataset
from .discharge.engine import discover_discharge_locations, discover_discharge_stations
from .exceptions import DataNotAvailableError
from .groundwater.engine import discover_groundwater_stations
from .gwq.engine import discover_gwq_locations, discover_gwq_stations
from .reservoir.operations import get_ffs_registry
from .reservoir.registry import get_reservoir_registry
from .swq.engine import discover_swq_locations, discover_swq_stations


def resolve_location_level(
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


def dispatch_locations(
    dataset: str,
    level: str | None,
    *,
    state: str | None,
    basin: str | None,
    search: str | None,
    boundary: str | None,
    boundary_url: str | Path | None,
    cache: bool,
    cache_dir: str | Path | None,
    catalog_url: str | Path | None,
    offline: bool,
    refresh: bool,
    proxy: str | None,
) -> pd.DataFrame:
    spec = get_dataset(dataset)
    if spec.name == "reservoir_operations":
        resolved_level = resolve_location_level(
            level, state=state, basin=basin, basin_child="river"
        )
        return get_ffs_registry().locations_frame(
            level=resolved_level, state=state, basin=basin, search=search
        )
    if spec.name == "groundwater":
        resolved_level = resolve_location_level(
            level, state=state, basin=basin, basin_child="sub_basin"
        )
        plugin = BoundaryPlugin(
            version=boundary, base_url=boundary_url, cache_dir=cache_dir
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
    if spec.name == "river_discharge":
        resolved_level = resolve_location_level(
            level, state=state, basin=basin, basin_child="sub_basin"
        )
        return discover_discharge_locations(
            resolved_level,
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
    if spec.name == "reservoir":
        resolved_level = resolve_location_level(
            level, state=state, basin=basin, basin_child="sub_basin"
        )
        return get_reservoir_registry().locations_frame(
            level=resolved_level, state=state, basin=basin, search=search
        )
    if spec.name == "swq":
        resolved_level = resolve_location_level(
            level, state=state, basin=basin, basin_child="sub_basin"
        )
        return discover_swq_locations(
            resolved_level,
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
    if spec.name == "gwq":
        resolved_level = resolve_location_level(
            level, state=state, basin=basin, basin_child="sub_basin"
        )
        return discover_gwq_locations(
            resolved_level,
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
    raise DataNotAvailableError(
        f"Bundled location directory is not yet available for dataset {spec.name!r}."
    )


def dispatch_stations(
    dataset: str,
    *,
    reservoirs_fn: Any,
    station: str | Iterable[str] | pd.DataFrame | None,
    state: str | Iterable[str] | None,
    district: str | Iterable[str] | None,
    basin: str | Iterable[str] | None,
    sub_basin: str | Iterable[str] | None,
    river: str | Iterable[str] | None,
    search: str | None,
    agency: str | Iterable[str] | None,
    parameter: str | Iterable[str] | None,
    mode: str,
    start: str | int | date | datetime | pd.Timestamp | None,
    end: str | int | date | datetime | pd.Timestamp | None,
    near: tuple[float, float, float] | None,
    bbox: tuple[float, float, float, float] | None,
    geometry: Any,
    boundary: str | None,
    boundary_url: str | Path | None,
    cache: bool,
    cache_dir: str | Path | None,
    catalog_url: str | Path | None,
    offline: bool,
    refresh: bool,
    proxy: str | None,
) -> pd.DataFrame:
    spec = get_dataset(dataset)
    if spec.name in {"reservoir", "reservoir_operations"}:
        unsupported: list[str] = []
        if station is not None:
            unsupported.append("station")
        if agency is not None:
            unsupported.append("agency")
        if parameter is not None:
            unsupported.append("parameter")
        if not isinstance(mode, str) or mode.strip().lower() != "all":
            unsupported.append("mode")
        if spec.name == "reservoir" and river is not None:
            unsupported.append("river")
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
                stacklevel=3,
            )
        if spec.name == "reservoir":
            return reservoirs_fn(
                state=state,
                district=district,
                basin=basin,
                sub_basin=sub_basin,
                search=search,
                near=near,
                bbox=bbox,
                geometry=geometry,
            )
        return reservoirs_fn(
            state=state,
            district=district,
            basin=basin,
            river=river,
            search=search,
            near=near,
            bbox=bbox,
            geometry=geometry,
            operations=True,
        )
    if spec.name == "groundwater":
        if river is not None:
            raise ValueError("Groundwater station searches do not support: river.")
        if parameter is not None:
            raise ValueError("Groundwater station searches do not support: parameter.")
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
    if spec.name == "river_discharge":
        if parameter is not None:
            raise ValueError("Discharge station searches do not support: parameter.")
        if start is not None or end is not None:
            raise ValueError(
                "Discharge station searches do not accept start or end; "
                "use wris.discharge() with dates to fetch observations."
            )
        return discover_discharge_stations(
            station=station,
            state=state,
            district=district,
            basin=basin,
            sub_basin=sub_basin,
            river=river,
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
    if spec.name == "swq":
        unsupported = []
        if river is not None:
            unsupported.append("river")
        if not isinstance(mode, str) or mode.strip().lower() != "all":
            unsupported.append("mode")
        if unsupported:
            names_str = ", ".join(unsupported)
            raise ValueError(f"SWQ station searches do not support: {names_str}.")
        if start is not None or end is not None:
            raise ValueError(
                "SWQ station searches do not accept start or end; "
                "use wris.swq() with dates to fetch observations."
            )
        return discover_swq_stations(
            station=station,
            state=state,
            district=district,
            basin=basin,
            sub_basin=sub_basin,
            agency=agency,
            parameter=parameter,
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
    if spec.name == "gwq":
        unsupported = []
        if river is not None:
            unsupported.append("river")
        if not isinstance(mode, str) or mode.strip().lower() != "all":
            unsupported.append("mode")
        if unsupported:
            names_str = ", ".join(unsupported)
            raise ValueError(f"GWQ station searches do not support: {names_str}.")
        if start is not None or end is not None:
            raise ValueError(
                "GWQ station searches do not accept start or end; "
                "use wris.gwq() with dates to fetch observations."
            )
        return discover_gwq_stations(
            station=station,
            state=state,
            district=district,
            basin=basin,
            sub_basin=sub_basin,
            agency=agency,
            parameter=parameter,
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
