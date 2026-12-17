from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..exceptions import DataNotAvailableError, LocationNotFoundError
from .datasets import get_dataset
from .inputs import normalize_str_or_iterable
from .locations import STATE_ALIASES, get_registry, normalize_name
from .matching import format_suggestions

AGENCY_COLUMNS: list[str] = ["agency", "state"]
_DEFAULT_AGENCIES_DATA_PATH: Path = (
    Path(__file__).resolve().parent.parent / "data" / "agencies.json"
)
_OFFICIAL_STATES: tuple[str, ...] = (
    "Andaman and Nicobar Islands",
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chandigarh",
    "Chhattisgarh",
    "Delhi",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu and Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Ladakh",
    "Lakshadweep",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Puducherry",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "The Dadra and Nagar Haveli and Daman and Diu",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
)
_AGENCY_STATE_ALIASES: dict[str, str] = {
    **STATE_ALIASES,
    "gujrat": "gujarat",
    "a and n islands": "andaman and nicobar islands",
    "andaman and nicobar": "andaman and nicobar islands",
    "andaman and nicobar islands": "andaman and nicobar islands",
    "andaman nicobar": "andaman and nicobar islands",
    "dadra and nagar haveli": "the dadra and nagar haveli and daman and diu",
    "dadra and nagar haveli and daman and diu": "the dadra and nagar haveli and daman and diu",
    "dadra nagar haveli": "the dadra and nagar haveli and daman and diu",
    "daman and diu": "the dadra and nagar haveli and daman and diu",
    "dnh and dd": "the dadra and nagar haveli and daman and diu",
    "dnhdd": "the dadra and nagar haveli and daman and diu",
    "delhi nct": "delhi",
    "national capital territory of delhi": "delhi",
    "jammu and kasmir": "jammu and kashmir",
}
_OFFICIAL_STATES_BY_NORM: dict[str, str] = {
    _AGENCY_STATE_ALIASES.get(normalize_name(name), normalize_name(name)): name
    for name in _OFFICIAL_STATES
}


@dataclass(frozen=True)
class AgencyRecord:
    agency: str
    state: str


def _normalize_state_key(state: str) -> str:
    norm = normalize_name(state)
    return _AGENCY_STATE_ALIASES.get(norm, norm)


def _empty_agencies_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "agency": pd.Series(dtype="object"),
            "state": pd.Series(dtype="object"),
        }
    )


class AgencyRegistry:
    def __init__(self, data_path: Path | str | None = None) -> None:
        self._data_path: Path = (
            Path(data_path) if data_path is not None else _DEFAULT_AGENCIES_DATA_PATH
        )
        self._loaded: bool = False
        self._by_dataset: dict[str, tuple[AgencyRecord, ...]] = {}
        self._all_states_by_norm: dict[str, str] = {}

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._data_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        raw_datasets = payload.get("datasets", {}) if isinstance(payload, dict) else {}
        by_dataset: dict[str, tuple[AgencyRecord, ...]] = {}
        all_states_by_norm: dict[str, str] = {}

        for dataset_name, entries in raw_datasets.items():
            deduped: set[tuple[str, str]] = set()
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                agency = str(entry.get("agency") or "").strip()
                state = str(entry.get("state") or "").strip()
                if not agency or not state:
                    continue
                deduped.add((state, agency))
                state_key = _normalize_state_key(state)
                if state_key:
                    all_states_by_norm.setdefault(state_key, state)
            ordered = tuple(
                AgencyRecord(agency=agency, state=state)
                for state, agency in sorted(deduped, key=lambda pair: (pair[0], pair[1]))
            )
            by_dataset[str(dataset_name).strip()] = ordered

        self._by_dataset = by_dataset
        self._all_states_by_norm = all_states_by_norm
        self._loaded = True

    def _resolve_state_name(self, state: str) -> str:
        self._ensure_loaded()
        key = _normalize_state_key(state)
        if key and key in self._all_states_by_norm:
            return self._all_states_by_norm[key]
        if key and key in _OFFICIAL_STATES_BY_NORM:
            return _OFFICIAL_STATES_BY_NORM[key]
        loc_registry = get_registry()
        try:
            loc_state = loc_registry.resolve_state(state)
            loc_key = _normalize_state_key(loc_state.state)
            return self._all_states_by_norm.get(
                loc_key,
                _OFFICIAL_STATES_BY_NORM.get(loc_key, loc_state.state),
            )
        except LocationNotFoundError:
            candidates: dict[str, str] = dict(self._all_states_by_norm)
            for norm_key, official_name in _OFFICIAL_STATES_BY_NORM.items():
                candidates.setdefault(norm_key, official_name)
            for rec in loc_registry.list_states():
                rec_key = _normalize_state_key(rec.state)
                if rec_key:
                    candidates.setdefault(rec_key, rec.state)
            for alias, target in _AGENCY_STATE_ALIASES.items():
                if target in candidates:
                    candidates.setdefault(alias, candidates[target])
            suggestion = format_suggestions(key, candidates)
            raise LocationNotFoundError(f"Unknown state {state!r}.{suggestion}")

    def supported_datasets(self) -> list[str]:
        self._ensure_loaded()
        return sorted(self._by_dataset.keys())

    def list_agencies(
        self,
        dataset: str,
        *,
        state: str | Iterable[str] | None = None,
    ) -> list[AgencyRecord]:
        self._ensure_loaded()
        spec = get_dataset(dataset)
        if spec.name not in self._by_dataset:
            raise DataNotAvailableError(
                f"Bundled agency directory is not yet available for dataset {spec.name!r}."
            )
        records = self._by_dataset[spec.name]
        state_items = normalize_str_or_iterable(state, "state")
        if state_items is None:
            return list(records)
        resolved_states = {self._resolve_state_name(item) for item in state_items}
        return [rec for rec in records if rec.state in resolved_states]

    def agencies_frame(
        self,
        dataset: str,
        *,
        state: str | Iterable[str] | None = None,
        search: str | None = None,
    ) -> pd.DataFrame:
        records = self.list_agencies(dataset, state=state)
        if search is not None:
            if not isinstance(search, str):
                raise TypeError(f"search must be a string, got {type(search).__name__}")
            raw_search = search.strip().lower()
            norm_search = normalize_name(search)
            state_alias = _AGENCY_STATE_ALIASES.get(norm_search) if norm_search else None
            if raw_search or norm_search:
                filtered: list[AgencyRecord] = []
                for rec in records:
                    agency_lower = rec.agency.lower()
                    state_lower = rec.state.lower()
                    agency_norm = normalize_name(rec.agency)
                    state_norm = normalize_name(rec.state)
                    if (
                        (raw_search and (raw_search in agency_lower or raw_search in state_lower))
                        or (norm_search and (norm_search in agency_norm or norm_search in state_norm))
                        or (state_alias is not None and state_alias in state_norm)
                    ):
                        filtered.append(rec)
                records = filtered

        if not records:
            return _empty_agencies_frame()

        ordered = sorted(records, key=lambda rec: (rec.state, rec.agency))
        rows = [{"agency": rec.agency, "state": rec.state} for rec in ordered]
        return pd.DataFrame(rows, columns=AGENCY_COLUMNS)


_DEFAULT_AGENCY_REGISTRY: AgencyRegistry | None = None


def get_agency_registry() -> AgencyRegistry:
    global _DEFAULT_AGENCY_REGISTRY
    if _DEFAULT_AGENCY_REGISTRY is None:
        _DEFAULT_AGENCY_REGISTRY = AgencyRegistry()
    return _DEFAULT_AGENCY_REGISTRY


__all__ = [
    "AGENCY_COLUMNS",
    "AgencyRecord",
    "AgencyRegistry",
    "get_agency_registry",
]
