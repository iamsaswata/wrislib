from __future__ import annotations

from .agencies import AGENCY_COLUMNS, AgencyRecord, AgencyRegistry, get_agency_registry
from .basins import BasinRecord, BasinRegistry, get_basin_registry
from .boundaries import BoundaryPlugin
from .cache import ChunkCache
from .client import WrisClient
from .datasets import DatasetSpec, get_dataset, list_datasets
from .inputs import normalize_str_or_iterable
from .locations import LocationRegistry, get_registry
from .progress import ProgressBar
from .spatial import (
    filter_spatial,
    haversine_km,
    validate_bbox,
    validate_geometry,
    validate_near,
)
from .transforms import (
    export,
    seasonal_summary,
    stations_from_dataframe,
    to_geodataframe,
    to_wide,
)

__all__ = [
    "AGENCY_COLUMNS",
    "AgencyRecord",
    "AgencyRegistry",
    "BasinRecord",
    "BasinRegistry",
    "BoundaryPlugin",
    "ChunkCache",
    "DatasetSpec",
    "LocationRegistry",
    "ProgressBar",
    "WrisClient",
    "export",
    "filter_spatial",
    "get_agency_registry",
    "get_basin_registry",
    "get_dataset",
    "get_registry",
    "haversine_km",
    "list_datasets",
    "normalize_str_or_iterable",
    "seasonal_summary",
    "stations_from_dataframe",
    "to_geodataframe",
    "to_wide",
    "validate_bbox",
    "validate_geometry",
    "validate_near",
]
