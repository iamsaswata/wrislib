from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa

from ..core.boundaries import BoundaryPlugin
from ..core.inputs import normalize_str_or_iterable
from .constants import GWQ_ALL_PARAMETERS
from .parameters import format_param_suggestions

_STATION_CODE_TYPE_HINT: str = (
    "Station codes must be exact opaque strings (preserving case, leading zeros, "
    "and any trailing spaces). When reading from CSV, pass dtype={'station_code': str}."
)


def extract_opaque_station_codes(
    station: str | Iterable[str] | pd.DataFrame | None,
) -> list[str] | None:
    if station is None:
        return None
    if isinstance(station, pd.DataFrame):
        if "station_code" not in station.columns:
            raise KeyError(
                "DataFrame passed to station= must contain a 'station_code' column."
            )
        codes: list[str] = []
        seen: set[str] = set()
        for raw in station["station_code"].tolist():
            if isinstance(raw, str):
                if raw.strip() and raw not in seen:
                    seen.add(raw)
                    codes.append(raw)
            elif (
                raw is None
                or raw is pd.NA
                or raw is pd.NaT
                or (isinstance(raw, float) and math.isnan(raw))
            ):
                continue
            else:
                raise TypeError(
                    f"Unsupported station_code item type: {type(raw).__name__}. "
                    f"{_STATION_CODE_TYPE_HINT}"
                )
        if not codes:
            raise ValueError("station cannot be empty.")
        return codes

    if isinstance(station, str):
        if not station.strip():
            raise ValueError("station cannot be empty.")
        return [station]

    if isinstance(station, (bytes, bytearray, Mapping)) or not isinstance(
        station, Iterable
    ):
        raise TypeError(
            f"Unsupported station type: {type(station).__name__}. {_STATION_CODE_TYPE_HINT}"
        )

    codes = []
    seen = set()
    for raw in station:
        if not isinstance(raw, str):
            raise TypeError(
                f"Unsupported station item type: {type(raw).__name__}. {_STATION_CODE_TYPE_HINT}"
            )
        if not raw.strip():
            raise ValueError("station cannot contain empty strings.")
        if raw not in seen:
            seen.add(raw)
            codes.append(raw)
    if not codes:
        raise ValueError("station cannot be empty.")
    return codes


def extract_param_set(cell: Any) -> set[str]:
    if cell is None or cell is pd.NA:
        return set()
    if isinstance(cell, float) and math.isnan(cell):
        return set()
    if isinstance(cell, (list, tuple, set, frozenset, np.ndarray)):
        return {str(item) for item in cell if isinstance(item, str) and item.strip()}
    if isinstance(cell, str):
        stripped = cell.strip()
        if not stripped:
            return set()
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return {str(item) for item in parsed if isinstance(item, str) and item.strip()}
            except ValueError:
                pass
        sep = "|" if "|" in stripped and "," not in stripped else ","
        return {part.strip() for part in stripped.split(sep) if part.strip()}
    return set()


def _validate_station_parameter_name(
    raw: str,
    ordered_valid: Sequence[str],
    valid_set: set[str],
) -> None:
    if raw.strip().lower() == "all":
        raise ValueError(
            f"Unknown GWQ parameter {raw!r}. "
            "Omit parameter= to list all GWQ stations, or pass a valid GWQ parameter name; "
            "call wris.parameters('gwq') to list valid names."
        )
    if raw not in valid_set:
        suggestion = format_param_suggestions(raw, ordered_valid)
        raise ValueError(
            f"Unknown GWQ parameter {raw!r}.{suggestion} "
            "Parameter names are exact case-sensitive codes; "
            "call wris.parameters('gwq') to list valid names."
        )


def normalize_parameter_filter(
    parameter: str | Iterable[str] | None,
    valid_params: Sequence[str] = GWQ_ALL_PARAMETERS,
) -> list[str] | None:
    if parameter is None:
        return None
    ordered_valid = list(valid_params)
    valid_set = set(ordered_valid)
    if isinstance(parameter, str):
        if not parameter.strip():
            raise ValueError("parameter cannot be empty.")
        _validate_station_parameter_name(parameter, ordered_valid, valid_set)
        return [parameter]
    if isinstance(parameter, (bytes, bytearray, Mapping, pd.DataFrame)) or not isinstance(
        parameter, Iterable
    ):
        raise TypeError(f"Unsupported parameter type: {type(parameter).__name__}")
    items: list[str] = []
    seen: set[str] = set()
    for raw in parameter:
        if not isinstance(raw, str):
            raise TypeError(f"Unsupported parameter item type: {type(raw).__name__}")
        if not raw.strip():
            raise ValueError("parameter cannot contain empty strings.")
        _validate_station_parameter_name(raw, ordered_valid, valid_set)
        if raw not in seen:
            seen.add(raw)
            items.append(raw)
    if not items:
        raise ValueError("parameter cannot be empty.")
    return items


def resolve_gwq_boundary_filters(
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
        return None, None, None, None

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
    return resolved_states, resolved_districts, resolved_basins, resolved_sub_basins


def apply_geography_filters(
    work: pd.DataFrame,
    *,
    states: list[str] | None,
    district_pairs: list[tuple[str, str]] | None,
    basins: list[str] | None,
    sub_basin_pairs: list[tuple[str, str]] | None,
) -> pd.Series:
    mask = pd.Series(True, index=work.index, dtype="bool")

    if district_pairs is not None:
        st_lower = work["state"].fillna("").str.lower()
        dist_lower = work["district"].fillna("").str.lower()
        pair_mask = pd.Series(False, index=work.index, dtype="bool")
        for dist_name, st_name in district_pairs:
            pair_mask |= (dist_lower == dist_name.lower()) & (st_lower == st_name.lower())
        mask &= pair_mask
    elif states is not None:
        st_lower = work["state"].fillna("").str.lower()
        mask &= st_lower.isin({s.lower() for s in states})

    if sub_basin_pairs is not None:
        bs_lower = work["basin"].fillna("").str.lower()
        sb_lower = work["sub_basin"].fillna("").str.lower()
        sb_mask = pd.Series(False, index=work.index, dtype="bool")
        for sb_name, bs_name in sub_basin_pairs:
            sb_mask |= (sb_lower == sb_name.lower()) & (bs_lower == bs_name.lower())
        mask &= sb_mask
    elif basins is not None:
        bs_lower = work["basin"].fillna("").str.lower()
        mask &= bs_lower.isin({b.lower() for b in basins})

    return mask


def apply_agency_and_search_filters(
    work: pd.DataFrame,
    *,
    agency_items: list[str] | None,
    search: str | None,
) -> pd.Series:
    mask = pd.Series(True, index=work.index, dtype="bool")
    if agency_items is not None:
        target_agencies = {item.lower() for item in agency_items}
        mask &= work["agency"].fillna("").str.lower().isin(target_agencies)
    if search is not None:
        needle = search.strip().lower()
        if needle:
            name_match = work["station_name"].fillna("").str.lower().str.contains(
                needle, regex=False, na=False
            )
            code_match = work["station_code"].fillna("").str.lower().str.contains(
                needle, regex=False, na=False
            )
            mask &= name_match | code_match
    return mask


def build_pyarrow_filters(
    arrow_schema: pa.Schema,
    *,
    requested_codes: list[str] | None,
    start_ts: pd.Timestamp | None,
    end_ts: pd.Timestamp | None,
    end_inclusive_day: bool | None,
) -> list[tuple[str, str, Any]] | None:
    filter_clauses: list[tuple[str, str, Any]] = []
    if requested_codes is not None and len(requested_codes) <= 500:
        filter_clauses.append(("station_code", "in", requested_codes))
    dt_field = arrow_schema.field("datetime")
    if pa.types.is_timestamp(dt_field.type) and dt_field.type.tz is None:
        if start_ts is not None:
            filter_clauses.append(("datetime", ">=", start_ts.to_pydatetime()))
        if end_ts is not None:
            if end_inclusive_day:
                end_exclusive = (end_ts.normalize() + pd.Timedelta(days=1)).to_pydatetime()
                filter_clauses.append(("datetime", "<", end_exclusive))
            else:
                filter_clauses.append(("datetime", "<=", end_ts.to_pydatetime()))
    return filter_clauses or None


__all__ = [
    "apply_agency_and_search_filters",
    "apply_geography_filters",
    "build_pyarrow_filters",
    "extract_opaque_station_codes",
    "extract_param_set",
    "normalize_parameter_filter",
    "resolve_gwq_boundary_filters",
]
