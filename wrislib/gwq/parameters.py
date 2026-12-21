from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from ..core.cache import validate_cache_flags
from ..core.client import build_proxy_dict
from ..core.inputs import normalize_str_or_iterable
from ..core.matching import format_suggestions
from ..exceptions import DataNotAvailableError
from .constants import (
    GWQ_PARAMETER_COLUMNS,
    GWQ_PARAMETER_REQUIRED_COLUMNS,
)
from .store import GwqParametersStore


def _clean_optional_text_series(series: pd.Series, *, strip: bool = True) -> pd.Series:
    na_mask = series.isna()
    text = series.astype(str)
    if strip:
        text = text.str.strip()
    empty_mask = na_mask | (text == "")
    return text.astype("object").where(~empty_mask, None)


def empty_parameters_frame() -> pd.DataFrame:
    data: dict[str, pd.Series] = {}
    for col in GWQ_PARAMETER_COLUMNS:
        if col in ("n_rows", "n_stations"):
            data[col] = pd.Series(dtype="int64")
        else:
            data[col] = pd.Series(dtype="object")
    return pd.DataFrame(data, columns=list(GWQ_PARAMETER_COLUMNS))


def normalize_parameters_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None:
        return empty_parameters_frame()
    missing = [col for col in GWQ_PARAMETER_REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise DataNotAvailableError(
            f"Invalid GWQ parameters table: missing required column(s): {missing}"
        )
    if df.empty:
        return empty_parameters_frame()

    work = df.copy()
    if "category" not in work.columns:
        work["category"] = pd.Series([None] * len(work), index=work.index, dtype="object")
    work = work[list(GWQ_PARAMETER_COLUMNS)].copy()

    work["parameter"] = _clean_optional_text_series(work["parameter"], strip=False)
    work["wris_label"] = _clean_optional_text_series(work["wris_label"], strip=True)
    work["reported_unit"] = _clean_optional_text_series(work["reported_unit"], strip=True)
    work["category"] = _clean_optional_text_series(work["category"], strip=True)
    work["n_rows"] = pd.to_numeric(work["n_rows"], errors="coerce").fillna(0).astype("int64")
    work["n_stations"] = (
        pd.to_numeric(work["n_stations"], errors="coerce").fillna(0).astype("int64")
    )
    work["date_min"] = _clean_optional_text_series(work["date_min"], strip=True)
    work["date_max"] = _clean_optional_text_series(work["date_max"], strip=True)
    work["note"] = _clean_optional_text_series(work["note"], strip=True)
    return work[list(GWQ_PARAMETER_COLUMNS)].reset_index(drop=True)


def format_param_suggestions(
    bad_name: str,
    valid_params: Sequence[str],
    *,
    allow_all: bool = False,
) -> str:
    key = bad_name.strip().lower()
    if allow_all and key == "all":
        return " Did you mean: 'all'?"
    candidates: dict[str, str] = {}
    for name in valid_params:
        candidates[name.lower()] = name
        trimmed = name.lstrip("_").lower()
        if trimmed and trimmed not in candidates:
            candidates[trimmed] = name
    if key in candidates:
        return f" Did you mean: {candidates[key]}?"
    return format_suggestions(key, candidates, limit=5, cutoff=0.45)


def resolve_parameters(
    parameters: Any,
    valid_params: Sequence[str],
) -> tuple[list[str], bool]:
    ordered_valid = list(valid_params)
    valid_set = set(ordered_valid)

    if parameters is None:
        raise ValueError(
            "parameters= is required for wris.gwq(). "
            "Pass a parameter name (e.g. 'no3'), a sequence of names, or 'all'. "
            "Call wris.parameters('gwq') to list valid GWQ parameter names."
        )

    if isinstance(parameters, str):
        if not parameters.strip():
            raise ValueError(
                "parameters= cannot be empty. "
                "Pass a parameter name (e.g. 'no3'), a sequence of names, or 'all'. "
                "Call wris.parameters('gwq') to list valid GWQ parameter names."
            )
        if parameters == "all":
            return ordered_valid, True
        if parameters not in valid_set:
            suggestion = format_param_suggestions(parameters, ordered_valid, allow_all=True)
            raise ValueError(
                f"Unknown GWQ parameter {parameters!r}.{suggestion} "
                "Parameter names are exact case-sensitive codes; "
                "call wris.parameters('gwq') to list valid names."
            )
        return [parameters], False

    if isinstance(parameters, (bool, bytes, bytearray, Mapping, pd.DataFrame)) or not isinstance(
        parameters, Iterable
    ):
        raise TypeError(
            f"Unsupported parameters type: {type(parameters).__name__}. "
            "Expected a parameter string, sequence of strings, or 'all'."
        )

    selected: list[str] = []
    seen: set[str] = set()
    for raw in parameters:
        if not isinstance(raw, str):
            raise TypeError(
                f"Unsupported parameter item type: {type(raw).__name__}. Expected str."
            )
        if not raw.strip():
            raise ValueError(
                "parameters= cannot contain empty strings. "
                "Call wris.parameters('gwq') to list valid GWQ parameter names."
            )
        if raw.strip().lower() == "all":
            raise ValueError(
                "Pass parameters='all' as a single string rather than inside a sequence."
            )
        if raw not in valid_set:
            suggestion = format_param_suggestions(raw, ordered_valid)
            raise ValueError(
                f"Unknown GWQ parameter {raw!r}.{suggestion} "
                "Parameter names are exact case-sensitive codes; "
                "call wris.parameters('gwq') to list valid names."
            )
        if raw not in seen:
            seen.add(raw)
            selected.append(raw)

    if not selected:
        raise ValueError(
            "parameters= cannot be empty. "
            "Pass a parameter name (e.g. 'no3'), a sequence of names, or 'all'. "
            "Call wris.parameters('gwq') to list valid GWQ parameter names."
        )
    return selected, False


def _fold_search_text(text: str) -> str:
    return text.casefold().replace("\u00b5", "u").replace("\u03bc", "u")


def _fold_search_series(series: pd.Series) -> pd.Series:
    return (
        series.fillna("")
        .str.casefold()
        .str.replace("\u00b5", "u", regex=False)
        .str.replace("\u03bc", "u", regex=False)
    )


def fetch_parameters(
    *,
    search: str | None = None,
    category: str | Iterable[str] | None = None,
    include_empty: bool = False,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    parameters_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    session: Any | None = None,
) -> pd.DataFrame:
    validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
    if search is not None and not isinstance(search, str):
        raise TypeError(f"Unsupported search type: {type(search).__name__}")
    if not isinstance(include_empty, bool):
        raise TypeError(
            f"include_empty must be a bool, got {type(include_empty).__name__}"
        )
    category_items = normalize_str_or_iterable(category, "category")

    store = GwqParametersStore(cache_dir=cache_dir, parameters_url=parameters_url)
    raw_df = store.load(
        cache=cache,
        offline=offline,
        refresh=refresh,
        proxies=build_proxy_dict(proxy),
        session=session,
    )
    df = normalize_parameters_frame(raw_df)
    if df.empty:
        return empty_parameters_frame()

    mask = pd.Series(True, index=df.index, dtype="bool")

    if not include_empty:
        mask &= df["n_rows"] > 0

    if category_items is not None:
        targets = {item.lower() for item in category_items}
        mask &= df["category"].fillna("").str.lower().isin(targets)

    if search is not None:
        needle = _fold_search_text(search.strip())
        if needle:
            hit = pd.Series(False, index=df.index, dtype="bool")
            for col in ("parameter", "wris_label", "reported_unit", "category", "note"):
                hit |= _fold_search_series(df[col]).str.contains(
                    needle, regex=False, na=False
                )
            mask &= hit

    return df.loc[mask, list(GWQ_PARAMETER_COLUMNS)].reset_index(drop=True)


__all__ = [
    "empty_parameters_frame",
    "fetch_parameters",
    "format_param_suggestions",
    "normalize_parameters_frame",
    "resolve_parameters",
]
