from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

_SCRIPTS_DIR: Path = Path(__file__).resolve().parent
_REPO_ROOT: Path = _SCRIPTS_DIR.parent
for _p in (str(_REPO_ROOT), str(_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _agency_probes import (
    discover_groundwater_live,
    extract_checkpoint_gw_candidates,
    probe_reservoir_state_agencies,
    verify_gw_agency_live,
)
from wrislib.core.agencies import _OFFICIAL_STATES_BY_NORM, _normalize_state_key
from wrislib.core.client import WrisClient
from wrislib.core.locations import LocationRegistry, get_registry
from wrislib.core.store import atomic_write_text as _atomic_write_text
from wrislib.exceptions import LocationNotFoundError
from wrislib.reservoir.operations import get_ffs_registry
from wrislib.reservoir.registry import get_reservoir_registry

_DEFAULT_OUT_PATH: Path = _REPO_ROOT / "wrislib" / "data" / "agencies.json"


def _canonicalize_state(state: str, registry: LocationRegistry) -> str:
    cleaned = str(state).strip()
    if not cleaned:
        return ""
    key = _normalize_state_key(cleaned)
    if key and key in _OFFICIAL_STATES_BY_NORM:
        return _OFFICIAL_STATES_BY_NORM[key]
    try:
        resolved = registry.resolve_state(cleaned).state
        resolved_key = _normalize_state_key(resolved)
        return _OFFICIAL_STATES_BY_NORM.get(resolved_key, resolved)
    except LocationNotFoundError:
        return cleaned


def _dedupe_and_sort(pairs: Iterable[tuple[str, str]]) -> list[dict[str, str]]:
    unique: set[tuple[str, str]] = set()
    for state, agency in pairs:
        st = str(state).strip()
        ag = str(agency).strip()
        if st and ag:
            unique.add((st, ag))
    return [
        {"agency": agency, "state": state}
        for state, agency in sorted(unique, key=lambda item: (item[0], item[1]))
    ]


def load_existing_entries(path: Path | None) -> dict[str, set[tuple[str, str]]]:
    if path is None or not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw_datasets = payload.get("datasets", {}) if isinstance(payload, dict) else {}
    result: dict[str, set[tuple[str, str]]] = {}
    for dataset_name, entries in raw_datasets.items():
        pairs: set[tuple[str, str]] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            state = str(entry.get("state") or "").strip()
            agency = str(entry.get("agency") or "").strip()
            if state and agency:
                pairs.add((state, agency))
        result[str(dataset_name).strip()] = pairs
    return result


def extract_groundwater_from_catalog(
    catalog_path: Path,
    registry: LocationRegistry,
    *,
    boundaries_stations_path: Path | None = None,
) -> set[tuple[str, str]]:
    df = pd.read_parquet(catalog_path)
    if "dataset" in df.columns:
        mask = df["dataset"].fillna("").astype(str).str.strip().str.lower() == "groundwater"
        df = df.loc[mask]
    if "agency" not in df.columns:
        raise ValueError(
            f"Groundwater catalog {catalog_path} is missing required column 'agency'."
        )
    use_boundary_states = False
    if boundaries_stations_path is not None:
        if "station_code" not in df.columns:
            raise ValueError(
                f"Groundwater catalog {catalog_path} is missing required column 'station_code' "
                "needed to join --boundaries-stations."
            )
        bnd = pd.read_parquet(boundaries_stations_path)
        missing_bnd = [col for col in ("station_code", "state") if col not in bnd.columns]
        if missing_bnd:
            raise ValueError(
                f"Boundaries stations file {boundaries_stations_path} is missing required "
                f"column(s): {missing_bnd}."
            )
        bnd_states = (
            bnd[["station_code", "state"]]
            .dropna(subset=["station_code"])
            .drop_duplicates(subset=["station_code"], keep="first")
        )
        if "state" in df.columns:
            df = df.drop(columns=["state"])
        df = df.merge(bnd_states, on="station_code", how="left")
        use_boundary_states = True
    elif "state" not in df.columns:
        raise ValueError(
            f"Groundwater catalog {catalog_path} does not contain a 'state' column; "
            "pass --boundaries-stations to join state assignments by station_code."
        )
    pairs: set[tuple[str, str]] = set()
    if df.empty:
        return pairs
    subset = df[["state", "agency"]].dropna().drop_duplicates()
    for raw_state, raw_agency in subset.itertuples(index=False, name=None):
        state = (
            str(raw_state).strip()
            if use_boundary_states
            else _canonicalize_state(str(raw_state), registry)
        )
        agency = str(raw_agency).strip()
        if state and agency:
            pairs.add((state, agency))
    return pairs


def extract_discharge_from_catalog(
    catalog_path: Path,
    registry: LocationRegistry,
) -> set[tuple[str, str]]:
    df = pd.read_parquet(catalog_path)
    missing = [col for col in ("state", "agency") if col not in df.columns]
    if missing:
        raise ValueError(
            f"Discharge catalog {catalog_path} is missing required column(s): {missing}."
        )
    pairs: set[tuple[str, str]] = set()
    if df.empty:
        return pairs
    subset = df[["state", "agency"]].dropna().drop_duplicates()
    for raw_state, raw_agency in subset.itertuples(index=False, name=None):
        state = _canonicalize_state(str(raw_state), registry)
        agency = str(raw_agency).strip()
        if state and agency:
            pairs.add((state, agency))
    return pairs


def extract_swq_from_catalog(
    catalog_path: Path,
    registry: LocationRegistry,
) -> set[tuple[str, str]]:
    df = pd.read_parquet(catalog_path)
    missing = [col for col in ("state", "agency") if col not in df.columns]
    if missing:
        raise ValueError(
            f"SWQ catalog {catalog_path} is missing required column(s): {missing}."
        )
    pairs: set[tuple[str, str]] = set()
    if df.empty:
        return pairs
    subset = df[["state", "agency"]].dropna().drop_duplicates()
    for raw_state, raw_agency in subset.itertuples(index=False, name=None):
        state = _canonicalize_state(str(raw_state), registry)
        agency = str(raw_agency).strip()
        if state and agency:
            pairs.add((state, agency))
    return pairs


def extract_gwq_from_catalog(
    catalog_path: Path,
    registry: LocationRegistry,
) -> set[tuple[str, str]]:
    df = pd.read_parquet(catalog_path)
    missing = [col for col in ("state", "agency") if col not in df.columns]
    if missing:
        raise ValueError(
            f"GWQ catalog {catalog_path} is missing required column(s): {missing}."
        )
    pairs: set[tuple[str, str]] = set()
    if df.empty:
        return pairs
    subset = df[["state", "agency"]].dropna().drop_duplicates()
    for raw_state, raw_agency in subset.itertuples(index=False, name=None):
        state = _canonicalize_state(str(raw_state), registry)
        agency = str(raw_agency).strip()
        if state and agency:
            pairs.add((state, agency))
    return pairs


def extract_cwc_reservoir_pairs(registry: LocationRegistry) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for rec in get_reservoir_registry().list_reservoirs():
        state = _canonicalize_state(rec.state, registry)
        if state:
            pairs.add((state, "CWC"))
    return pairs


def extract_ffs_reservoir_pairs(registry: LocationRegistry) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for rec in get_ffs_registry().list_stations():
        state = _canonicalize_state(rec.state, registry)
        if state:
            pairs.add((state, "CWC"))
    return pairs


def build_agencies_payload(
    *,
    catalog: Path | None = None,
    discharge_catalog: Path | None = None,
    swq_catalog: Path | None = None,
    gwq_catalog: Path | None = None,
    boundaries_stations: Path | None = None,
    checkpoints: Path | None = None,
    existing_out: Path | None = None,
    proxy: str | None = None,
    skip_network: bool = False,
    client: WrisClient | None = None,
) -> dict[str, Any]:
    registry = get_registry()
    existing = load_existing_entries(existing_out)

    gw_pairs: set[tuple[str, str]] = set()
    if catalog is not None:
        gw_pairs.update(
            extract_groundwater_from_catalog(
                catalog,
                registry,
                boundaries_stations_path=boundaries_stations,
            )
        )
    elif skip_network:
        for state, agency in existing.get("groundwater", set()):
            canon = _canonicalize_state(state, registry)
            if canon:
                gw_pairs.add((canon, agency))

    discharge_pairs: set[tuple[str, str]] = set()
    if discharge_catalog is not None:
        discharge_pairs.update(extract_discharge_from_catalog(discharge_catalog, registry))
    else:
        for state, agency in existing.get("river_discharge", set()):
            canon = _canonicalize_state(state, registry)
            if canon:
                discharge_pairs.add((canon, agency))

    swq_pairs: set[tuple[str, str]] = set()
    if swq_catalog is not None:
        swq_pairs.update(extract_swq_from_catalog(swq_catalog, registry))
    else:
        for state, agency in existing.get("swq", set()):
            canon = _canonicalize_state(state, registry)
            if canon:
                swq_pairs.add((canon, agency))

    gwq_pairs: set[tuple[str, str]] = set()
    if gwq_catalog is not None:
        gwq_pairs.update(extract_gwq_from_catalog(gwq_catalog, registry))
    else:
        for state, agency in existing.get("gwq", set()):
            canon = _canonicalize_state(state, registry)
            if canon:
                gwq_pairs.add((canon, agency))

    reservoir_pairs = extract_cwc_reservoir_pairs(registry)
    ops_pairs = extract_ffs_reservoir_pairs(registry)

    if skip_network:
        for state, agency in existing.get("reservoir", set()):
            if agency.lower() != "cwc":
                canon = _canonicalize_state(state, registry)
                if canon:
                    reservoir_pairs.add((canon, agency))
    else:
        resolved_checkpoints = checkpoints
        if resolved_checkpoints is None and catalog is not None:
            sibling = catalog.parent / "checkpoints"
            if sibling.is_dir():
                resolved_checkpoints = sibling

        owns_client = client is None
        active_client = client if client is not None else WrisClient(proxy=proxy)
        try:
            extra_gw = discover_groundwater_live(
                active_client,
                registry,
                known_pairs=gw_pairs,
                checkpoints_dir=resolved_checkpoints,
            )
            gw_pairs.update(extra_gw)
            state_res = probe_reservoir_state_agencies(
                active_client, registry, _canonicalize_state
            )
            reservoir_pairs.update(state_res)
        finally:
            if owns_client:
                active_client.close()

    datasets: dict[str, list[dict[str, str]]] = {
        "groundwater": _dedupe_and_sort(gw_pairs),
        "gwq": _dedupe_and_sort(gwq_pairs),
        "reservoir": _dedupe_and_sort(reservoir_pairs),
        "reservoir_operations": _dedupe_and_sort(ops_pairs),
        "river_discharge": _dedupe_and_sort(discharge_pairs),
        "swq": _dedupe_and_sort(swq_pairs),
    }
    return {"version": 1, "datasets": datasets}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="build_agencies.py",
        description="Build bundled wrislib agencies.json directory.",
    )
    parser.add_argument("--out", type=Path, default=_DEFAULT_OUT_PATH, help="Output JSON path.")
    parser.add_argument(
        "--catalog",
        type=Path,
        default=None,
        help="Optional path to groundwater_catalog.parquet for groundwater agencies.",
    )
    parser.add_argument(
        "--discharge-catalog",
        type=Path,
        default=None,
        help="Optional path to discharge_catalog.parquet for river_discharge agencies.",
    )
    parser.add_argument(
        "--swq-catalog",
        type=Path,
        default=None,
        help="Optional path to swq_catalog.parquet for swq agencies.",
    )
    parser.add_argument(
        "--gwq-catalog",
        type=Path,
        default=None,
        help="Optional path to gwq_catalog.parquet for gwq agencies.",
    )
    parser.add_argument(
        "--boundaries-stations",
        type=Path,
        default=None,
        help="Optional path to boundaries_<version>_stations.parquet for station state assignments.",
    )
    parser.add_argument(
        "--checkpoints",
        type=Path,
        default=None,
        help="Optional path to catalog build checkpoints directory.",
    )
    parser.add_argument(
        "--proxy",
        type=str,
        default=None,
        help="Optional proxy URL for live India-WRIS probing.",
    )
    parser.add_argument(
        "--skip-network",
        action="store_true",
        help="Rebuild offline from local catalogs, bundled reservoir JSONs, and existing output.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_agencies_payload(
        catalog=args.catalog,
        discharge_catalog=args.discharge_catalog,
        swq_catalog=args.swq_catalog,
        gwq_catalog=args.gwq_catalog,
        boundaries_stations=args.boundaries_stations,
        checkpoints=args.checkpoints,
        existing_out=args.out,
        proxy=args.proxy,
        skip_network=args.skip_network,
    )
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    _atomic_write_text(args.out, serialized)
    for name, entries in payload["datasets"].items():
        unique_agencies = len({row["agency"] for row in entries})
        unique_states = len({row["state"] for row in entries})
        print(
            f"{name}: {len(entries)} (state, agency) pairs, "
            f"{unique_agencies} agencies, {unique_states} states"
        )
    return 0


__all__ = [
    "build_agencies_payload",
    "discover_groundwater_live",
    "extract_checkpoint_gw_candidates",
    "extract_cwc_reservoir_pairs",
    "extract_discharge_from_catalog",
    "extract_ffs_reservoir_pairs",
    "extract_groundwater_from_catalog",
    "extract_gwq_from_catalog",
    "extract_swq_from_catalog",
    "load_existing_entries",
    "main",
    "parse_args",
    "probe_reservoir_state_agencies",
    "verify_gw_agency_live",
]

if __name__ == "__main__":
    raise SystemExit(main())
