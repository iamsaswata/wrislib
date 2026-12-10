from __future__ import annotations

from .base import BaseAdapter, GenericDatasetAdapter
from .groundwater import GROUNDWATER_COLUMNS, GroundwaterAdapter

_GROUNDWATER_ALIASES: frozenset[str] = frozenset(
    {
        "ground water level",
        "groundwater",
        "ground water",
        "gwaterlvl",
        "gw",
    }
)


def get_adapter(dataset_name: str) -> BaseAdapter:
    normalized = " ".join(
        dataset_name.strip().lower().replace("_", " ").replace("-", " ").split()
    )
    if normalized in _GROUNDWATER_ALIASES:
        return GroundwaterAdapter()
    return GenericDatasetAdapter()


__all__ = [
    "BaseAdapter",
    "GROUNDWATER_COLUMNS",
    "GenericDatasetAdapter",
    "GroundwaterAdapter",
    "get_adapter",
]
