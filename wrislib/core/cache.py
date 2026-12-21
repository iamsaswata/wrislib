from __future__ import annotations

import json
import os
import re
import threading
import uuid
import warnings
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ..config import _VERSION_RE, resolve_cache_dir
from ..exceptions import DataNotAvailableError
from .datasets import DATASETS, get_dataset
from .dates import IST, parse_timestamps
from .store import atomic_write_text as _atomic_write_text
from .store import validate_cache_flags

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_PERIOD_YEAR_RE = re.compile(r"^(\d{4})$")
_PERIOD_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_MANIFEST_NAME = "manifest.json"
_MANIFEST_VERSION = 1
_WRITTEN_AT_KEY: bytes = b"wrislib_written_at"
_AUX_JSON_CACHE_DIRS: frozenset[str] = frozenset({"boundaries", "catalog", "bulletins"})
_MANAGED_CATALOG_FILES: tuple[str, ...] = (
    "groundwater_catalog.parquet",
    "groundwater_catalog.meta.json",
    "discharge_catalog.parquet",
    "discharge_catalog.meta.json",
    "nwdp_resources.json",
)
_MANAGED_BULLETIN_FILES: tuple[str, ...] = (
    "cwc_weekly_bulletins.parquet",
    "manifest.json",
)
_MANAGED_SWQ_FILES: tuple[str, ...] = (
    "swq_data.parquet",
    "swq_data.meta.json",
    "swq_catalog.parquet",
    "swq_catalog.meta.json",
    "swq_parameters.parquet",
    "swq_parameters.meta.json",
)
_MANAGED_GWQ_FILES: tuple[str, ...] = (
    "gwq_data.parquet",
    "gwq_data.meta.json",
    "gwq_catalog.parquet",
    "gwq_catalog.meta.json",
    "gwq_parameters.parquet",
    "gwq_parameters.meta.json",
)
_CACHE_LOCKS_GUARD = threading.Lock()
_CACHE_LOCKS: dict[Path, threading.RLock] = {}


def _cache_dir_lock(cache_dir: Path) -> threading.RLock:
    key = cache_dir.resolve()
    with _CACHE_LOCKS_GUARD:
        lock = _CACHE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _CACHE_LOCKS[key] = lock
        return lock


def _resolve_dataset_slug(dataset: str) -> str:
    raw_slug = _slugify(dataset)
    if raw_slug in _AUX_JSON_CACHE_DIRS:
        return raw_slug
    try:
        return get_dataset(dataset).name
    except ValueError:
        return raw_slug


def _is_valid_parquet_file(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        pq.read_metadata(path)
    except (OSError, pa.ArrowInvalid):
        return False
    return True


def _is_period_stem(stem: str) -> bool:
    if _PERIOD_YEAR_RE.match(stem):
        return True
    month_match = _PERIOD_MONTH_RE.match(stem)
    return bool(month_match and 1 <= int(month_match.group(2)) <= 12)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ist_now() -> datetime:
    return utc_now().astimezone(IST)


def ist_today() -> date:
    return ist_now().date()


def period_end_exclusive_ist(period: int | str) -> datetime:
    _, year, month = _parse_period(period)
    if month is None or month == 12:
        return datetime(year + 1, 1, 1, tzinfo=IST)
    return datetime(year, month + 1, 1, tzinfo=IST)


def _parse_utc_timestamp(raw: str | bytes | None) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    elif isinstance(raw, str):
        text = raw
    else:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _is_date_or_datetime_series(series: pd.Series, col_name: str) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    non_null = series.dropna()
    if non_null.empty:
        return False
    sample = non_null.iloc[0]
    if isinstance(sample, (datetime, date, pd.Timestamp)):
        return True
    return col_name in {"datetime", "date"}


def _normalize_key_column(
    series: pd.Series,
    col_name: str,
    *,
    numeric_as_float: bool = False,
) -> list[Any]:
    if _is_date_or_datetime_series(series, col_name):
        dt_series = parse_timestamps(series)
        if dt_series.notna().sum() == series.notna().sum():
            return [None if pd.isna(val) else val.isoformat() for val in dt_series]
    if numeric_as_float:
        if pd.api.types.is_bool_dtype(series):
            return [None if pd.isna(val) else ("b", bool(val)) for val in series]
        if pd.api.types.is_numeric_dtype(series):
            return [None if pd.isna(val) else float(val) for val in series]
    values: list[Any] = []
    for val in series:
        if val is None or (not isinstance(val, (str, bytes, list, dict)) and pd.isna(val)):
            values.append(None)
        elif isinstance(val, (datetime, date, pd.Timestamp)):
            ts = pd.Timestamp(val)
            if ts.tzinfo is not None:
                ts = ts.tz_convert(IST).tz_localize(None)
            values.append(ts.isoformat())
        elif numeric_as_float and isinstance(val, bool):
            values.append(("b", val))
        elif numeric_as_float and isinstance(val, (int, float)):
            values.append(float(val))
        elif isinstance(val, str):
            values.append(val)
        elif isinstance(val, (list, dict)):
            values.append(repr(val))
        else:
            values.append(str(val))
    return values


def _extract_observation_keys(
    df: pd.DataFrame | None, key_cols: Sequence[str]
) -> set[tuple[Any, ...]]:
    if df is None or df.empty:
        return set()
    missing_cols = [col for col in key_cols if col not in df.columns]
    if missing_cols:
        raise KeyError(f"Missing observation key columns: {missing_cols}")
    normalized_cols = [_normalize_key_column(df[col], col) for col in key_cols]
    return set(zip(*normalized_cols))


def check_observation_loss(
    previous_df: pd.DataFrame | None,
    new_df: pd.DataFrame,
    key_cols: list[str],
) -> tuple[int, int]:
    previous_keys = _extract_observation_keys(previous_df, key_cols)
    new_keys = _extract_observation_keys(new_df, key_cols)
    missing_count = len(previous_keys - new_keys)
    added_count = len(new_keys - previous_keys)
    return missing_count, added_count


def _parse_period(period: int | str) -> tuple[str, int, int | None]:
    if isinstance(period, bool):
        raise TypeError("Cache period cannot be a boolean")
    if isinstance(period, int):
        if period < 1 or period > 9999:
            raise ValueError(f"Invalid cache period year: {period}")
        return f"{period:04d}", period, None
    if isinstance(period, str):
        cleaned = period.strip()
        year_match = _PERIOD_YEAR_RE.match(cleaned)
        if year_match:
            year = int(year_match.group(1))
            return f"{year:04d}", year, None
        month_match = _PERIOD_MONTH_RE.match(cleaned)
        if month_match:
            year = int(month_match.group(1))
            month = int(month_match.group(2))
            if month < 1 or month > 12:
                raise ValueError(f"Invalid month in cache period: {period!r}")
            return f"{year:04d}-{month:02d}", year, month
        raise ValueError(f"Invalid cache period: {period!r}")
    raise TypeError(f"Unsupported cache period type: {type(period).__name__}")


def _slugify(value: str) -> str:
    cleaned = _SLUG_RE.sub("_", str(value).strip().lower()).strip("_")
    return cleaned if cleaned else "all"


def _atomic_write_parquet(
    target: Path,
    df: pd.DataFrame,
    *,
    written_at: datetime | None = None,
    extra_metadata: dict[bytes, bytes] | None = None,
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f"{target.name}.{uuid.uuid4().hex[:8]}.tmp"
    ts = written_at if written_at is not None else utc_now()
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    else:
        ts = ts.astimezone(timezone.utc)
    try:
        if df.empty and len(df.columns) == 0:
            table = pa.table({})
        else:
            table = pa.Table.from_pandas(df, preserve_index=False)
        metadata = dict(table.schema.metadata or {})
        if extra_metadata:
            metadata.update(extra_metadata)
        metadata[_WRITTEN_AT_KEY] = ts.isoformat().encode("utf-8")
        pq.write_table(table.replace_schema_metadata(metadata), tmp_path)
        os.replace(tmp_path, target)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _prune_empty_dirs(root: Path, stop_at: Path) -> None:
    if not root.exists() or not root.is_dir():
        return
    for current, dirnames, filenames in os.walk(root, topdown=False):
        current_path = Path(current)
        if current_path == stop_at:
            continue
        if not dirnames and not filenames:
            try:
                current_path.rmdir()
            except OSError:
                pass


class ChunkCache:
    def __init__(self, cache_dir: str | Path | None = None) -> None:
        self.cache_dir: Path = resolve_cache_dir(cache_dir)
        self._manifest_path: Path = self.cache_dir / _MANIFEST_NAME
        self._lock: threading.RLock = _cache_dir_lock(self.cache_dir)
        self._manifest_sig: tuple[int, int, int] | None = None
        self._manifest_data: dict[str, Any] | None = None
        self._batch_depth: int = 0
        self._batch_updates: dict[str, dict[str, Any]] = {}
        self._batch_deletes: set[str] = set()
        self._batch_clear_all: bool = False
        self._batch_clear_datasets: set[str] = set()
        self._batch_dirty: bool = False

    @staticmethod
    def _entry_matches_dataset(key: str, entry: Any, slug: str) -> bool:
        return key.startswith(f"{slug}/") or (
            isinstance(entry, dict) and entry.get("dataset") == slug
        )

    @classmethod
    def _apply_batch_delta(
        cls,
        entries: dict[str, Any],
        *,
        clear_all: bool,
        clear_datasets: set[str],
        deletes: set[str],
        updates: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        if clear_all:
            merged: dict[str, Any] = {}
        elif clear_datasets:
            merged = {
                k: v
                for k, v in entries.items()
                if not any(cls._entry_matches_dataset(k, v, slug) for slug in clear_datasets)
            }
        else:
            merged = dict(entries)
        for key in deletes:
            merged.pop(key, None)
        merged.update(updates)
        return merged

    def _load_manifest(self) -> dict[str, Any]:
        if not self._manifest_path.is_file():
            return {"version": _MANIFEST_VERSION, "entries": {}}
        try:
            payload = json.loads(self._manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"version": _MANIFEST_VERSION, "entries": {}}
        if not isinstance(payload, dict) or not isinstance(payload.get("entries"), dict):
            return {"version": _MANIFEST_VERSION, "entries": {}}
        return payload

    def _load_manifest_cached(self) -> dict[str, Any]:
        with self._lock:
            try:
                st = self._manifest_path.stat()
            except OSError:
                self._manifest_sig = None
                self._manifest_data = None
                payload: dict[str, Any] = {"version": _MANIFEST_VERSION, "entries": {}}
            else:
                sig = (st.st_ino, st.st_mtime_ns, st.st_size)
                if self._manifest_sig == sig and self._manifest_data is not None:
                    payload = self._manifest_data
                else:
                    payload = self._load_manifest()
                    self._manifest_sig = sig
                    self._manifest_data = payload
            if self._batch_depth == 0 or not self._batch_dirty:
                return payload
            return {
                "version": payload.get("version", _MANIFEST_VERSION),
                "entries": self._apply_batch_delta(
                    payload["entries"],
                    clear_all=self._batch_clear_all,
                    clear_datasets=self._batch_clear_datasets,
                    deletes=self._batch_deletes,
                    updates=self._batch_updates,
                ),
            }

    def _save_manifest(self, manifest: dict[str, Any]) -> None:
        content = json.dumps(manifest, separators=(",", ":"), sort_keys=True)
        _atomic_write_text(self._manifest_path, content)
        try:
            st = self._manifest_path.stat()
        except OSError:
            self._manifest_sig = None
            self._manifest_data = None
        else:
            self._manifest_sig = (st.st_ino, st.st_mtime_ns, st.st_size)
            self._manifest_data = manifest

    def _record_manifest_updates(self, updates: dict[str, dict[str, Any]]) -> None:
        if not updates:
            return
        if self._batch_depth > 0:
            for key, entry in updates.items():
                self._batch_deletes.discard(key)
                self._batch_updates[key] = entry
            self._batch_dirty = True
            return
        manifest = self._load_manifest()
        manifest["entries"].update(updates)
        self._save_manifest(manifest)

    def _record_manifest_deletes(self, keys: Sequence[str]) -> bool:
        if not keys:
            return False
        if self._batch_depth > 0:
            effective = self._load_manifest_cached()["entries"]
            removed_any = False
            for key in keys:
                if key in effective or key in self._batch_updates:
                    removed_any = True
                self._batch_updates.pop(key, None)
                self._batch_deletes.add(key)
            if removed_any:
                self._batch_dirty = True
            return removed_any
        manifest = self._load_manifest()
        removed_any = False
        for key in keys:
            if key in manifest["entries"]:
                manifest["entries"].pop(key, None)
                removed_any = True
        if removed_any:
            self._save_manifest(manifest)
        return removed_any

    @contextmanager
    def batch(self) -> Iterator[ChunkCache]:
        with self._lock:
            if self._batch_depth == 0:
                self._batch_updates = {}
                self._batch_deletes = set()
                self._batch_clear_all = False
                self._batch_clear_datasets = set()
                self._batch_dirty = False
            self._batch_depth += 1
        try:
            yield self
        finally:
            with self._lock:
                self._batch_depth -= 1
                if self._batch_depth == 0:
                    dirty = self._batch_dirty
                    clear_all = self._batch_clear_all
                    clear_datasets = set(self._batch_clear_datasets)
                    deletes = set(self._batch_deletes)
                    updates = dict(self._batch_updates)
                    self._batch_updates = {}
                    self._batch_deletes = set()
                    self._batch_clear_all = False
                    self._batch_clear_datasets = set()
                    self._batch_dirty = False
                    if dirty:
                        manifest = self._load_manifest()
                        manifest["entries"] = self._apply_batch_delta(
                            manifest["entries"],
                            clear_all=clear_all,
                            clear_datasets=clear_datasets,
                            deletes=deletes,
                            updates=updates,
                        )
                        self._save_manifest(manifest)

    def _key_for(self, path: Path) -> str:
        return path.relative_to(self.cache_dir).as_posix()

    def chunk_path(self, dataset: str, parts: tuple[str, ...], period: int | str) -> Path:
        label, _, _ = _parse_period(period)
        slug_parts = [_slugify(dataset), *(_slugify(part) for part in parts)]
        return self.cache_dir.joinpath(*slug_parts, f"{label}.parquet")

    def _is_current_period(self, period: int | str) -> bool:
        _, year, month = _parse_period(period)
        today = ist_today()
        if month is None:
            return year >= today.year
        return (year, month) >= (today.year, today.month)

    def _written_at_for_key(
        self, key: str, *, manifest: dict[str, Any] | None = None
    ) -> datetime | None:
        path = self.cache_dir / key
        file_exists = path.is_file()
        if file_exists:
            try:
                footer_meta = pq.read_metadata(path).metadata or {}
            except (OSError, pa.ArrowInvalid):
                return None
            footer_ts = _parse_utc_timestamp(footer_meta.get(_WRITTEN_AT_KEY))
            if footer_ts is not None:
                return footer_ts
        loaded_manifest = manifest if manifest is not None else self._load_manifest_cached()
        entry = loaded_manifest["entries"].get(key)
        is_empty_manifest = isinstance(entry, dict) and bool(entry.get("empty"))
        if not file_exists and not is_empty_manifest:
            return None
        if isinstance(entry, dict):
            manifest_ts = _parse_utc_timestamp(entry.get("written_at"))
            if manifest_ts is not None:
                return manifest_ts
        if file_exists:
            try:
                return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
            except OSError:
                return None
        return None

    def written_at(
        self, dataset: str, parts: tuple[str, ...], period: int | str
    ) -> datetime | None:
        path = self.chunk_path(dataset, parts, period)
        return self._written_at_for_key(self._key_for(path))

    def _is_timestamp_fresh(
        self, ts: datetime, period: int | str, ttl_hours: float = 24.0
    ) -> bool:
        if self._is_current_period(period):
            age = utc_now() - ts
            return age <= timedelta(hours=ttl_hours)
        return ts.astimezone(IST) >= period_end_exclusive_ist(period)

    def is_fresh(
        self,
        key: str,
        period: int | str,
        ttl_hours: float = 24.0,
        *,
        manifest: dict[str, Any] | None = None,
    ) -> bool:
        ts = self._written_at_for_key(key, manifest=manifest)
        if ts is None:
            return False
        return self._is_timestamp_fresh(ts, period, ttl_hours=ttl_hours)

    def is_incomplete_period(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
        window_end: pd.Timestamp | None = None,
    ) -> bool:
        path = self.chunk_path(dataset, parts, period)
        key = self._key_for(path)
        manifest = self._load_manifest_cached()
        entry = manifest["entries"].get(key)
        file_exists = path.is_file()
        if file_exists:
            if not _is_valid_parquet_file(path):
                return False
        else:
            empty_manifest = isinstance(entry, dict) and bool(entry.get("empty"))
            if not empty_manifest:
                return False
        check_period: int | str = period
        if isinstance(period, int) and window_end is not None and window_end.year == period:
            check_period = f"{period:04d}-{window_end.month:02d}"
        if self._is_current_period(check_period):
            return False
        ts = self._written_at_for_key(key, manifest=manifest)
        return ts is None or ts.astimezone(IST) < period_end_exclusive_ist(check_period)

    def has(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
        *,
        allow_stale: bool = False,
        ttl_hours: float = 24.0,
    ) -> bool:
        path = self.chunk_path(dataset, parts, period)
        key = self._key_for(path)
        manifest = self._load_manifest_cached()
        if path.is_file():
            if not _is_valid_parquet_file(path):
                return False
        else:
            entry = manifest["entries"].get(key)
            if not (isinstance(entry, dict) and bool(entry.get("empty"))):
                return False
        if allow_stale:
            return True
        return self.is_fresh(key, period, ttl_hours=ttl_hours, manifest=manifest)

    def annual_covers_month_freshly(
        self,
        dataset: str,
        parts: tuple[str, ...],
        year: int,
        month: int,
        *,
        ttl_hours: float = 24.0,
    ) -> bool:
        if not self.has(dataset, parts, year, allow_stale=True):
            return False
        annual_key = self._key_for(self.chunk_path(dataset, parts, year))
        month_label = f"{int(year):04d}-{int(month):02d}"
        return self.is_fresh(annual_key, month_label, ttl_hours=ttl_hours)

    def has_for_window(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
        req_start: pd.Timestamp,
        req_end: pd.Timestamp,
        *,
        allow_stale: bool = False,
        ttl_hours: float = 24.0,
    ) -> bool:
        _, year, month = _parse_period(period)
        if self.has(dataset, parts, period, allow_stale=allow_stale, ttl_hours=ttl_hours):
            if month is None and not allow_stale and req_end.year == year:
                end_month_label = f"{year:04d}-{req_end.month:02d}"
                if not self._is_current_period(end_month_label):
                    annual_key = self._key_for(self.chunk_path(dataset, parts, year))
                    if not self.is_fresh(annual_key, end_month_label, ttl_hours=ttl_hours):
                        return False
            return True
        if month is not None:
            if allow_stale:
                return self.has(dataset, parts, year, allow_stale=True)
            return self.annual_covers_month_freshly(
                dataset, parts, year, month, ttl_hours=ttl_hours
            )
        if allow_stale:
            return False
        if (req_end - req_start).days > 62:
            return False
        req_months = range(req_start.month, req_end.month + 1)
        return all(
            self.annual_covers_month_freshly(dataset, parts, year, m, ttl_hours=ttl_hours)
            for m in req_months
        )

    def effective_chunk_period(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
    ) -> int | str:
        label, year, month = _parse_period(period)
        if month is None:
            return year
        m_exists = self.has(dataset, parts, label, allow_stale=True)
        y_exists = self.has(dataset, parts, year, allow_stale=True)
        if not m_exists:
            return year if y_exists else label
        if not y_exists:
            return label
        m_ts = self.written_at(dataset, parts, label)
        y_ts = self.written_at(dataset, parts, year)
        if y_ts is not None and (m_ts is None or y_ts > m_ts):
            return year
        return label

    def read(self, dataset: str, parts: tuple[str, ...], period: int | str) -> pd.DataFrame | None:
        path = self.chunk_path(dataset, parts, period)
        if path.is_file():
            try:
                return pd.read_parquet(path)
            except (OSError, pa.ArrowInvalid):
                return None
        key = self._key_for(path)
        manifest = self._load_manifest_cached()
        entry = manifest["entries"].get(key)
        if isinstance(entry, dict) and bool(entry.get("empty")):
            return pd.DataFrame()
        return None

    def read_fresh(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
        *,
        allow_stale: bool = False,
        ttl_hours: float = 24.0,
    ) -> tuple[bool, pd.DataFrame | None]:
        path = self.chunk_path(dataset, parts, period)
        try:
            pf = pq.ParquetFile(path)
        except FileNotFoundError:
            key = self._key_for(path)
            manifest = self._load_manifest_cached()
            entry = manifest["entries"].get(key)
            if not (isinstance(entry, dict) and bool(entry.get("empty"))):
                return False, None
            if allow_stale:
                return True, pd.DataFrame()
            ts = _parse_utc_timestamp(entry.get("written_at"))
            if ts is None or not self._is_timestamp_fresh(ts, period, ttl_hours=ttl_hours):
                return False, None
            return True, pd.DataFrame()
        except (OSError, pa.ArrowInvalid):
            return False, None

        try:
            if not allow_stale:
                footer_meta = pf.metadata.metadata or {}
                ts = _parse_utc_timestamp(footer_meta.get(_WRITTEN_AT_KEY))
                if ts is None:
                    key = self._key_for(path)
                    manifest = self._load_manifest_cached()
                    entry = manifest["entries"].get(key)
                    if isinstance(entry, dict):
                        ts = _parse_utc_timestamp(entry.get("written_at"))
                    if ts is None:
                        ts = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
                if not self._is_timestamp_fresh(ts, period, ttl_hours=ttl_hours):
                    return False, None

            if pf.metadata.num_rows == 0:
                return True, pd.DataFrame()
            return True, pf.read().to_pandas()
        except (OSError, pa.ArrowInvalid):
            return False, None

    def list_monthly_periods(
        self, dataset: str, parts: tuple[str, ...], year: int
    ) -> list[str]:
        year_int = int(year)
        year_prefix = f"{year_int:04d}-"
        base_dir = self.chunk_path(dataset, parts, year_int).parent
        found: set[str] = set()
        if base_dir.is_dir():
            for parquet_file in base_dir.glob(f"{year_prefix}*.parquet"):
                if not parquet_file.is_file():
                    continue
                match = _PERIOD_MONTH_RE.match(parquet_file.stem)
                if match and 1 <= int(match.group(2)) <= 12:
                    found.add(parquet_file.stem)
        manifest = self._load_manifest_cached()
        rel_dir = base_dir.relative_to(self.cache_dir).as_posix()
        key_prefix = f"{rel_dir}/{year_prefix}"
        for key, entry in manifest["entries"].items():
            if not isinstance(entry, dict):
                continue
            if not key.startswith(key_prefix) or not key.endswith(".parquet"):
                continue
            stem = key.rsplit("/", 1)[-1][:-8]
            match = _PERIOD_MONTH_RE.match(stem)
            if match and 1 <= int(match.group(2)) <= 12:
                found.add(stem)
        return sorted(found)

    def prune_superseded_months(
        self, dataset: str, parts: tuple[str, ...], year: int, cutoff: datetime
    ) -> list[str]:
        with self._lock:
            cutoff_utc = (
                cutoff.replace(tzinfo=timezone.utc)
                if cutoff.tzinfo is None
                else cutoff.astimezone(timezone.utc)
            )
            monthly_periods = self.list_monthly_periods(dataset, parts, year)
            if not monthly_periods:
                return []
            manifest = self._load_manifest_cached()
            pruned: list[str] = []
            keys_to_delete: list[str] = []
            for period in monthly_periods:
                path = self.chunk_path(dataset, parts, period)
                key = self._key_for(path)
                ts = self._written_at_for_key(key, manifest=manifest)
                if ts is None or ts <= cutoff_utc:
                    path.unlink(missing_ok=True)
                    if key in manifest["entries"]:
                        keys_to_delete.append(key)
                    pruned.append(period)
            if keys_to_delete:
                self._record_manifest_deletes(keys_to_delete)
            return pruned

    def has_newer_monthly(
        self,
        dataset: str,
        parts: tuple[str, ...],
        year: int,
        months: list[int] | None = None,
    ) -> bool:
        monthly_periods = self.list_monthly_periods(dataset, parts, year)
        if not monthly_periods:
            return False
        month_filter = set(months) if months is not None else None
        manifest = self._load_manifest_cached()
        annual_path = self.chunk_path(dataset, parts, year)
        annual_key = self._key_for(annual_path)
        annual_entry = manifest["entries"].get(annual_key)
        annual_exists = (
            _is_valid_parquet_file(annual_path)
            if annual_path.is_file()
            else (isinstance(annual_entry, dict) and bool(annual_entry.get("empty")))
        )
        annual_ts = (
            self._written_at_for_key(annual_key, manifest=manifest) if annual_exists else None
        )
        for m_period in monthly_periods:
            _, _, m_num = _parse_period(m_period)
            if month_filter is not None and m_num not in month_filter:
                continue
            m_path = self.chunk_path(dataset, parts, m_period)
            m_key = self._key_for(m_path)
            m_entry = manifest["entries"].get(m_key)
            m_exists = (
                _is_valid_parquet_file(m_path)
                if m_path.is_file()
                else (isinstance(m_entry, dict) and bool(m_entry.get("empty")))
            )
            if not m_exists:
                continue
            if not annual_exists:
                return True
            m_ts = self._written_at_for_key(m_key, manifest=manifest)
            if m_ts is not None and (annual_ts is None or m_ts > annual_ts):
                return True
        return False

    def read_reconciled_period(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
        date_col: str,
    ) -> pd.DataFrame | None:
        label, year, month = _parse_period(period)
        if month is not None:
            monthly_df = self.read(dataset, parts, label)
            monthly_ts = self.written_at(dataset, parts, label) if monthly_df is not None else None
            annual_df = self.read(dataset, parts, year)
            annual_ts = self.written_at(dataset, parts, year) if annual_df is not None else None
            use_annual = False
            if monthly_df is None:
                if annual_df is None:
                    return None
                use_annual = True
            elif annual_df is not None and annual_ts is not None and (
                monthly_ts is None or annual_ts > monthly_ts
            ):
                use_annual = True
            if not use_annual:
                return monthly_df
            assert annual_df is not None
            if annual_df.empty or date_col not in annual_df.columns:
                return annual_df.iloc[:0].copy()
            dt_series = parse_timestamps(annual_df[date_col])
            mask = (dt_series.dt.year == year) & (dt_series.dt.month == month)
            return annual_df.loc[mask].reset_index(drop=True)

        annual_df = self.read(dataset, parts, year)
        annual_ts = self.written_at(dataset, parts, year) if annual_df is not None else None
        overlays: list[tuple[int, pd.DataFrame]] = []
        for m_period in self.list_monthly_periods(dataset, parts, year):
            m_df = self.read(dataset, parts, m_period)
            if m_df is None:
                continue
            m_ts = self.written_at(dataset, parts, m_period)
            include = False
            if annual_df is None:
                include = True
            elif m_ts is not None and (annual_ts is None or m_ts > annual_ts):
                include = True
            if include:
                _, _, m_num = _parse_period(m_period)
                assert m_num is not None
                overlays.append((m_num, m_df))

        if annual_df is None and not overlays:
            return None
        if not overlays:
            return annual_df

        if annual_df is None:
            frames = [m_df for _, m_df in overlays]
        else:
            overlay_months = {m_num for m_num, _ in overlays}
            if not annual_df.empty and date_col in annual_df.columns:
                dt_series = parse_timestamps(annual_df[date_col])
                in_overlay = (dt_series.dt.year == year) & dt_series.dt.month.isin(overlay_months)
                base_df = annual_df.loc[~in_overlay]
            else:
                base_df = annual_df
            frames = [base_df, *(m_df for _, m_df in overlays)]

        non_empty = [frame for frame in frames if not frame.empty]
        if not non_empty:
            for frame in frames:
                if len(frame.columns) > 0:
                    return frame.iloc[:0].copy()
            return pd.DataFrame()
        if len(non_empty) == 1:
            return non_empty[0].reset_index(drop=True)
        return pd.concat(non_empty, ignore_index=True)

    def _has_nonempty_monthly(
        self, dataset: str, parts: tuple[str, ...], year: int
    ) -> bool:
        for m_period in self.list_monthly_periods(dataset, parts, year):
            m_path = self.chunk_path(dataset, parts, m_period)
            if m_path.is_file():
                try:
                    if pq.read_metadata(m_path).num_rows > 0:
                        return True
                except (OSError, pa.ArrowInvalid):
                    continue
        return False

    def _empty_overwrite_error(self, key: str) -> DataNotAvailableError:
        return DataNotAvailableError(
            f"Cache refresh for {key} returned no observations. "
            "The original cache is unchanged. Retry later, use offline=True for the old data, "
            "or inspect the new response with cache=False or a different cache_dir."
        )

    def _check_empty_overwrite(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
        frame: pd.DataFrame,
    ) -> None:
        if not frame.empty:
            return
        _, year, month = _parse_period(period)
        path = self.chunk_path(dataset, parts, period)
        key = self._key_for(path)
        has_previous = False
        if path.is_file():
            try:
                has_previous = pq.read_metadata(path).num_rows > 0
            except (OSError, pa.ArrowInvalid):
                has_previous = False
        if not has_previous and month is None:
            has_previous = self._has_nonempty_monthly(dataset, parts, year)
        if has_previous:
            raise self._empty_overwrite_error(key)

    def write(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
        df: pd.DataFrame,
    ) -> Path:
        with self._lock:
            label, year, month = _parse_period(period)
            path = self.chunk_path(dataset, parts, period)
            key = self._key_for(path)
            now_utc = utc_now()
            entry: dict[str, Any] = {
                "dataset": _slugify(dataset),
                "period": label,
                "year": year,
                "rows": int(len(df)),
                "empty": len(df) == 0,
                "written_at": now_utc.isoformat(),
            }
            if month is not None:
                entry["month"] = month
            self._check_empty_overwrite(dataset, parts, period, df)
            _atomic_write_parquet(path, df, written_at=now_utc)
            self._record_manifest_updates({key: entry})
            if month is None:
                self.prune_superseded_months(dataset, parts, year, now_utc)
            return path

    def write_many(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period_frames: Sequence[tuple[int | str, pd.DataFrame]],
        *,
        write_empty_files: bool = False,
        prune_months: bool = False,
    ) -> list[Path]:
        if not period_frames:
            return []
        ds_slug = _slugify(dataset)
        prepared: list[tuple[str, int, int | None, Path, str, pd.DataFrame]] = []
        for period, df in period_frames:
            label, year, month = _parse_period(period)
            path = self.chunk_path(dataset, parts, period)
            key = self._key_for(path)
            prepared.append((label, year, month, path, key, df))

        for label, year, month, _, _, df in prepared:
            if df.empty:
                self._check_empty_overwrite(
                    dataset, parts, year if month is None else label, df
                )

        now_utc = utc_now()
        now_iso = now_utc.isoformat()
        for _, _, _, path, _, df in prepared:
            if not df.empty:
                _atomic_write_parquet(path, df, written_at=now_utc)

        with self._lock:
            stale_empty_files: list[Path] = []
            empty_to_write: list[tuple[Path, pd.DataFrame]] = []
            for label, year, month, path, key, df in prepared:
                if not df.empty:
                    continue
                if path.is_file():
                    try:
                        num_rows = pq.read_metadata(path).num_rows
                    except (OSError, pa.ArrowInvalid):
                        num_rows = 0
                    if num_rows > 0:
                        raise self._empty_overwrite_error(key)
                    if not write_empty_files:
                        stale_empty_files.append(path)
                if month is None and self._has_nonempty_monthly(dataset, parts, year):
                    raise self._empty_overwrite_error(key)
                if write_empty_files:
                    empty_to_write.append((path, df))

            for path, df in empty_to_write:
                _atomic_write_parquet(path, df, written_at=now_utc)
            for stale_path in stale_empty_files:
                stale_path.unlink(missing_ok=True)

            updates: dict[str, dict[str, Any]] = {}
            for label, year, month, _, key, df in prepared:
                entry: dict[str, Any] = {
                    "dataset": ds_slug,
                    "period": label,
                    "year": year,
                    "rows": int(len(df)),
                    "empty": len(df) == 0,
                    "written_at": now_iso,
                }
                if month is not None:
                    entry["month"] = month
                updates[key] = entry
            self._record_manifest_updates(updates)
            if prune_months:
                for _, year, month, _, _, _ in prepared:
                    if month is None:
                        self.prune_superseded_months(dataset, parts, year, now_utc)
        return [item[3] for item in prepared]

    def delete_period(
        self,
        dataset: str,
        parts: Sequence[str],
        period: int | str,
    ) -> bool:
        with self._lock:
            path = self.chunk_path(dataset, tuple(parts), period)
            key = self._key_for(path)
            removed = False
            if path.is_file():
                path.unlink(missing_ok=True)
                removed = True
            if self._record_manifest_deletes([key]):
                removed = True
            if removed:
                _prune_empty_dirs(path.parent, self.cache_dir)
            return removed

    def _iter_managed_files(
        self,
        dataset: str | None = None,
        *,
        manifest: dict[str, Any] | None = None,
    ) -> list[tuple[str, Path]]:
        if not self.cache_dir.exists():
            return []
        target_slug = _slugify(dataset) if dataset is not None else None
        loaded_manifest = manifest if manifest is not None else self._load_manifest_cached()
        entries = loaded_manifest.get("entries", {})
        root_resolved = self.cache_dir.resolve()
        manifest_datasets: set[str] = set()
        manifest_paths: dict[str, set[Path]] = {}
        if isinstance(entries, dict):
            for key, entry in entries.items():
                if not isinstance(key, str) or not key:
                    continue
                rel = Path(key)
                if rel.is_absolute() or ".." in rel.parts or not rel.parts:
                    continue
                candidate = (self.cache_dir / rel).resolve()
                if candidate == root_resolved or not candidate.is_relative_to(root_resolved):
                    continue
                top_ds = rel.parts[0]
                if top_ds not in _AUX_JSON_CACHE_DIRS:
                    manifest_datasets.add(top_ds)
                    manifest_paths.setdefault(top_ds, set()).add(candidate)
                if isinstance(entry, dict) and isinstance(entry.get("dataset"), str):
                    entry_ds = _slugify(entry["dataset"])
                    if entry_ds not in _AUX_JSON_CACHE_DIRS:
                        manifest_datasets.add(entry_ds)

        results: list[tuple[str, Path]] = []
        seen: set[Path] = set()

        def _add_if_file(ds_name: str, path: Path) -> None:
            if not path.is_file():
                return
            resolved = path.resolve()
            if resolved == root_resolved or not resolved.is_relative_to(root_resolved):
                return
            if resolved not in seen:
                seen.add(resolved)
                results.append((ds_name, path))

        if target_slug is None or target_slug == "catalog":
            cat_dir = self.cache_dir / "catalog"
            if cat_dir.is_dir():
                for fname in _MANAGED_CATALOG_FILES:
                    _add_if_file("catalog", cat_dir / fname)

        if target_slug is None or target_slug == "bulletins":
            bul_dir = self.cache_dir / "bulletins"
            if bul_dir.is_dir():
                for fname in _MANAGED_BULLETIN_FILES:
                    _add_if_file("bulletins", bul_dir / fname)

        if target_slug is None or target_slug == "swq":
            swq_dir = self.cache_dir / "swq"
            if swq_dir.is_dir():
                for fname in _MANAGED_SWQ_FILES:
                    _add_if_file("swq", swq_dir / fname)

        if target_slug is None or target_slug == "gwq":
            gwq_dir = self.cache_dir / "gwq"
            if gwq_dir.is_dir():
                for fname in _MANAGED_GWQ_FILES:
                    _add_if_file("gwq", gwq_dir / fname)

        if target_slug is None or target_slug == "boundaries":
            bdy_root = self.cache_dir / "boundaries"
            if bdy_root.is_dir():
                for child in sorted(bdy_root.iterdir()):
                    if not child.is_dir():
                        continue
                    ver = child.name
                    if not _VERSION_RE.fullmatch(ver):
                        continue
                    for fname in (
                        f"boundaries_{ver}_stations.parquet",
                        f"boundaries_{ver}_stations.meta.json",
                        f"boundaries_{ver}_index.json",
                        f"boundaries_{ver}_index.meta.json",
                    ):
                        _add_if_file("boundaries", child / fname)

        known_datasets = (set(DATASETS.keys()) | manifest_datasets) - _AUX_JSON_CACHE_DIRS
        if target_slug is None:
            chunk_datasets = sorted(known_datasets)
        elif target_slug in known_datasets:
            chunk_datasets = [target_slug]
        else:
            chunk_datasets = []

        for ds_name in chunk_datasets:
            ds_dir = self.cache_dir / ds_name
            if not ds_dir.is_dir():
                continue
            ds_manifest_paths = manifest_paths.get(ds_name, set())
            for parquet_file in ds_dir.rglob("*.parquet"):
                if not parquet_file.is_file():
                    continue
                if (
                    _is_period_stem(parquet_file.stem)
                    or parquet_file.resolve() in ds_manifest_paths
                ):
                    _add_if_file(ds_name, parquet_file)

        return results

    def info(self) -> dict[str, Any]:
        if not self.cache_dir.exists():
            return {
                "cache_dir": str(self.cache_dir),
                "file_count": 0,
                "total_bytes": 0,
                "datasets": [],
            }
        file_count = 0
        total_bytes = 0
        datasets: set[str] = set()
        for ds_name, managed_path in self._iter_managed_files():
            try:
                size = managed_path.stat().st_size
            except OSError:
                continue
            file_count += 1
            total_bytes += size
            datasets.add(ds_name)
        return {
            "cache_dir": str(self.cache_dir),
            "file_count": file_count,
            "total_bytes": total_bytes,
            "datasets": sorted(datasets),
        }

    def clear(self, dataset: str | None = None) -> int:
        with self._lock:
            if not self.cache_dir.exists():
                return 0
            resolved_slug = _resolve_dataset_slug(dataset) if dataset is not None else None
            manifest = self._load_manifest_cached()
            managed = self._iter_managed_files(dataset=resolved_slug, manifest=manifest)
            deleted = 0
            touched_datasets: set[str] = set()
            for ds_name, managed_path in managed:
                if managed_path.is_file():
                    managed_path.unlink(missing_ok=True)
                    deleted += 1
                    touched_datasets.add(ds_name)
            for ds_name in sorted(touched_datasets):
                ds_dir = self.cache_dir / ds_name
                _prune_empty_dirs(ds_dir, self.cache_dir)
                if ds_dir.exists():
                    try:
                        ds_dir.rmdir()
                    except OSError:
                        pass
            if resolved_slug is None:
                if self._batch_depth > 0:
                    self._batch_clear_all = True
                    self._batch_clear_datasets.clear()
                    self._batch_updates.clear()
                    self._batch_deletes.clear()
                    self._batch_dirty = True
                elif self._manifest_path.exists():
                    disk_manifest = self._load_manifest()
                    disk_manifest["entries"] = {}
                    self._save_manifest(disk_manifest)
                return deleted
            if self._batch_depth > 0:
                self._batch_updates = {
                    k: v
                    for k, v in self._batch_updates.items()
                    if not self._entry_matches_dataset(k, v, resolved_slug)
                }
                self._batch_clear_datasets.add(resolved_slug)
                self._batch_dirty = True
                return deleted
            disk_manifest = self._load_manifest()
            disk_entries: dict[str, Any] = disk_manifest.get("entries", {})
            remaining = {
                k: v
                for k, v in disk_entries.items()
                if not self._entry_matches_dataset(k, v, resolved_slug)
            }
            if len(remaining) != len(disk_entries):
                disk_manifest["entries"] = remaining
                self._save_manifest(disk_manifest)
            return deleted


def warn_offline_incomplete_periods(
    incomplete_periods: list[str],
    *,
    dataset_label: str,
    stacklevel: int = 3,
) -> None:
    if not incomplete_periods:
        return
    examples = ", ".join(incomplete_periods[:3])
    extra = f" and {len(incomplete_periods) - 3} more" if len(incomplete_periods) > 3 else ""
    warnings.warn(
        f"Offline {dataset_label} cache for {examples}{extra} was downloaded before the "
        "period ended and may be incomplete. Run online with offline=False to refresh.",
        UserWarning,
        stacklevel=stacklevel,
    )


def _resolve_loss_key_cols(
    previous_df: pd.DataFrame,
    fresh_df: pd.DataFrame,
    key_cols: list[str],
) -> list[str] | None:
    if key_cols:
        if set(key_cols).issubset(previous_df.columns) and set(key_cols).issubset(fresh_df.columns):
            return key_cols
        return None
    candidates = [
        col
        for col in ("station_code", "stationCode", "datetime", "date", "agency", "datatype_code")
        if col in previous_df.columns and col in fresh_df.columns
    ]
    if candidates:
        return candidates
    common = [col for col in previous_df.columns if col in fresh_df.columns]
    return common if common else None


def _unit_rows_equal(
    prev_u: pd.DataFrame,
    fresh_u: pd.DataFrame,
    key_cols: list[str],
) -> bool:
    if prev_u.empty and fresh_u.empty:
        return True
    if prev_u.empty or fresh_u.empty or len(prev_u) != len(fresh_u):
        return False
    common_cols = [col for col in prev_u.columns if col in fresh_u.columns]
    if not common_cols:
        return False
    ordered_cols = [col for col in key_cols if col in common_cols] + [
        col for col in common_cols if col not in key_cols
    ]
    prev_rows = zip(
        *(_normalize_key_column(prev_u[col], col, numeric_as_float=True) for col in ordered_cols)
    )
    fresh_rows = zip(
        *(_normalize_key_column(fresh_u[col], col, numeric_as_float=True) for col in ordered_cols)
    )
    return Counter(prev_rows) == Counter(fresh_rows)


def _reconcile_protected_units(
    cache: ChunkCache,
    dataset: str,
    parts: tuple[str, ...],
    period: int | str,
    *,
    prev_df: pd.DataFrame,
    retried_df: pd.DataFrame,
    date_col: str,
    retry_keys: list[str],
    group_col: str | None,
    write_unit_fn: Callable[[str | None, int | str, pd.DataFrame], None] | None,
    missing: int,
    added: int,
    chunk_label: str,
    warning_stacklevel: int,
) -> tuple[pd.DataFrame, bool]:
    is_annual = isinstance(period, int)
    has_group = (
        group_col is not None
        and group_col in prev_df.columns
        and group_col in retried_df.columns
    )
    has_dates = date_col in prev_df.columns and date_col in retried_df.columns

    def _warn_atomic() -> tuple[pd.DataFrame, bool]:
        warnings.warn(
            f"Automatic cache refresh for {chunk_label} omitted {missing:,} previously cached "
            f"observation(s) ({added:,} new upstream observation(s) seen) even after retrying. "
            "Keeping the existing cached data unchanged. Pass refresh=True to accept the "
            "upstream replacement, or cache=False to inspect the upstream response directly.",
            UserWarning,
            stacklevel=warning_stacklevel,
        )
        return prev_df, False

    if not has_group and (not is_annual or not has_dates):
        return _warn_atomic()

    output_parts: list[pd.DataFrame] = []
    affected_labels: list[str] = []

    def _persist(gid: str | None, unit_period: int | str, df: pd.DataFrame) -> None:
        if write_unit_fn is not None:
            write_unit_fn(gid, unit_period, df)
        else:
            cache.write(dataset, parts, unit_period, df)

    def _reconcile_months(
        prev_sub: pd.DataFrame,
        fresh_sub: pd.DataFrame,
        year: int,
        gid: str | None,
    ) -> None:
        prev_dt = (
            parse_timestamps(prev_sub[date_col])
            if not prev_sub.empty
            else pd.Series(dtype="datetime64[ns]")
        )
        fresh_dt = (
            parse_timestamps(fresh_sub[date_col])
            if not fresh_sub.empty
            else pd.Series(dtype="datetime64[ns]")
        )
        prev_months = prev_dt.dt.month.where(prev_dt.dt.year == year)
        fresh_months = fresh_dt.dt.month.where(fresh_dt.dt.year == year)
        month_nums = sorted(
            {int(m) for m in prev_months.dropna().tolist()}
            | {int(m) for m in fresh_months.dropna().tolist()}
        )
        for m in month_nums:
            m_label = f"{year:04d}-{m:02d}"
            prev_m = prev_sub.loc[prev_months == m] if not prev_sub.empty else prev_sub
            fresh_m = fresh_sub.loc[fresh_months == m] if not fresh_sub.empty else fresh_sub
            m_missing, _ = check_observation_loss(prev_m, fresh_m, retry_keys)
            if m_missing > 0:
                if not prev_m.empty:
                    output_parts.append(prev_m)
                affected_labels.append(m_label if gid is None else f"{gid} {m_label}")
            elif not fresh_m.empty:
                output_parts.append(fresh_m)
                if prev_m.empty or not _unit_rows_equal(prev_m, fresh_m, retry_keys):
                    _persist(gid, m_label, fresh_m.reset_index(drop=True))
        prev_other = prev_sub.loc[prev_months.isna()] if not prev_sub.empty else prev_sub
        fresh_other = fresh_sub.loc[fresh_months.isna()] if not fresh_sub.empty else fresh_sub
        if not prev_other.empty or not fresh_other.empty:
            o_missing, _ = check_observation_loss(prev_other, fresh_other, retry_keys)
            if o_missing > 0:
                output_parts.append(prev_other)
                affected_labels.append(str(year) if gid is None else f"{gid} {year}")
            elif not fresh_other.empty:
                output_parts.append(fresh_other)

    if not has_group:
        assert isinstance(period, int)
        _reconcile_months(prev_df, retried_df, period, None)
    else:
        assert group_col is not None
        empty_prev = prev_df.iloc[:0]
        empty_fresh = retried_df.iloc[:0]
        prev_null_mask = prev_df[group_col].isna()
        fresh_null_mask = retried_df[group_col].isna()
        if prev_null_mask.any() or fresh_null_mask.any():
            prev_null = prev_df.loc[prev_null_mask]
            fresh_null = retried_df.loc[fresh_null_mask]
            n_missing, _ = check_observation_loss(prev_null, fresh_null, retry_keys)
            if n_missing > 0:
                output_parts.append(prev_null)
                affected_labels.append("unknown")
            elif not fresh_null.empty:
                output_parts.append(fresh_null)
        prev_groups = {
            str(gid): grp
            for gid, grp in prev_df.loc[~prev_null_mask].groupby(group_col, dropna=True, sort=False)
        }
        fresh_groups = {
            str(gid): grp
            for gid, grp in retried_df.loc[~fresh_null_mask].groupby(
                group_col, dropna=True, sort=False
            )
        }
        for gid in sorted(set(prev_groups) | set(fresh_groups)):
            prev_g = prev_groups.get(gid, empty_prev)
            fresh_g = fresh_groups.get(gid, empty_fresh)
            g_missing, _ = check_observation_loss(prev_g, fresh_g, retry_keys)
            if g_missing == 0:
                if not fresh_g.empty:
                    output_parts.append(fresh_g)
                    if prev_g.empty or not _unit_rows_equal(prev_g, fresh_g, retry_keys):
                        _persist(gid, period, fresh_g.reset_index(drop=True))
            elif is_annual and has_dates:
                assert isinstance(period, int)
                _reconcile_months(prev_g, fresh_g, period, gid)
            else:
                if not prev_g.empty:
                    output_parts.append(prev_g)
                affected_labels.append(gid)

    if not affected_labels:
        return _warn_atomic()

    non_empty = [frame for frame in output_parts if not frame.empty]
    if not non_empty:
        merged = prev_df.copy()
    elif len(non_empty) == 1:
        merged = non_empty[0].copy()
    else:
        merged = pd.concat(non_empty, ignore_index=True)
    if (
        date_col in merged.columns
        and date_col in retried_df.columns
        and pd.api.types.is_datetime64_any_dtype(retried_df[date_col])
    ):
        merged[date_col] = parse_timestamps(merged[date_col])
    if retry_keys and set(retry_keys).issubset(merged.columns):
        merged = merged.drop_duplicates(subset=retry_keys, keep="last")
    merged = merged.reset_index(drop=True)

    units_text = ", ".join(affected_labels[:3])
    extra = f" and {len(affected_labels) - 3} more" if len(affected_labels) > 3 else ""
    warnings.warn(
        f"Automatic cache refresh for {chunk_label} omitted {missing:,} previously cached "
        f"observation(s) in {units_text}{extra} ({added:,} new upstream observation(s) seen) "
        "even after retrying. Keeping the affected cached unit(s) unchanged on disk and "
        "preserving unaffected updates. Pass refresh=True to accept the upstream replacement, "
        "or cache=False to inspect the upstream response directly.",
        UserWarning,
        stacklevel=warning_stacklevel,
    )
    return merged, False


def commit_refreshed_chunk(
    cache: ChunkCache,
    dataset: str,
    parts: tuple[str, ...],
    period: int | str,
    *,
    date_col: str,
    key_cols: list[str],
    fetch_once: Callable[[], tuple[pd.DataFrame, bool]],
    write_fn: Callable[[pd.DataFrame, bool], None],
    refresh: bool,
    previous_df: pd.DataFrame | None = None,
    use_provided_previous: bool = False,
    sleep_fn: Callable[[float], None] | None = None,
    retry_delay: float = 1.0,
    label: str | None = None,
    warning_stacklevel: int = 3,
    group_col: str | None = None,
    write_unit_fn: Callable[[str | None, int | str, pd.DataFrame], None] | None = None,
) -> tuple[pd.DataFrame, bool]:
    prev_df = (
        previous_df
        if use_provided_previous
        else cache.read_reconciled_period(dataset, parts, period, date_col)
    )
    has_previous = prev_df is not None and not prev_df.empty
    fresh_df, _ = fetch_once()
    if not has_previous:
        write_fn(fresh_df, False)
        return fresh_df, False

    assert prev_df is not None
    chunk_label = label or cache._key_for(cache.chunk_path(dataset, parts, period))
    missing = 0
    added = 0
    retry_keys: list[str] | None = None
    retried_df = fresh_df
    for attempt in range(2):
        candidate_df = fresh_df if attempt == 0 else retried_df
        attempt_label = "refresh" if attempt == 0 else "refresh retry"
        if candidate_df.empty:
            raise DataNotAvailableError(
                f"Cache {attempt_label} for {chunk_label} returned no observations. "
                "The original cache is unchanged. Retry later, use offline=True for the old data, "
                "or inspect the new response with cache=False or a different cache_dir."
            )
        retry_keys = _resolve_loss_key_cols(prev_df, candidate_df, key_cols)
        if retry_keys is None:
            write_fn(candidate_df, False)
            return candidate_df, False
        missing, added = check_observation_loss(prev_df, candidate_df, retry_keys)
        if missing == 0:
            write_fn(candidate_df, False)
            return candidate_df, False
        if attempt == 0:
            if callable(sleep_fn):
                sleep_fn(retry_delay)
            retried_df, _ = fetch_once()

    assert retry_keys is not None

    if not refresh:
        return _reconcile_protected_units(
            cache,
            dataset,
            parts,
            period,
            prev_df=prev_df,
            retried_df=retried_df,
            date_col=date_col,
            retry_keys=retry_keys,
            group_col=group_col,
            write_unit_fn=write_unit_fn,
            missing=missing,
            added=added,
            chunk_label=chunk_label,
            warning_stacklevel=warning_stacklevel,
        )

    write_fn(retried_df, False)
    warnings.warn(
        f"Cache refresh for {chunk_label} replaced cached data while {missing:,} previously "
        f"cached observation(s) were no longer present upstream ({added:,} new observation(s) added).",
        UserWarning,
        stacklevel=warning_stacklevel,
    )
    return retried_df, False


def get_dir() -> Path:
    return resolve_cache_dir()


def info() -> dict[str, Any]:
    return ChunkCache().info()


def clear(dataset: str | None = None) -> int:
    return ChunkCache().clear(dataset=dataset)
