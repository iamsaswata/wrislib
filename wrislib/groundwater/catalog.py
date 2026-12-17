from __future__ import annotations

import functools
import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import DEFAULT_DATA_RELEASE_BASE_URL, resolve_catalog_url
from ..core.inputs import normalize_str_or_iterable
from ..core.spatial import (
    _apply_spatial_filters,
    validate_bbox,
    validate_geometry,
    validate_near,
)
from ..core.store import FileMemoCache, RemoteParquetStore
from ..exceptions import DataNotAvailableError
from .adapter import validate_mode

DEFAULT_GROUNDWATER_CATALOG_URL: str = (
    f"{DEFAULT_DATA_RELEASE_BASE_URL}/groundwater_catalog.parquet"
)

CATALOG_COLUMNS: list[str] = [
    "station_code",
    "station_name",
    "agency",
    "latitude",
    "longitude",
    "mode",
    "well_type",
    "well_depth_m",
    "aquifer_type",
]

_CATALOG_FLOAT_COLUMNS: frozenset[str] = frozenset(
    {"latitude", "longitude", "well_depth_m"}
)
_CATALOG_DIR_NAME: str = "catalog"
_CATALOG_FILE_NAME: str = "groundwater_catalog.parquet"
_META_FILE_NAME: str = "groundwater_catalog.meta.json"
_META_VERSION: int = 1
_LOOKUP_EXCEPTIONS_PATH: Path = (
    Path(__file__).resolve().parent.parent / "data" / "gw_lookup_exceptions.json"
)
_CATALOG_MEMO = FileMemoCache(maxsize=8)
_STATION_CODE_TYPE_HINT: str = (
    "Station codes must be strings to preserve leading zeros (e.g. '070212'). "
    "When reading from CSV, pass dtype={'station_code': str}."
)


def normalize_agency_filter(
    agency: str | Iterable[str] | None,
) -> list[str] | None:
    items = normalize_str_or_iterable(agency, "agency")
    if items is None or any(item.lower() == "all" for item in items):
        return None
    return items


def attach_boundary_columns(
    df: pd.DataFrame,
    boundary_df: pd.DataFrame | None,
    boundary_cols: list[str],
) -> pd.DataFrame:
    if not boundary_cols:
        return df
    columns = list(df.columns)
    insert_at = columns.index("agency") + 1 if "agency" in columns else 1
    out_cols = [
        *columns[:insert_at],
        *boundary_cols,
        *[col for col in columns[insert_at:] if col not in boundary_cols],
    ]
    if df.empty:
        out = df.copy()
        for col in boundary_cols:
            out[col] = pd.Series(dtype="object")
        return out[out_cols]
    work = df.copy()
    if boundary_df is None or boundary_df.empty:
        for col in boundary_cols:
            work[col] = pd.Series([None] * len(work), index=work.index, dtype="object")
        return work[out_cols]
    lookup = (
        boundary_df[["station_code", *boundary_cols]]
        .drop_duplicates(subset=["station_code"], keep="first")
        .set_index("station_code")
    )
    codes = work["station_code"].fillna("").astype(str).str.strip()
    for col in boundary_cols:
        mapped = codes.map(lookup[col])
        na_mask = mapped.isna()
        work[col] = mapped.astype(str).astype("object").where(~na_mask, None)
    return work[out_cols].reset_index(drop=True)


def _read_lookup_exceptions(path: Path) -> dict[str, str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return {str(k).strip(): str(v) for k, v in payload.items() if str(k).strip()}


@functools.lru_cache(maxsize=1)
def _load_default_lookup_exceptions() -> dict[str, str]:
    if not _LOOKUP_EXCEPTIONS_PATH.is_file():
        return {}
    return _read_lookup_exceptions(_LOOKUP_EXCEPTIONS_PATH)


def load_lookup_exceptions(path: str | Path | None = None) -> dict[str, str]:
    if path is None:
        return dict(_load_default_lookup_exceptions())
    return _read_lookup_exceptions(Path(path))


def canonical_station_code(code: str) -> str:
    return str(code).strip()


def resolve_api_station_code(
    code: str,
    exceptions: dict[str, str] | None = None,
) -> str:
    exc_map = _load_default_lookup_exceptions() if exceptions is None else exceptions
    if code in exc_map.values():
        return code
    canonical = canonical_station_code(code)
    return exc_map.get(canonical, canonical)


def extract_station_codes(
    station: str | Iterable[str] | pd.DataFrame | None,
) -> list[str] | None:
    if isinstance(station, pd.DataFrame):
        if "station_code" not in station.columns:
            raise KeyError(
                "DataFrame passed to station= must contain a 'station_code' column."
            )
        codes: list[str] = []
        seen: set[str] = set()
        for raw in station["station_code"].tolist():
            if isinstance(raw, str):
                cleaned = canonical_station_code(raw)
                if cleaned and cleaned not in seen:
                    seen.add(cleaned)
                    codes.append(cleaned)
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
    try:
        return normalize_str_or_iterable(station, "station")
    except TypeError as exc:
        raise TypeError(f"{exc}. {_STATION_CODE_TYPE_HINT}") from None


def _normalize_catalog_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None:
        return GroundwaterCatalog.empty_frame()
    missing = [col for col in CATALOG_COLUMNS if col not in df.columns]
    if missing:
        raise DataNotAvailableError(
            f"Invalid groundwater catalog: missing required column(s): {missing}"
        )
    if df.empty:
        return GroundwaterCatalog.empty_frame()
    work = df[CATALOG_COLUMNS].copy()
    for col in CATALOG_COLUMNS:
        if col in _CATALOG_FLOAT_COLUMNS:
            work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
        else:
            series = work[col]
            na_mask = series.isna()
            work[col] = series.astype(str).str.strip().astype("object").where(~na_mask, None)
    return work[CATALOG_COLUMNS].reset_index(drop=True)


class GroundwaterCatalog(RemoteParquetStore):
    _store_dir_name = _CATALOG_DIR_NAME
    _parquet_file_name = _CATALOG_FILE_NAME
    _meta_file_name = _META_FILE_NAME
    _meta_version = _META_VERSION
    _resource_label = "groundwater catalog"
    _source_noun = "catalog"

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        catalog_url: str | Path | None = None,
        ttl_hours: float = 168.0,
        timeout: float | None = None,
    ) -> None:
        super().__init__(
            cache_dir=cache_dir,
            ttl_hours=ttl_hours,
            timeout=timeout,
            memo=_CATALOG_MEMO,
        )
        self._catalog_url_override: str | Path | None = catalog_url

    @staticmethod
    def empty_frame() -> pd.DataFrame:
        data: dict[str, pd.Series] = {}
        for col in CATALOG_COLUMNS:
            if col in _CATALOG_FLOAT_COLUMNS:
                data[col] = pd.Series(dtype="float64")
            else:
                data[col] = pd.Series(dtype="object")
        return pd.DataFrame(data, columns=CATALOG_COLUMNS)

    @property
    def catalog_url(self) -> str:
        resolved = resolve_catalog_url(self._catalog_url_override)
        return resolved if resolved is not None else DEFAULT_GROUNDWATER_CATALOG_URL

    def _resolve_url(self) -> str:
        return self.catalog_url

    def _normalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return _normalize_catalog_frame(df)

    def _validate_downloaded_frame(self, frame: pd.DataFrame, url: str) -> None:
        codes = frame["station_code"].fillna("").str.strip()
        if not (codes != "").any():
            raise DataNotAvailableError(
                f"Invalid groundwater catalog from {url!r}: no row with station_code."
            )

    def _load_frame(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        return super().load(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=proxies,
            session=session,
        )

    def load(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        return self._load_frame(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=proxies,
            session=session,
        ).copy()

    def query(
        self,
        df: pd.DataFrame | None = None,
        *,
        station: str | Iterable[str] | pd.DataFrame | None = None,
        agency: str | Iterable[str] | None = None,
        mode: str = "all",
        search: str | None = None,
        near: tuple[float, float, float] | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        geometry: Any = None,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        _normalized: bool = False,
    ) -> pd.DataFrame:
        validated_near = validate_near(near) if near is not None else None
        validated_bbox = validate_bbox(bbox) if bbox is not None else None
        validated_geom = validate_geometry(geometry) if geometry is not None else None
        if search is not None and not isinstance(search, str):
            raise TypeError(f"Unsupported search type: {type(search).__name__}")

        target_codes = extract_station_codes(station)
        agency_items = normalize_agency_filter(agency)
        normalized_mode = validate_mode(mode)
        target_mode = None if normalized_mode == "all" else normalized_mode

        target_agencies: set[str] | None = (
            {item.lower() for item in agency_items} if agency_items is not None else None
        )

        if df is None:
            work = self._load_frame(
                cache=cache,
                offline=offline,
                refresh=refresh,
                proxies=proxies,
            )
        elif _normalized:
            work = df
        else:
            work = _normalize_catalog_frame(df)
        if work.empty:
            return self.empty_frame()

        mask = pd.Series(True, index=work.index, dtype="bool")

        if target_codes is not None:
            mask &= work["station_code"].isin(set(target_codes))

        if target_agencies is not None:
            mask &= work["agency"].str.lower().isin(target_agencies)

        if target_mode is not None:
            mask &= work["mode"].str.lower().eq(target_mode)

        if search is not None:
            needle = search.strip().lower()
            if needle:
                name_match = work["station_name"].str.lower().str.contains(
                    needle, regex=False, na=False
                )
                code_match = work["station_code"].str.lower().str.contains(
                    needle, regex=False, na=False
                )
                mask &= name_match | code_match

        filtered = work.loc[mask].copy()
        if filtered.empty:
            return self.empty_frame()

        result = _apply_spatial_filters(
            filtered,
            validated_near=validated_near,
            validated_bbox=validated_bbox,
            validated_geom=validated_geom,
            include_distance=False,
        )
        return result[CATALOG_COLUMNS].reset_index(drop=True)
