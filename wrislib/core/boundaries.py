from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd

from ..config import DEFAULT_BOUNDARY_VERSION, resolve_boundary_url, resolve_boundary_version
from ..exceptions import AmbiguousLocationError, DataNotAvailableError, LocationNotFoundError
from .client import build_proxy_dict
from .inputs import normalize_str_or_iterable
from .matching import format_suggestions
from .store import (
    FileMemoCache,
    RemoteJsonStore,
    RemoteParquetStore,
    is_http_url,
    validate_cache_flags,
)

ADMIN_BOUNDARY_COLUMNS: list[str] = ["state", "district"]
BASIN_BOUNDARY_COLUMNS: list[str] = ["basin", "sub_basin"]
STATION_BOUNDARY_COLUMNS: list[str] = [
    "station_code",
    "state",
    "district",
    "basin",
    "sub_basin",
]

_STATION_SCHEMA: tuple[tuple[str, str], ...] = tuple(
    (col, "object") for col in STATION_BOUNDARY_COLUMNS
)
_PUNCTUATION_RE = re.compile(r"[.,\-'()]")
_SPACES_RE = re.compile(r"\s+")
_VALID_LEVELS: tuple[str, ...] = ("state", "district", "basin", "sub_basin")
_STATIONS_MEMO = FileMemoCache(maxsize=8)
_INDEX_MEMO = FileMemoCache(maxsize=8)


def normalize_boundary_name(text: str) -> str:
    if not isinstance(text, str):
        raise TypeError(f"Expected a string, got {type(text).__name__}")
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = stripped.lower().replace("&", " and ")
    return _SPACES_RE.sub(" ", _PUNCTUATION_RE.sub(" ", lowered)).strip()


def _join_base_and_file(base: str, filename: str) -> str:
    if is_http_url(base) or urlparse(base).scheme.lower() == "file":
        return f"{base.rstrip('/')}/{filename}"
    return str(Path(base).expanduser() / filename)


def _typed_frame(
    rows: list[dict[str, Any]],
    schema: tuple[tuple[str, str], ...],
) -> pd.DataFrame:
    cols = [col for col, _ in schema]
    if not rows:
        return pd.DataFrame({col: pd.Series(dtype=dtype) for col, dtype in schema}, columns=cols)
    df = pd.DataFrame(rows, columns=cols)
    for col, dtype in schema:
        if dtype == "Int64":
            df[col] = pd.array(df[col].tolist(), dtype="Int64")
        elif dtype != "object":
            df[col] = df[col].astype(dtype)
    return df


def _normalize_stations_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None:
        return _typed_frame([], _STATION_SCHEMA)
    missing = [col for col in STATION_BOUNDARY_COLUMNS if col not in df.columns]
    if missing:
        raise DataNotAvailableError(
            f"Invalid boundary stations parquet: missing required column(s): {missing}"
        )
    if df.empty:
        return _typed_frame([], _STATION_SCHEMA)
    work = df[STATION_BOUNDARY_COLUMNS].copy()
    for col in STATION_BOUNDARY_COLUMNS:
        series = work[col]
        work[col] = series.astype(str).str.strip().astype("object").where(~series.isna(), None)
    return work[STATION_BOUNDARY_COLUMNS].reset_index(drop=True)


@dataclass(frozen=True)
class _TopLevelIndex:
    names: tuple[str, ...]
    lookup: dict[str, str]
    official_candidates: dict[str, str]
    search_keys: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class _ChildLevelIndex:
    records: tuple[tuple[Any, ...], ...]
    lookup: dict[str, tuple[tuple[str, str], ...]]
    official_by_norm: dict[str, tuple[tuple[str, str], ...]]
    search_keys: dict[tuple[str, str], tuple[str, ...]]
    count_by_parent: dict[str, int]


@dataclass(frozen=True)
class _CompiledBoundaryIndex:
    meta: dict[str, Any]
    states: _TopLevelIndex
    districts: _ChildLevelIndex
    split_districts: dict[str, tuple[str, tuple[str, ...]]]
    newer_districts: dict[str, tuple[str, str, str]]
    not_districts: dict[str, tuple[str, str, str]]
    basins: _TopLevelIndex
    sub_basins: _ChildLevelIndex


def _append_unique(bucket: dict[Any, list[Any]], key: Any, value: Any) -> None:
    if not key:
        return
    items = bucket.setdefault(key, [])
    if value not in items:
        items.append(value)


def _freeze_pair_buckets(
    buckets: dict[str, list[tuple[str, str]]],
) -> dict[str, tuple[tuple[str, str], ...]]:
    return {
        key: tuple(sorted(vals, key=lambda item: (item[1], item[0])))
        for key, vals in buckets.items()
    }


def _compile_top_level(
    raw_names: Iterable[Any],
    raw_aliases: dict[str, Any] | None,
) -> _TopLevelIndex:
    names = tuple(sorted({str(name).strip() for name in raw_names if str(name).strip()}))
    official_candidates: dict[str, str] = {}
    lookup: dict[str, str] = {}
    keys_map: dict[str, list[str]] = {}
    for name in names:
        norm = normalize_boundary_name(name)
        official_candidates[norm] = name
        lookup[norm] = name
        _append_unique(keys_map, name, norm)
    for raw_alias, target in (raw_aliases or {}).items():
        norm = normalize_boundary_name(raw_alias)
        target_name = str(target).strip()
        if norm and target_name:
            lookup[norm] = target_name
            _append_unique(keys_map, target_name, norm)
    return _TopLevelIndex(
        names=names,
        lookup=lookup,
        official_candidates=official_candidates,
        search_keys={key: tuple(vals) for key, vals in keys_map.items()},
    )


def _compile_child_level(
    raw_records: Iterable[tuple[Any, ...]],
    alias_pairs: Iterable[tuple[str, tuple[str, str]]],
    extra_search_keys: Iterable[tuple[tuple[str, str], str]] = (),
) -> _ChildLevelIndex:
    deduped: list[tuple[Any, ...]] = []
    seen: set[tuple[str, str]] = set()
    for record in raw_records:
        pair = (record[0], record[1])
        if pair[0] and pair[1] and pair not in seen:
            seen.add(pair)
            deduped.append(record)
    ordered = tuple(sorted(deduped, key=lambda item: (item[1], item[0])))
    official_buckets: dict[str, list[tuple[str, str]]] = {}
    lookup_buckets: dict[str, list[tuple[str, str]]] = {}
    keys_map: dict[tuple[str, str], list[str]] = {}
    counts: Counter[str] = Counter()
    for record in ordered:
        pair = (record[0], record[1])
        norm = normalize_boundary_name(pair[0])
        counts[pair[1]] += 1
        _append_unique(official_buckets, norm, pair)
        _append_unique(lookup_buckets, norm, pair)
        _append_unique(keys_map, pair, norm)
    for norm, pair in alias_pairs:
        if norm:
            _append_unique(lookup_buckets, norm, pair)
            _append_unique(keys_map, pair, norm)
    for pair, norm in extra_search_keys:
        if norm:
            _append_unique(keys_map, pair, norm)
    return _ChildLevelIndex(
        records=ordered,
        lookup=_freeze_pair_buckets(lookup_buckets),
        official_by_norm=_freeze_pair_buckets(official_buckets),
        search_keys={key: tuple(vals) for key, vals in keys_map.items()},
        count_by_parent=dict(counts),
    )


def _parse_district_notes(raw: Any) -> dict[str, tuple[str, str, str]]:
    parsed: dict[str, tuple[str, str, str]] = {}
    for raw_key, entry in (raw or {}).items():
        if not isinstance(entry, dict):
            continue
        norm = normalize_boundary_name(raw_key)
        name = str(entry.get("name", "")).strip()
        s_name = str(entry.get("state", "")).strip()
        parent = str(entry.get("parent_district", "")).strip()
        if norm and name and s_name and parent:
            parsed[norm] = (name, s_name, parent)
    return parsed


def _parse_split_districts(
    raw: Any,
) -> tuple[dict[str, tuple[str, tuple[str, ...]]], list[tuple[tuple[str, str], str]]]:
    splits: dict[str, tuple[str, tuple[str, ...]]] = {}
    search_keys: list[tuple[tuple[str, str], str]] = []
    for raw_key, entry in (raw or {}).items():
        if not isinstance(entry, dict):
            continue
        norm = normalize_boundary_name(raw_key)
        s_name = str(entry.get("state", "")).strip()
        children = tuple(
            str(item).strip() for item in (entry.get("districts") or []) if str(item).strip()
        )
        if norm and s_name and children:
            splits[norm] = (s_name, children)
            search_keys.extend(((child, s_name), norm) for child in children)
    return splits, search_keys


def _compile_index(payload: Any) -> _CompiledBoundaryIndex:
    if not isinstance(payload, dict):
        raise DataNotAvailableError("Invalid boundary index JSON: expected an object.")
    missing = [key for key in ("meta", "states", "districts", "basins", "sub_basins") if key not in payload]
    if missing:
        raise DataNotAvailableError(
            f"Invalid boundary index JSON: missing required key(s): {missing}"
        )

    raw_districts = [
        (
            str(e.get("district", "")).strip(),
            str(e.get("state", "")).strip(),
            int(e["lgd_code"]) if e.get("lgd_code") is not None else None,
        )
        for e in payload["districts"]
        if isinstance(e, dict)
    ]
    district_aliases = [
        (normalize_boundary_name(raw_alias), (d_name, s_name))
        for raw_alias, targets in (payload.get("district_aliases") or {}).items()
        if isinstance(targets, list)
        for e in targets
        if isinstance(e, dict)
        and (d_name := str(e.get("district", "")).strip())
        and (s_name := str(e.get("state", "")).strip())
    ]
    split_districts, split_search_keys = _parse_split_districts(payload.get("split_districts"))

    raw_sub_basins = [
        (str(e.get("sub_basin", "")).strip(), str(e.get("basin", "")).strip())
        for e in payload["sub_basins"]
        if isinstance(e, dict)
    ]
    sb_parents: dict[str, list[str]] = {}
    for sb_name, b_name in raw_sub_basins:
        if sb_name and b_name:
            _append_unique(sb_parents, sb_name, b_name)
    sb_aliases = [
        (normalize_boundary_name(raw_alias), (target_sb, b_name))
        for raw_alias, target in (payload.get("sub_basin_aliases") or {}).items()
        if (target_sb := str(target).strip())
        for b_name in sb_parents.get(target_sb, [])
    ]

    return _CompiledBoundaryIndex(
        meta=dict(payload["meta"]) if isinstance(payload["meta"], dict) else {},
        states=_compile_top_level(payload["states"], payload.get("state_aliases")),
        districts=_compile_child_level(raw_districts, district_aliases, split_search_keys),
        split_districts=split_districts,
        newer_districts=_parse_district_notes(payload.get("newer_districts")),
        not_districts=_parse_district_notes(payload.get("not_districts")),
        basins=_compile_top_level(payload["basins"], payload.get("basin_aliases")),
        sub_basins=_compile_child_level(raw_sub_basins, sb_aliases),
    )


class _BoundaryStoreMixin:
    _source_noun: str = "boundary"
    _kind: str = ""
    _ext: str = ""
    _store_memo: FileMemoCache | None = None

    def __init__(
        self,
        *,
        version: str,
        url_resolver: Any,
        cache_dir: str | Path | None,
        ttl_hours: float,
        timeout: float | None,
    ) -> None:
        self._store_dir_name = str(Path("boundaries") / version)
        self._file_name = f"boundaries_{version}_{self._kind}.{self._ext}"
        self._meta_file_name = f"boundaries_{version}_{self._kind}.meta.json"
        self._resource_label = f"boundary {version} {self._kind}"
        self._url_resolver = url_resolver
        super().__init__(
            cache_dir=cache_dir, ttl_hours=ttl_hours, timeout=timeout, memo=self._store_memo
        )

    def _resolve_url(self) -> str:
        return str(self._url_resolver())


class _BoundaryStationsStore(_BoundaryStoreMixin, RemoteParquetStore):
    _kind = "stations"
    _ext = "parquet"
    _store_memo = _STATIONS_MEMO

    def _normalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return _normalize_stations_frame(df)

    def _validate_downloaded_frame(self, frame: pd.DataFrame, url: str) -> None:
        if not (frame["station_code"].fillna("").str.strip() != "").any():
            raise DataNotAvailableError(
                f"Invalid boundary stations parquet from {url!r}: no row with station_code."
            )


class _BoundaryIndexStore(_BoundaryStoreMixin, RemoteJsonStore):
    _kind = "index"
    _ext = "json"
    _store_memo = _INDEX_MEMO

    def _normalize_payload(self, payload: Any) -> _CompiledBoundaryIndex:
        return _compile_index(payload)


def _pair_fuzzy_candidates(
    by_norm: dict[str, tuple[tuple[str, str], ...]],
    allowed_parents: set[str] | None,
) -> dict[str, str]:
    candidates: dict[str, str] = {}
    for norm, pairs in by_norm.items():
        scoped = (
            tuple((c, p) for c, p in pairs if p in allowed_parents)
            if allowed_parents is not None
            else pairs
        )
        if len(scoped) == 1:
            candidates[norm] = scoped[0][0]
        elif len(scoped) > 1:
            candidates[norm] = ", ".join(f"{c} ({p})" for c, p in scoped)
    return candidates


def _matches_search(
    keys: tuple[str, ...], display: str, norm_search: str, raw_search: str
) -> bool:
    if not norm_search and not raw_search:
        return True
    if raw_search and raw_search in display.lower():
        return True
    return bool(norm_search and any(norm_search in key for key in keys))


def _resolve_top_level(level: _TopLevelIndex, name: str, label: str) -> str:
    if not isinstance(name, str):
        raise TypeError(f"{label} must be a string, got {type(name).__name__}")
    key = normalize_boundary_name(name)
    if not key:
        raise LocationNotFoundError(f"Unknown {label} {name!r}.")
    hit = level.lookup.get(key)
    if hit is not None:
        return hit
    suggestion = format_suggestions(key, level.official_candidates) or format_suggestions(
        key, level.lookup
    )
    raise LocationNotFoundError(f"Unknown {label} {name!r}.{suggestion}")


def _resolve_many_top(
    level: _TopLevelIndex, items: list[str] | None, label: str
) -> list[str] | None:
    return [_resolve_top_level(level, item, label) for item in items] if items is not None else None


def _resolve_child_level(
    level: _ChildLevelIndex,
    name: str,
    resolved_parents: list[str] | None,
    *,
    label: str,
    parent_kwarg: str,
    child_kwarg: str,
    on_missing: Callable[[str, set[str] | None], None] | None = None,
) -> tuple[str, str]:
    if not isinstance(name, str):
        raise TypeError(f"{label} must be a string, got {type(name).__name__}")
    key = normalize_boundary_name(name)
    if not key:
        raise LocationNotFoundError(f"Unknown {label} {name!r}.")

    parent_set = set(resolved_parents) if resolved_parents is not None else None
    matches = level.lookup.get(key, ())
    scoped = (
        tuple((c, p) for c, p in matches if p in parent_set) if parent_set is not None else matches
    )
    if len(scoped) == 1:
        return scoped[0]
    if len(scoped) > 1:
        options = ", ".join(f"{c} ({p})" for c, p in scoped)
        raise AmbiguousLocationError(
            f"{label.capitalize()} {name!r} is ambiguous: {options}. "
            f"Specify {parent_kwarg}=, e.g. {child_kwarg}={name!r}, {parent_kwarg}={scoped[0][1]!r}."
        )
    if parent_set is not None and matches:
        found = ", ".join(f"{c} ({p})" for c, p in matches)
        raise LocationNotFoundError(
            f"No {label} named {name!r} in {', '.join(resolved_parents or ())}. Found: {found}."
        )

    if on_missing is not None:
        on_missing(key, parent_set)

    suggestion = format_suggestions(
        key, _pair_fuzzy_candidates(level.official_by_norm, parent_set)
    ) or format_suggestions(key, _pair_fuzzy_candidates(level.lookup, parent_set))
    if resolved_parents is not None:
        raise LocationNotFoundError(
            f"No {label} named {name!r} in {', '.join(resolved_parents)}.{suggestion}"
        )
    raise LocationNotFoundError(f"Unknown {label} {name!r}.{suggestion}")


def _raise_district_hint(
    index: _CompiledBoundaryIndex,
    *,
    version: str,
    name: str,
    key: str,
    resolved_states: list[str] | None,
    state_set: set[str] | None,
) -> None:
    states_label = ", ".join(resolved_states or ())
    if (split_entry := index.split_districts.get(key)) is not None:
        split_state, children = split_entry
        children_label = ", ".join(children)
        if state_set is None or split_state in state_set:
            raise AmbiguousLocationError(
                f"{name!r} was split into: {children_label} ({split_state}). "
                "Specify one or pass a list."
            )
        raise LocationNotFoundError(
            f"No district named {name!r} in {states_label}. "
            f"Found split district in {split_state}: {children_label}."
        )

    if (hit := index.not_districts.get(key)) is not None:
        entry_name, entry_state, parent = hit
        if state_set is None or entry_state in state_set:
            raise LocationNotFoundError(
                f"{entry_name!r} is not a separate district in boundary version "
                f"{version!r}; it is part of {parent!r} ({entry_state})."
            )
        raise LocationNotFoundError(
            f"No district named {name!r} in {states_label}. "
            f"{entry_name!r} is part of {parent!r} ({entry_state})."
        )

    if (hit := index.newer_districts.get(key)) is not None:
        entry_name, entry_state, parent = hit
        detail = (
            f"{entry_name!r} ({entry_state}) is newer than boundary version "
            f"{version!r}; use parent district={parent!r}."
        )
        if state_set is None or entry_state in state_set:
            raise LocationNotFoundError(detail)
        raise LocationNotFoundError(f"No district named {name!r} in {states_label}. {detail}")


class BoundaryPlugin:
    def __init__(
        self,
        version: str | None = None,
        base_url: str | Path | None = None,
        cache_dir: str | Path | None = None,
        ttl_days: float = 30.0,
        timeout: float | None = None,
    ) -> None:
        if float(ttl_days) < 0.0:
            raise ValueError("ttl_days must be non-negative")
        self.version: str = resolve_boundary_version(version)
        self._base_url_override: str | Path | None = base_url
        self.ttl_days: float = float(ttl_days)
        self._timeout_override: float | None = float(timeout) if timeout is not None else None
        store_kwargs = dict(
            version=self.version,
            cache_dir=cache_dir,
            ttl_hours=self.ttl_days * 24.0,
            timeout=self._timeout_override,
        )
        self._stations_store = _BoundaryStationsStore(
            url_resolver=lambda: self.stations_url, **store_kwargs
        )
        self._index_store = _BoundaryIndexStore(
            url_resolver=lambda: self.index_url, **store_kwargs
        )

    @property
    def base_url(self) -> str:
        return resolve_boundary_url(self._base_url_override)

    @property
    def stations_url(self) -> str:
        return _join_base_and_file(self.base_url, f"boundaries_{self.version}_stations.parquet")

    @property
    def index_url(self) -> str:
        return _join_base_and_file(self.base_url, f"boundaries_{self.version}_index.json")

    @property
    def stations_path(self) -> Path:
        return self._stations_store.parquet_path

    @property
    def index_path(self) -> Path:
        return self._index_store.json_path

    def _load_index(
        self, *, cache: bool = True, offline: bool = False, refresh: bool = False, proxy: str | None = None
    ) -> _CompiledBoundaryIndex:
        return self._index_store.load(
            cache=cache, offline=offline, refresh=refresh, proxies=build_proxy_dict(proxy)
        )

    def _load_stations(
        self, *, cache: bool = True, offline: bool = False, refresh: bool = False, proxy: str | None = None
    ) -> pd.DataFrame:
        return self._stations_store.load(
            cache=cache, offline=offline, refresh=refresh, proxies=build_proxy_dict(proxy)
        )

    def _resolve_district_in(
        self, index: _CompiledBoundaryIndex, name: str, resolved_states: list[str] | None
    ) -> tuple[str, str]:
        return _resolve_child_level(
            index.districts,
            name,
            resolved_states,
            label="district",
            parent_kwarg="state",
            child_kwarg="district",
            on_missing=lambda key, state_set: _raise_district_hint(
                index,
                version=self.version,
                name=name,
                key=key,
                resolved_states=resolved_states,
                state_set=state_set,
            ),
        )

    def _resolve_sub_basin_in(
        self, index: _CompiledBoundaryIndex, name: str, resolved_basins: list[str] | None
    ) -> tuple[str, str]:
        return _resolve_child_level(
            index.sub_basins,
            name,
            resolved_basins,
            label="sub-basin",
            parent_kwarg="basin",
            child_kwarg="sub_basin",
        )

    def resolve_state(
        self, name: str, *, cache: bool = True, offline: bool = False, refresh: bool = False, proxy: str | None = None
    ) -> str:
        if not isinstance(name, str):
            raise TypeError(f"state must be a string, got {type(name).__name__}")
        index = self._load_index(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
        return _resolve_top_level(index.states, name, "state")

    def resolve_district(
        self,
        name: str,
        *,
        states: str | Iterable[str] | None = None,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxy: str | None = None,
    ) -> tuple[str, str]:
        if not isinstance(name, str):
            raise TypeError(f"district must be a string, got {type(name).__name__}")
        state_items = normalize_str_or_iterable(states, "states")
        index = self._load_index(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
        return self._resolve_district_in(index, name, _resolve_many_top(index.states, state_items, "state"))

    def resolve_basin(
        self, name: str, *, cache: bool = True, offline: bool = False, refresh: bool = False, proxy: str | None = None
    ) -> str:
        if not isinstance(name, str):
            raise TypeError(f"basin must be a string, got {type(name).__name__}")
        index = self._load_index(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
        return _resolve_top_level(index.basins, name, "basin")

    def resolve_sub_basin(
        self,
        name: str,
        *,
        basins: str | Iterable[str] | None = None,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxy: str | None = None,
    ) -> tuple[str, str]:
        if not isinstance(name, str):
            raise TypeError(f"sub-basin must be a string, got {type(name).__name__}")
        basin_items = normalize_str_or_iterable(basins, "basins")
        index = self._load_index(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
        return self._resolve_sub_basin_in(index, name, _resolve_many_top(index.basins, basin_items, "basin"))

    def query_stations(
        self,
        *,
        state: str | Iterable[str] | None = None,
        district: str | Iterable[str] | None = None,
        basin: str | Iterable[str] | None = None,
        sub_basin: str | Iterable[str] | None = None,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxy: str | None = None,
    ) -> tuple[pd.DataFrame, list[str]]:
        validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
        state_items = normalize_str_or_iterable(state, "state")
        district_items = normalize_str_or_iterable(district, "district")
        basin_items = normalize_str_or_iterable(basin, "basin")
        sub_basin_items = normalize_str_or_iterable(sub_basin, "sub_basin")

        attached_columns: list[str] = []
        if state_items is not None or district_items is not None:
            attached_columns.extend(ADMIN_BOUNDARY_COLUMNS)
        if basin_items is not None or sub_basin_items is not None:
            attached_columns.extend(BASIN_BOUNDARY_COLUMNS)
        if not attached_columns:
            raise ValueError(
                "Specify at least one boundary filter: state, district, basin, or sub_basin."
            )

        index = self._load_index(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
        resolved_states = _resolve_many_top(index.states, state_items, "state")
        resolved_districts = (
            [self._resolve_district_in(index, item, resolved_states) for item in district_items]
            if district_items is not None
            else None
        )
        resolved_basins = _resolve_many_top(index.basins, basin_items, "basin")
        resolved_sub_basins = (
            [self._resolve_sub_basin_in(index, item, resolved_basins) for item in sub_basin_items]
            if sub_basin_items is not None
            else None
        )

        stations_df = self._load_stations(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
        out_cols = ["station_code", *attached_columns]
        if stations_df.empty:
            return _typed_frame([], tuple((col, "object") for col in out_cols)), attached_columns

        mask = pd.Series(True, index=stations_df.index, dtype="bool")
        if resolved_districts is not None:
            pair_mask = pd.Series(False, index=stations_df.index, dtype="bool")
            for dist_name, st_name in resolved_districts:
                pair_mask |= (stations_df["district"] == dist_name) & (stations_df["state"] == st_name)
            mask &= pair_mask
        elif resolved_states is not None:
            mask &= stations_df["state"].isin(set(resolved_states))

        if resolved_sub_basins is not None:
            if resolved_basins is not None:
                sb_pair_mask = pd.Series(False, index=stations_df.index, dtype="bool")
                for sb_name, basin_name in resolved_sub_basins:
                    sb_pair_mask |= (
                        (stations_df["sub_basin"] == sb_name)
                        & (stations_df["basin"] == basin_name)
                    )
                mask &= sb_pair_mask
            else:
                mask &= stations_df["sub_basin"].isin(
                    {sb_name for sb_name, _ in resolved_sub_basins}
                )
        elif resolved_basins is not None:
            mask &= stations_df["basin"].isin(set(resolved_basins))

        return stations_df.loc[mask, out_cols].reset_index(drop=True), attached_columns

    def locations_frame(
        self,
        level: str = "state",
        *,
        state: str | None = None,
        basin: str | None = None,
        search: str | None = None,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxy: str | None = None,
    ) -> pd.DataFrame:
        validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
        normalized_level = level.strip().lower() if isinstance(level, str) else ""
        if normalized_level not in _VALID_LEVELS:
            raise ValueError(f"Invalid level {level!r}. Choose one of: {', '.join(_VALID_LEVELS)}.")
        if search is not None and not isinstance(search, str):
            raise TypeError(f"Unsupported search type: {type(search).__name__}")
        if state is not None and not isinstance(state, str):
            raise TypeError(f"Unsupported state type: {type(state).__name__}")
        if basin is not None and not isinstance(basin, str):
            raise TypeError(f"Unsupported basin type: {type(basin).__name__}")
        if normalized_level in ("state", "district") and basin is not None:
            raise ValueError(
                f"Cannot filter level={normalized_level!r} by basin=. Use level='basin' or level='sub_basin'."
            )
        if normalized_level in ("basin", "sub_basin") and state is not None:
            raise ValueError(
                f"Cannot filter level={normalized_level!r} by state=. Use level='state' or level='district'."
            )

        index = self._load_index(cache=cache, offline=offline, refresh=refresh, proxy=proxy)
        norm_search = normalize_boundary_name(search) if search is not None else ""
        raw_search = search.strip().lower() if search is not None else ""

        if normalized_level in ("state", "basin"):
            is_state = normalized_level == "state"
            top = index.states if is_state else index.basins
            counts = (index.districts if is_state else index.sub_basins).count_by_parent
            parent_arg = state if is_state else basin
            target = _resolve_top_level(top, parent_arg, normalized_level) if parent_arg is not None else None
            count_col = "district_count" if is_state else "sub_basin_count"
            rows = [
                {normalized_level: name, count_col: counts.get(name, 0)}
                for name in top.names
                if (target is None or name == target)
                and _matches_search(
                    top.search_keys.get(name, (normalize_boundary_name(name),)),
                    name,
                    norm_search,
                    raw_search,
                )
            ]
            return _typed_frame(rows, ((normalized_level, "object"), (count_col, "int64")))

        is_district = normalized_level == "district"
        parent_level = index.states if is_district else index.basins
        child_level = index.districts if is_district else index.sub_basins
        parent_arg = state if is_district else basin
        target_parent = (
            _resolve_top_level(parent_level, parent_arg, "state" if is_district else "basin")
            if parent_arg is not None
            else None
        )
        rows = [
            {"state": rec[1], "district": rec[0], "lgd_code": rec[2]}
            if is_district
            else {"basin": rec[1], "sub_basin": rec[0]}
            for rec in child_level.records
            if (target_parent is None or rec[1] == target_parent)
            and _matches_search(
                child_level.search_keys.get((rec[0], rec[1]), (normalize_boundary_name(rec[0]),)),
                rec[0],
                norm_search,
                raw_search,
            )
        ]
        schema = (
            (("state", "object"), ("district", "object"), ("lgd_code", "Int64"))
            if is_district
            else (("basin", "object"), ("sub_basin", "object"))
        )
        return _typed_frame(rows, schema)

    def info(
        self, *, cache: bool = True, offline: bool = False, refresh: bool = False, proxy: str | None = None
    ) -> dict[str, Any]:
        return dict(self._load_index(cache=cache, offline=offline, refresh=refresh, proxy=proxy).meta)


__all__ = [
    "ADMIN_BOUNDARY_COLUMNS",
    "BASIN_BOUNDARY_COLUMNS",
    "BoundaryPlugin",
    "DEFAULT_BOUNDARY_VERSION",
    "STATION_BOUNDARY_COLUMNS",
    "normalize_boundary_name",
]
