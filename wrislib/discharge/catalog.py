from __future__ import annotations

import functools
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import DEFAULT_DATA_RELEASE_BASE_URL, resolve_discharge_catalog_url
from ..core.inputs import normalize_str_or_iterable
from ..core.matching import format_suggestions
from ..core.spatial import (
    _apply_spatial_filters,
    validate_bbox,
    validate_geometry,
    validate_near,
)
from ..core.store import FileMemoCache, RemoteParquetStore
from ..exceptions import DataNotAvailableError, LocationNotFoundError
from ..groundwater.catalog import (
    canonical_station_code,
    extract_station_codes,
    normalize_agency_filter,
)
from .adapter import validate_mode

DEFAULT_DISCHARGE_CATALOG_URL: str = (
    f"{DEFAULT_DATA_RELEASE_BASE_URL}/discharge_catalog.parquet"
)

PUBLIC_CATALOG_COLUMNS: list[str] = [
    "station_code",
    "station_name",
    "agency",
    "state",
    "district",
    "basin",
    "sub_basin",
    "river",
    "latitude",
    "longitude",
    "mode",
    "source",
]

ROUTING_COLUMNS: list[str] = [
    "nwdp_package",
    "nwdp_station",
    "nwdp_filter_field",
    "nwdp_state_hint",
    "wris_station_code",
]

CATALOG_COLUMNS: list[str] = [*PUBLIC_CATALOG_COLUMNS, *ROUTING_COLUMNS]

_CATALOG_FLOAT_COLUMNS: frozenset[str] = frozenset({"latitude", "longitude"})
_CATALOG_DIR_NAME: str = "catalog"
_CATALOG_FILE_NAME: str = "discharge_catalog.parquet"
_META_FILE_NAME: str = "discharge_catalog.meta.json"
_META_VERSION: int = 1
_LOOKUP_EXCEPTIONS_PATH: Path = (
    Path(__file__).resolve().parent.parent / "data" / "discharge_lookup_exceptions.json"
)
_CATALOG_MEMO = FileMemoCache(maxsize=8)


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


def load_discharge_lookup_exceptions(path: str | Path | None = None) -> dict[str, str]:
    if path is None:
        return dict(_load_default_lookup_exceptions())
    return _read_lookup_exceptions(Path(path))


def resolve_wris_discharge_code(
    code: str,
    exceptions: dict[str, str] | None = None,
) -> str:
    exc_map = _load_default_lookup_exceptions() if exceptions is None else exceptions
    if code in exc_map.values():
        return code
    canonical = canonical_station_code(code)
    return exc_map.get(canonical, canonical)


def _normalize_object_string_series(series: pd.Series) -> pd.Series:
    na_mask = series.isna()
    cleaned = series.astype(str).str.strip()
    empty_mask = na_mask | (cleaned == "")
    return cleaned.astype("object").where(~empty_mask, None)


def _normalize_catalog_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None:
        return DischargeCatalog.empty_frame(include_routing=True)
    missing = [col for col in PUBLIC_CATALOG_COLUMNS if col not in df.columns]
    if missing:
        raise DataNotAvailableError(
            f"Invalid discharge catalog: missing required column(s): {missing}"
        )
    if df.empty:
        return DischargeCatalog.empty_frame(include_routing=True)
    work = df.copy()
    for col in ROUTING_COLUMNS:
        if col not in work.columns:
            work[col] = pd.Series([None] * len(work), index=work.index, dtype="object")
    work = work[CATALOG_COLUMNS].copy()
    for col in CATALOG_COLUMNS:
        if col in _CATALOG_FLOAT_COLUMNS:
            work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
        else:
            work[col] = _normalize_object_string_series(work[col])
    return work[CATALOG_COLUMNS].reset_index(drop=True)


def _normalize_pair_filter(
    pairs: Iterable[tuple[str, str]] | None,
    name: str,
) -> list[tuple[str, str]] | None:
    if pairs is None:
        return None
    normalized: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in pairs:
        if not isinstance(item, tuple) or len(item) != 2:
            raise TypeError(f"{name} items must be (child, parent) tuples.")
        child = str(item[0]).strip()
        parent = str(item[1]).strip()
        if not child or not parent:
            raise ValueError(f"{name} tuples cannot contain empty strings.")
        pair = (child, parent)
        if pair not in seen:
            seen.add(pair)
            normalized.append(pair)
    if not normalized:
        raise ValueError(f"{name} cannot be empty.")
    return normalized


def _display_name_rank(text: str) -> tuple[int, int, int, str]:
    is_title = 0 if text == text.title() else 1
    has_upper = 0 if any(ch.isupper() for ch in text) else 1
    is_all_upper = 1 if (len(text) > 1 and text.isupper()) else 0
    return (is_title, has_upper, is_all_upper, text)


def _resolve_river_targets(
    work: pd.DataFrame,
    river_items: list[str] | None,
) -> set[str] | None:
    if river_items is None:
        return None
    river_lookup: dict[str, str] = {}
    if not work.empty and "river" in work.columns:
        unique_rivers = sorted({str(val) for val in work["river"].dropna().tolist() if str(val)})
        for display in unique_rivers:
            river_lookup.setdefault(display.lower(), display)
    targets: set[str] = set()
    for raw_river in river_items:
        key = raw_river.strip().lower()
        if key not in river_lookup:
            suggestion = format_suggestions(key, river_lookup, cutoff=0.55)
            raise LocationNotFoundError(f"Unknown river {raw_river!r}.{suggestion}")
        targets.add(key)
    return targets


class DischargeCatalog(RemoteParquetStore):
    _store_dir_name = _CATALOG_DIR_NAME
    _parquet_file_name = _CATALOG_FILE_NAME
    _meta_file_name = _META_FILE_NAME
    _meta_version = _META_VERSION
    _resource_label = "discharge catalog"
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
    def empty_frame(*, include_routing: bool = False) -> pd.DataFrame:
        cols = CATALOG_COLUMNS if include_routing else PUBLIC_CATALOG_COLUMNS
        data: dict[str, pd.Series] = {}
        for col in cols:
            if col in _CATALOG_FLOAT_COLUMNS:
                data[col] = pd.Series(dtype="float64")
            else:
                data[col] = pd.Series(dtype="object")
        return pd.DataFrame(data, columns=cols)

    @property
    def catalog_url(self) -> str:
        resolved = resolve_discharge_catalog_url(self._catalog_url_override)
        return resolved if resolved is not None else DEFAULT_DISCHARGE_CATALOG_URL

    def _resolve_url(self) -> str:
        return self.catalog_url

    def _normalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return _normalize_catalog_frame(df)

    def _validate_downloaded_frame(self, frame: pd.DataFrame, url: str) -> None:
        codes = frame["station_code"].fillna("").str.strip()
        if not (codes != "").any():
            raise DataNotAvailableError(
                f"Invalid discharge catalog from {url!r}: no row with station_code."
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
        include_routing: bool = False,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        frame = self._load_frame(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=proxies,
            session=session,
        )
        cols = CATALOG_COLUMNS if include_routing else PUBLIC_CATALOG_COLUMNS
        return frame[cols].copy()

    def query(
        self,
        df: pd.DataFrame | None = None,
        *,
        station: str | Iterable[str] | pd.DataFrame | None = None,
        states: str | Iterable[str] | None = None,
        districts: Iterable[tuple[str, str]] | None = None,
        basins: str | Iterable[str] | None = None,
        sub_basins: Iterable[tuple[str, str]] | None = None,
        river: str | Iterable[str] | None = None,
        agency: str | Iterable[str] | None = None,
        mode: str = "all",
        search: str | None = None,
        near: tuple[float, float, float] | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        geometry: Any = None,
        include_routing: bool = False,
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
        state_items = normalize_str_or_iterable(states, "states")
        district_pairs = _normalize_pair_filter(districts, "districts")
        basin_items = normalize_str_or_iterable(basins, "basins")
        sub_basin_pairs = _normalize_pair_filter(sub_basins, "sub_basins")
        river_items = normalize_str_or_iterable(river, "river")
        agency_items = normalize_agency_filter(agency)
        normalized_mode = validate_mode(mode)
        target_mode = None if normalized_mode == "all" else normalized_mode
        target_agencies = (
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

        target_rivers = _resolve_river_targets(work, river_items)
        out_cols = CATALOG_COLUMNS if include_routing else PUBLIC_CATALOG_COLUMNS
        if work.empty:
            return self.empty_frame(include_routing=include_routing)

        mask = pd.Series(True, index=work.index, dtype="bool")

        if target_codes is not None:
            mask &= work["station_code"].isin(set(target_codes))

        if district_pairs is not None:
            st_lower = work["state"].fillna("").str.lower()
            dist_lower = work["district"].fillna("").str.lower()
            pair_mask = pd.Series(False, index=work.index, dtype="bool")
            for dist_name, st_name in district_pairs:
                pair_mask |= (dist_lower == dist_name.lower()) & (st_lower == st_name.lower())
            mask &= pair_mask
        elif state_items is not None:
            mask &= work["state"].fillna("").str.lower().isin({s.lower() for s in state_items})

        if sub_basin_pairs is not None:
            basin_lower = work["basin"].fillna("").str.lower()
            sb_lower = work["sub_basin"].fillna("").str.lower()
            sb_mask = pd.Series(False, index=work.index, dtype="bool")
            for sb_name, basin_name in sub_basin_pairs:
                sb_mask |= (sb_lower == sb_name.lower()) & (basin_lower == basin_name.lower())
            mask &= sb_mask
        elif basin_items is not None:
            mask &= work["basin"].fillna("").str.lower().isin({b.lower() for b in basin_items})

        if target_rivers is not None:
            mask &= work["river"].fillna("").str.lower().isin(target_rivers)

        if target_agencies is not None:
            mask &= work["agency"].fillna("").str.lower().isin(target_agencies)

        if target_mode is not None:
            mask &= work["mode"].fillna("").str.lower().eq(target_mode)

        if search is not None:
            needle = search.strip().lower()
            if needle:
                name_match = work["station_name"].fillna("").str.lower().str.contains(
                    needle, regex=False, na=False
                )
                code_match = work["station_code"].fillna("").str.lower().str.contains(
                    needle, regex=False, na=False
                )
                river_match = work["river"].fillna("").str.lower().str.contains(
                    needle, regex=False, na=False
                )
                mask &= name_match | code_match | river_match

        filtered = work.loc[mask].copy()
        if filtered.empty:
            return self.empty_frame(include_routing=include_routing)

        result = _apply_spatial_filters(
            filtered,
            validated_near=validated_near,
            validated_bbox=validated_bbox,
            validated_geom=validated_geom,
            include_distance=False,
        )
        return result[out_cols].reset_index(drop=True)

    def locations_frame(
        self,
        level: str = "river",
        *,
        state: str | None = None,
        basin: str | None = None,
        search: str | None = None,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
    ) -> pd.DataFrame:
        normalized_level = level.strip().lower() if isinstance(level, str) else ""
        if normalized_level != "river":
            raise ValueError(f"Invalid level {level!r}. Expected 'river'.")
        if state is not None and not isinstance(state, str):
            raise TypeError(f"Unsupported state type: {type(state).__name__}")
        if basin is not None and not isinstance(basin, str):
            raise TypeError(f"Unsupported basin type: {type(basin).__name__}")
        if search is not None and not isinstance(search, str):
            raise TypeError(f"Unsupported search type: {type(search).__name__}")

        empty_loc = pd.DataFrame(
            {
                "river": pd.Series(dtype="object"),
                "basin": pd.Series(dtype="object"),
                "station_count": pd.Series(dtype="int64"),
            },
            columns=["river", "basin", "station_count"],
        )

        work = self._load_frame(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=proxies,
        )
        if work.empty:
            return empty_loc

        mask = work["river"].notna() & (work["river"].fillna("").str.strip() != "")
        if state is not None:
            st_key = state.strip().lower()
            mask &= work["state"].fillna("").str.lower() == st_key
        if basin is not None:
            bs_key = basin.strip().lower()
            mask &= work["basin"].fillna("").str.lower() == bs_key
        if search is not None:
            needle = search.strip().lower()
            if needle:
                rv_match = work["river"].fillna("").str.lower().str.contains(
                    needle, regex=False, na=False
                )
                bs_match = work["basin"].fillna("").str.lower().str.contains(
                    needle, regex=False, na=False
                )
                mask &= rv_match | bs_match

        filtered = work.loc[mask, ["river", "basin"]]
        if filtered.empty:
            return empty_loc

        counts: dict[tuple[str, str], int] = {}
        river_names: dict[tuple[str, str], str] = {}
        basin_names: dict[tuple[str, str], str | None] = {}
        for rv_val, bs_val in filtered.itertuples(index=False, name=None):
            rv = str(rv_val).strip()
            bs = None if (bs_val is None or pd.isna(bs_val)) else str(bs_val).strip() or None
            key = (rv.lower(), bs.lower() if bs else "")
            counts[key] = counts.get(key, 0) + 1
            if key not in river_names or _display_name_rank(rv) < _display_name_rank(river_names[key]):
                river_names[key] = rv
            if key not in basin_names:
                basin_names[key] = bs
            elif bs is not None and basin_names[key] is not None:
                if _display_name_rank(bs) < _display_name_rank(basin_names[key]):
                    basin_names[key] = bs

        ordered = sorted(
            (
                (river_names[key], basin_names[key], cnt)
                for key, cnt in counts.items()
            ),
            key=lambda item: (item[1] is None, "" if item[1] is None else item[1], item[0]),
        )
        rows = [{"river": rv, "basin": bs, "station_count": cnt} for rv, bs, cnt in ordered]
        out = pd.DataFrame(rows, columns=["river", "basin", "station_count"])
        out["river"] = out["river"].astype("object")
        out["basin"] = out["basin"].astype("object").where(out["basin"].notna(), None)
        out["station_count"] = out["station_count"].astype("int64")
        return out.reset_index(drop=True)


__all__ = [
    "CATALOG_COLUMNS",
    "DEFAULT_DISCHARGE_CATALOG_URL",
    "DischargeCatalog",
    "PUBLIC_CATALOG_COLUMNS",
    "ROUTING_COLUMNS",
    "load_discharge_lookup_exceptions",
    "resolve_wris_discharge_code",
]
