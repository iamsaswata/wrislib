from __future__ import annotations

import argparse
import ast
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import requests

_SCRIPTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPTS_DIR.parent
_DEFAULT_CWC_PATH = _REPO_ROOT / "wrislib" / "data" / "reservoirs_cwc.json"
_DEFAULT_FFS_PATH = _REPO_ROOT / "wrislib" / "data" / "reservoirs_ffs.json"
_DEFAULT_BASINS_PATH = _REPO_ROOT / "wrislib" / "data" / "basins.json"
_DEFAULT_PARQUET_SCRIPT = _SCRIPTS_DIR / "build_cwc_weekly_parquet.py"
_DEFAULT_AGENCIES_SCRIPT = _SCRIPTS_DIR / "build_agencies.py"
_DEFAULT_EXPLORER_SCRIPT = _SCRIPTS_DIR / "build_explorer_data.py"

_NON_ALNUM_RE = re.compile(r"[^A-Z0-9]+")
_NAME_ALIAS_RE = re.compile(r"(NAME_ALIAS_MAP\s*:\s*dict\[str,\s*str\]\s*=\s*\{.*?\n\})", re.DOTALL)
_NON_RESERVOIR_TYPES = frozenset({"base", "level", "level forecast"})
_EXCLUDED_FFS_CODES = frozenset({"5635"})


def normalize_alias_key(text: str) -> str:
    return _NON_ALNUM_RE.sub("", text.strip().upper())


def _clean_opt_str(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(str(value).strip().split())
    return None if not cleaned or cleaned == "-" else cleaned


def _clean_opt_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _extract_nested_name(row: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        val = row.get(key)
        cleaned = _clean_opt_str(val.get("name") if isinstance(val, dict) else val)
        if cleaned is not None:
            return cleaned
    return None


def _first_float(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        val = _clean_opt_float(row.get(key))
        if val is not None:
            return val
    return None


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _resolve_basin(basin: str, basins_path: Path) -> tuple[str, str]:
    cleaned = " ".join(basin.strip().split())
    if basins_path.exists():
        payload = json.loads(basins_path.read_text(encoding="utf-8"))
        for item in payload.get("basins", []):
            canon = str(item["basin"]).strip()
            wris_name = str(item.get("basin_wris") or f"{canon} Basin").strip()
            candidates = {canon.lower(), wris_name.lower()}
            candidates.update(str(a).strip().lower() for a in item.get("aliases", []) if str(a).strip())
            if cleaned.lower() in candidates:
                return canon, wris_name
    wris_name = cleaned if cleaned.lower().endswith(" basin") else f"{cleaned} Basin"
    return cleaned, wris_name


def _rebuild_downstream(
    *,
    repo_root: Path = _REPO_ROOT,
    agencies_script: Path = _DEFAULT_AGENCIES_SCRIPT,
    explorer_script: Path = _DEFAULT_EXPLORER_SCRIPT,
) -> None:
    for cmd in (
        [sys.executable, str(agencies_script), "--skip-network"],
        [sys.executable, str(explorer_script)],
    ):
        proc = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True, check=False)
        if proc.stdout:
            sys.stderr.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            raise RuntimeError(f"Command {' '.join(cmd)} failed with exit code {proc.returncode}.")


def _find_cwc_target(reservoirs: list[dict[str, Any]], target: str) -> dict[str, Any] | None:
    cleaned = " ".join(target.strip().split())
    if not cleaned:
        return None
    target_lower = cleaned.lower()
    target_norm = normalize_alias_key(cleaned)
    for item in reservoirs:
        if any(str(item.get(f) or "").strip().lower() == target_lower for f in ("name", "rsms_name", "reservoir_id")):
            return item
    if target_norm:
        for item in reservoirs:
            if any(normalize_alias_key(str(item.get(f) or "")) == target_norm for f in ("name", "rsms_name")):
                return item
    return None


def add_alias(
    alias: str,
    target: str,
    *,
    cwc_path: Path = _DEFAULT_CWC_PATH,
    parquet_script_path: Path = _DEFAULT_PARQUET_SCRIPT,
) -> dict[str, Any]:
    alias_key = normalize_alias_key(alias)
    if not alias_key:
        raise ValueError("Alias must contain at least one alphanumeric character.")
    cwc_payload = json.loads(cwc_path.read_text(encoding="utf-8"))
    matched = _find_cwc_target(list(cwc_payload.get("reservoirs", [])), target)
    if matched is None:
        raise ValueError(f"Target reservoir {target!r} not found in {cwc_path.name}.")
    canonical_target = str(matched.get("rsms_name") or matched["name"]).strip().upper()
    source = parquet_script_path.read_text(encoding="utf-8")
    block_match = _NAME_ALIAS_RE.search(source)
    if block_match is None:
        raise RuntimeError(f"NAME_ALIAS_MAP block not found in {parquet_script_path}.")
    parsed = ast.literal_eval(block_match.group(1).split("=", 1)[1].strip())
    if not isinstance(parsed, dict):
        raise RuntimeError("Parsed NAME_ALIAS_MAP is not a dictionary.")
    alias_map = {str(k): str(v) for k, v in parsed.items()}
    entry_line = f"{json.dumps(alias_key)}: {json.dumps(canonical_target)},"
    summary: dict[str, Any] = {
        "action": "add_alias",
        "changed": False,
        "alias": alias_key,
        "target": canonical_target,
        "reservoir_name": str(matched["name"]),
        "entry_line": entry_line,
        "sync_note": f"Remember to sync NAME_ALIAS_MAP in wrislib-cwc-relay/api/parser.py with: {entry_line}",
    }
    if alias_key in alias_map:
        if alias_map[alias_key] == canonical_target:
            return summary
        raise ValueError(
            f"Alias {alias_key!r} already maps to {alias_map[alias_key]!r}; cannot remap to {canonical_target!r}."
        )
    alias_map[alias_key] = canonical_target
    lines = ["NAME_ALIAS_MAP: dict[str, str] = {"]
    lines.extend(f"    {json.dumps(k)}: {json.dumps(v)}," for k, v in sorted(alias_map.items()))
    lines.append("}")
    updated_source = source[: block_match.start(1)] + "\n".join(lines) + source[block_match.end(1) :]
    ast.parse(updated_source)
    _atomic_write_text(parquet_script_path, updated_source)
    summary["changed"] = True
    return summary


def add_reservoir(
    *,
    name: str,
    state: str,
    basin: str,
    reservoir_id: str,
    district: str | None = None,
    sub_basin: str | None = None,
    frl_m: float | None = None,
    live_cap_bcm: float | None = None,
    lat: float | None = None,
    lon: float | None = None,
    cwc_path: Path = _DEFAULT_CWC_PATH,
    basins_path: Path = _DEFAULT_BASINS_PATH,
    skip_rebuild: bool = False,
    agencies_script: Path = _DEFAULT_AGENCIES_SCRIPT,
    explorer_script: Path = _DEFAULT_EXPLORER_SCRIPT,
) -> dict[str, Any]:
    clean_name = _clean_opt_str(name)
    clean_state = _clean_opt_str(state)
    clean_basin = _clean_opt_str(basin)
    clean_id = _clean_opt_str(reservoir_id)
    if not clean_name or not clean_state or not clean_basin or not clean_id:
        raise ValueError("name, state, basin, and reservoir_id are all required.")
    payload = json.loads(cwc_path.read_text(encoding="utf-8"))
    reservoirs = list(payload.get("reservoirs", []))
    id_key = clean_id.lower()
    pair_key = (clean_name.lower(), clean_state.lower())
    for item in reservoirs:
        if str(item.get("reservoir_id") or "").strip().lower() == id_key:
            raise ValueError(f"Duplicate reservoir_id {clean_id!r} already exists.")
        existing_pair = (
            " ".join(str(item.get("name") or "").strip().split()).lower(),
            " ".join(str(item.get("state") or "").strip().split()).lower(),
        )
        if existing_pair == pair_key:
            raise ValueError(f"Duplicate reservoir ({clean_name!r}, {clean_state!r}) already exists.")
    canonical_basin, basin_wris = _resolve_basin(clean_basin, basins_path)
    entry: dict[str, Any] = {
        "reservoir_id": clean_id, "rsms_id": None, "name": clean_name, "rsms_name": clean_name.upper(),
        "wris_name": None, "ffs_station_code_raw": None, "ffs_station_code": None, "ffs_type": None,
        "state": clean_state, "district": _clean_opt_str(district), "basin": canonical_basin,
        "basin_wris": basin_wris, "sub_basin": _clean_opt_str(sub_basin),
        "latitude": _clean_opt_float(lat), "longitude": _clean_opt_float(lon),
        "frl_m": _clean_opt_float(frl_m), "dsl_m": None, "live_cap_bcm": _clean_opt_float(live_cap_bcm),
        "gross_cap_bcm": None, "dead_cap_bcm": None, "wris_min_date": None, "wris_max_date": None,
        "storage_curve_step": False, "aliases": [],
    }
    reservoirs.append(entry)
    reservoirs.sort(key=lambda r: (str(r.get("name") or "").lower(), str(r.get("reservoir_id") or "").lower()))
    payload["reservoirs"] = reservoirs
    if "reservoir_count" in payload:
        payload["reservoir_count"] = len(reservoirs)
    if "compiled_at" in payload:
        payload["compiled_at"] = date.today().isoformat()
    _atomic_write_text(cwc_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    if not skip_rebuild:
        _rebuild_downstream(agencies_script=agencies_script, explorer_script=explorer_script)
    return {
        "action": "add_reservoir",
        "changed": True,
        "reservoir_id": clean_id,
        "name": clean_name,
        "state": clean_state,
        "basin": canonical_basin,
        "reservoir_count": len(reservoirs),
    }


def is_ffs_reservoir_station(row: dict[str, Any]) -> bool:
    if not isinstance(row, dict):
        return False
    code = str(row.get("stationCode") or "").strip()
    if not code or code.lower() in _EXCLUDED_FFS_CODES:
        return False
    name = str(row.get("name") or row.get("stationName") or "").strip()
    if code.isdigit() and name.isdigit():
        return False
    if "floodForecastStaticStationCode" in row:
        ff_static = row.get("floodForecastStaticStationCode")
        if not isinstance(ff_static, dict):
            return False
        return str(ff_static.get("type") or "").strip().lower() == "inflow"
    station_type = str(row.get("stationType") or "").strip().lower()
    flood_forecast = row.get("floodForecast")
    if "inflow" in station_type:
        return flood_forecast is not False
    if row.get("reservoir") is True:
        return flood_forecast is not False and station_type not in _NON_RESERVOIR_TYPES
    return "reservoir" in station_type and flood_forecast is not False


def fetch_ffs_stations(
    relay_url: str,
    relay_token: str,
    *,
    page_size: int = 200,
    max_pages: int = 50,
    session: requests.Session | None = None,
) -> list[dict[str, Any]]:
    base, token = relay_url.strip().rstrip("/"), relay_token.strip()
    if not base or not token:
        raise ValueError("relay_url and relay_token are required for FFS actions.")
    owns_session = session is None
    active = session if session is not None else requests.Session()
    all_rows: list[dict[str, Any]] = []
    try:
        headers = {"Authorization": f"Bearer {token}"}
        for page in range(max_pages):
            resp = active.get(
                f"{base}/ffs-stations",
                headers=headers,
                params={"page": page, "size": page_size, "type": "Inflow"},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict):
                if data.get("ok") is False:
                    raise RuntimeError(f"Relay /ffs-stations error on page {page}.")
                batch = list(data.get("rows") or [])
            elif isinstance(data, list):
                batch = list(data)
            else:
                raise RuntimeError(f"Unexpected /ffs-stations response: {type(data).__name__}")
            if not batch:
                break
            all_rows.extend(item for item in batch if isinstance(item, dict))
    finally:
        if owns_session:
            active.close()
    return all_rows


def _build_ffs_entry(
    row: dict[str, Any], *, cwc_by_ffs_code: dict[str, str], basins_path: Path
) -> dict[str, Any]:
    raw_code = str(row["stationCode"])
    code = raw_code.strip()
    ffs_name = _clean_opt_str(row.get("stationName") or row.get("name")) or code
    name = _clean_opt_str(row.get("name") or row.get("stationName")) or code
    raw_basin = _extract_nested_name(row, "basin", "basinName")
    basin = _resolve_basin(raw_basin, basins_path)[0] if raw_basin is not None else None
    ff_static = row.get("floodForecastStaticStationCode")
    static_dict = ff_static if isinstance(ff_static, dict) else {}
    return {
        "station_code_raw": raw_code, "station_code": code,
        "reservoir_id": cwc_by_ffs_code.get(code.lower()), "name": name, "ffs_name": ffs_name,
        "state": _extract_nested_name(row, "stateCode", "stateName", "state") or "",
        "district": _extract_nested_name(row, "districtId", "district", "districtName"),
        "basin": basin, "river": _extract_nested_name(row, "localRiver", "river", "riverName"),
        "latitude": _first_float(row, "lat", "latitude"), "longitude": _first_float(row, "lon", "longitude"),
        "frl_m": _first_float(static_dict, "frl") or _first_float(row, "frl_m", "frl", "fullReservoirLevel"),
        "mwl_m": _first_float(static_dict, "mwl") or _first_float(row, "mwl_m", "mwl", "maximumWaterLevel"),
        "ffs_type": "Inflow", "aliases": [ffs_name] if ffs_name != name else [],
    }


def _load_cwc_ffs_code_map(cwc_path: Path) -> dict[str, str]:
    if not cwc_path.exists():
        return {}
    payload = json.loads(cwc_path.read_text(encoding="utf-8"))
    return {
        code.lower(): rid
        for item in payload.get("reservoirs", [])
        if (code := _clean_opt_str(item.get("ffs_station_code")))
        and (rid := _clean_opt_str(item.get("reservoir_id")))
    }


def check_ffs(
    relay_url: str,
    relay_token: str,
    *,
    ffs_path: Path = _DEFAULT_FFS_PATH,
    cwc_path: Path = _DEFAULT_CWC_PATH,
    basins_path: Path = _DEFAULT_BASINS_PATH,
    page_size: int = 200,
    max_pages: int = 50,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    ffs_payload = json.loads(ffs_path.read_text(encoding="utf-8"))
    existing_stations = list(ffs_payload.get("stations", []))
    existing_codes = {
        str(item.get(key) or "").strip().lower()
        for item in existing_stations
        for key in ("station_code", "station_code_raw")
        if str(item.get(key) or "").strip()
    }
    cwc_map = _load_cwc_ffs_code_map(cwc_path)
    live_rows = fetch_ffs_stations(
        relay_url, relay_token, page_size=page_size, max_pages=max_pages, session=session
    )
    seen_new: set[str] = set()
    new_stations: list[dict[str, Any]] = []
    for row in live_rows:
        if not is_ffs_reservoir_station(row):
            continue
        code_key = str(row["stationCode"]).strip().lower()
        if code_key in existing_codes or code_key in seen_new:
            continue
        seen_new.add(code_key)
        new_stations.append(_build_ffs_entry(row, cwc_by_ffs_code=cwc_map, basins_path=basins_path))
    new_stations.sort(key=lambda s: (str(s.get("name") or "").lower(), str(s.get("station_code") or "").lower()))
    return {
        "action": "check_ffs",
        "existing_count": len(existing_stations),
        "new_count": len(new_stations),
        "new_stations": new_stations,
    }


def sync_ffs(
    relay_url: str,
    relay_token: str,
    *,
    ffs_path: Path = _DEFAULT_FFS_PATH,
    cwc_path: Path = _DEFAULT_CWC_PATH,
    basins_path: Path = _DEFAULT_BASINS_PATH,
    page_size: int = 200,
    max_pages: int = 50,
    session: requests.Session | None = None,
    skip_rebuild: bool = False,
    agencies_script: Path = _DEFAULT_AGENCIES_SCRIPT,
    explorer_script: Path = _DEFAULT_EXPLORER_SCRIPT,
) -> dict[str, Any]:
    checked = check_ffs(
        relay_url, relay_token, ffs_path=ffs_path, cwc_path=cwc_path, basins_path=basins_path,
        page_size=page_size, max_pages=max_pages, session=session,
    )
    new_stations, existing_count = checked["new_stations"], checked["existing_count"]
    if not new_stations:
        return {
            "action": "sync_ffs", "changed": False, "existing_count": existing_count,
            "new_count": 0, "station_count": existing_count, "new_stations": [],
        }
    payload = json.loads(ffs_path.read_text(encoding="utf-8"))
    existing_stations = list(payload.get("stations", []))
    existing_raw_codes = {str(s["station_code_raw"]) for s in existing_stations}
    merged = sorted(
        existing_stations + list(new_stations),
        key=lambda s: (str(s.get("name") or "").lower(), str(s.get("station_code") or "").lower()),
    )
    if len(merged) < len(existing_stations):
        raise RuntimeError("Safety check failed: FFS station count cannot shrink.")
    if not existing_raw_codes.issubset({str(s["station_code_raw"]) for s in merged}):
        raise RuntimeError("Safety check failed: existing FFS stations would be lost.")
    payload["stations"] = merged
    if "station_count" in payload:
        payload["station_count"] = len(merged)
    _atomic_write_text(ffs_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    if not skip_rebuild:
        _rebuild_downstream(agencies_script=agencies_script, explorer_script=explorer_script)
    return {
        "action": "sync_ffs", "changed": True, "existing_count": existing_count,
        "new_count": len(new_stations), "station_count": len(merged), "new_stations": new_stations,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="manage_reservoir.py")
    parser.add_argument("--action", required=True, choices=["add_alias", "add_reservoir", "check_ffs", "sync_ffs"])
    parser.add_argument("--alias", type=str, default="")
    parser.add_argument("--target", type=str, default="")
    parser.add_argument("--name", type=str, default="")
    parser.add_argument("--state", type=str, default="")
    parser.add_argument("--basin", type=str, default="")
    parser.add_argument("--reservoir-id", type=str, default="")
    parser.add_argument("--district", type=str, default=None)
    parser.add_argument("--sub-basin", type=str, default=None)
    parser.add_argument("--frl-m", type=float, default=None)
    parser.add_argument("--live-cap-bcm", type=float, default=None)
    parser.add_argument("--lat", type=float, default=None)
    parser.add_argument("--lon", type=float, default=None)
    parser.add_argument("--relay-url", type=str, default=os.environ.get("CWC_RELAY_URL", ""))
    parser.add_argument("--relay-token", type=str, default=os.environ.get("CWC_RELAY_TOKEN", ""))
    parser.add_argument("--page-size", type=int, default=200)
    parser.add_argument("--cwc-json", type=Path, default=_DEFAULT_CWC_PATH)
    parser.add_argument("--ffs-json", type=Path, default=_DEFAULT_FFS_PATH)
    parser.add_argument("--parquet-script", type=Path, default=_DEFAULT_PARQUET_SCRIPT)
    parser.add_argument("--skip-rebuild", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.action == "add_alias":
            result = add_alias(args.alias, args.target, cwc_path=args.cwc_json, parquet_script_path=args.parquet_script)
        elif args.action == "add_reservoir":
            result = add_reservoir(
                name=args.name, state=args.state, basin=args.basin, reservoir_id=args.reservoir_id,
                district=args.district, sub_basin=args.sub_basin, frl_m=args.frl_m,
                live_cap_bcm=args.live_cap_bcm, lat=args.lat, lon=args.lon,
                cwc_path=args.cwc_json, skip_rebuild=args.skip_rebuild,
            )
        elif args.action == "check_ffs":
            result = check_ffs(
                args.relay_url, args.relay_token, ffs_path=args.ffs_json,
                cwc_path=args.cwc_json, page_size=args.page_size,
            )
        else:
            result = sync_ffs(
                args.relay_url, args.relay_token, ffs_path=args.ffs_json,
                cwc_path=args.cwc_json, page_size=args.page_size, skip_rebuild=args.skip_rebuild,
            )
    except (ValueError, RuntimeError, requests.RequestException) as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
