from __future__ import annotations

import difflib
import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from ..core.basins import get_basin_registry
from ..core.inputs import normalize_str_or_iterable
from ..core.locations import DISTRICT_ALIASES, STATE_ALIASES, get_registry, normalize_name
from ..core.spatial import filter_spatial
from ..exceptions import AmbiguousLocationError, LocationNotFoundError

_DEFAULT_RESERVOIR_DATA_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "reservoirs_cwc.json"
)
_TRAILING_BASIN_RE = re.compile(r"\s+basin$")
_TRAILING_RESERVOIR_SUFFIX_RE = re.compile(
    r"(?:\s+(?:reservoir|dam|project|tank|barrage))+$"
)
_SEPARATOR_RE = re.compile(r"[\\_]+")

_RESERVOIR_STATE_ALIASES: dict[str, str] = {
    **STATE_ALIASES,
    "gujrat": "gujarat",
    "chattisgarh": "chhattisgarh",
}

_BASIN_ALIASES: dict[str, str] = {
    "brahamaputra": "brahmaputra",
    "subernarekha": "subarnarekha",
    "indus": "indus up to border",
    "barak and other": "barak and others",
    "barak": "barak and others",
    "kaveri": "cauvery",
    "tapti": "tapi",
    "penna": "pennar",
    "penner": "pennar",
    "brahmani and baitarani": "brahmani and baitarni",
}

_RSMS_NAME_QUIRKS: dict[str, str] = {
    "machchhu": "machchhu i",
}

RESERVOIR_CATALOG_COLUMNS: list[str] = [
    "reservoir_id",
    "reservoir_name",
    "state",
    "district",
    "basin",
    "sub_basin",
    "frl_m",
    "live_cap_bcm",
    "latitude",
    "longitude",
    "wris_name",
    "has_wris_history",
    "ffs_station_code",
]


@dataclass(frozen=True)
class ReservoirRecord:
    reservoir_id: str
    name: str
    rsms_name: str
    wris_name: str | None
    ffs_station_code: str | None
    state: str
    district: str | None
    basin: str
    basin_wris: str | None
    sub_basin: str | None
    latitude: float | None
    longitude: float | None
    frl_m: float | None
    dsl_m: float | None
    live_cap_bcm: float | None
    wris_min_date: str | None
    wris_max_date: str | None
    storage_curve_step: bool
    aliases: tuple[str, ...]


def _normalize_text(text: str) -> str:
    return normalize_name(_SEPARATOR_RE.sub(" ", text))


def _strip_reservoir_suffix(norm_text: str) -> str:
    return _TRAILING_RESERVOIR_SUFFIX_RE.sub("", norm_text).strip()


def _normalize_basin_key(basin: str) -> str:
    norm = _normalize_text(basin)
    norm = _TRAILING_BASIN_RE.sub("", norm).strip()
    return _BASIN_ALIASES.get(norm, norm)


def _normalize_state_key(state: str) -> str:
    norm = _normalize_text(state)
    return _RESERVOIR_STATE_ALIASES.get(norm, norm)


def _format_suggestions(
    key: str,
    candidates: dict[str, str],
    limit: int = 3,
) -> str:
    matches = difflib.get_close_matches(key, list(candidates.keys()), n=limit, cutoff=0.55)
    seen: list[str] = []
    for match in matches:
        display = candidates[match]
        if display not in seen:
            seen.append(display)
    if not seen:
        return ""
    return f" Did you mean: {', '.join(seen)}?"


def _to_optional_float(value: Any) -> float | None:
    if value is None:
        return None
    val = float(value)
    return val if math.isfinite(val) else None


def _to_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _record_search_keys(record: ReservoirRecord) -> tuple[str, ...]:
    keys: list[str] = []
    seen: set[str] = set()
    candidates = [record.name, record.rsms_name]
    if record.wris_name:
        candidates.append(record.wris_name)
    candidates.extend(record.aliases)
    for raw in candidates:
        norm = _normalize_text(raw)
        if norm and norm not in seen:
            seen.add(norm)
            keys.append(norm)
    return tuple(keys)


def _empty_catalog_frame() -> pd.DataFrame:
    columns: dict[str, pd.Series] = {}
    for col in RESERVOIR_CATALOG_COLUMNS:
        if col in ("frl_m", "live_cap_bcm", "latitude", "longitude"):
            columns[col] = pd.Series(dtype="float64")
        elif col == "has_wris_history":
            columns[col] = pd.Series(dtype="bool")
        else:
            columns[col] = pd.Series(dtype="object")
    return pd.DataFrame(columns)


class ReservoirRegistry:
    def __init__(self, data_path: Path | str | None = None) -> None:
        self._data_path: Path = (
            Path(data_path) if data_path is not None else _DEFAULT_RESERVOIR_DATA_PATH
        )
        self._loaded: bool = False
        self._records: tuple[ReservoirRecord, ...] = ()
        self._by_id: dict[str, ReservoirRecord] = {}
        self._by_wris_exact: dict[str, ReservoirRecord] = {}
        self._by_wris_norm: dict[str, tuple[ReservoirRecord, ...]] = {}
        self._by_rsms_exact: dict[str, tuple[ReservoirRecord, ...]] = {}
        self._by_rsms_norm: dict[str, tuple[ReservoirRecord, ...]] = {}
        self._by_state_norm: dict[str, str] = {}
        self._by_basin_norm: dict[str, str] = {}
        self._record_keys: dict[str, tuple[str, ...]] = {}

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._data_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        raw_rows = payload.get("reservoirs", []) if isinstance(payload, dict) else payload

        records: list[ReservoirRecord] = []
        by_id: dict[str, ReservoirRecord] = {}
        by_wris_exact: dict[str, ReservoirRecord] = {}
        by_wris_norm_list: dict[str, list[ReservoirRecord]] = {}
        by_rsms_exact_list: dict[str, list[ReservoirRecord]] = {}
        by_rsms_norm_list: dict[str, list[ReservoirRecord]] = {}
        by_state_norm: dict[str, str] = {}
        by_basin_norm: dict[str, str] = {}
        record_keys: dict[str, tuple[str, ...]] = {}

        for entry in raw_rows:
            aliases = tuple(
                str(a).strip() for a in entry.get("aliases", ()) if str(a).strip()
            )
            record = ReservoirRecord(
                reservoir_id=str(entry["reservoir_id"]).strip(),
                name=str(entry["name"]).strip(),
                rsms_name=str(entry["rsms_name"]).strip(),
                wris_name=_to_optional_str(entry.get("wris_name")),
                ffs_station_code=_to_optional_str(entry.get("ffs_station_code")),
                state=str(entry["state"]).strip(),
                district=_to_optional_str(entry.get("district")),
                basin=str(entry["basin"]).strip(),
                basin_wris=_to_optional_str(entry.get("basin_wris")),
                sub_basin=_to_optional_str(entry.get("sub_basin")),
                latitude=_to_optional_float(entry.get("latitude")),
                longitude=_to_optional_float(entry.get("longitude")),
                frl_m=_to_optional_float(entry.get("frl_m")),
                dsl_m=_to_optional_float(entry.get("dsl_m")),
                live_cap_bcm=_to_optional_float(entry.get("live_cap_bcm")),
                wris_min_date=_to_optional_str(entry.get("wris_min_date")),
                wris_max_date=_to_optional_str(entry.get("wris_max_date")),
                storage_curve_step=bool(entry.get("storage_curve_step", False)),
                aliases=aliases,
            )
            records.append(record)
            by_id[record.reservoir_id.upper()] = record

            if record.wris_name:
                by_wris_exact[record.wris_name.strip().lower()] = record
                wris_norm = _normalize_text(record.wris_name)
                if wris_norm:
                    by_wris_norm_list.setdefault(wris_norm, []).append(record)

            rsms_lower = record.rsms_name.strip().lower()
            by_rsms_exact_list.setdefault(rsms_lower, []).append(record)
            rsms_norm = _normalize_text(record.rsms_name)
            if rsms_norm:
                by_rsms_norm_list.setdefault(rsms_norm, []).append(record)

            state_norm = _normalize_state_key(record.state)
            by_state_norm[state_norm] = record.state

            basin_norm = _normalize_basin_key(record.basin)
            by_basin_norm[basin_norm] = record.basin
            if record.basin_wris:
                wris_basin_norm = _normalize_basin_key(record.basin_wris)
                by_basin_norm.setdefault(wris_basin_norm, record.basin)

            record_keys[record.reservoir_id] = _record_search_keys(record)

        self._records = tuple(records)
        self._by_id = by_id
        self._by_wris_exact = by_wris_exact
        self._by_wris_norm = {k: tuple(v) for k, v in by_wris_norm_list.items()}
        self._by_rsms_exact = {k: tuple(v) for k, v in by_rsms_exact_list.items()}
        self._by_rsms_norm = {k: tuple(v) for k, v in by_rsms_norm_list.items()}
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

    def list_reservoirs(
        self,
        *,
        state: str | Iterable[str] | None = None,
        district: str | Iterable[str] | None = None,
        basin: str | Iterable[str] | None = None,
        sub_basin: str | Iterable[str] | None = None,
    ) -> list[ReservoirRecord]:
        self._ensure_loaded()
        state_items = normalize_str_or_iterable(state, "state")
        district_items = normalize_str_or_iterable(district, "district")
        basin_items = normalize_str_or_iterable(basin, "basin")
        sub_basin_items = normalize_str_or_iterable(sub_basin, "sub_basin")

        resolved_states = (
            {self._resolve_state_name(item) for item in state_items}
            if state_items is not None
            else None
        )
        resolved_basins = (
            {self.resolve_basin(item) for item in basin_items}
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

        sub_basin_norms = (
            {_normalize_text(item) for item in sub_basin_items}
            if sub_basin_items is not None
            else None
        )

        result: list[ReservoirRecord] = []
        for record in self._records:
            if resolved_states is not None and record.state not in resolved_states:
                continue
            if resolved_basins is not None and record.basin not in resolved_basins:
                continue
            if district_targets is not None:
                if not record.district:
                    continue
                rec_dist_norm = _normalize_text(record.district)
                rec_dist_alias = DISTRICT_ALIASES.get(rec_dist_norm, rec_dist_norm)
                if rec_dist_norm not in district_targets and rec_dist_alias not in district_targets:
                    continue
            if sub_basin_norms is not None:
                if not record.sub_basin or _normalize_text(record.sub_basin) not in sub_basin_norms:
                    continue
            result.append(record)
        return result

    def resolve_reservoir(
        self,
        query: str,
        *,
        state: str | None = None,
        basin: str | None = None,
    ) -> ReservoirRecord:
        self._ensure_loaded()
        cleaned = str(query).strip()
        if not cleaned:
            raise LocationNotFoundError(f"Unknown reservoir {query!r}.")

        pool = self.list_reservoirs(state=state, basin=basin)
        pool_ids = {rec.reservoir_id for rec in pool}

        by_id_match = self._by_id.get(cleaned.upper())
        if by_id_match is not None and by_id_match.reservoir_id in pool_ids:
            return by_id_match

        norm_query = _normalize_text(cleaned)
        if not norm_query:
            raise LocationNotFoundError(f"Unknown reservoir {query!r}.")
        stripped_query = _strip_reservoir_suffix(norm_query)

        exact_matches: list[ReservoirRecord] = []
        for rec in pool:
            keys = self._record_keys[rec.reservoir_id]
            if norm_query in keys:
                exact_matches.append(rec)
        if len(exact_matches) == 1:
            return exact_matches[0]
        if len(exact_matches) > 1:
            names = ", ".join(r.name for r in exact_matches)
            raise AmbiguousLocationError(
                f"Reservoir {query!r} is ambiguous: {names}. Specify state or reservoir_id."
            )

        if stripped_query and stripped_query != norm_query:
            stripped_matches = [
                rec for rec in pool if stripped_query in self._record_keys[rec.reservoir_id]
            ]
            if len(stripped_matches) == 1:
                return stripped_matches[0]
            if len(stripped_matches) > 1:
                names = ", ".join(r.name for r in stripped_matches)
                raise AmbiguousLocationError(
                    f"Reservoir {query!r} is ambiguous: {names}. Specify state or reservoir_id."
                )

        search_key = stripped_query or norm_query

        prefix_matches: list[ReservoirRecord] = []
        for rec in pool:
            keys = self._record_keys[rec.reservoir_id]
            if any(k.startswith(search_key) for k in keys):
                prefix_matches.append(rec)
        if len(prefix_matches) == 1:
            return prefix_matches[0]
        if len(prefix_matches) > 1:
            names = ", ".join(r.name for r in prefix_matches)
            raise AmbiguousLocationError(
                f"Reservoir {query!r} is ambiguous: {names}. Specify state or reservoir_id."
            )

        substr_matches: list[ReservoirRecord] = []
        for rec in pool:
            keys = self._record_keys[rec.reservoir_id]
            if any(search_key in k for k in keys):
                substr_matches.append(rec)
        if len(substr_matches) == 1:
            return substr_matches[0]
        if len(substr_matches) > 1:
            names = ", ".join(r.name for r in substr_matches)
            raise AmbiguousLocationError(
                f"Reservoir {query!r} is ambiguous: {names}. Specify state or reservoir_id."
            )

        candidates: dict[str, str] = {}
        for rec in pool:
            for key in self._record_keys[rec.reservoir_id]:
                candidates.setdefault(key, rec.name)
        suggestion = _format_suggestions(search_key, candidates)
        raise LocationNotFoundError(f"Unknown reservoir {query!r}.{suggestion}")

    def resolve_by_wris_name(self, wris_name: str) -> ReservoirRecord | None:
        self._ensure_loaded()
        cleaned = str(wris_name).strip()
        if not cleaned:
            return None
        exact = self._by_wris_exact.get(cleaned.lower())
        if exact is not None:
            return exact
        norm = _normalize_text(cleaned)
        if not norm:
            return None
        by_norm = self._by_wris_norm.get(norm)
        if by_norm and len(by_norm) == 1:
            return by_norm[0]
        stripped = _strip_reservoir_suffix(norm)
        matches = [
            rec
            for rec in self._records
            if norm in self._record_keys[rec.reservoir_id]
            or (stripped and stripped in self._record_keys[rec.reservoir_id])
        ]
        if len(matches) == 1:
            return matches[0]
        return None

    def resolve_by_rsms_name(
        self,
        rsms_name: str,
        state: str | None = None,
    ) -> ReservoirRecord | None:
        self._ensure_loaded()
        cleaned = str(rsms_name).strip()
        if not cleaned:
            return None
        state_norm = _normalize_state_key(state) if state is not None else None

        def filter_state(recs: tuple[ReservoirRecord, ...] | list[ReservoirRecord]) -> ReservoirRecord | None:
            if not recs:
                return None
            if state_norm is not None:
                filtered = [r for r in recs if _normalize_state_key(r.state) == state_norm]
                if len(filtered) == 1:
                    return filtered[0]
                if len(filtered) > 1:
                    return None
            if len(recs) == 1:
                return recs[0]
            return None

        exact = self._by_rsms_exact.get(cleaned.lower())
        if exact:
            hit = filter_state(exact)
            if hit is not None:
                return hit

        norm = _normalize_text(cleaned)
        if not norm:
            return None
        quirk_target = _RSMS_NAME_QUIRKS.get(norm, norm)

        by_norm = self._by_rsms_norm.get(quirk_target)
        if by_norm:
            hit = filter_state(by_norm)
            if hit is not None:
                return hit

        matches = [
            rec
            for rec in self._records
            if quirk_target in self._record_keys[rec.reservoir_id]
        ]
        return filter_state(matches)

    def get_by_id(self, reservoir_id: str) -> ReservoirRecord | None:
        self._ensure_loaded()
        cleaned = str(reservoir_id).strip().upper()
        if not cleaned:
            return None
        return self._by_id.get(cleaned)

    def reservoirs_frame(
        self,
        *,
        state: str | Iterable[str] | None = None,
        district: str | Iterable[str] | None = None,
        basin: str | Iterable[str] | None = None,
        sub_basin: str | Iterable[str] | None = None,
        search: str | None = None,
        near: tuple[float, float, float] | None = None,
        bbox: tuple[float, float, float, float] | None = None,
    ) -> pd.DataFrame:
        self._ensure_loaded()
        records = self.list_reservoirs(
            state=state,
            district=district,
            basin=basin,
            sub_basin=sub_basin,
        )

        if search is not None:
            norm_search = _normalize_text(search)
            raw_search = search.strip().lower()
            if norm_search or raw_search:
                filtered: list[ReservoirRecord] = []
                for rec in records:
                    haystack = [
                        rec.reservoir_id.lower(),
                        *self._record_keys[rec.reservoir_id],
                        _normalize_text(rec.state),
                        _normalize_text(rec.basin),
                    ]
                    if rec.district:
                        haystack.append(_normalize_text(rec.district))
                    if rec.sub_basin:
                        haystack.append(_normalize_text(rec.sub_basin))
                    if any(
                        (norm_search and norm_search in item)
                        or (raw_search and raw_search in item)
                        for item in haystack
                    ):
                        filtered.append(rec)
                records = filtered

        if not records:
            empty = _empty_catalog_frame()
            return filter_spatial(empty, near=near, bbox=bbox)

        rows = [
            {
                "reservoir_id": rec.reservoir_id,
                "reservoir_name": rec.name,
                "state": rec.state,
                "district": rec.district,
                "basin": rec.basin,
                "sub_basin": rec.sub_basin,
                "frl_m": rec.frl_m,
                "live_cap_bcm": rec.live_cap_bcm,
                "latitude": rec.latitude,
                "longitude": rec.longitude,
                "wris_name": rec.wris_name,
                "has_wris_history": rec.wris_name is not None,
                "ffs_station_code": rec.ffs_station_code,
            }
            for rec in records
        ]
        df = pd.DataFrame(rows, columns=RESERVOIR_CATALOG_COLUMNS)
        for col in ("frl_m", "live_cap_bcm", "latitude", "longitude"):
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
        df["has_wris_history"] = df["has_wris_history"].astype("bool")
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
        if normalized_level not in {"state", "district", "basin", "sub_basin"}:
            raise ValueError(
                f"Invalid level {level!r}. Choose one of: state, district, basin, sub_basin."
            )

        records = self.list_reservoirs(state=state, basin=basin)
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
                rows.append({"state": state_name, "reservoir_count": state_counts[state_name]})
            if not rows:
                return pd.DataFrame(
                    {
                        "state": pd.Series(dtype="object"),
                        "reservoir_count": pd.Series(dtype="int64"),
                    }
                )
            df = pd.DataFrame(rows, columns=["state", "reservoir_count"])
            df["reservoir_count"] = df["reservoir_count"].astype("int64")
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
                        "reservoir_count": district_counts[(state_name, district_name)],
                    }
                )
            if not rows:
                return pd.DataFrame(
                    {
                        "state": pd.Series(dtype="object"),
                        "district": pd.Series(dtype="object"),
                        "reservoir_count": pd.Series(dtype="int64"),
                    }
                )
            df = pd.DataFrame(rows, columns=["state", "district", "reservoir_count"])
            df["reservoir_count"] = df["reservoir_count"].astype("int64")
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
                rows.append({"basin": basin_name, "reservoir_count": basin_counts[basin_name]})
            if not rows:
                return pd.DataFrame(
                    {
                        "basin": pd.Series(dtype="object"),
                        "reservoir_count": pd.Series(dtype="int64"),
                    }
                )
            df = pd.DataFrame(rows, columns=["basin", "reservoir_count"])
            df["reservoir_count"] = df["reservoir_count"].astype("int64")
            return df

        sub_basin_counts = Counter(
            (rec.basin, rec.sub_basin) for rec in records if rec.basin and rec.sub_basin
        )
        basin_alias = _normalize_basin_key(search) if norm_search else ""
        rows = []
        for basin_name, sub_basin_name in sorted(sub_basin_counts):
            basin_norm = _normalize_text(basin_name)
            basin_key = _normalize_basin_key(basin_name)
            sub_norm = _normalize_text(sub_basin_name)
            if norm_search or raw_search:
                if not (
                    (norm_search and (norm_search in sub_norm or norm_search in basin_norm))
                    or (
                        raw_search
                        and (raw_search in sub_basin_name.lower() or raw_search in basin_name.lower())
                    )
                    or (basin_alias and basin_alias in basin_key)
                ):
                    continue
            rows.append(
                {
                    "basin": basin_name,
                    "sub_basin": sub_basin_name,
                    "reservoir_count": sub_basin_counts[(basin_name, sub_basin_name)],
                }
            )
        if not rows:
            return pd.DataFrame(
                {
                    "basin": pd.Series(dtype="object"),
                    "sub_basin": pd.Series(dtype="object"),
                    "reservoir_count": pd.Series(dtype="int64"),
                }
            )
        df = pd.DataFrame(rows, columns=["basin", "sub_basin", "reservoir_count"])
        df["reservoir_count"] = df["reservoir_count"].astype("int64")
        return df


_DEFAULT_RESERVOIR_REGISTRY: ReservoirRegistry | None = None


def get_reservoir_registry() -> ReservoirRegistry:
    global _DEFAULT_RESERVOIR_REGISTRY
    if _DEFAULT_RESERVOIR_REGISTRY is None:
        _DEFAULT_RESERVOIR_REGISTRY = ReservoirRegistry()
    return _DEFAULT_RESERVOIR_REGISTRY
