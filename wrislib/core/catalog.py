from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import pandas as pd
import requests

from ..config import (
    DEFAULT_DATA_RELEASE_BASE_URL,
    get_config,
    resolve_cache_dir,
    resolve_catalog_url,
)
from ..exceptions import AmbiguousLocationError, DataNotAvailableError, LocationNotFoundError
from .basins import BasinRecord, get_basin_registry
from .cache import validate_cache_flags
from .datasets import get_dataset
from .inputs import normalize_str_or_iterable
from .locations import DISTRICT_ALIASES, STATE_ALIASES, get_registry, normalize_name
from .spatial import filter_spatial, validate_bbox, validate_near
from .tls import resolve_verify_ssl

DEFAULT_CATALOG_URL: str = f"{DEFAULT_DATA_RELEASE_BASE_URL}/station_catalog.parquet"
CATALOG_COLUMNS: list[str] = [
    "dataset",
    "station_code",
    "station_name",
    "agency",
    "state",
    "district",
    "basin",
    "sub_basin",
    "latitude",
    "longitude",
    "mode",
    "well_type",
    "well_depth_m",
    "aquifer_type",
    "station_status",
    "reservoir_id",
    "ffs_station_code",
    "frl_m",
    "live_cap_bcm",
]
_CATALOG_FLOAT_COLUMNS: frozenset[str] = frozenset(
    {"latitude", "longitude", "well_depth_m", "frl_m", "live_cap_bcm"}
)
_CATALOG_DIR_NAME: str = "catalog"
_CATALOG_FILE_NAME: str = "station_catalog.parquet"
_META_FILE_NAME: str = "station_catalog.meta.json"
_META_VERSION: int = 1
_TRAILING_BASIN_RE = re.compile(r"\s+basin$")
_SEARCH_COLUMNS: tuple[str, ...] = (
    "station_code",
    "station_name",
    "district",
    "basin",
    "sub_basin",
)


def _is_http_url(target: str) -> bool:
    parsed = urlparse(target)
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def _resolve_local_path(target: str) -> Path | None:
    if _is_http_url(target):
        return None
    parsed = urlparse(target)
    if parsed.scheme.lower() == "file":
        path_part = url2pathname(unquote(parsed.path))
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            path_part = f"//{parsed.netloc}{path_part}"
        return Path(path_part)
    return Path(target).expanduser()


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f"{target.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        tmp_path.write_bytes(data)
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_text(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f"{target.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _normalize_dataset_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("dataset must be a non-empty string")
    try:
        return get_dataset(name).name
    except ValueError:
        normalized = " ".join(name.strip().lower().replace("-", " ").split())
        return normalized.replace(" ", "_")


def _normalize_dataset_cell(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    if not text:
        return ""
    try:
        return get_dataset(text).name
    except ValueError:
        normalized = " ".join(text.lower().replace("-", " ").split())
        return normalized.replace(" ", "_")


def _normalize_basin_key(text: str) -> str:
    norm = normalize_name(text)
    return _TRAILING_BASIN_RE.sub("", norm).strip()


def _normalize_catalog_frame(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None or df.empty:
        return StationCatalog.empty_frame()
    work = df.copy()
    for col in CATALOG_COLUMNS:
        if col not in work.columns:
            if col in _CATALOG_FLOAT_COLUMNS:
                work[col] = pd.Series(float("nan"), index=work.index, dtype="float64")
            else:
                work[col] = pd.Series([None] * len(work), index=work.index, dtype="object")
    for col in CATALOG_COLUMNS:
        if col in _CATALOG_FLOAT_COLUMNS:
            work[col] = pd.to_numeric(work[col], errors="coerce").astype("float64")
        else:
            work[col] = pd.Series(
                [None if (val is None or pd.isna(val)) else str(val) for val in work[col].tolist()],
                index=work.index,
                dtype="object",
            )
    return work[CATALOG_COLUMNS].reset_index(drop=True)


class StationCatalog:
    def __init__(
        self,
        cache_dir: str | Path | None = None,
        catalog_url: str | Path | None = None,
        ttl_hours: float = 168.0,
        timeout: float | None = None,
    ) -> None:
        if float(ttl_hours) < 0.0:
            raise ValueError("ttl_hours must be non-negative")
        self._cache_dir_override: str | Path | None = cache_dir
        self._catalog_url_override: str | Path | None = catalog_url
        self.ttl_hours: float = float(ttl_hours)
        self._timeout_override: float | None = float(timeout) if timeout is not None else None

    @staticmethod
    def empty_frame() -> pd.DataFrame:
        data: dict[str, pd.Series] = {}
        for col in CATALOG_COLUMNS:
            if col in _CATALOG_FLOAT_COLUMNS:
                data[col] = pd.Series(dtype="float64")
            else:
                data[col] = pd.Series(dtype="object")
        return pd.DataFrame(data, columns=CATALOG_COLUMNS)

    @property
    def cache_dir(self) -> Path:
        return resolve_cache_dir(self._cache_dir_override)

    @property
    def catalog_url(self) -> str:
        resolved = resolve_catalog_url(self._catalog_url_override)
        return resolved if resolved is not None else DEFAULT_CATALOG_URL

    @property
    def _catalog_dir(self) -> Path:
        return self.cache_dir / _CATALOG_DIR_NAME

    @property
    def parquet_path(self) -> Path:
        return self._catalog_dir / _CATALOG_FILE_NAME

    @property
    def meta_path(self) -> Path:
        return self._catalog_dir / _META_FILE_NAME

    def _load_meta(self) -> dict[str, Any] | None:
        path = self.meta_path
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    def _save_meta(self, url: str, size_bytes: int, response: Any) -> None:
        headers = getattr(response, "headers", None) or {}
        meta: dict[str, Any] = {
            "version": _META_VERSION,
            "url": url,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "size_bytes": int(size_bytes),
        }
        etag = headers.get("ETag") or headers.get("etag")
        if etag:
            meta["etag"] = str(etag)
        last_modified = headers.get("Last-Modified") or headers.get("last-modified")
        if last_modified:
            meta["last_modified"] = str(last_modified)
        content = json.dumps(meta, indent=2, sort_keys=True)
        _atomic_write_text(self.meta_path, content)

    def _is_cache_fresh(self, url: str) -> bool:
        target = self.parquet_path
        if not target.is_file():
            return False
        meta = self._load_meta()
        fetched_at: datetime | None = None
        if meta is not None:
            meta_url = meta.get("url")
            if isinstance(meta_url, str) and meta_url != url:
                return False
            raw_ts = meta.get("fetched_at")
            if isinstance(raw_ts, str):
                try:
                    fetched_at = datetime.fromisoformat(raw_ts)
                    if fetched_at.tzinfo is None:
                        fetched_at = fetched_at.replace(tzinfo=timezone.utc)
                except ValueError:
                    fetched_at = None
        if fetched_at is None:
            fetched_at = datetime.fromtimestamp(target.stat().st_mtime, tz=timezone.utc)
        age = datetime.now(timezone.utc) - fetched_at
        return age <= timedelta(hours=self.ttl_hours)

    def _download(
        self,
        url: str,
        *,
        write_cache: bool = True,
        proxies: dict[str, str] | None,
        session: Any | None,
    ) -> pd.DataFrame:
        cfg = get_config()
        timeout = (
            self._timeout_override
            if self._timeout_override is not None
            else cfg.timeout
        )
        verify = resolve_verify_ssl(cfg.verify_ssl, session=session)
        request_kwargs: dict[str, Any] = {"timeout": timeout, "verify": verify}
        if proxies is not None:
            request_kwargs["proxies"] = proxies

        try:
            if session is not None:
                response = session.get(url, **request_kwargs)
            else:
                response = requests.get(url, **request_kwargs)
        except requests.RequestException as exc:
            raise DataNotAvailableError(
                f"Failed to download station catalog parquet from {url!r}: {exc}"
            ) from exc

        status_code = getattr(response, "status_code", 200)
        if status_code >= 400:
            raise DataNotAvailableError(
                f"HTTP {status_code} downloading station catalog parquet from {url!r}"
            )

        content = getattr(response, "content", b"")
        if not content:
            raise DataNotAvailableError(
                f"Empty response downloading station catalog parquet from {url!r}"
            )

        try:
            frame = _normalize_catalog_frame(pd.read_parquet(BytesIO(content)))
        except Exception as exc:
            raise DataNotAvailableError(
                f"Invalid station catalog parquet from {url!r}: {exc}"
            ) from exc
        datasets = frame["dataset"].fillna("").str.strip()
        codes = frame["station_code"].fillna("").str.strip()
        if not ((datasets != "") & (codes != "")).any():
            raise DataNotAvailableError(
                f"Invalid station catalog from {url!r}: no row with both dataset and station_code."
            )

        if write_cache:
            _atomic_write_bytes(self.parquet_path, content)
            self._save_meta(url, len(content), response)
        return frame

    def load(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
        url = self.catalog_url
        local_path = _resolve_local_path(url)
        if local_path is not None:
            if not local_path.is_file():
                raise DataNotAvailableError(
                    f"Local station catalog parquet not found: {local_path}"
                )
            return _normalize_catalog_frame(pd.read_parquet(local_path))

        cached = self.parquet_path
        if offline:
            if cached.is_file():
                source = (self._load_meta() or {}).get("url")
                if isinstance(source, str) and source != url:
                    raise DataNotAvailableError(
                        "The saved station catalog came from a different source. "
                        "Use the original catalog URL or download the selected catalog online first."
                    )
                return _normalize_catalog_frame(pd.read_parquet(cached))
            raise DataNotAvailableError(
                f"No cached station catalog parquet available at {cached} while offline=True."
            )

        if not cache:
            return self._download(url, write_cache=False, proxies=proxies, session=session)

        if not refresh and self._is_cache_fresh(url):
            return _normalize_catalog_frame(pd.read_parquet(cached))

        return self._download(url, write_cache=True, proxies=proxies, session=session)

    def query(
        self,
        df: pd.DataFrame | None = None,
        *,
        dataset: str | None = None,
        state: str | Iterable[str] | None = None,
        district: str | Iterable[str] | None = None,
        basin: str | Iterable[str] | None = None,
        sub_basin: str | Iterable[str] | None = None,
        agency: str | Iterable[str] | None = None,
        mode: str | None = None,
        search: str | None = None,
        near: tuple[float, float, float] | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
    ) -> pd.DataFrame:
        if near is not None:
            validate_near(near)
        if bbox is not None:
            validate_bbox(bbox)

        target_dataset = _normalize_dataset_name(dataset) if dataset is not None else None
        state_items = normalize_str_or_iterable(state, "state")
        district_items = normalize_str_or_iterable(district, "district")
        basin_items = normalize_str_or_iterable(basin, "basin")
        sub_basin_items = normalize_str_or_iterable(sub_basin, "sub_basin")
        agency_items = normalize_str_or_iterable(agency, "agency")

        target_mode: str | None = None
        if mode is not None:
            if not isinstance(mode, str):
                raise TypeError(f"Unsupported mode type: {type(mode).__name__}")
            cleaned_mode = mode.strip().lower()
            if cleaned_mode != "all":
                if cleaned_mode not in {"manual", "telemetric"}:
                    raise ValueError(
                        f"Invalid mode {mode!r}. Choose one of: all, manual, telemetric."
                    )
                target_mode = cleaned_mode

        target_agencies: set[str] | None = None
        if agency_items is not None:
            lowered_agencies = [item.lower() for item in agency_items]
            if "all" not in lowered_agencies:
                target_agencies = set(lowered_agencies)

        loc_registry = get_registry()
        resolved_state_norms: set[str] = set()
        resolved_state_names: list[str] = []
        if state_items is not None:
            for item in state_items:
                try:
                    state_rec = loc_registry.resolve_state(item)
                    resolved_state_norms.add(normalize_name(state_rec.state))
                    resolved_state_names.append(state_rec.state)
                except LocationNotFoundError:
                    norm_item = normalize_name(item)
                    if norm_item:
                        resolved_state_norms.add(norm_item)
                        alias_target = STATE_ALIASES.get(norm_item)
                        if alias_target:
                            resolved_state_norms.add(alias_target)
                    resolved_state_names.append(item)

        district_pairs: set[tuple[str, str]] = set()
        district_fallback_norms: set[str] = set()
        if district_items is not None:
            for item in district_items:
                matched_records = []
                if state_items is None:
                    try:
                        matched_records = loc_registry.resolve_district_variants(item, state=None)
                    except LocationNotFoundError:
                        matched_records = []
                elif len(resolved_state_names) == 1:
                    try:
                        matched_records = loc_registry.resolve_district_variants(
                            item,
                            state=resolved_state_names[0],
                        )
                    except LocationNotFoundError:
                        matched_records = []
                else:
                    for state_name in resolved_state_names:
                        try:
                            matched_records.extend(
                                loc_registry.resolve_district_variants(item, state=state_name)
                            )
                        except LocationNotFoundError:
                            continue

                if matched_records:
                    for rec in matched_records:
                        rec_state_norm = normalize_name(rec.state)
                        district_pairs.add((rec_state_norm, normalize_name(rec.name)))
                        for raw_name in rec.raw_names:
                            raw_norm = normalize_name(raw_name)
                            if raw_norm:
                                district_pairs.add((rec_state_norm, raw_norm))
                else:
                    norm_item = normalize_name(item)
                    if norm_item:
                        district_fallback_norms.add(norm_item)
                        alias_target = DISTRICT_ALIASES.get(norm_item)
                        if alias_target:
                            district_fallback_norms.add(alias_target)

        basin_registry = get_basin_registry()
        resolved_basins: list[BasinRecord] = []
        target_basin_keys: set[str] = set()
        if basin_items is not None:
            for item in basin_items:
                rec = basin_registry.resolve_basin(item)
                resolved_basins.append(rec)
                target_basin_keys.add(_normalize_basin_key(rec.basin))
                target_basin_keys.add(_normalize_basin_key(rec.basin_wris))

        target_sub_pairs: set[tuple[str, str]] = set()
        target_sub_norms: set[str] = set()
        if sub_basin_items is not None:
            for item in sub_basin_items:
                if len(resolved_basins) == 1:
                    b_rec, canonical_sub = basin_registry.resolve_sub_basin(
                        item,
                        basin=resolved_basins[0].basin,
                    )
                    sub_norm = normalize_name(canonical_sub)
                    target_sub_pairs.add((_normalize_basin_key(b_rec.basin), sub_norm))
                    target_sub_pairs.add((_normalize_basin_key(b_rec.basin_wris), sub_norm))
                    target_sub_norms.add(sub_norm)
                elif len(resolved_basins) > 1:
                    matches: list[tuple[BasinRecord, str]] = []
                    for candidate_basin in resolved_basins:
                        try:
                            matches.append(
                                basin_registry.resolve_sub_basin(
                                    item,
                                    basin=candidate_basin.basin,
                                )
                            )
                        except LocationNotFoundError:
                            continue
                    if not matches:
                        raise LocationNotFoundError(
                            f"Unknown sub-basin {item!r} in specified basins."
                        )
                    if len(matches) > 1:
                        names = ", ".join(f"{sub} ({rec.basin})" for rec, sub in matches)
                        raise AmbiguousLocationError(
                            f"Sub-basin {item!r} is ambiguous: {names}. Specify basin."
                        )
                    b_rec, canonical_sub = matches[0]
                    sub_norm = normalize_name(canonical_sub)
                    target_sub_pairs.add((_normalize_basin_key(b_rec.basin), sub_norm))
                    target_sub_pairs.add((_normalize_basin_key(b_rec.basin_wris), sub_norm))
                    target_sub_norms.add(sub_norm)
                else:
                    b_rec, canonical_sub = basin_registry.resolve_sub_basin(item)
                    sub_norm = normalize_name(canonical_sub)
                    target_sub_pairs.add((_normalize_basin_key(b_rec.basin), sub_norm))
                    target_sub_pairs.add((_normalize_basin_key(b_rec.basin_wris), sub_norm))
                    target_sub_norms.add(sub_norm)

        work = (
            self.load(cache=cache, offline=offline, refresh=refresh, proxies=proxies)
            if df is None
            else _normalize_catalog_frame(df)
        )
        if work.empty:
            return filter_spatial(work, near=near, bbox=bbox)

        mask = pd.Series(True, index=work.index, dtype="bool")

        if target_dataset is not None:
            ds_norm = work["dataset"].map(_normalize_dataset_cell)
            mask &= ds_norm == target_dataset

        if resolved_state_norms:
            state_norm = work["state"].fillna("").astype(str).map(normalize_name)
            mask &= state_norm.isin(resolved_state_norms)

        if district_pairs or district_fallback_norms:
            row_states = work["state"].fillna("").astype(str).map(normalize_name)
            row_districts = work["district"].fillna("").astype(str).map(normalize_name)
            pair_dist_norms = {dist_norm for _, dist_norm in district_pairs}
            dist_mask = pd.Series(False, index=work.index, dtype="bool")
            if district_pairs:
                pair_matches = [
                    (st, dt) in district_pairs or (not st and dt in pair_dist_norms)
                    for st, dt in zip(row_states, row_districts)
                ]
                dist_mask |= pd.Series(pair_matches, index=work.index, dtype="bool")
            if district_fallback_norms:
                dist_mask |= row_districts.isin(district_fallback_norms)
            mask &= dist_mask

        if target_basin_keys:
            basin_keys = work["basin"].fillna("").astype(str).map(_normalize_basin_key)
            mask &= basin_keys.isin(target_basin_keys)

        if target_sub_pairs:
            row_basin_keys = work["basin"].fillna("").astype(str).map(_normalize_basin_key)
            row_sub_norms = work["sub_basin"].fillna("").astype(str).map(normalize_name)
            sub_matches = [
                (bk, sb) in target_sub_pairs or (not bk and sb in target_sub_norms)
                for bk, sb in zip(row_basin_keys, row_sub_norms)
            ]
            mask &= pd.Series(sub_matches, index=work.index, dtype="bool")

        if target_agencies is not None:
            ag_norm = work["agency"].fillna("").astype(str).str.strip().str.lower()
            mask &= ag_norm.isin(target_agencies)

        if target_mode is not None:
            mode_norm = work["mode"].fillna("").astype(str).str.strip().str.lower()
            mask &= mode_norm == target_mode

        if search is not None:
            needle = str(search).strip().lower()
            if needle:
                search_mask = pd.Series(False, index=work.index, dtype="bool")
                for col in _SEARCH_COLUMNS:
                    search_mask |= (
                        work[col]
                        .fillna("")
                        .astype(str)
                        .str.lower()
                        .str.contains(needle, regex=False)
                    )
                mask &= search_mask

        filtered = work.loc[mask].copy()
        return filter_spatial(filtered, near=near, bbox=bbox)
