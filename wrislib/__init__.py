from __future__ import annotations

from .api import (
    agencies,
    configure,
    discharge,
    filter_spatial,
    groundwater,
    locations,
    reservoir,
    reservoir_operations,
    reservoirs,
    stations,
)
from .config import get_config, reset_config
from .core import cache
from .core.boundaries import BoundaryPlugin
from .core.client import WrisClient
from .core.datasets import list_datasets
from .core.transforms import (
    export,
    seasonal_summary,
    stations_from_dataframe,
    to_geodataframe,
    to_wide,
)
from .discharge import DischargeCatalog, NwdpClient
from .exceptions import (
    AmbiguousLocationError,
    ApiError,
    DataNotAvailableError,
    GeoBlockError,
    LocationError,
    LocationNotFoundError,
    WrisError,
)
from .groundwater import GroundwaterCatalog
from .reservoir.operations import FfsClient
from .version import __version__

__all__ = [
    "__version__",
    "configure",
    "get_config",
    "reset_config",
    "agencies",
    "locations",
    "stations",
    "stations_from_dataframe",
    "discharge",
    "groundwater",
    "reservoir",
    "reservoir_operations",
    "reservoirs",
    "filter_spatial",
    "to_wide",
    "seasonal_summary",
    "to_geodataframe",
    "export",
    "list_datasets",
    "cache",
    "BoundaryPlugin",
    "DischargeCatalog",
    "GroundwaterCatalog",
    "NwdpClient",
    "WrisClient",
    "FfsClient",
    "WrisError",
    "GeoBlockError",
    "ApiError",
    "DataNotAvailableError",
    "LocationError",
    "LocationNotFoundError",
    "AmbiguousLocationError",
]
