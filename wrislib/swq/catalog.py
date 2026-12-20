from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import validate_boundary_version
from ..core.boundaries import BoundaryPlugin
from ..core.cache import validate_cache_flags
from ..core.client import build_proxy_dict
from ..core.spatial import (
    _apply_spatial_filters,
    validate_bbox,
    validate_geometry,
    validate_near,
)
from ..exceptions import DataNotAvailableError
from ..groundwater.catalog import normalize_agency_filter
from ._filters import (
    apply_geography_filters,
    extract_opaque_station_codes,
    extract_param_set,
    normalize_parameter_filter,
    resolve_swq_boundary_filters,
)
from .constants import (
    SWQ_CATALOG_OPTIONAL_COLUMNS,
    SWQ_CATALOG_REQUIRED_COLUMNS,
    SWQ_FLOAT_METADATA_COLUMNS,
    SWQ_LOCATION_LEVELS,
)
from .store import SwqCatalogStore


def _clean_text_series(series: pd.Series, *, strip: bool) -> pd.Series:
    na_mask = series.isna()
    text = series.astype(str)
    if strip:
        text = text.str.strip()
        empty_mask = na_mask | (text == "")
    else:
        empty_mask = na_mask | (text.str.strip() == "")
    return text.astype("object").where(~empty_mask, None)


def _catalog_columns_for(df: pd.DataFrame) -> list[str]:
    extras = [col for col in SWQ_CATALOG_OPTIONAL_COLUMNS if col in df.columns]
    return [*SWQ_CATALOG_REQUIRED_COLUMNS, *extras]


def _normalize_catalog_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None:
        return SwqCatalog.empty_frame()
    missing = [col for col in SWQ_CATALOG_REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise DataNotAvailableError(
            f"Invalid SWQ catalog: missing required column(s): {missing}"
        )
    cols = _catalog_columns_for(df)
    if df.empty:
        return SwqCatalog.empty_frame(columns=cols)
    work = df[cols].copy()
    for col in cols:
        if col in SWQ_FLOAT_METADATA_COLUMNS:
            work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
        elif col in ("station_code", "station_name"):
            na_mask = work[col].isna()
            work[col] = work[col].astype(str).astype("object").where(~na_mask, None)
        elif col in ("n_samples", "n_rows", "n_parameters"):
            work[col] = pd.to_numeric(work[col], errors="coerce").fillna(0).astype("int64")
        elif col in ("parameters", "measured_parameters"):
            work[col] = work[col].astype("object")
        else:
            work[col] = _clean_text_series(work[col], strip=True)
    return work[cols].reset_index(drop=True)


class SwqCatalog:
    def __init__(
        self,
        cache_dir: str | Path | None = None,
        catalog_url: str | Path | None = None,
        ttl_hours: float = 168.0,
        timeout: float | None = None,
    ) -> None:
        self._store = SwqCatalogStore(
            cache_dir=cache_dir,
            catalog_url=catalog_url,
            ttl_hours=ttl_hours,
            timeout=timeout,
        )

    @property
    def catalog_url(self) -> str:
        return self._store.catalog_url

    @property
    def parquet_path(self) -> Path:
        return self._store.parquet_path

    @staticmethod
    def empty_frame(columns: list[str] | None = None) -> pd.DataFrame:
        cols = list(SWQ_CATALOG_REQUIRED_COLUMNS) if columns is None else list(columns)
        data: dict[str, pd.Series] = {}
        for col in cols:
            if col in SWQ_FLOAT_METADATA_COLUMNS:
                data[col] = pd.Series(dtype="float64")
            elif col in ("n_samples", "n_rows", "n_parameters"):
                data[col] = pd.Series(dtype="int64")
            else:
                data[col] = pd.Series(dtype="object")
        return pd.DataFrame(data, columns=cols)

    def load(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        raw = self._store.load(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=proxies,
            session=session,
        )
        return _normalize_catalog_frame(raw)

    def query(
        self,
        df: pd.DataFrame | None = None,
        *,
        station: str | Iterable[str] | pd.DataFrame | None = None,
        state: str | Iterable[str] | None = None,
        district: str | Iterable[str] | None = None,
        basin: str | Iterable[str] | None = None,
        sub_basin: str | Iterable[str] | None = None,
        agency: str | Iterable[str] | None = None,
        parameter: str | Iterable[str] | None = None,
        search: str | None = None,
        near: tuple[float, float, float] | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        geometry: Any = None,
        boundary: str | None = None,
        boundary_url: str | Path | None = None,
        cache: bool = True,
        cache_dir: str | Path | None = None,
        offline: bool = False,
        refresh: bool = False,
        proxy: str | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
        if boundary is not None:
            validate_boundary_version(boundary)
        if search is not None and not isinstance(search, str):
            raise TypeError(f"Unsupported search type: {type(search).__name__}")

        validated_near = validate_near(near) if near is not None else None
        validated_bbox = validate_bbox(bbox) if bbox is not None else None
        validated_geom = validate_geometry(geometry) if geometry is not None else None

        target_codes = extract_opaque_station_codes(station)
        agency_items = normalize_agency_filter(agency)
        param_items = normalize_parameter_filter(parameter)

        resolved_states, district_pairs, resolved_basins, sub_basin_pairs = (
            resolve_swq_boundary_filters(
                state=state,
                district=district,
                basin=basin,
                sub_basin=sub_basin,
                boundary=boundary,
                boundary_url=boundary_url,
                cache=cache,
                cache_dir=cache_dir if cache_dir is not None else self._store._cache_dir_override,
                offline=offline,
                refresh=refresh,
                proxy=proxy,
            )
        )

        work = (
            self.load(
                cache=cache,
                offline=offline,
                refresh=refresh,
                proxies=build_proxy_dict(proxy),
                session=session,
            )
            if df is None
            else _normalize_catalog_frame(df)
        )
        cols = list(work.columns)
        if work.empty:
            return self.empty_frame(columns=cols)

        mask = pd.Series(True, index=work.index, dtype="bool")

        if target_codes is not None:
            mask &= work["station_code"].isin(set(target_codes))

        mask &= apply_geography_filters(
            work,
            states=resolved_states,
            district_pairs=district_pairs,
            basins=resolved_basins,
            sub_basin_pairs=sub_basin_pairs,
        )

        if agency_items is not None:
            target_agencies = {item.lower() for item in agency_items}
            mask &= work["agency"].fillna("").str.lower().isin(target_agencies)

        if param_items is not None:
            param_col = (
                "parameters"
                if "parameters" in work.columns
                else ("measured_parameters" if "measured_parameters" in work.columns else None)
            )
            if param_col is None:
                raise DataNotAvailableError(
                    "SWQ catalog does not include a 'parameters' column for parameter= filtering."
                )
            target_params = set(param_items)
            has_param = work[param_col].map(
                lambda cell: bool(extract_param_set(cell) & target_params)
            )
            mask &= has_param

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

        filtered = work.loc[mask].copy()
        if filtered.empty:
            return self.empty_frame(columns=cols)

        result = _apply_spatial_filters(
            filtered,
            validated_near=validated_near,
            validated_bbox=validated_bbox,
            validated_geom=validated_geom,
            include_distance=False,
        )
        return result[cols].reset_index(drop=True)

    def locations_frame(
        self,
        level: str = "state",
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
        session: Any | None = None,
    ) -> pd.DataFrame:
        validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
        if boundary is not None:
            validate_boundary_version(boundary)
        normalized_level = level.strip().lower() if isinstance(level, str) else ""
        if normalized_level not in SWQ_LOCATION_LEVELS:
            allowed = ", ".join(SWQ_LOCATION_LEVELS)
            raise ValueError(f"Invalid level {level!r}. Choose one of: {allowed}.")
        if state is not None and not isinstance(state, str):
            raise TypeError(f"Unsupported state type: {type(state).__name__}")
        if basin is not None and not isinstance(basin, str):
            raise TypeError(f"Unsupported basin type: {type(basin).__name__}")
        if search is not None and not isinstance(search, str):
            raise TypeError(f"Unsupported search type: {type(search).__name__}")
        if normalized_level in ("state", "district") and basin is not None:
            raise ValueError(
                f"Cannot filter level={normalized_level!r} by basin=. "
                "Use level='basin' or level='sub_basin'."
            )
        if normalized_level in ("basin", "sub_basin") and state is not None:
            raise ValueError(
                f"Cannot filter level={normalized_level!r} by state=. "
                "Use level='state' or level='district'."
            )

        resolved_state = state
        resolved_basin = basin
        if state is not None or basin is not None:
            plugin = BoundaryPlugin(
                version=boundary,
                base_url=boundary_url,
                cache_dir=cache_dir if cache_dir is not None else self._store._cache_dir_override,
            )
            opts = dict(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
            if state is not None:
                resolved_state = plugin.resolve_state(state, **opts)
            if basin is not None:
                resolved_basin = plugin.resolve_basin(basin, **opts)

        key_cols = (
            ["state"]
            if normalized_level == "state"
            else ["state", "district"]
            if normalized_level == "district"
            else ["basin"]
            if normalized_level == "basin"
            else ["basin", "sub_basin"]
        )
        out_cols = [*key_cols, "station_count"]
        empty_df = pd.DataFrame(
            {
                **{col: pd.Series(dtype="object") for col in key_cols},
                "station_count": pd.Series(dtype="int64"),
            },
            columns=out_cols,
        )

        work = self.load(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=build_proxy_dict(proxy),
            session=session,
        )
        if work.empty:
            return empty_df

        mask = pd.Series(True, index=work.index, dtype="bool")
        for col in key_cols:
            mask &= work[col].notna() & (work[col].fillna("").str.strip() != "")
        if resolved_state is not None:
            mask &= work["state"].fillna("").str.lower() == resolved_state.lower()
        if resolved_basin is not None:
            mask &= work["basin"].fillna("").str.lower() == resolved_basin.lower()

        filtered = work.loc[mask, key_cols]
        if filtered.empty:
            return empty_df

        grouped = (
            filtered.groupby(key_cols, dropna=False, sort=True)
            .size()
            .reset_index(name="station_count")
        )
        if search is not None:
            needle = search.strip().lower()
            if needle:
                leaf_col = key_cols[-1]
                hit = grouped[leaf_col].fillna("").str.lower().str.contains(
                    needle, regex=False, na=False
                )
                grouped = grouped.loc[hit].reset_index(drop=True)
        if grouped.empty:
            return empty_df

        grouped["station_count"] = grouped["station_count"].astype("int64")
        return grouped[out_cols].reset_index(drop=True)


__all__ = [
    "SwqCatalog",
    "apply_geography_filters",
    "extract_opaque_station_codes",
    "resolve_swq_boundary_filters",
]
