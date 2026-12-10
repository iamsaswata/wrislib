from __future__ import annotations

from collections.abc import Iterable, Mapping

import pandas as pd


def normalize_str_or_iterable(
    value: str | Iterable[str] | None,
    name: str,
    *,
    strip_items: bool = True,
) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip() if strip_items else value
        if not cleaned.strip():
            raise ValueError(f"{name} cannot be empty.")
        return [str(cleaned)]
    if isinstance(value, (bytes, bytearray, Mapping, pd.DataFrame)) or not isinstance(
        value, Iterable
    ):
        raise TypeError(f"Unsupported {name} type: {type(value).__name__}")
    items: list[str] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, str):
            raise TypeError(f"Unsupported {name} item type: {type(raw).__name__}")
        cleaned = raw.strip() if strip_items else raw
        if not cleaned.strip():
            raise ValueError(f"{name} cannot be empty.")
        text = str(cleaned)
        if text not in seen:
            seen.add(text)
            items.append(text)
    if not items:
        raise ValueError(f"{name} cannot be empty.")
    return items


__all__ = ["normalize_str_or_iterable"]
