from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from wrislib.core.client import WrisClient
from wrislib.core.datasets import DatasetSpec, get_dataset
from wrislib.core.locations import DistrictRecord, LocationRegistry
from wrislib.exceptions import ApiError
from wrislib.reservoir.engine import _WRIS_EMPTY_500_MARKERS

_SLUG_RE = re.compile(r"[^a-z0-9]+")
DEFAULT_GW_VERIFY_WINDOWS: tuple[tuple[str, str], ...] = (
    ("2020-01-01", "2025-12-31"),
    ("2010-01-01", "2019-12-31"),
)
DEFAULT_RESERVOIR_PROBE_WINDOWS: tuple[tuple[str, str], ...] = (
    ("2025-06-01", "2025-06-10"),
    ("2024-01-01", "2024-01-05"),
    ("2023-08-01", "2023-08-05"),
    ("2021-09-01", "2021-09-05"),
)


def _slugify(text: str) -> str:
    return _SLUG_RE.sub("_", text.strip().lower()).strip("_")


def fetch_district_agency_records(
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
    windows: Sequence[tuple[str, str]] = DEFAULT_GW_VERIFY_WINDOWS,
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
                for _, agency_name in fetch_district_agency_records(client, spec, dist_rec):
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
    canonicalize_state: Callable[[str, LocationRegistry], str],
    *,
    windows: Sequence[tuple[str, str]] = DEFAULT_RESERVOIR_PROBE_WINDOWS,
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
                state = canonicalize_state(raw_state, registry)
                if state:
                    verified.add((state, raw_agency))
                break
    return verified
