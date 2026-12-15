from __future__ import annotations

import json
import math
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from types import TracebackType
from typing import Any

import numpy as np
import pandas as pd
import requests

from ..adapters.base import clip_date_range
from ..adapters.engine import (
    _parse_date,
    _validate_out_path,
)
from ..config import WrisConfig, get_config
from ..core.basins import get_basin_registry
from ..core.cache import (
    ChunkCache,
    commit_refreshed_chunk,
    ist_today,
    validate_cache_flags,
    warn_offline_incomplete_periods,
)
from ..core.client import (
    DEFAULT_USER_AGENT,
    RETRY_DELAYS,
    TokenBucket,
    _extract_http_error_message,
    _has_env_proxy,
    _is_tcp_connect_timeout,
    _resolve_client_proxies,
)
from ..core.inputs import normalize_str_or_iterable
from ..core.locations import DISTRICT_ALIASES, get_registry
from ..core.progress import ProgressBar
from ..core.spatial import filter_spatial, validate_bbox, validate_near
from ..core.tls import resolve_verify_ssl
from ..core.transforms import export
from ..exceptions import (
    AmbiguousLocationError,
    ApiError,
    DataNotAvailableError,
    GeoBlockError,
    LocationNotFoundError,
)
from .registry import (
    _BASIN_ALIASES,
    _format_suggestions,
    _normalize_basin_key,
    _normalize_state_key,
    _normalize_text,
    _strip_reservoir_suffix,
    _to_optional_float,
    _to_optional_str,
    get_reservoir_registry,
)

FFS_BASE_URL: str = "https://ffs.india-water.gov.in"
FFS_ENTRIES_PATH: str = "/iam/api/new-entry-data/specification/sorted-page/"

FFS_HYDROLOGY_MAP: dict[str, str] = {
    "HHS": "level_m",
    "FIN": "inflow_cumecs",
    "FOU": "outflow_fou_cumecs",
    "FOL": "outflow_fol_cumecs",
    "MPS": "rainfall_mm",
    "STR": "storage_mcm",
}

RESERVOIR_OPERATIONS_COLUMNS: list[str] = [
    "reservoir_id",
    "ffs_station_code",
    "reservoir_name",
    "datetime",
    "level_m",
    "inflow_cumecs",
    "outflow_cumecs",
    "outflow_fou_cumecs",
    "outflow_fol_cumecs",
    "rainfall_mm",
    "storage_mcm",
    "frl_m",
    "mwl_m",
    "state",
    "district",
    "basin",
    "river",
    "latitude",
    "longitude",
    "source",
    "qc_flag",
]

RESERVOIR_OPERATIONS_RAW_COLUMNS: list[str] = [
    "reservoir_id",
    "ffs_station_code",
    "reservoir_name",
    "datetime",
    "datatype_code",
    "value",
    "validated_value",
    "raw_value",
    "frl_m",
    "mwl_m",
    "state",
    "district",
    "basin",
    "river",
    "latitude",
    "longitude",
    "source",
    "qc_flag",
]

FFS_CATALOG_COLUMNS: list[str] = [
    "ffs_station_code",
    "reservoir_id",
    "reservoir_name",
    "state",
    "district",
    "basin",
    "river",
    "frl_m",
    "mwl_m",
    "latitude",
    "longitude",
    "str_unreconciled",
]

_DEFAULT_FFS_DATA_PATH: Path = (
    Path(__file__).resolve().parent.parent / "data" / "reservoirs_ffs.json"
)
_MIN_VALID_TIMESTAMP: pd.Timestamp = pd.Timestamp("1980-01-01")
_LEVEL_TOLERANCE_M: float = 0.5
_CURRENT_MONTH_TTL_HOURS: float = 1.0
_DEFAULT_LOOKBACK_DAYS: int = 6
_FFS_DEDUP_KEYS: list[str] = ["ffs_station_code", "datetime", "datatype_code"]

_HYDROLOGY_VALUE_COLUMNS: tuple[str, ...] = (
    "level_m",
    "inflow_cumecs",
    "outflow_cumecs",
    "outflow_fou_cumecs",
    "outflow_fol_cumecs",
    "rainfall_mm",
    "storage_mcm",
)
_FLOW_COLUMNS: tuple[str, ...] = (
    "inflow_cumecs",
    "outflow_cumecs",
    "outflow_fou_cumecs",
    "outflow_fol_cumecs",
    "rainfall_mm",
)
_HYDROLOGY_FLOAT_COLUMNS: tuple[str, ...] = (
    "level_m",
    "inflow_cumecs",
    "outflow_cumecs",
    "outflow_fou_cumecs",
    "outflow_fol_cumecs",
    "rainfall_mm",
    "storage_mcm",
    "frl_m",
    "mwl_m",
    "latitude",
    "longitude",
)
_RAW_FLOAT_COLUMNS: tuple[str, ...] = (
    "value",
    "validated_value",
    "raw_value",
    "frl_m",
    "mwl_m",
    "latitude",
    "longitude",
)
_CATALOG_FLOAT_COLUMNS: tuple[str, ...] = (
    "frl_m",
    "mwl_m",
    "latitude",
    "longitude",
)


@dataclass(frozen=True)
class FfsStationRecord:
    station_code_raw: str
    station_code: str
    reservoir_id: str | None
    name: str
    ffs_name: str
    state: str
    district: str | None
    basin: str | None
    river: str | None
    latitude: float | None
    longitude: float | None
    frl_m: float | None
    mwl_m: float | None
    str_unreconciled: bool
    aliases: tuple[str, ...]


def _record_search_keys(record: FfsStationRecord) -> tuple[str, ...]:
    keys: list[str] = []
    seen: set[str] = set()
    candidates = [record.name, record.ffs_name, *record.aliases]
    for raw in candidates:
        norm = _normalize_text(raw)
        if norm and norm not in seen:
            seen.add(norm)
            keys.append(norm)
    return tuple(keys)


def _empty_ffs_catalog_frame() -> pd.DataFrame:
    columns: dict[str, pd.Series] = {}
    for col in FFS_CATALOG_COLUMNS:
        if col in _CATALOG_FLOAT_COLUMNS:
            columns[col] = pd.Series(dtype="float64")
        elif col == "str_unreconciled":
            columns[col] = pd.Series(dtype="bool")
        else:
            columns[col] = pd.Series(dtype="object")
    return pd.DataFrame(columns)


class FfsReservoirRegistry:
    def __init__(self, data_path: Path | str | None = None) -> None:
        self._data_path: Path = (
            Path(data_path) if data_path is not None else _DEFAULT_FFS_DATA_PATH
        )
        self._loaded: bool = False
        self._records: tuple[FfsStationRecord, ...] = ()
        self._by_raw_code_lower: dict[str, FfsStationRecord] = {}
        self._by_code_lower: dict[str, FfsStationRecord] = {}
        self._by_reservoir_id: dict[str, FfsStationRecord] = {}
        self._by_state_norm: dict[str, str] = {}
        self._by_basin_norm: dict[str, str] = {}
        self._record_keys: dict[str, tuple[str, ...]] = {}

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._data_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        raw_rows = payload.get("stations", []) if isinstance(payload, dict) else payload

        records: list[FfsStationRecord] = []
        by_raw_code_lower: dict[str, FfsStationRecord] = {}
        by_code_lower: dict[str, FfsStationRecord] = {}
        by_reservoir_id: dict[str, FfsStationRecord] = {}
        by_state_norm: dict[str, str] = {}
        by_basin_norm: dict[str, str] = {}
        record_keys: dict[str, tuple[str, ...]] = {}

        for entry in raw_rows:
            raw_code = str(entry["station_code_raw"])
            stripped_code = str(entry["station_code"]).strip()
            aliases = tuple(
                str(alias).strip()
                for alias in entry.get("aliases", ())
                if str(alias).strip()
            )
            record = FfsStationRecord(
                station_code_raw=raw_code,
                station_code=stripped_code,
                reservoir_id=_to_optional_str(entry.get("reservoir_id")),
                name=str(entry["name"]).strip(),
                ffs_name=str(entry["ffs_name"]).strip(),
                state=str(entry["state"]).strip(),
                district=_to_optional_str(entry.get("district")),
                basin=_to_optional_str(entry.get("basin")),
                river=_to_optional_str(entry.get("river")),
                latitude=_to_optional_float(entry.get("latitude")),
                longitude=_to_optional_float(entry.get("longitude")),
                frl_m=_to_optional_float(entry.get("frl_m")),
                mwl_m=_to_optional_float(entry.get("mwl_m")),
                str_unreconciled=bool(entry.get("str_unreconciled", False)),
                aliases=aliases,
            )
            records.append(record)
            code_key = record.station_code.lower()
            by_raw_code_lower[record.station_code_raw.lower()] = record
            by_code_lower[code_key] = record
            if record.reservoir_id:
                by_reservoir_id[record.reservoir_id.upper()] = record

            state_norm = _normalize_state_key(record.state)
            by_state_norm[state_norm] = record.state

            if record.basin:
                basin_norm = _normalize_basin_key(record.basin)
                by_basin_norm.setdefault(basin_norm, record.basin)

            record_keys[code_key] = _record_search_keys(record)

        self._records = tuple(records)
        self._by_raw_code_lower = by_raw_code_lower
        self._by_code_lower = by_code_lower
        self._by_reservoir_id = by_reservoir_id
        self._by_state_norm = by_state_norm
        self._by_basin_norm = by_basin_norm
        self._record_keys = record_keys
        self._loaded = True

    def _resolve_state_name(self, state: str) -> str:
        self._ensure_loaded()
        key = _normalize_state_key(state)
        if key in self._by_state_norm:
            return self._by_state_norm[key]
        try:
            loc_state = get_registry().resolve_state(state)
            loc_key = _normalize_state_key(loc_state.state)
            return self._by_state_norm.get(loc_key, loc_state.state)
        except LocationNotFoundError:
            candidates = {norm: name for norm, name in self._by_state_norm.items()}
            suggestion = _format_suggestions(key, candidates)
            raise LocationNotFoundError(f"Unknown state {state!r}.{suggestion}")

    def resolve_basin(self, basin: str) -> str:
        self._ensure_loaded()
        key = _normalize_basin_key(basin)
        if key and key in self._by_basin_norm:
            return self._by_basin_norm[key]
        try:
            basin_rec = get_basin_registry().resolve_basin(basin)
            basin_key = _normalize_basin_key(basin_rec.basin)
            return self._by_basin_norm.get(basin_key, basin_rec.basin)
        except LocationNotFoundError:
            candidates: dict[str, str] = dict(self._by_basin_norm)
            for alias, target in _BASIN_ALIASES.items():
                if target in self._by_basin_norm:
                    candidates[alias] = self._by_basin_norm[target]
            suggestion = _format_suggestions(key, candidates)
            raise LocationNotFoundError(f"Unknown basin {basin!r}.{suggestion}")

    def get_by_station_code(self, station_code: str) -> FfsStationRecord | None:
        self._ensure_loaded()
        raw_text = str(station_code)
        if not raw_text.strip():
            return None
        hit = self._by_raw_code_lower.get(raw_text.lower())
        if hit is not None:
            return hit
        return self._by_code_lower.get(raw_text.strip().lower())

    def list_stations(
        self,
        *,
        state: str | Iterable[str] | None = None,
        district: str | Iterable[str] | None = None,
        basin: str | Iterable[str] | None = None,
        river: str | Iterable[str] | None = None,
    ) -> list[FfsStationRecord]:
        self._ensure_loaded()
        state_items = normalize_str_or_iterable(state, "state")
        district_items = normalize_str_or_iterable(district, "district")
        basin_items = normalize_str_or_iterable(basin, "basin")
        river_items = normalize_str_or_iterable(river, "river")

        resolved_states = (
            {self._resolve_state_name(item) for item in state_items}
            if state_items is not None
            else None
        )
        resolved_basin_keys = (
            {_normalize_basin_key(self.resolve_basin(item)) for item in basin_items}
            if basin_items is not None
            else None
        )

        district_targets: set[str] | None = None
        if district_items is not None:
            district_targets = set()
            for item in district_items:
                dist_norm = _normalize_text(item)
                district_targets.add(dist_norm)
                alias_target = DISTRICT_ALIASES.get(dist_norm)
                if alias_target:
                    district_targets.add(alias_target)

        river_norms = (
            {_normalize_text(item) for item in river_items}
            if river_items is not None
            else None
        )

        result: list[FfsStationRecord] = []
        for record in self._records:
            if resolved_states is not None and record.state not in resolved_states:
                continue
            if resolved_basin_keys is not None:
                if (
                    not record.basin
                    or _normalize_basin_key(record.basin) not in resolved_basin_keys
                ):
                    continue
            if district_targets is not None:
                if not record.district:
                    continue
                rec_dist_norm = _normalize_text(record.district)
                rec_dist_alias = DISTRICT_ALIASES.get(rec_dist_norm, rec_dist_norm)
                if rec_dist_norm not in district_targets and rec_dist_alias not in district_targets:
                    continue
            if river_norms is not None:
                if not record.river or _normalize_text(record.river) not in river_norms:
                    continue
            result.append(record)
        return result

    def resolve_station(
        self,
        query: str,
        *,
        state: str | None = None,
        basin: str | None = None,
    ) -> FfsStationRecord:
        self._ensure_loaded()
        raw_query = str(query)
        cleaned = raw_query.strip()
        if not cleaned:
            raise LocationNotFoundError(f"Unknown FFS reservoir station {query!r}.")

        pool = self.list_stations(state=state, basin=basin)
        pool_codes = {rec.station_code.lower() for rec in pool}

        raw_match = self._by_raw_code_lower.get(raw_query.lower())
        if raw_match is not None and raw_match.station_code.lower() in pool_codes:
            return raw_match

        code_match = self._by_code_lower.get(cleaned.lower())
        if code_match is not None and code_match.station_code.lower() in pool_codes:
            return code_match

        res_id_match = self._by_reservoir_id.get(cleaned.upper())
        if res_id_match is not None and res_id_match.station_code.lower() in pool_codes:
            return res_id_match

        norm_query = _normalize_text(cleaned)
        if not norm_query:
            raise LocationNotFoundError(f"Unknown FFS reservoir station {query!r}.")
        stripped_query = _strip_reservoir_suffix(norm_query)

        exact_matches = [
            rec
            for rec in pool
            if norm_query in self._record_keys[rec.station_code.lower()]
        ]
        if len(exact_matches) == 1:
            return exact_matches[0]
        if len(exact_matches) > 1:
            names = ", ".join(r.name for r in exact_matches)
            raise AmbiguousLocationError(
                f"FFS station {query!r} is ambiguous: {names}. Specify state or station_code."
            )

        if stripped_query:
            stripped_matches = [
                rec
                for rec in pool
                if any(
                    k == stripped_query or _strip_reservoir_suffix(k) == stripped_query
                    for k in self._record_keys[rec.station_code.lower()]
                )
            ]
            if len(stripped_matches) == 1:
                return stripped_matches[0]
            if len(stripped_matches) > 1:
                names = ", ".join(r.name for r in stripped_matches)
                raise AmbiguousLocationError(
                    f"FFS station {query!r} is ambiguous: {names}. Specify state or station_code."
                )

        search_key = stripped_query or norm_query

        prefix_matches = [
            rec
            for rec in pool
            if any(
                k.startswith(search_key)
                for k in self._record_keys[rec.station_code.lower()]
            )
        ]
        if len(prefix_matches) == 1:
            return prefix_matches[0]
        if len(prefix_matches) > 1:
            names = ", ".join(r.name for r in prefix_matches)
            raise AmbiguousLocationError(
                f"FFS station {query!r} is ambiguous: {names}. Specify state or station_code."
            )

        substr_matches = [
            rec
            for rec in pool
            if any(
                search_key in k
                for k in self._record_keys[rec.station_code.lower()]
            )
        ]
        if len(substr_matches) == 1:
            return substr_matches[0]
        if len(substr_matches) > 1:
            names = ", ".join(r.name for r in substr_matches)
            raise AmbiguousLocationError(
                f"FFS station {query!r} is ambiguous: {names}. Specify state or station_code."
            )

        candidates: dict[str, str] = {}
        for rec in pool:
            for key in self._record_keys[rec.station_code.lower()]:
                candidates.setdefault(key, rec.name)
        suggestion = _format_suggestions(search_key, candidates)
        raise LocationNotFoundError(
            f"Unknown FFS reservoir station {query!r}.{suggestion}"
        )

    def stations_frame(
        self,
        *,
        state: str | Iterable[str] | None = None,
        district: str | Iterable[str] | None = None,
        basin: str | Iterable[str] | None = None,
        river: str | Iterable[str] | None = None,
        search: str | None = None,
        near: tuple[float, float, float] | None = None,
        bbox: tuple[float, float, float, float] | None = None,
    ) -> pd.DataFrame:
        self._ensure_loaded()
        records = self.list_stations(
            state=state,
            district=district,
            basin=basin,
            river=river,
        )

        if search is not None:
            norm_search = _normalize_text(search)
            raw_search = search.strip().lower()
            if norm_search or raw_search:
                filtered: list[FfsStationRecord] = []
                for rec in records:
                    haystack = [
                        rec.station_code.lower(),
                        *self._record_keys[rec.station_code.lower()],
                        _normalize_text(rec.state),
                    ]
                    if rec.reservoir_id:
                        haystack.append(rec.reservoir_id.lower())
                    if rec.district:
                        haystack.append(_normalize_text(rec.district))
                    if rec.basin:
                        haystack.append(_normalize_text(rec.basin))
                    if rec.river:
                        haystack.append(_normalize_text(rec.river))
                    if any(
                        (norm_search and norm_search in item)
                        or (raw_search and raw_search in item)
                        for item in haystack
                    ):
                        filtered.append(rec)
                records = filtered

        if not records:
            empty = _empty_ffs_catalog_frame()
            return filter_spatial(empty, near=near, bbox=bbox)

        rows = [
            {
                "ffs_station_code": rec.station_code,
                "reservoir_id": rec.reservoir_id,
                "reservoir_name": rec.name,
                "state": rec.state,
                "district": rec.district,
                "basin": rec.basin,
                "river": rec.river,
                "frl_m": rec.frl_m,
                "mwl_m": rec.mwl_m,
                "latitude": rec.latitude,
                "longitude": rec.longitude,
                "str_unreconciled": rec.str_unreconciled,
            }
            for rec in records
        ]
        df = pd.DataFrame(rows, columns=FFS_CATALOG_COLUMNS)
        for col in _CATALOG_FLOAT_COLUMNS:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
        df["str_unreconciled"] = df["str_unreconciled"].astype("bool")
        return filter_spatial(df, near=near, bbox=bbox)

    def locations_frame(
        self,
        level: str = "state",
        *,
        state: str | None = None,
        basin: str | None = None,
        search: str | None = None,
    ) -> pd.DataFrame:
        self._ensure_loaded()
        normalized_level = level.strip().lower() if isinstance(level, str) else ""
        if normalized_level not in {"state", "district", "basin", "river"}:
            raise ValueError(
                f"Invalid level {level!r}. Choose one of: state, district, basin, river."
            )

        records = self.list_stations(state=state, basin=basin)
        norm_search = _normalize_text(search) if search is not None else ""
        raw_search = search.strip().lower() if search is not None else ""

        if normalized_level == "state":
            state_counts = Counter(rec.state for rec in records)
            state_alias = _normalize_state_key(search) if norm_search else ""
            rows: list[dict[str, object]] = []
            for state_name in sorted(state_counts):
                state_norm = _normalize_text(state_name)
                if norm_search or raw_search:
                    if not (
                        (norm_search and norm_search in state_norm)
                        or (raw_search and raw_search in state_name.lower())
                        or (state_alias and state_alias in state_norm)
                    ):
                        continue
                rows.append({"state": state_name, "station_count": state_counts[state_name]})
            if not rows:
                return pd.DataFrame(
                    {
                        "state": pd.Series(dtype="object"),
                        "station_count": pd.Series(dtype="int64"),
                    }
                )
            df = pd.DataFrame(rows, columns=["state", "station_count"])
            df["station_count"] = df["station_count"].astype("int64")
            return df

        if normalized_level == "district":
            district_counts = Counter(
                (rec.state, rec.district) for rec in records if rec.district
            )
            district_alias = DISTRICT_ALIASES.get(norm_search) if norm_search else None
            state_alias = _normalize_state_key(search) if norm_search else ""
            rows = []
            for state_name, district_name in sorted(district_counts):
                dist_norm = _normalize_text(district_name)
                state_norm = _normalize_text(state_name)
                if norm_search or raw_search:
                    if not (
                        (norm_search and (norm_search in dist_norm or norm_search in state_norm))
                        or (
                            raw_search
                            and (raw_search in district_name.lower() or raw_search in state_name.lower())
                        )
                        or (district_alias is not None and district_alias in dist_norm)
                        or (state_alias and state_alias in state_norm)
                    ):
                        continue
                rows.append(
                    {
                        "state": state_name,
                        "district": district_name,
                        "station_count": district_counts[(state_name, district_name)],
                    }
                )
            if not rows:
                return pd.DataFrame(
                    {
                        "state": pd.Series(dtype="object"),
                        "district": pd.Series(dtype="object"),
                        "station_count": pd.Series(dtype="int64"),
                    }
                )
            df = pd.DataFrame(rows, columns=["state", "district", "station_count"])
            df["station_count"] = df["station_count"].astype("int64")
            return df

        if normalized_level == "basin":
            basin_counts = Counter(rec.basin for rec in records if rec.basin)
            basin_alias = _normalize_basin_key(search) if norm_search else ""
            rows = []
            for basin_name in sorted(basin_counts):
                basin_norm = _normalize_text(basin_name)
                basin_key = _normalize_basin_key(basin_name)
                if norm_search or raw_search:
                    if not (
                        (norm_search and norm_search in basin_norm)
                        or (raw_search and raw_search in basin_name.lower())
                        or (basin_alias and basin_alias in basin_key)
                    ):
                        continue
                rows.append({"basin": basin_name, "station_count": basin_counts[basin_name]})
            if not rows:
                return pd.DataFrame(
                    {
                        "basin": pd.Series(dtype="object"),
                        "station_count": pd.Series(dtype="int64"),
                    }
                )
            df = pd.DataFrame(rows, columns=["basin", "station_count"])
            df["station_count"] = df["station_count"].astype("int64")
            return df

        river_counts = Counter(rec.river for rec in records if rec.river)
        rows = []
        for river_name in sorted(river_counts):
            river_norm = _normalize_text(river_name)
            if norm_search or raw_search:
                if not (
                    (norm_search and norm_search in river_norm)
                    or (raw_search and raw_search in river_name.lower())
                ):
                    continue
            rows.append({"river": river_name, "station_count": river_counts[river_name]})
        if not rows:
            return pd.DataFrame(
                {
                    "river": pd.Series(dtype="object"),
                    "station_count": pd.Series(dtype="int64"),
                }
            )
        df = pd.DataFrame(rows, columns=["river", "station_count"])
        df["station_count"] = df["station_count"].astype("int64")
        return df


_DEFAULT_FFS_REGISTRY: FfsReservoirRegistry | None = None


def get_ffs_registry() -> FfsReservoirRegistry:
    global _DEFAULT_FFS_REGISTRY
    if _DEFAULT_FFS_REGISTRY is None:
        _DEFAULT_FFS_REGISTRY = FfsReservoirRegistry()
    return _DEFAULT_FFS_REGISTRY


def _ffs_op(field: str, operator: str, value: Any) -> dict[str, Any]:
    return {
        "expression": {
            "valueIsRelationField": False,
            "fieldName": field,
            "operator": operator,
            "value": value,
        }
    }


def _ffs_and(specs: Sequence[dict[str, Any]]) -> dict[str, Any]:
    current = specs[0]
    for nxt in specs[1:]:
        current = {"where": current, "and": nxt}
    return current


def _format_ffs_timestamp(value: pd.Timestamp) -> str:
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return ts.strftime("%Y-%m-%dT%H:%M:%S")


class FfsClient:
    def __init__(
        self,
        config: WrisConfig | None = None,
        proxy: str | dict[str, str] | None = None,
        session: requests.Session | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        base_url: str = FFS_BASE_URL,
    ) -> None:
        self._config: WrisConfig = config if config is not None else get_config()
        self._base_url: str = str(base_url).rstrip("/")
        self._sleep: Callable[[float], None] = (
            sleep_fn if sleep_fn is not None else time.sleep
        )
        self._limiter: TokenBucket = TokenBucket(
            self._config.rate_limit,
            sleep_fn=self._sleep,
        )
        self._owns_session: bool = session is None
        self._session: requests.Session = (
            session if session is not None else requests.Session()
        )
        self._configure_session_headers()
        proxies = _resolve_client_proxies(self._config, proxy)
        if proxies:
            self._session.proxies.update(proxies)
        self._has_proxy: bool = bool(
            proxies
            or self._session.proxies
            or (self._session.trust_env and _has_env_proxy())
        )

    def _configure_session_headers(self) -> None:
        headers = {
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Origin": self._base_url,
            "Referer": f"{self._base_url}/",
        }
        if self._owns_session:
            self._session.headers.update(headers)
        else:
            for key, value in headers.items():
                self._session.headers.setdefault(key, value)

    def _backoff_delay(self, attempt: int) -> float:
        index = min(attempt, len(RETRY_DELAYS) - 1)
        return RETRY_DELAYS[index]

    def _should_raise_geoblock(self, exc: BaseException) -> bool:
        if self._has_proxy:
            return False
        if "ffs.india-water.gov.in" not in self._base_url.lower():
            return False
        return _is_tcp_connect_timeout(exc)

    def _geoblock_message(self, path: str) -> str:
        return (
            f"Connection to {self._base_url}{path} timed out without a proxy. "
            "CWC Flood Forecast System (ffs.india-water.gov.in) geo-blocks non-Indian IP addresses. "
            "Configure an Indian proxy via wris.configure(proxy='socks5://host:port') "
            "or set the WRIS_PROXY environment variable."
        )

    def get_raw_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self._base_url}/{path.lstrip('/')}"
        verify = resolve_verify_ssl(self._config.verify_ssl, session=self._session)
        max_attempts = self._config.max_retries + 1
        for attempt in range(max_attempts):
            self._limiter.acquire()
            try:
                response = self._session.get(
                    url,
                    params=params,
                    timeout=self._config.timeout,
                    verify=verify,
                )
            except requests.exceptions.SSLError as exc:
                raise ApiError(f"TLS verification or handshake failed for {self._base_url}.") from exc
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                if attempt < self._config.max_retries:
                    self._sleep(self._backoff_delay(attempt))
                    continue
                if self._should_raise_geoblock(exc):
                    raise GeoBlockError(self._geoblock_message(path)) from exc
                raise ApiError(
                    f"Network error requesting {path}: {exc}",
                    status_code=None,
                ) from exc
            if response.status_code >= 500:
                message = _extract_http_error_message(response)
                if attempt < self._config.max_retries:
                    self._sleep(self._backoff_delay(attempt))
                    continue
                raise ApiError(message, status_code=response.status_code)
            if response.status_code >= 400:
                message = _extract_http_error_message(response)
                raise ApiError(message, status_code=response.status_code)
            try:
                return response.json()
            except ValueError as exc:
                raise ApiError(
                    f"Invalid JSON response from {path}",
                    status_code=response.status_code,
                ) from exc
        raise ApiError(f"Request retries exhausted for {path}", status_code=None)

    def fetch_station_entries(
        self,
        station_code_raw: str,
        start_dt: pd.Timestamp,
        end_dt_exclusive: pd.Timestamp,
        *,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        if page_size < 1:
            raise ValueError("page_size must be at least 1")
        start_iso = _format_ffs_timestamp(start_dt)
        end_iso_exclusive = _format_ffs_timestamp(end_dt_exclusive)
        spec = _ffs_and(
            [
                _ffs_op("id.stationCode", "eq", station_code_raw),
                _ffs_op("id.dataTime", "gte", start_iso),
                _ffs_op("id.dataTime", "lt", end_iso_exclusive),
            ]
        )
        spec_json = json.dumps(spec, separators=(",", ":"))
        sort_json = json.dumps(
            {"sortOrderDtos": [{"sortDirection": "ASC", "field": "id.dataTime"}]},
            separators=(",", ":"),
        )

        all_rows: list[dict[str, Any]] = []
        page_number = 0
        while True:
            payload = self.get_raw_json(
                FFS_ENTRIES_PATH,
                params={
                    "specification": spec_json,
                    "sort-criteria": sort_json,
                    "page-number": page_number,
                    "page-size": page_size,
                },
            )
            if payload is None:
                batch: list[Any] = []
            elif isinstance(payload, list):
                batch = payload
            elif isinstance(payload, dict) and isinstance(payload.get("content"), list):
                batch = payload["content"]
            else:
                raise ApiError(
                    f"Unexpected payload type from {FFS_ENTRIES_PATH}",
                    status_code=200,
                )
            if not batch:
                break
            all_rows.extend(row for row in batch if isinstance(row, dict))
            if len(batch) < page_size:
                break
            page_number += 1
        return all_rows

    def close(self) -> None:
        if self._owns_session:
            self._session.close()

    def __enter__(self) -> FfsClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class _FfsClientScope:
    def __init__(
        self,
        external_client: FfsClient | None,
        proxy: str | None,
    ) -> None:
        self._client: FfsClient | None = external_client
        self._proxy: str | None = proxy
        self._owned: bool = False

    def get(self) -> FfsClient:
        if self._client is None:
            self._client = FfsClient(proxy=self._proxy)
            self._owned = True
        return self._client

    def __enter__(self) -> _FfsClientScope:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._owned and self._client is not None:
            self._client.close()


def _to_float(value: Any) -> float:
    if value is None or isinstance(value, bool):
        return float("nan")
    if isinstance(value, (int, float)):
        val = float(value)
        return val if math.isfinite(val) else float("nan")
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return float("nan")
        try:
            val = float(cleaned)
        except ValueError:
            return float("nan")
        return val if math.isfinite(val) else float("nan")
    try:
        val = float(value)
    except (TypeError, ValueError):
        return float("nan")
    return val if math.isfinite(val) else float("nan")


def _parse_datetime_series(
    values: Sequence[Any] | pd.Series,
    *,
    index: pd.Index | None = None,
) -> pd.Series:
    series = (
        values.copy()
        if isinstance(values, pd.Series)
        else pd.Series(list(values), index=index, dtype="object")
    )
    parsed = pd.to_datetime(series, errors="coerce")
    if parsed.dtype == "object":
        parsed = pd.to_datetime(parsed, errors="coerce", utc=True).dt.tz_localize(None)
    elif isinstance(parsed.dtype, pd.DatetimeTZDtype):
        parsed = parsed.dt.tz_localize(None)
    return parsed.astype("datetime64[ns]")


def _raw_qc_flag(value: float, datatype_code: str, station: FfsStationRecord) -> str | None:
    if not math.isfinite(value):
        return "MISSING_VALUE"
    if datatype_code == "STR" and station.str_unreconciled:
        return "UNRECONCILED_STORAGE"
    return None


def _compute_hydrology_qc_flag(
    row: dict[str, Any],
    station: FfsStationRecord,
) -> str | None:
    tokens: list[str] = []
    level_m = _to_float(row.get("level_m"))
    storage_mcm = _to_float(row.get("storage_mcm"))
    flow_vals = [_to_float(row.get(col)) for col in _FLOW_COLUMNS]

    if any(math.isfinite(v) and v < 0.0 for v in flow_vals):
        tokens.append("NEGATIVE_FLOW")
    if math.isfinite(storage_mcm) and storage_mcm < 0.0:
        tokens.append("NEGATIVE_STORAGE")
    has_valid_mwl = station.mwl_m is not None and (
        station.frl_m is None or station.mwl_m >= station.frl_m
    )
    if (
        has_valid_mwl
        and station.mwl_m is not None
        and math.isfinite(level_m)
        and level_m > station.mwl_m + _LEVEL_TOLERANCE_M
    ):
        tokens.append("ABOVE_MWL")
    elif (
        not has_valid_mwl
        and station.frl_m is not None
        and math.isfinite(level_m)
        and level_m > station.frl_m + _LEVEL_TOLERANCE_M
    ):
        tokens.append("ABOVE_FRL")
    if station.str_unreconciled and math.isfinite(storage_mcm):
        tokens.append("UNRECONCILED_STORAGE")
    all_vals = [level_m, storage_mcm, *flow_vals]
    if all(not math.isfinite(v) for v in all_vals):
        tokens.append("MISSING_VALUE")
    return ",".join(tokens) if tokens else None


class FfsReservoirAdapter:
    def empty_raw_frame(self) -> pd.DataFrame:
        columns: dict[str, pd.Series] = {}
        for col in RESERVOIR_OPERATIONS_RAW_COLUMNS:
            if col == "datetime":
                columns[col] = pd.Series(dtype="datetime64[ns]")
            elif col in _RAW_FLOAT_COLUMNS:
                columns[col] = pd.Series(dtype="float64")
            else:
                columns[col] = pd.Series(dtype="object")
        return pd.DataFrame(columns)

    def empty_hydrology_frame(self) -> pd.DataFrame:
        columns: dict[str, pd.Series] = {}
        for col in RESERVOIR_OPERATIONS_COLUMNS:
            if col == "datetime":
                columns[col] = pd.Series(dtype="datetime64[ns]")
            elif col in _HYDROLOGY_FLOAT_COLUMNS:
                columns[col] = pd.Series(dtype="float64")
            else:
                columns[col] = pd.Series(dtype="object")
        return pd.DataFrame(columns)

    def normalize_raw_records(
        self,
        records: list[dict[str, Any]],
        *,
        station: FfsStationRecord,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
    ) -> pd.DataFrame:
        if not records:
            return self.empty_raw_frame()

        raw_dts: list[Any] = []
        rows: list[dict[str, Any]] = []
        for entry in records:
            if not isinstance(entry, dict):
                continue
            entry_id = entry.get("id") if isinstance(entry.get("id"), dict) else {}
            raw_dt = (
                entry_id.get("dataTime")
                if entry_id.get("dataTime") is not None
                else entry.get("dataTime")
            )
            raw_code = (
                entry_id.get("datatypeCode")
                if entry_id.get("datatypeCode") is not None
                else entry.get("datatypeCode")
            )
            if raw_dt is None or raw_code is None:
                continue
            datatype_code = str(raw_code).strip()
            if not datatype_code:
                continue

            validated_val = _to_float(entry.get("dataValidatedValue"))
            raw_val = _to_float(entry.get("dataValue"))
            value = validated_val if math.isfinite(validated_val) else raw_val

            raw_dts.append(raw_dt)
            rows.append(
                {
                    "reservoir_id": station.reservoir_id,
                    "ffs_station_code": station.station_code,
                    "reservoir_name": station.name,
                    "datatype_code": datatype_code,
                    "value": value,
                    "validated_value": validated_val,
                    "raw_value": raw_val,
                    "frl_m": station.frl_m,
                    "mwl_m": station.mwl_m,
                    "state": station.state,
                    "district": station.district,
                    "basin": station.basin,
                    "river": station.river,
                    "latitude": station.latitude,
                    "longitude": station.longitude,
                    "source": "ffs",
                    "qc_flag": _raw_qc_flag(value, datatype_code, station),
                }
            )

        if not rows:
            return self.empty_raw_frame()

        df = pd.DataFrame(rows)
        df.insert(3, "datetime", _parse_datetime_series(raw_dts, index=df.index))
        valid_dt = df["datetime"].notna() & (df["datetime"] >= _MIN_VALID_TIMESTAMP)
        df = df.loc[valid_dt].copy()
        if df.empty:
            return self.empty_raw_frame()

        df = df.drop_duplicates(
            subset=["ffs_station_code", "datetime", "datatype_code"],
            keep="last",
        )
        df = clip_date_range(df, "datetime", start, end)
        if df.empty:
            return self.empty_raw_frame()

        for col in _RAW_FLOAT_COLUMNS:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
        df["qc_flag"] = df["qc_flag"].astype("object")
        df["datetime"] = df["datetime"].astype("datetime64[ns]")
        df = df.sort_values(
            ["ffs_station_code", "datetime", "datatype_code"],
            kind="mergesort",
        ).reset_index(drop=True)
        return df[RESERVOIR_OPERATIONS_RAW_COLUMNS]

    def pivot_hydrology(
        self,
        raw_df: pd.DataFrame,
        *,
        station: FfsStationRecord,
    ) -> pd.DataFrame:
        if raw_df is None or raw_df.empty:
            return self.empty_hydrology_frame()

        work = raw_df.loc[raw_df["datatype_code"].isin(FFS_HYDROLOGY_MAP)].copy()
        if work.empty:
            return self.empty_hydrology_frame()

        work["datetime"] = _parse_datetime_series(work["datetime"])
        work = work.loc[work["datetime"].notna()].copy()
        if work.empty:
            return self.empty_hydrology_frame()

        work["value"] = pd.to_numeric(work["value"], errors="coerce").astype("float64")
        work = work.drop_duplicates(subset=["datetime", "datatype_code"], keep="last")
        work["_target_col"] = work["datatype_code"].map(FFS_HYDROLOGY_MAP)

        pivoted = work.pivot(index="datetime", columns="_target_col", values="value")
        pivoted.columns.name = None
        pivoted = pivoted.reset_index()

        for col in _HYDROLOGY_VALUE_COLUMNS:
            if col not in pivoted.columns:
                pivoted[col] = np.nan
            pivoted[col] = pd.to_numeric(pivoted[col], errors="coerce").astype("float64")

        fou = pivoted["outflow_fou_cumecs"].where(np.isfinite(pivoted["outflow_fou_cumecs"]))
        fol = pivoted["outflow_fol_cumecs"].where(np.isfinite(pivoted["outflow_fol_cumecs"]))
        pivoted["outflow_fou_cumecs"] = fou.astype("float64")
        pivoted["outflow_fol_cumecs"] = fol.astype("float64")
        both_outflow = fou.notna() & fol.notna()
        pivoted["outflow_cumecs"] = pd.Series(
            np.where(both_outflow, fou + fol, np.where(fou.notna(), fou, fol)),
            index=pivoted.index,
            dtype="float64",
        )

        pivoted["reservoir_id"] = station.reservoir_id
        pivoted["ffs_station_code"] = station.station_code
        pivoted["reservoir_name"] = station.name
        pivoted["frl_m"] = station.frl_m
        pivoted["mwl_m"] = station.mwl_m
        pivoted["state"] = station.state
        pivoted["district"] = station.district
        pivoted["basin"] = station.basin
        pivoted["river"] = station.river
        pivoted["latitude"] = station.latitude
        pivoted["longitude"] = station.longitude
        pivoted["source"] = "ffs"

        value_records = pivoted[list(_HYDROLOGY_VALUE_COLUMNS)].to_dict(orient="records")
        pivoted["qc_flag"] = pd.Series(
            [_compute_hydrology_qc_flag(rec, station) for rec in value_records],
            index=pivoted.index,
            dtype="object",
        )

        for col in _HYDROLOGY_FLOAT_COLUMNS:
            pivoted[col] = pd.to_numeric(pivoted[col], errors="coerce").astype("float64")
        pivoted["datetime"] = pivoted["datetime"].astype("datetime64[ns]")
        pivoted = pivoted.sort_values(
            ["ffs_station_code", "datetime"],
            kind="mergesort",
        ).reset_index(drop=True)
        return pivoted[RESERVOIR_OPERATIONS_COLUMNS]


def _is_date_only_input(value: str | int | date | datetime | pd.Timestamp) -> bool:
    if isinstance(value, int) and not isinstance(value, bool):
        return True
    if isinstance(value, date) and not isinstance(value, datetime):
        return True
    if isinstance(value, str):
        return ":" not in value
    return False


def _resolve_operations_bounds(
    start: str | int | date | datetime | pd.Timestamp | None,
    end: str | int | date | datetime | pd.Timestamp | None,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    end_of_day = pd.Timedelta(hours=23, minutes=59, seconds=59)
    if start is None and end is None:
        today = pd.Timestamp(ist_today())
        return today - pd.Timedelta(days=_DEFAULT_LOOKBACK_DAYS), today + end_of_day
    if start is None:
        raise ValueError("Provide start= when passing end=.")

    start_ts = _parse_date(start, is_end=False)
    if end is None:
        end_ts = pd.Timestamp(ist_today()).normalize() + end_of_day
    else:
        end_ts = _parse_date(end, is_end=True)
        if _is_date_only_input(end):
            end_ts = end_ts.normalize() + end_of_day
    if start_ts > end_ts:
        raise ValueError(
            f"start timestamp ({start_ts}) must be on or before end timestamp ({end_ts})"
        )
    return start_ts, end_ts


def _monthly_chunks(
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> list[tuple[str, pd.Timestamp, pd.Timestamp]]:
    chunks: list[tuple[str, pd.Timestamp, pd.Timestamp]] = []
    year = start_ts.year
    month = start_ts.month
    end_ym = (end_ts.year, end_ts.month)
    while (year, month) <= end_ym:
        month_start = pd.Timestamp(year=year, month=month, day=1)
        next_year = year + (1 if month == 12 else 0)
        next_month = 1 if month == 12 else month + 1
        next_month_start = pd.Timestamp(year=next_year, month=next_month, day=1)
        chunks.append((f"{year:04d}-{month:02d}", month_start, next_month_start))
        year, month = next_year, next_month
    return chunks


def _ensure_raw_schema(
    df: pd.DataFrame | None,
    adapter: FfsReservoirAdapter,
) -> pd.DataFrame:
    if df is None or df.empty:
        return adapter.empty_raw_frame()
    work = df.copy()
    for col in RESERVOIR_OPERATIONS_RAW_COLUMNS:
        if col not in work.columns:
            work[col] = np.nan if col in _RAW_FLOAT_COLUMNS else None
    work["datetime"] = _parse_datetime_series(work["datetime"].tolist())
    for col in _RAW_FLOAT_COLUMNS:
        work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
    return work[RESERVOIR_OPERATIONS_RAW_COLUMNS]


def _check_cwc_without_ffs(
    query: str,
    *,
    state: str | None,
    basin: str | None,
) -> None:
    cwc_registry = get_reservoir_registry()
    try:
        cwc_rec = cwc_registry.resolve_reservoir(query, state=state, basin=basin)
    except (LocationNotFoundError, AmbiguousLocationError):
        return
    raise DataNotAvailableError(
        f"Reservoir {cwc_rec.name!r} ({cwc_rec.reservoir_id}) does not have a CWC FFS "
        f"operational inflow station. Use wris.reservoir({cwc_rec.name!r}) for weekly storage data."
    )


def _filter_ffs_records_spatial(
    records: list[FfsStationRecord],
    *,
    near: tuple[float, float, float] | None,
    bbox: tuple[float, float, float, float] | None,
) -> tuple[list[FfsStationRecord], dict[str, float] | None]:
    if near is None and bbox is None:
        return records, None
    if not records:
        return [], ({} if near is not None else None)
    coords_df = pd.DataFrame(
        [
            {
                "ffs_station_code": rec.station_code,
                "latitude": rec.latitude,
                "longitude": rec.longitude,
            }
            for rec in records
        ]
    )
    matched_df = filter_spatial(coords_df, near=near, bbox=bbox)
    by_code = {rec.station_code: rec for rec in records}
    filtered_records = [by_code[code] for code in matched_df["ffs_station_code"].tolist()]
    distance_map: dict[str, float] | None = None
    if near is not None:
        distance_map = {
            str(code): float(dist)
            for code, dist in zip(
                matched_df["ffs_station_code"].tolist(),
                matched_df["distance_km"].tolist(),
            )
        }
    return filtered_records, distance_map


def _attach_ffs_distance(
    df: pd.DataFrame,
    distance_map: dict[str, float] | None,
    base_columns: list[str],
) -> pd.DataFrame:
    if distance_map is None:
        return df
    out = df.copy()
    if out.empty:
        out["distance_km"] = pd.Series(dtype="float64")
        return out[[*base_columns, "distance_km"]]
    out["distance_km"] = out["ffs_station_code"].map(distance_map).astype("float64")
    return out[[*base_columns, "distance_km"]]


def _resolve_ffs_targets(
    registry: FfsReservoirRegistry,
    *,
    names: list[str] | None,
    station_codes: list[str] | None,
    states: list[str] | None,
    districts: list[str] | None,
    basins: list[str] | None,
    rivers: list[str] | None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> tuple[list[FfsStationRecord], dict[str, float] | None]:
    all_records = registry.list_stations()
    allowed_codes: set[str] = {rec.station_code.lower() for rec in all_records}

    if states is not None:
        state_codes: set[str] = set()
        for st in states:
            for rec in registry.list_stations(state=st):
                state_codes.add(rec.station_code.lower())
        allowed_codes &= state_codes

    if basins is not None:
        basin_codes: set[str] = set()
        for bsn in basins:
            for rec in registry.list_stations(basin=bsn):
                basin_codes.add(rec.station_code.lower())
        allowed_codes &= basin_codes

    if districts is not None:
        district_codes: set[str] = set()
        loc_registry = get_registry()
        for dist in districts:
            dist_records = registry.list_stations(district=dist)
            if not dist_records:
                try:
                    loc_registry.resolve_district(dist)
                except AmbiguousLocationError:
                    pass
            for rec in dist_records:
                district_codes.add(rec.station_code.lower())
        allowed_codes &= district_codes

    if rivers is not None:
        river_codes: set[str] = set()
        river_candidates = {
            _normalize_text(rec.river): rec.river for rec in all_records if rec.river
        }
        for rv in rivers:
            rv_records = registry.list_stations(river=rv)
            if not rv_records:
                suggestion = _format_suggestions(_normalize_text(rv), river_candidates)
                raise LocationNotFoundError(f"Unknown river {rv!r}.{suggestion}")
            for rec in rv_records:
                river_codes.add(rec.station_code.lower())
        allowed_codes &= river_codes

    if station_codes is None and names is None:
        pool = [rec for rec in all_records if rec.station_code.lower() in allowed_codes]
        filtered_pool, distance_map = _filter_ffs_records_spatial(
            pool,
            near=near,
            bbox=bbox,
        )
        if not filtered_pool:
            raise DataNotAvailableError(
                "No CWC FFS reservoir stations match the requested filters."
            )
        return filtered_pool, distance_map

    resolved: list[FfsStationRecord] = []
    seen_codes: set[str] = set()

    if station_codes is not None:
        code_candidates = {rec.station_code.lower(): rec.station_code for rec in all_records}
        for code in station_codes:
            rec = registry.get_by_station_code(code)
            if rec is None:
                suggestion = _format_suggestions(code.strip().lower(), code_candidates)
                raise LocationNotFoundError(
                    f"Unknown FFS station code {code!r}.{suggestion}"
                )
            code_key = rec.station_code.lower()
            if code_key in allowed_codes and code_key not in seen_codes:
                seen_codes.add(code_key)
                resolved.append(rec)

    if names is not None:
        single_state = states[0] if states is not None and len(states) == 1 else None
        single_basin = basins[0] if basins is not None and len(basins) == 1 else None
        multi_filter = (
            (states is not None and len(states) > 1)
            or (basins is not None and len(basins) > 1)
        )
        for query in names:
            if not multi_filter:
                try:
                    rec = registry.resolve_station(
                        query,
                        state=single_state,
                        basin=single_basin,
                    )
                except LocationNotFoundError:
                    if single_state is None and single_basin is None:
                        _check_cwc_without_ffs(query, state=None, basin=None)
                        raise
                    try:
                        registry.resolve_station(query)
                    except AmbiguousLocationError:
                        pass
                    except LocationNotFoundError:
                        _check_cwc_without_ffs(
                            query,
                            state=single_state,
                            basin=single_basin,
                        )
                        _check_cwc_without_ffs(query, state=None, basin=None)
                        raise
                    continue
                code_key = rec.station_code.lower()
                if code_key in allowed_codes and code_key not in seen_codes:
                    seen_codes.add(code_key)
                    resolved.append(rec)
            else:
                state_opts: list[str | None] = list(states) if states is not None else [None]
                basin_opts: list[str | None] = list(basins) if basins is not None else [None]
                hits: dict[str, FfsStationRecord] = {}
                for st_opt in state_opts:
                    for bsn_opt in basin_opts:
                        try:
                            rec = registry.resolve_station(
                                query,
                                state=st_opt,
                                basin=bsn_opt,
                            )
                        except LocationNotFoundError:
                            continue
                        code_key = rec.station_code.lower()
                        if code_key in allowed_codes:
                            hits[code_key] = rec
                if not hits:
                    try:
                        registry.resolve_station(query)
                    except AmbiguousLocationError:
                        pass
                    except LocationNotFoundError:
                        for st_opt in state_opts:
                            for bsn_opt in basin_opts:
                                _check_cwc_without_ffs(query, state=st_opt, basin=bsn_opt)
                        _check_cwc_without_ffs(query, state=None, basin=None)
                        raise
                    continue
                if len(hits) > 1:
                    hit_names = ", ".join(r.name for r in hits.values())
                    raise AmbiguousLocationError(
                        f"FFS station {query!r} is ambiguous: {hit_names}. Specify state or station_code."
                    )
                rec = next(iter(hits.values()))
                code_key = rec.station_code.lower()
                if code_key not in seen_codes:
                    seen_codes.add(code_key)
                    resolved.append(rec)

    filtered_resolved, distance_map = _filter_ffs_records_spatial(
        resolved,
        near=near,
        bbox=bbox,
    )
    if not filtered_resolved:
        raise DataNotAvailableError(
            "No CWC FFS reservoir stations match the requested filters."
        )
    return filtered_resolved, distance_map


def fetch_reservoir_operations(
    name: str | Iterable[str] | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    station_code: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    raw: bool = False,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: FfsClient | None = None,
    registry: FfsReservoirRegistry | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    out_path = _validate_out_path(out)
    validated_near = validate_near(near) if near is not None else None
    validated_bbox = validate_bbox(bbox) if bbox is not None else None
    start_ts, end_ts = _resolve_operations_bounds(start, end)

    names = normalize_str_or_iterable(name, "name")
    station_codes = normalize_str_or_iterable(
        station_code,
        "station_code",
        strip_items=False,
    )
    states = normalize_str_or_iterable(state, "state")
    districts = normalize_str_or_iterable(district, "district")
    basins = normalize_str_or_iterable(basin, "basin")
    rivers = normalize_str_or_iterable(river, "river")

    ffs_registry = registry if registry is not None else get_ffs_registry()
    targets, distance_map = _resolve_ffs_targets(
        ffs_registry,
        names=names,
        station_codes=station_codes,
        states=states,
        districts=districts,
        basins=basins,
        rivers=rivers,
        near=validated_near,
        bbox=validated_bbox,
    )

    cfg = get_config()
    show_progress = cfg.progress if progress is None else bool(progress)
    chunk_cache = ChunkCache(cache_dir=cache_dir) if cache else None
    adapter = FfsReservoirAdapter()
    months = _monthly_chunks(start_ts, end_ts)

    chunks_total = len(targets) * len(months)
    chunks_cached = 0
    chunks_fetched = 0
    completed = 0
    total_rows = 0
    station_frames: list[pd.DataFrame] = []
    incomplete_periods: list[str] = []

    with (
        _FfsClientScope(client, proxy) as client_scope,
        ProgressBar(total=chunks_total, label="reservoir_operations", enabled=show_progress) as bar,
    ):
        for station in targets:
            parts = (station.station_code,)
            station_raw_chunks: list[pd.DataFrame] = []
            for period, month_start, next_month_start in months:
                if (
                    not refresh
                    and chunk_cache is not None
                    and chunk_cache.has(
                        "reservoir_operations",
                        parts,
                        period,
                        allow_stale=offline,
                        ttl_hours=_CURRENT_MONTH_TTL_HOURS,
                    )
                ):
                    cached_df = chunk_cache.read("reservoir_operations", parts, period)
                    chunk_df = _ensure_raw_schema(cached_df, adapter)
                    if offline and chunk_cache.is_incomplete_period(
                        "reservoir_operations", parts, period
                    ):
                        incomplete_periods.append(f"{station.station_code} {period}")
                    chunks_cached += 1
                elif offline:
                    raise DataNotAvailableError(
                        f"Cached FFS operational data for {station.name!r} "
                        f"({station.station_code}) period {period} is not available "
                        "while offline=True."
                    )
                else:
                    if chunk_cache is not None:
                        query_start = month_start
                        query_end_exclusive = next_month_start
                    else:
                        query_start = max(start_ts, month_start)
                        end_exclusive_bound = end_ts + pd.Timedelta(seconds=1)
                        query_end_exclusive = min(end_exclusive_bound, next_month_start)

                    def _fetch_ffs_once(
                        station: FfsStationRecord = station,
                        query_start: pd.Timestamp = query_start,
                        query_end_exclusive: pd.Timestamp = query_end_exclusive,
                    ) -> tuple[pd.DataFrame, bool]:
                        records = client_scope.get().fetch_station_entries(
                            station.station_code_raw,
                            query_start,
                            query_end_exclusive,
                        )
                        return (
                            adapter.normalize_raw_records(
                                records,
                                station=station,
                                start=query_start,
                                end=query_end_exclusive - pd.Timedelta(nanoseconds=1),
                            ),
                            False,
                        )

                    if chunk_cache is not None:
                        prev_cached = chunk_cache.read_reconciled_period(
                            "reservoir_operations", parts, period, "datetime"
                        )
                        prev_df = (
                            _ensure_raw_schema(prev_cached, adapter)
                            if prev_cached is not None and not prev_cached.empty
                            else None
                        )
                        chunk_df, _ = commit_refreshed_chunk(
                            chunk_cache,
                            "reservoir_operations",
                            parts,
                            period,
                            date_col="datetime",
                            key_cols=_FFS_DEDUP_KEYS,
                            fetch_once=_fetch_ffs_once,
                            write_fn=lambda df, _p, cp=parts, per=period: chunk_cache.write(
                                "reservoir_operations", cp, per, df
                            ),
                            refresh=refresh,
                            previous_df=prev_df,
                            use_provided_previous=True,
                            sleep_fn=getattr(client_scope.get(), "_sleep", None),
                            retry_delay=RETRY_DELAYS[0],
                            label=f"{station.station_code} {period}",
                            warning_stacklevel=3,
                        )
                        chunk_df = _ensure_raw_schema(chunk_df, adapter)
                    else:
                        chunk_df, _ = _fetch_ffs_once()
                    chunks_fetched += 1

                if not chunk_df.empty:
                    station_raw_chunks.append(chunk_df)
                completed += 1
                total_rows += len(chunk_df)
                bar.update(completed, detail=f"{station.station_code} {period}", rows=total_rows)

            if station_raw_chunks:
                station_raw = pd.concat(station_raw_chunks, ignore_index=True)
                station_raw = station_raw.drop_duplicates(
                    subset=_FFS_DEDUP_KEYS,
                    keep="last",
                )
                mask = (station_raw["datetime"] >= start_ts) & (
                    station_raw["datetime"] <= end_ts
                )
                station_raw = station_raw.loc[mask].reset_index(drop=True)
            else:
                station_raw = adapter.empty_raw_frame()

            if raw:
                if not station_raw.empty:
                    station_frames.append(station_raw)
            else:
                pivoted = adapter.pivot_hydrology(station_raw, station=station)
                if not pivoted.empty:
                    station_frames.append(pivoted)

    if offline:
        warn_offline_incomplete_periods(
            incomplete_periods,
            dataset_label="reservoir_operations",
            stacklevel=2,
        )

    if station_frames:
        result = pd.concat(station_frames, ignore_index=True)
        if raw:
            result = result.sort_values(
                ["ffs_station_code", "datetime", "datatype_code"],
                kind="mergesort",
            ).reset_index(drop=True)
            result = result[RESERVOIR_OPERATIONS_RAW_COLUMNS]
        else:
            result = result.sort_values(
                ["ffs_station_code", "datetime"],
                kind="mergesort",
            ).reset_index(drop=True)
            result = result[RESERVOIR_OPERATIONS_COLUMNS]
    else:
        result = adapter.empty_raw_frame() if raw else adapter.empty_hydrology_frame()

    base_columns = RESERVOIR_OPERATIONS_RAW_COLUMNS if raw else RESERVOIR_OPERATIONS_COLUMNS
    result = _attach_ffs_distance(result, distance_map, base_columns)

    if out_path is not None:
        export(result, out_path)

    result.attrs = {
        "dataset": "reservoir_operations",
        "source": "ffs",
        "raw": bool(raw),
        "start": start_ts.isoformat(),
        "end": end_ts.isoformat(),
        "station_count": int(result["ffs_station_code"].nunique()) if not result.empty else 0,
        "chunks_cached": chunks_cached,
        "chunks_fetched": chunks_fetched,
    }
    return result


__all__ = [
    "FFS_BASE_URL",
    "FFS_CATALOG_COLUMNS",
    "FFS_ENTRIES_PATH",
    "FFS_HYDROLOGY_MAP",
    "FfsClient",
    "FfsReservoirAdapter",
    "FfsReservoirRegistry",
    "FfsStationRecord",
    "RESERVOIR_OPERATIONS_COLUMNS",
    "RESERVOIR_OPERATIONS_RAW_COLUMNS",
    "fetch_reservoir_operations",
    "get_ffs_registry",
]
