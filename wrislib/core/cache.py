from __future__ import annotations

import json
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ..config import resolve_cache_dir
from ..exceptions import DataNotAvailableError

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_PERIOD_YEAR_RE = re.compile(r"^(\d{4})$")
_PERIOD_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_MANIFEST_NAME = "manifest.json"
_MANIFEST_VERSION = 1
_GW_METHOD_KEY = b"wrislib.groundwater.pagination"
_GW_METHOD = "date-split-v1"
_GW_PROVISIONAL_SINCE = b"wrislib.groundwater.provisional_since"
_GW_PROVISIONAL_RECHECKS = b"wrislib.groundwater.provisional_rechecks"
_GW_RECHECK_INTERVALS = (timedelta(hours=1), timedelta(hours=24))
_GW_MAX_PROVISIONAL_RECHECKS = len(_GW_RECHECK_INTERVALS)
_GW_KEYS = ["station_code", "datetime", "agency", "datatype_code"]


def _parse_provisional_rechecks(raw: bytes | None) -> int:
    if raw is None:
        return 0
    try:
        value = int(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return 0
    return max(0, value)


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


def _atomic_write_parquet(target: Path, df: pd.DataFrame) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f"{target.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        if df.empty and len(df.columns) == 0:
            pq.write_table(pa.table({}), tmp_path)
        else:
            df.to_parquet(tmp_path, index=False, engine="pyarrow")
        os.replace(tmp_path, target)
    except Exception:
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

    def _save_manifest(self, manifest: dict[str, Any]) -> None:
        content = json.dumps(manifest, indent=2, sort_keys=True)
        _atomic_write_text(self._manifest_path, content)

    def _key_for(self, path: Path) -> str:
        return path.relative_to(self.cache_dir).as_posix()

    def chunk_path(self, dataset: str, parts: tuple[str, ...], period: int | str) -> Path:
        label, _, _ = _parse_period(period)
        slug_parts = [_slugify(dataset), *(_slugify(part) for part in parts)]
        return self.cache_dir.joinpath(*slug_parts, f"{label}.parquet")

    def _is_current_period(self, period: int | str) -> bool:
        _, year, month = _parse_period(period)
        today = date.today()
        if month is None:
            return year >= today.year
        return (year, month) >= (today.year, today.month)

    def is_fresh(self, key: str, period: int | str, ttl_hours: float = 24.0) -> bool:
        if not self._is_current_period(period):
            return True
        manifest = self._load_manifest()
        entry = manifest["entries"].get(key)
        written_at: datetime | None = None
        if isinstance(entry, dict) and isinstance(entry.get("written_at"), str):
            try:
                written_at = datetime.fromisoformat(entry["written_at"])
                if written_at.tzinfo is None:
                    written_at = written_at.replace(tzinfo=timezone.utc)
            except ValueError:
                written_at = None
        if written_at is None:
            path = self.cache_dir / key
            if not path.is_file():
                return False
            written_at = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        age = datetime.now(timezone.utc) - written_at
        return age <= timedelta(hours=ttl_hours)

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
        manifest = self._load_manifest()
        entry = manifest["entries"].get(key)
        exists = path.is_file() or (isinstance(entry, dict) and bool(entry.get("empty")))
        if not exists:
            return False
        if allow_stale:
            return True
        return self.is_fresh(key, period, ttl_hours=ttl_hours)

    def read(self, dataset: str, parts: tuple[str, ...], period: int | str) -> pd.DataFrame | None:
        path = self.chunk_path(dataset, parts, period)
        if path.is_file():
            return pd.read_parquet(path)
        key = self._key_for(path)
        manifest = self._load_manifest()
        entry = manifest["entries"].get(key)
        if isinstance(entry, dict) and bool(entry.get("empty")):
            return pd.DataFrame()
        return None

    def groundwater_admin_current(self, parts: tuple[str, ...], period: int | str) -> bool:
        path = self.chunk_path("groundwater", parts, period)
        if not path.is_file():
            return False
        metadata = pq.read_metadata(path).metadata or {}
        return metadata.get(_GW_METHOD_KEY) == _GW_METHOD.encode()

    def groundwater_admin_empty(self, parts: tuple[str, ...], period: int | str) -> bool:
        path = self.chunk_path("groundwater", parts, period)
        if path.is_file():
            return pq.read_metadata(path).num_rows == 0
        entry = self._load_manifest()["entries"].get(self._key_for(path))
        return isinstance(entry, dict) and bool(entry.get("empty"))

    def _groundwater_provisional_state(
        self, parts: tuple[str, ...], period: int | str
    ) -> tuple[bool, datetime | None, int]:
        if parts[:1] != ("admin",):
            return False, None, 0
        path = self.chunk_path("groundwater", parts, period)
        if not path.is_file():
            return self.groundwater_admin_empty(parts, period), None, 0
        footer = pq.read_metadata(path)
        metadata = footer.metadata or {}
        rechecks = _parse_provisional_rechecks(metadata.get(_GW_PROVISIONAL_RECHECKS))
        marker = metadata.get(_GW_PROVISIONAL_SINCE)
        if marker is None:
            if rechecks >= _GW_MAX_PROVISIONAL_RECHECKS and not self._is_current_period(period):
                return False, None, rechecks
            return footer.num_rows == 0, None, rechecks
        if rechecks >= _GW_MAX_PROVISIONAL_RECHECKS and not self._is_current_period(period):
            return False, None, rechecks
        try:
            since = datetime.fromisoformat(marker.decode("ascii"))
        except ValueError:
            return True, None, rechecks
        return True, since if since.tzinfo is not None else None, rechecks

    def groundwater_admin_provisional(self, parts: tuple[str, ...], period: int | str) -> bool:
        provisional, _, _ = self._groundwater_provisional_state(parts, period)
        return provisional

    def groundwater_admin_provisional_rechecks(self, parts: tuple[str, ...], period: int | str) -> int:
        _, _, rechecks = self._groundwater_provisional_state(parts, period)
        return rechecks

    def groundwater_admin_recheck_due(self, parts: tuple[str, ...], period: int | str) -> bool:
        provisional, since, rechecks = self._groundwater_provisional_state(parts, period)
        if not provisional:
            return False
        if since is None:
            return True
        interval = _GW_RECHECK_INTERVALS[min(rechecks, len(_GW_RECHECK_INTERVALS) - 1)]
        age = datetime.now(timezone.utc) - since
        return age < timedelta(0) or age >= interval

    def _check_groundwater_refresh(
        self, path: Path, frame: pd.DataFrame, provisional: bool
    ) -> None:
        if not path.is_file():
            return
        metadata = pq.read_metadata(path)
        if not metadata.num_rows:
            return
        previous_partial = _GW_PROVISIONAL_SINCE in (metadata.metadata or {})
        if frame.empty:
            problem = "returned no observations"
        elif provisional and not previous_partial:
            problem = "returned provisional data that may be missing readings"
        elif not previous_partial and (metadata.metadata or {}).get(_GW_METHOD_KEY) == _GW_METHOD.encode():
            return
        elif not set(_GW_KEYS).issubset(metadata.schema.names) or not set(_GW_KEYS).issubset(frame):
            problem = "could not verify previous observation keys"
        else:
            previous = pd.read_parquet(path, columns=_GW_KEYS)
            old_keys = pd.MultiIndex.from_frame(previous)
            new_keys = pd.MultiIndex.from_frame(frame[_GW_KEYS])
            missing = old_keys.difference(new_keys, sort=False)
            if not len(missing):
                return
            problem = f"omitted {len(missing):,} previously cached observation keys"
        raise DataNotAvailableError(
            f"Groundwater refresh for {self._key_for(path)} {problem}. "
            "The original cache is unchanged. Retry later, use offline=True for the old data, "
            "or inspect the new response with cache=False or a different cache_dir."
        )

    def _write_groundwater_admin(
        self, path: Path, df: pd.DataFrame, manifest: dict[str, Any], entry: dict[str, Any]
    ) -> None:
        provisional = bool(entry.get("provisional", False))
        self._check_groundwater_refresh(path, df, provisional)
        path.parent.mkdir(parents=True, exist_ok=True)
        staging = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        key = self._key_for(path)
        updated = {**manifest, "entries": {**manifest["entries"], key: entry}}
        table = pa.Table.from_pandas(df, preserve_index=False)
        metadata = dict(table.schema.metadata or {})
        if "pagination" in entry:
            metadata[_GW_METHOD_KEY] = _GW_METHOD.encode()
        if provisional:
            metadata[_GW_PROVISIONAL_SINCE] = entry["written_at"].encode("ascii")
        if "provisional_rechecks" in entry:
            metadata[_GW_PROVISIONAL_RECHECKS] = str(entry["provisional_rechecks"]).encode("ascii")
        try:
            pq.write_table(table.replace_schema_metadata(metadata), staging)
            self._save_manifest(updated)
            try:
                os.replace(staging, path)
            except OSError:
                self._save_manifest(manifest)
                raise
        finally:
            staging.unlink(missing_ok=True)

    def write(
        self,
        dataset: str,
        parts: tuple[str, ...],
        period: int | str,
        df: pd.DataFrame,
        *,
        groundwater_date_split: bool = False,
        groundwater_provisional: bool = False,
        provisional_rechecks: int = 0,
    ) -> Path:
        label, year, month = _parse_period(period)
        path = self.chunk_path(dataset, parts, period)
        key = self._key_for(path)
        manifest = self._load_manifest()
        entry: dict[str, Any] = {
            "dataset": _slugify(dataset),
            "period": label,
            "year": year,
            "rows": int(len(df)),
            "empty": len(df) == 0,
            "written_at": datetime.now(timezone.utc).isoformat(),
        }
        if month is not None:
            entry["month"] = month
        if groundwater_date_split or groundwater_provisional or provisional_rechecks > 0:
            if dataset != "groundwater" or parts[:1] != ("admin",):
                raise ValueError("Groundwater provenance requires administrative groundwater data.")
            rechecks = max(0, int(provisional_rechecks))
            if groundwater_date_split:
                entry["pagination"] = _GW_METHOD
            graduated = (
                groundwater_provisional
                and rechecks >= _GW_MAX_PROVISIONAL_RECHECKS
                and not self._is_current_period(period)
            )
            if groundwater_provisional and not graduated:
                entry["provisional"] = True
                entry["provisional_rechecks"] = rechecks
            elif graduated or rechecks > 0:
                entry["provisional_rechecks"] = rechecks
            self._write_groundwater_admin(path, df, manifest, entry)
            return path
        _atomic_write_parquet(path, df)
        manifest["entries"][key] = entry
        self._save_manifest(manifest)
        return path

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
        for parquet_file in self.cache_dir.rglob("*.parquet"):
            if not parquet_file.is_file():
                continue
            file_count += 1
            total_bytes += parquet_file.stat().st_size
            rel_parts = parquet_file.relative_to(self.cache_dir).parts
            if rel_parts:
                datasets.add(rel_parts[0])
        return {
            "cache_dir": str(self.cache_dir),
            "file_count": file_count,
            "total_bytes": total_bytes,
            "datasets": sorted(datasets),
        }

    def clear(self, dataset: str | None = None) -> int:
        if not self.cache_dir.exists():
            return 0
        deleted = 0
        manifest = self._load_manifest()
        entries: dict[str, Any] = manifest.get("entries", {})
        if dataset is None:
            for parquet_file in list(self.cache_dir.rglob("*.parquet")):
                if parquet_file.is_file():
                    parquet_file.unlink(missing_ok=True)
                    deleted += 1
            _prune_empty_dirs(self.cache_dir, self.cache_dir)
            manifest["entries"] = {}
            if self._manifest_path.exists():
                self._save_manifest(manifest)
            return deleted
        slug = _slugify(dataset)
        target_dir = self.cache_dir / slug
        if target_dir.exists():
            for parquet_file in list(target_dir.rglob("*.parquet")):
                if parquet_file.is_file():
                    parquet_file.unlink(missing_ok=True)
                    deleted += 1
            _prune_empty_dirs(target_dir, self.cache_dir)
            if target_dir.exists():
                try:
                    target_dir.rmdir()
                except OSError:
                    pass
        prefix = f"{slug}/"
        remaining = {
            k: v
            for k, v in entries.items()
            if not k.startswith(prefix) and not (isinstance(v, dict) and v.get("dataset") == slug)
        }
        if len(remaining) != len(entries):
            manifest["entries"] = remaining
            self._save_manifest(manifest)
        return deleted


def get_dir() -> Path:
    return resolve_cache_dir()


def info() -> dict[str, Any]:
    return ChunkCache().info()


def clear(dataset: str | None = None) -> int:
    return ChunkCache().clear(dataset=dataset)
