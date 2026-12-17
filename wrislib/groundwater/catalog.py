from __future__ import annotations

import functools
import json
import threading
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
from ..core.store import RemoteParquetStore, resolve_local_path, validate_cache_flags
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
_CATALOG_MEMO_MAXSIZE: int = 8
_CATALOG_MEMO_LOCK = threading.Lock()
_CATALOG_MEMO: dict[tuple[str, int, int], pd.DataFrame] = {}


def _memo_key(path: Path) -> tuple[str, int, int]:
    st = path.stat()
    return (str(path), st.st_mtime_ns, st.st_size)


def _memo_get(key: tuple[str, int, int]) -> pd.DataFrame | None:
    with _CATALOG_MEMO_LOCK:
        return _CATALOG_MEMO.get(key)


def _memo_set(key: tuple[str, int, int], frame: pd.DataFrame) -> None:
    with _CATALOG_MEMO_LOCK:
        if key in _CATALOG_MEMO:
            del _CATALOG_MEMO[key]
        elif len(_CATALOG_MEMO) >= _CATALOG_MEMO_MAXSIZE:
            oldest_key = next(iter(_CATALOG_MEMO))
            del _CATALOG_MEMO[oldest_key]
        _CATALOG_MEMO[key] = frame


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
            if raw is None or pd.isna(raw):
                continue
            cleaned = canonical_station_code(str(raw))
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                codes.append(cleaned)
        if not codes:
            raise ValueError("station cannot be empty.")
        return codes
    return normalize_str_or_iterable(station, "station")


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
            work[col] = series.astype(str).astype("object").where(~na_mask, None)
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

    def _read_local_memoized(
        self,
        path: Path,
        *,
        use_memo: bool,
        update_memo: bool,
    ) -> pd.DataFrame:
        resolved = path.resolve()
        key = _memo_key(resolved)
        if use_memo:
            cached_frame = _memo_get(key)
            if cached_frame is not None:
                return cached_frame
        frame = self._normalize_frame(pd.read_parquet(resolved))
        if update_memo:
            _memo_set(key, frame)
        return frame

    def _load_frame(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
        url = self._resolve_url()
        local_path = resolve_local_path(url)
        if local_path is not None:
            if not local_path.is_file():
                raise DataNotAvailableError(
                    f"Local {self._resource_label} parquet not found: {local_path}"
                )
            return self._read_local_memoized(
                local_path,
                use_memo=cache and not refresh,
                update_memo=cache,
            )

        cached = self.parquet_path
        if offline:
            if cached.is_file():
                source = (self._load_meta() or {}).get("url")
                if isinstance(source, str) and source.strip() and source != url:
                    raise DataNotAvailableError(
                        f"The saved {self._resource_label} came from a different source. "
                        f"Use the original {self._source_noun} URL or download the selected "
                        f"{self._source_noun} online first."
                    )
                return self._read_local_memoized(cached, use_memo=True, update_memo=True)
            raise DataNotAvailableError(
                f"No cached {self._resource_label} parquet available at {cached} while offline=True."
            )

        if not cache:
            return self._download(url, write_cache=False, proxies=proxies, session=session)

        if not refresh and self._is_cache_fresh(url):
            return self._read_local_memoized(cached, use_memo=True, update_memo=True)

        frame = self._download(url, write_cache=True, proxies=proxies, session=session)
        if cached.is_file():
            _memo_set(_memo_key(cached.resolve()), frame)
        return frame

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

        target_codes = extract_station_codes(station)
        agency_items = normalize_str_or_iterable(agency, "agency")
        normalized_mode = validate_mode(mode)
        target_mode = None if normalized_mode == "all" else normalized_mode

        target_agencies: set[str] | None = None
        if agency_items is not None:
            lowered = [item.lower() for item in agency_items]
            if "all" not in lowered:
                target_agencies = set(lowered)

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
            code_norm = work["station_code"].fillna("").astype(str).str.strip()
            mask &= code_norm.isin(set(target_codes))

        if target_agencies is not None:
            ag_norm = work["agency"].fillna("").astype(str).str.strip().str.lower()
            mask &= ag_norm.isin(target_agencies)

        if target_mode is not None:
            mode_norm = work["mode"].fillna("").astype(str).str.strip().str.lower()
            mask &= mode_norm == target_mode

        if search is not None:
            if not isinstance(search, str):
                raise TypeError(f"Unsupported search type: {type(search).__name__}")
            needle = search.strip().lower()
            if needle:
                name_match = (
                    work["station_name"]
                    .fillna("")
                    .astype(str)
                    .str.lower()
                    .str.contains(needle, regex=False)
                )
                code_match = (
                    work["station_code"]
                    .fillna("")
                    .astype(str)
                    .str.lower()
                    .str.contains(needle, regex=False)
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
