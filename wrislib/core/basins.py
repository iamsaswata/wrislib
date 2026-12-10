from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..exceptions import AmbiguousLocationError, LocationNotFoundError
from .locations import normalize_name

_DEFAULT_BASINS_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "basins.json"
_TRAILING_BASIN_RE = re.compile(r"\s+basin$")
_BASIN_FRAME_COLUMNS = ["basin", "basin_code", "basin_wris", "sub_basin_count"]
_SUB_BASIN_FRAME_COLUMNS = ["basin", "basin_code", "sub_basin"]


@dataclass(frozen=True)
class BasinRecord:
    basin_code: str
    basin: str
    basin_wris: str
    sub_basins: tuple[str, ...]
    aliases: tuple[str, ...]


def _normalize_basin_key(text: str) -> str:
    norm = normalize_name(text)
    return _TRAILING_BASIN_RE.sub("", norm).strip()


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


def _record_matches_search(
    record: BasinRecord,
    raw_search: str,
    norm_search: str,
    basin_search_key: str,
) -> bool:
    if raw_search and raw_search in record.basin_code.lower():
        return True
    haystack = [record.basin, record.basin_wris, *record.aliases]
    for item in haystack:
        if raw_search and raw_search in item.lower():
            return True
        norm_item = normalize_name(item)
        if norm_search and norm_search in norm_item:
            return True
        key_item = _normalize_basin_key(item)
        if basin_search_key and basin_search_key in key_item:
            return True
    return False


class BasinRegistry:
    def __init__(self, data_path: Path | str | None = None) -> None:
        self._data_path: Path = (
            Path(data_path) if data_path is not None else _DEFAULT_BASINS_DATA_PATH
        )
        self._loaded: bool = False
        self._basins: tuple[BasinRecord, ...] = ()
        self._by_code: dict[str, BasinRecord] = {}
        self._by_key: dict[str, BasinRecord] = {}

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._data_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        raw_basins = payload.get("basins", []) if isinstance(payload, dict) else payload
        basins: list[BasinRecord] = []
        by_code: dict[str, BasinRecord] = {}
        by_key: dict[str, BasinRecord] = {}

        for entry in raw_basins:
            basin_code = str(entry["basin_code"]).strip()
            basin_name = str(entry["basin"]).strip()
            basin_wris = str(entry["basin_wris"]).strip()
            sub_basins = tuple(
                str(sub).strip() for sub in entry.get("sub_basins", ()) if str(sub).strip()
            )
            aliases = tuple(
                str(alias).strip() for alias in entry.get("aliases", ()) if str(alias).strip()
            )
            record = BasinRecord(
                basin_code=basin_code,
                basin=basin_name,
                basin_wris=basin_wris,
                sub_basins=sub_basins,
                aliases=aliases,
            )
            basins.append(record)
            by_code[basin_code.upper()] = record

            for raw_label in (basin_name, basin_wris, *aliases):
                norm_label = normalize_name(raw_label)
                if norm_label:
                    by_key.setdefault(norm_label, record)
                stripped_label = _normalize_basin_key(raw_label)
                if stripped_label:
                    by_key.setdefault(stripped_label, record)

        self._basins = tuple(basins)
        self._by_code = by_code
        self._by_key = by_key
        self._loaded = True

    def list_basins(self) -> list[BasinRecord]:
        self._ensure_loaded()
        return list(self._basins)

    def resolve_basin(self, query: str) -> BasinRecord:
        self._ensure_loaded()
        cleaned = str(query).strip()
        if not cleaned:
            raise LocationNotFoundError(f"Unknown basin {query!r}.")

        code_match = self._by_code.get(cleaned.upper())
        if code_match is not None:
            return code_match

        norm_key = _normalize_basin_key(cleaned)
        if norm_key and norm_key in self._by_key:
            return self._by_key[norm_key]

        raw_norm = normalize_name(cleaned)
        if raw_norm and raw_norm in self._by_key:
            return self._by_key[raw_norm]

        candidates: dict[str, str] = {key: rec.basin for key, rec in self._by_key.items()}
        suggestion = _format_suggestions(norm_key or raw_norm, candidates)
        raise LocationNotFoundError(f"Unknown basin {query!r}.{suggestion}")

    def resolve_sub_basin(
        self,
        query: str,
        *,
        basin: str | None = None,
    ) -> tuple[BasinRecord, str]:
        self._ensure_loaded()
        scoped_basin = self.resolve_basin(basin) if basin is not None else None
        cleaned = str(query).strip()
        if not cleaned:
            if scoped_basin is not None:
                raise LocationNotFoundError(
                    f"Unknown sub-basin {query!r} in basin {scoped_basin.basin!r}."
                )
            raise LocationNotFoundError(f"Unknown sub-basin {query!r}.")

        norm_query = normalize_name(cleaned)
        if not norm_query:
            if scoped_basin is not None:
                raise LocationNotFoundError(
                    f"Unknown sub-basin {query!r} in basin {scoped_basin.basin!r}."
                )
            raise LocationNotFoundError(f"Unknown sub-basin {query!r}.")

        pool_basins = [scoped_basin] if scoped_basin is not None else list(self._basins)
        entries: list[tuple[BasinRecord, str, str]] = [
            (rec, sub, normalize_name(sub))
            for rec in pool_basins
            for sub in rec.sub_basins
        ]

        exact = [(rec, sub) for rec, sub, sub_norm in entries if sub_norm == norm_query]
        if len(exact) == 1:
            return exact[0]
        if len(exact) > 1:
            names = ", ".join(f"{sub} ({rec.basin})" for rec, sub in exact)
            raise AmbiguousLocationError(
                f"Sub-basin {query!r} is ambiguous: {names}. Specify basin."
            )

        prefix = [(rec, sub) for rec, sub, sub_norm in entries if sub_norm.startswith(norm_query)]
        if len(prefix) == 1:
            return prefix[0]
        if len(prefix) > 1:
            names = ", ".join(f"{sub} ({rec.basin})" for rec, sub in prefix)
            raise AmbiguousLocationError(
                f"Sub-basin {query!r} is ambiguous: {names}. Specify basin."
            )

        substr = [(rec, sub) for rec, sub, sub_norm in entries if norm_query in sub_norm]
        if len(substr) == 1:
            return substr[0]
        if len(substr) > 1:
            names = ", ".join(f"{sub} ({rec.basin})" for rec, sub in substr)
            raise AmbiguousLocationError(
                f"Sub-basin {query!r} is ambiguous: {names}. Specify basin."
            )

        candidates: dict[str, str] = {sub_norm: sub for _, sub, sub_norm in entries}
        suggestion = _format_suggestions(norm_query, candidates)
        if scoped_basin is not None:
            raise LocationNotFoundError(
                f"Unknown sub-basin {query!r} in basin {scoped_basin.basin!r}.{suggestion}"
            )
        raise LocationNotFoundError(f"Unknown sub-basin {query!r}.{suggestion}")

    def locations_frame(
        self,
        level: str = "basin",
        *,
        basin: str | None = None,
        search: str | None = None,
    ) -> pd.DataFrame:
        self._ensure_loaded()
        normalized_level = level.strip().lower() if isinstance(level, str) else ""
        if normalized_level not in {"basin", "sub_basin"}:
            raise ValueError(
                f"Invalid level {level!r}. Choose one of: basin, sub_basin."
            )

        basins = [self.resolve_basin(basin)] if basin is not None else list(self._basins)
        raw_search = search.strip().lower() if search is not None else ""
        norm_search = normalize_name(search) if search is not None else ""
        basin_search_key = _normalize_basin_key(search) if norm_search else ""

        if normalized_level == "basin":
            rows: list[dict[str, object]] = []
            for rec in sorted(basins, key=lambda item: item.basin):
                if (raw_search or norm_search) and not _record_matches_search(
                    rec,
                    raw_search,
                    norm_search,
                    basin_search_key,
                ):
                    continue
                rows.append(
                    {
                        "basin": rec.basin,
                        "basin_code": rec.basin_code,
                        "basin_wris": rec.basin_wris,
                        "sub_basin_count": len(rec.sub_basins),
                    }
                )
            if not rows:
                return pd.DataFrame(
                    {
                        "basin": pd.Series(dtype="object"),
                        "basin_code": pd.Series(dtype="object"),
                        "basin_wris": pd.Series(dtype="object"),
                        "sub_basin_count": pd.Series(dtype="int64"),
                    }
                )
            df = pd.DataFrame(rows, columns=_BASIN_FRAME_COLUMNS)
            df["sub_basin_count"] = df["sub_basin_count"].astype("int64")
            return df

        sub_rows: list[dict[str, object]] = []
        for rec in sorted(basins, key=lambda item: item.basin):
            for sub in sorted(rec.sub_basins):
                if raw_search or norm_search:
                    sub_norm = normalize_name(sub)
                    if not (
                        (norm_search and norm_search in sub_norm)
                        or (raw_search and raw_search in sub.lower())
                    ):
                        continue
                sub_rows.append(
                    {
                        "basin": rec.basin,
                        "basin_code": rec.basin_code,
                        "sub_basin": sub,
                    }
                )
        if not sub_rows:
            return pd.DataFrame(
                {
                    "basin": pd.Series(dtype="object"),
                    "basin_code": pd.Series(dtype="object"),
                    "sub_basin": pd.Series(dtype="object"),
                }
            )
        return pd.DataFrame(sub_rows, columns=_SUB_BASIN_FRAME_COLUMNS)


_DEFAULT_BASIN_REGISTRY: BasinRegistry | None = None


def get_basin_registry() -> BasinRegistry:
    global _DEFAULT_BASIN_REGISTRY
    if _DEFAULT_BASIN_REGISTRY is None:
        _DEFAULT_BASIN_REGISTRY = BasinRegistry()
    return _DEFAULT_BASIN_REGISTRY
