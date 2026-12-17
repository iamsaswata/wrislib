from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

_REPO_ROOT: Path = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from wrislib.core.client import WrisClient
from wrislib.core.store import atomic_write_text as _atomic_write_text
from wrislib.core.datasets import DatasetSpec, get_dataset
from wrislib.core.locations import DistrictRecord, LocationRegistry, get_registry
from wrislib.exceptions import ApiError, LocationNotFoundError
from wrislib.reservoir.engine import _WRIS_EMPTY_500_MARKERS
from wrislib.reservoir.operations import get_ffs_registry
from wrislib.reservoir.registry import get_reservoir_registry


def _fetch_district_agency_records(
    client: WrisClient,
    spec: DatasetSpec,
    district_rec: DistrictRecord,
) -> list[tuple[str, str]]:
    if spec.code is None:
        return []
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for did in district_rec.ids:
        rows = client.post_master(
            "/masterAgency/AgencyListInAnyCase",
            {
                "district_id": str(did),
                "datasetcode": spec.code,
                "localriverid": 0,
                "tributaryid": 0,
            },
        )
        for row in rows:
            raw_name = row.get("agencyname") or row.get("agencyName") or row.get("agency_name")
            raw_id = row.get("agencyid") if row.get("agencyid") is not None else row.get("agencyId")
            if raw_name is None:
                continue
            name = str(raw_name).strip()
            if not name:
                continue
            agency_id = "" if raw_id is None else str(raw_id).strip()
            key = (agency_id, name)
            if key not in seen:
                seen.add(key)
                found.append(key)
    return found

_DEFAULT_OUT_PATH: Path = _REPO_ROOT / "wrislib" / "data" / "agencies.json"
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_DEFAULT_GW_VERIFY_WINDOWS: tuple[tuple[str, str], ...] = (
    ("2020-01-01", "2025-12-31"),
    ("2010-01-01", "2019-12-31"),
)
_DEFAULT_RESERVOIR_PROBE_WINDOWS: tuple[tuple[str, str], ...] = (
    ("2025-06-01", "2025-06-10"),
    ("2024-01-01", "2024-01-05"),
    ("2023-08-01", "2023-08-05"),
    ("2021-09-01", "2021-09-05"),
)


def _slugify(text: str) -> str:
    return _SLUG_RE.sub("_", text.strip().lower()).strip("_")


def _canonicalize_state(state: str, registry: LocationRegistry) -> str:
    cleaned = str(state).strip()
    if not cleaned:
        return ""
    try:
        return registry.resolve_state(cleaned).state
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


def extract_checkpoint_gw_candidates(
    checkpoints_dir: Path,
    registry: LocationRegistry,
) -> dict[tuple[str, str], list[str]]:
    slug_to_state: dict[str, str] = {}
    dist_lookup: dict[tuple[str, str], str] = {}
    for state_rec in registry.list_states():
        st_slug = _slugify(state_rec.state)
        slug_to_state[st_slug] = state_rec.state
        for dist_rec in state_rec.districts:
            dist_lookup[(state_rec.state, _slugify(dist_rec.name))] = dist_rec.name

    candidates: dict[tuple[str, str], list[str]] = {}
    for path in sorted(checkpoints_dir.glob("*__agencies.json")):
        parts = path.name.split("__")
        if len(parts) < 3:
            continue
        state = slug_to_state.get(parts[0])
        if not state:
            continue
        district = dist_lookup.get((state, parts[1]), parts[1])
        raw_agencies = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw_agencies, list):
            continue
        for item in raw_agencies:
            if isinstance(item, dict):
                raw_name = item.get("agencyname") or item.get("agencyName") or item.get("agency_name")
            else:
                raw_name = item
            agency = str(raw_name or "").strip()
            if not agency:
                continue
            bucket = candidates.setdefault((state, agency), [])
            if district not in bucket:
                bucket.append(district)
    return candidates


def verify_gw_agency_live(
    client: WrisClient,
    state: str,
    agency: str,
    districts: Sequence[str],
    *,
    windows: Sequence[tuple[str, str]] = _DEFAULT_GW_VERIFY_WINDOWS,
    max_districts: int = 3,
) -> bool:
    for district in list(districts)[:max_districts]:
        for start_str, end_str in windows:
            try:
                rows = client.post_dataset(
                    "/Dataset/Ground Water Level",
                    {
                        "stateName": state,
                        "districtName": district,
                        "agencyName": agency,
                        "startdate": start_str,
                        "enddate": end_str,
                        "download": "false",
                        "page": "0",
                        "size": "10",
                    },
                )
            except ApiError:
                break
            if rows:
                return True
    return False


def discover_groundwater_live(
    client: WrisClient,
    registry: LocationRegistry,
    *,
    known_pairs: set[tuple[str, str]],
    checkpoints_dir: Path | None = None,
) -> set[tuple[str, str]]:
    candidates: dict[tuple[str, str], list[str]] = {}
    if checkpoints_dir is not None and checkpoints_dir.is_dir():
        candidates = extract_checkpoint_gw_candidates(checkpoints_dir, registry)
    elif not known_pairs:
        spec = get_dataset("groundwater")
        for state_rec in registry.list_states():
            for dist_rec in state_rec.districts:
                for _, agency_name in _fetch_district_agency_records(client, spec, dist_rec):
                    bucket = candidates.setdefault((state_rec.state, agency_name), [])
                    if dist_rec.name not in bucket:
                        bucket.append(dist_rec.name)

    verified: set[tuple[str, str]] = set()
    for (state, agency), districts in sorted(candidates.items()):
        if (state, agency) in known_pairs:
            continue
        if verify_gw_agency_live(client, state, agency, districts):
            verified.add((state, agency))
    return verified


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


def _query_resdnlddata(
    client: WrisClient,
    *,
    agency: str,
    parent: str,
    start_str: str,
    end_str: str,
) -> list[dict[str, Any]]:
    body = {
        "stnVal": {
            "Reporttype": "Level & Storage Timeseries",
            "View": "Admin",
            "Agencyname": agency,
            "Reservoir": "All",
            "Timestep": "Daily",
            "Parent": parent,
            "Child": "",
            "Startdate": start_str,
            "Enddate": end_str,
        }
    }
    payload = client.post_raw_json(
        "/resdnlddata",
        json_body=body,
        empty_on_500_markers=_WRIS_EMPTY_500_MARKERS,
    )
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [row for row in data if isinstance(row, dict)]
    return []


def probe_reservoir_state_agencies(
    client: WrisClient,
    registry: LocationRegistry,
    *,
    windows: Sequence[tuple[str, str]] = _DEFAULT_RESERVOIR_PROBE_WINDOWS,
) -> set[tuple[str, str]]:
    raw_candidates: set[tuple[str, str]] = set()
    for start_str, end_str in windows:
        try:
            rows = _query_resdnlddata(
                client,
                agency="All",
                parent="",
                start_str=start_str,
                end_str=end_str,
            )
        except ApiError:
            continue
        for row in rows:
            raw_state = str(row.get("Parent") or "").strip()
            raw_agency = str(row.get("Agency Name") or "").strip()
            if not raw_state or not raw_agency:
                continue
            if raw_agency.lower() == "cwc":
                continue
            raw_candidates.add((raw_state, raw_agency))

    verified: set[tuple[str, str]] = set()
    for raw_state, raw_agency in sorted(raw_candidates):
        for start_str, end_str in windows:
            try:
                rows = _query_resdnlddata(
                    client,
                    agency=raw_agency,
                    parent=raw_state,
                    start_str=start_str,
                    end_str=end_str,
                )
            except ApiError:
                continue
            if rows:
                state = _canonicalize_state(raw_state, registry)
                if state:
                    verified.add((state, raw_agency))
                break
    return verified


def build_agencies_payload(
    *,
    catalog: Path | None = None,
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
            state_res = probe_reservoir_state_agencies(active_client, registry)
            reservoir_pairs.update(state_res)
        finally:
            if owns_client:
                active_client.close()

    return {
        "version": 1,
        "datasets": {
            "groundwater": _dedupe_and_sort(gw_pairs),
            "reservoir": _dedupe_and_sort(reservoir_pairs),
            "reservoir_operations": _dedupe_and_sort(ops_pairs),
        },
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="build_agencies.py",
        description="Build bundled wrislib agencies.json directory.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=_DEFAULT_OUT_PATH,
        help="Output JSON path.",
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=None,
        help="Optional path to groundwater_catalog.parquet for groundwater agencies.",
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
        help="Rebuild offline from local catalog, bundled reservoir JSONs, and existing output.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_agencies_payload(
        catalog=args.catalog,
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


if __name__ == "__main__":
    raise SystemExit(main())
