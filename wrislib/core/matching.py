from __future__ import annotations

import difflib
from collections.abc import Mapping


def format_suggestions(
    key: str,
    candidates: Mapping[str, str],
    *,
    limit: int = 3,
    cutoff: float = 0.6,
) -> str:
    matches = difflib.get_close_matches(key, list(candidates.keys()), n=limit, cutoff=cutoff)
    seen: list[str] = []
    for match in matches:
        display = candidates[match]
        if display not in seen:
            seen.append(display)
    if not seen:
        return ""
    return f" Did you mean: {', '.join(seen)}?"


__all__ = ["format_suggestions"]
