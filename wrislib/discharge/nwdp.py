from __future__ import annotations

import csv
import io
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from ..config import get_config, resolve_cache_dir, resolve_proxy
from ..core.client import build_proxy_dict
from ..core.store import atomic_write_text
from ..core.tls import resolve_verify_ssl
from ..exceptions import ApiError

NWDP_BASE_URL: str = "https://nwdp.nwic.gov.in"
NWDP_RESOURCE_CACHE_FILE: str = "nwdp_resources.json"
DEFAULT_NWDP_TTL_HOURS: float = 24.0
DEFAULT_PAGE_LIMIT: int = 32000

_YEAR_RANGE_RE = re.compile(
    r"(?:^|[^0-9])((?:19|20)\d{2})\s*(?:-|–|—|to|_)\s*((?:19|20)\d{2})(?:[^0-9]|$)",
    re.IGNORECASE,
)
_SINGLE_YEAR_RE = re.compile(r"(?:^|[^0-9])((?:19|20)\d{2})(?:[^0-9]|$)")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_RETRY_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
_CACHE_LOCK = threading.RLock()
_PKG_LOCKS_GUARD = threading.Lock()
_PKG_LOCKS: dict[tuple[str, str, str], threading.Lock] = {}
_MEMORY_PACKAGES: dict[
    tuple[str, str, str], tuple[datetime, tuple[int, int, int] | None, list[dict[str, Any]]]
] = {}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _file_stat_sig(path: Path) -> tuple[int, int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _get_package_lock(mem_key: tuple[str, str, str]) -> threading.Lock:
    with _PKG_LOCKS_GUARD:
        lock = _PKG_LOCKS.get(mem_key)
        if lock is None:
            lock = threading.Lock()
            _PKG_LOCKS[mem_key] = lock
        return lock


def _norm_token(text: str) -> str:
    return _NON_ALNUM_RE.sub(" ", text.strip().lower().replace("&", " and ")).strip()


def parse_resource_year_span(
    name: str | None,
    url: str | None = None,
    description: str | None = None,
) -> tuple[int | None, int | None]:
    for text in (name, url, description):
        if not text:
            continue
        match = _YEAR_RANGE_RE.search(str(text))
        if match:
            start_yr = int(match.group(1))
            end_yr = int(match.group(2))
            if start_yr <= end_yr:
                return start_yr, end_yr
            return end_yr, start_yr
    for text in (name, url):
        if not text:
            continue
        years = [int(y) for y in _SINGLE_YEAR_RE.findall(str(text))]
        if years:
            return min(years), max(years)
    return None, None


def resource_overlaps_years(
    span: tuple[int | None, int | None],
    start_year: int,
    end_year: int,
) -> bool:
    res_start, res_end = span
    if res_start is None and res_end is None:
        return True
    lo = res_start if res_start is not None else -10**9
    hi = res_end if res_end is not None else 10**9
    return lo <= end_year and hi >= start_year


def _resource_matches_state(resource: dict[str, Any], state_hint: str) -> bool:
    needle = _norm_token(state_hint)
    if not needle:
        return True
    name_norm = _norm_token(str(resource.get("name") or ""))
    if f" {needle} " in f" {name_norm} ":
        return True
    filename = _norm_token(Path(urlparse(str(resource.get("url") or "")).path).stem)
    return needle in filename.split() or f" {needle} " in f" {filename} "


def _extract_resource_entry(raw: dict[str, Any]) -> dict[str, Any] | None:
    res_id = str(raw.get("id") or "").strip()
    if not res_id:
        return None
    fmt = str(raw.get("format") or "").strip().lower()
    url = str(raw.get("url") or "").strip()
    if fmt and fmt not in {"csv", "tsv", "txt"} and not url.lower().endswith(".csv"):
        return None
    name = str(raw.get("name") or "").strip()
    desc = str(raw.get("description") or "").strip()
    start_yr, end_yr = parse_resource_year_span(name, url, desc)
    return {
        "id": res_id,
        "name": name,
        "url": url,
        "format": fmt or "csv",
        "datastore_active": bool(raw.get("datastore_active", True)),
        "start_year": start_yr,
        "end_year": end_yr,
        "last_modified": str(raw.get("last_modified") or raw.get("created") or "").strip() or None,
    }


def _load_disk_resource_cache(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"version": 1, "packages": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": 1, "packages": {}}
    if not isinstance(payload, dict) or not isinstance(payload.get("packages"), dict):
        return {"version": 1, "packages": {}}
    return payload


def _save_disk_resource_cache(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(payload, separators=(",", ":"), sort_keys=True))


def _parse_iso_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class NwdpClient:
    def __init__(
        self,
        *,
        base_url: str = NWDP_BASE_URL,
        proxy: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        cache_dir: str | Path | None = None,
        ttl_hours: float = DEFAULT_NWDP_TTL_HOURS,
        session: requests.Session | None = None,
    ) -> None:
        cfg = get_config()
        self.base_url: str = base_url.rstrip("/")
        self.proxy: str | None = resolve_proxy(proxy)
        self.timeout: float = float(cfg.timeout if timeout is None else timeout)
        self.max_retries: int = int(cfg.max_retries if max_retries is None else max_retries)
        self.cache_dir: Path = resolve_cache_dir(cache_dir)
        self.ttl_hours: float = float(ttl_hours)
        self._owns_session: bool = session is None
        self._session: requests.Session = session if session is not None else requests.Session()
        self._session.headers.setdefault(
            "User-Agent",
            "Mozilla/5.0 (compatible; wrislib/0.3; +https://github.com/iamsaswata/wrislib)",
        )
        proxies = build_proxy_dict(self.proxy)
        if proxies:
            self._session.proxies.update(proxies)

    def clone(self) -> NwdpClient:
        return NwdpClient(
            base_url=self.base_url,
            proxy=self.proxy,
            timeout=self.timeout,
            max_retries=self.max_retries,
            cache_dir=self.cache_dir,
            ttl_hours=self.ttl_hours,
        )

    def close(self) -> None:
        if self._owns_session:
            self._session.close()

    def __enter__(self) -> NwdpClient:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    @property
    def resource_cache_path(self) -> Path:
        return self.cache_dir / "catalog" / NWDP_RESOURCE_CACHE_FILE

    def _request(
        self, url: str, *, params: dict[str, Any] | None = None, stream: bool = False
    ) -> requests.Response:
        verify = resolve_verify_ssl(get_config().verify_ssl, session=self._session)
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = self._session.get(
                    url, params=params, timeout=self.timeout, verify=verify, stream=stream
                )
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(min(2.0**attempt * 0.5, 8.0))
                    continue
                raise ApiError(f"NWDP request failed for {url}: {exc}") from exc
            if resp.status_code in _RETRY_STATUS_CODES and attempt < self.max_retries:
                resp.close()
                time.sleep(min(2.0**attempt * 0.5, 8.0))
                continue
            return resp
        raise ApiError(f"NWDP request failed for {url}: {last_exc}")

    def _ckan_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/api/3/action/{action}"
        resp = self._request(url, params=params)
        if resp.status_code >= 400:
            snippet = resp.text[:240]
            raise ApiError(
                f"NWDP CKAN {action} returned HTTP {resp.status_code}: {snippet}",
                status_code=resp.status_code,
            )
        try:
            payload = resp.json()
        except ValueError as exc:
            raise ApiError(f"NWDP CKAN {action} returned invalid JSON") from exc
        if not isinstance(payload, dict) or not payload.get("success"):
            err = payload.get("error") if isinstance(payload, dict) else payload
            raise ApiError(f"NWDP CKAN {action} failed: {err}")
        result = payload.get("result")
        if not isinstance(result, dict):
            raise ApiError(f"NWDP CKAN {action} returned unexpected result payload")
        return result

    def _fetch_package_resources_live(self, package_id: str) -> list[dict[str, Any]]:
        try:
            result = self._ckan_action("package_show", {"id": package_id})
            raw_resources = result.get("resources") or []
        except ApiError:
            search = self._ckan_action("package_search", {"q": f"name:{package_id}", "rows": 5})
            matches = search.get("results") or []
            raw_resources = []
            for pkg in matches:
                if isinstance(pkg, dict) and pkg.get("name") == package_id:
                    raw_resources = pkg.get("resources") or []
                    break
            if not raw_resources:
                raise
        resources: list[dict[str, Any]] = []
        for item in raw_resources:
            if not isinstance(item, dict):
                continue
            parsed = _extract_resource_entry(item)
            if parsed is not None:
                resources.append(parsed)
        return resources

    def _read_cached_package(
        self,
        mem_key: tuple[str, str, str],
        pkg_key: str,
        now: datetime,
        ttl: timedelta,
        offline: bool,
    ) -> list[dict[str, Any]] | None:
        with _CACHE_LOCK:
            cur_stat = _file_stat_sig(self.resource_cache_path)
            mem = _MEMORY_PACKAGES.get(mem_key)
            if mem is not None:
                fetched_at, saved_stat, res_list = mem
                if saved_stat is not None and cur_stat == saved_stat:
                    if offline or (now - fetched_at) <= ttl:
                        return [dict(r) for r in res_list]
                else:
                    _MEMORY_PACKAGES.pop(mem_key, None)
            if cur_stat is None:
                return None
            disk = _load_disk_resource_cache(self.resource_cache_path)
            entry = disk["packages"].get(pkg_key)
            if not isinstance(entry, dict) or not isinstance(entry.get("resources"), list):
                return None
            entry_base = entry.get("base_url")
            if entry_base and entry_base != self.base_url:
                return None
            fetched_at = _parse_iso_utc(entry.get("fetched_at"))
            if offline or (fetched_at is not None and (now - fetched_at) <= ttl):
                res_list = [dict(r) for r in entry["resources"]]
                _MEMORY_PACKAGES[mem_key] = (fetched_at or now, cur_stat, res_list)
                return [dict(r) for r in res_list]
        return None

    def get_package_resources(
        self,
        package_id: str,
        *,
        cache: bool = True,
        refresh: bool = False,
        offline: bool = False,
    ) -> list[dict[str, Any]]:
        pkg_key = str(package_id).strip()
        if not pkg_key:
            raise ValueError("package_id must be a non-empty string")
        mem_key = (self.base_url, str(self.resource_cache_path.resolve()), pkg_key)
        ttl = timedelta(hours=self.ttl_hours)

        if cache and not refresh:
            hit = self._read_cached_package(mem_key, pkg_key, _utc_now(), ttl, offline)
            if hit is not None:
                return hit

        if offline:
            raise ApiError(f"Offline mode: NWDP package metadata for {pkg_key!r} is not cached.")

        with _get_package_lock(mem_key):
            if cache and not refresh:
                hit = self._read_cached_package(mem_key, pkg_key, _utc_now(), ttl, False)
                if hit is not None:
                    return hit
            resources = self._fetch_package_resources_live(pkg_key)
            now = _utc_now()
            if cache:
                with _CACHE_LOCK:
                    disk = _load_disk_resource_cache(self.resource_cache_path)
                    disk["packages"][pkg_key] = {
                        "base_url": self.base_url,
                        "fetched_at": now.isoformat(),
                        "resources": resources,
                    }
                    _save_disk_resource_cache(self.resource_cache_path, disk)
                    saved_stat = _file_stat_sig(self.resource_cache_path)
                    _MEMORY_PACKAGES[mem_key] = (now, saved_stat, [dict(r) for r in resources])
            return [dict(r) for r in resources]

    def select_resources(
        self,
        package_id: str,
        *,
        start_year: int,
        end_year: int,
        state_hints: tuple[str, ...] = (),
        cache: bool = True,
        refresh: bool = False,
        offline: bool = False,
    ) -> list[dict[str, Any]]:
        resources = self.get_package_resources(
            package_id, cache=cache, refresh=refresh, offline=offline
        )
        if not resources:
            return []
        candidates = resources
        for hint in (h.strip() for h in state_hints if h and h.strip()):
            state_matched = [res for res in resources if _resource_matches_state(res, hint)]
            if state_matched:
                candidates = state_matched
                break
        selected = [
            res
            for res in candidates
            if resource_overlaps_years((res.get("start_year"), res.get("end_year")), start_year, end_year)
        ]
        selected.sort(
            key=lambda r: (
                r.get("start_year") if r.get("start_year") is not None else -1,
                r.get("end_year") if r.get("end_year") is not None else 9999,
                str(r.get("name") or ""),
            )
        )
        return selected

    def _fetch_datastore_records(
        self,
        resource_id: str,
        *,
        filter_field: str,
        filter_value: str,
        limit: int = DEFAULT_PAGE_LIMIT,
    ) -> list[dict[str, Any]]:
        all_rows: list[dict[str, Any]] = []
        offset = 0
        filters_json = json.dumps({filter_field: filter_value}, ensure_ascii=False)
        while True:
            result = self._ckan_action(
                "datastore_search",
                {"resource_id": resource_id, "filters": filters_json, "limit": limit, "offset": offset},
            )
            batch = result.get("records") or []
            if not isinstance(batch, list) or not batch:
                break
            all_rows.extend(row for row in batch if isinstance(row, dict))
            total = result.get("total")
            offset += len(batch)
            if isinstance(total, int) and not isinstance(total, bool):
                if offset >= total:
                    break
            elif len(batch) < limit:
                break
        return all_rows

    def _fetch_csv_records(
        self, resource_url: str, *, filter_field: str, filter_value: str
    ) -> list[dict[str, Any]]:
        resp = self._request(resource_url, stream=False)
        if resp.status_code >= 400:
            raise ApiError(
                f"NWDP CSV download failed with HTTP {resp.status_code} for {resource_url}",
                status_code=resp.status_code,
            )
        text = resp.content.decode("utf-8-sig", errors="replace")
        target = filter_value.strip()
        return [
            dict(row)
            for row in csv.DictReader(io.StringIO(text, newline=""))
            if row.get(filter_field) is not None and str(row.get(filter_field)).strip() == target
        ]

    def fetch_station_records(
        self,
        resource: dict[str, Any],
        *,
        filter_field: str,
        filter_value: str,
        limit: int = DEFAULT_PAGE_LIMIT,
    ) -> list[dict[str, Any]]:
        resource_id = str(resource.get("id") or "").strip()
        resource_url = str(resource.get("url") or "").strip()
        if resource_id and bool(resource.get("datastore_active", True)):
            try:
                return self._fetch_datastore_records(
                    resource_id, filter_field=filter_field, filter_value=filter_value, limit=limit
                )
            except ApiError as exc:
                if exc.status_code not in {404, 409} or not resource_url:
                    raise
        if not resource_url:
            raise ApiError(f"NWDP resource {resource_id!r} has no downloadable URL.")
        return self._fetch_csv_records(
            resource_url, filter_field=filter_field, filter_value=filter_value
        )


def clear_nwdp_memory_cache() -> None:
    with _CACHE_LOCK:
        _MEMORY_PACKAGES.clear()


__all__ = [
    "DEFAULT_NWDP_TTL_HOURS",
    "NWDP_BASE_URL",
    "NWDP_RESOURCE_CACHE_FILE",
    "NwdpClient",
    "clear_nwdp_memory_cache",
    "parse_resource_year_span",
    "resource_overlaps_years",
]
