from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pandas as pd

from .constants import (
    GWQ_ALL_PARAMETER_SET,
    GWQ_METADATA_COLUMN_SET,
    GWQ_WELL_METADATA_COLUMNS,
)

_DEFAULT_STANDARD_VALUE_COLS: frozenset[str] = frozenset(
    {
        "depth_m",
        "discharge_cumecs",
        "storage_bcm",
        "inflow_cumecs",
    }
)
_GWQ_DISALLOWED_VALUE_COLS: frozenset[str] = (
    GWQ_METADATA_COLUMN_SET | GWQ_WELL_METADATA_COLUMNS
)


def is_gwq_frame(
    df: pd.DataFrame,
    standard_value_cols: Iterable[str] = _DEFAULT_STANDARD_VALUE_COLS,
) -> bool:
    cols = set(df.columns)
    if cols & set(standard_value_cols):
        return False
    dataset = df.attrs.get("dataset")
    if dataset == "gwq":
        return True
    if isinstance(dataset, str) and dataset.strip():
        return False
    if "sample_collection_id" in cols:
        return True
    if "station_code" in cols and bool(cols & GWQ_ALL_PARAMETER_SET):
        return True
    return False


def _available_gwq_params(
    df: pd.DataFrame,
    standard_value_cols: Iterable[str] = _DEFAULT_STANDARD_VALUE_COLS,
) -> list[str]:
    std_set = set(standard_value_cols)
    return [
        str(col)
        for col in df.columns
        if col not in _GWQ_DISALLOWED_VALUE_COLS and col not in std_set
    ]


def validate_gwq_value_col(
    df: pd.DataFrame,
    value_col: Any,
    *,
    fn_name: str,
    standard_value_cols: Iterable[str] = _DEFAULT_STANDARD_VALUE_COLS,
) -> str | None:
    if not is_gwq_frame(df, standard_value_cols=standard_value_cols):
        if value_col is not None and not isinstance(value_col, str):
            raise ValueError(
                f"{fn_name}() requires a single string column name for value_col=."
            )
        return value_col

    if value_col is None:
        present = _available_gwq_params(df, standard_value_cols=standard_value_cols)
        preview = ", ".join(repr(col) for col in present[:8])
        suffix = f" Available parameter columns: {preview}." if preview else ""
        raise ValueError(
            f"{fn_name}() requires an explicit single value_col= for groundwater quality "
            f"DataFrames (never auto-picks a parameter column).{suffix}"
        )
    if not isinstance(value_col, str) or not value_col.strip():
        raise ValueError(
            f"{fn_name}() requires a single non-empty parameter column name for value_col= "
            "(e.g. value_col='no3')."
        )
    if value_col in _GWQ_DISALLOWED_VALUE_COLS:
        present = _available_gwq_params(df, standard_value_cols=standard_value_cols)
        preview = ", ".join(repr(col) for col in present[:8])
        suffix = f" Available parameter columns: {preview}." if preview else ""
        raise ValueError(
            f"{fn_name}() cannot use GWQ metadata column {value_col!r} as value_col=. "
            f"Pass a numeric parameter column name (e.g. value_col='no3').{suffix}"
        )
    return value_col


__all__ = [
    "is_gwq_frame",
    "validate_gwq_value_col",
]
