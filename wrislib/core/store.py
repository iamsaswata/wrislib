from __future__ import annotations

import json
import os
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import pandas as pd
import requests

from ..config import get_config, resolve_cache_dir
from ..exceptions import DataNotAvailableError
from .tls import resolve_verify_ssl


def is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def resolve_local_path(value: str) -> Path | None:
    if is_http_url(value):
        return None
    parsed = urlparse(value)
    if parsed.scheme.lower() == "file":
        path_part = url2pathname(unquote(parsed.path))
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            path_part = f"//{parsed.netloc}{path_part}"
        return Path(path_part)
    return Path(value).expanduser()


def atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f"{path.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        tmp_path.write_bytes(payload)
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f"{path.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        tmp_path.write_text(text, encoding="utf-8")
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def is_file_fresh(
    path: Path,
    ttl_hours: float,
    *,
    fetched_at: datetime | None = None,
) -> bool:
    if not path.is_file():
        return False
    ts = fetched_at
    if ts is None:
        ts = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    elif ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    age = datetime.now(timezone.utc) - ts
    return age <= timedelta(hours=ttl_hours)


def validate_cache_flags(*, cache: bool, offline: bool, refresh: bool) -> None:
    if refresh and offline:
        raise ValueError("Cannot combine refresh=True with offline=True.")
    if refresh and not cache:
        raise ValueError("Cannot combine refresh=True with cache=False.")
    if not cache and offline:
        raise ValueError("Cannot combine cache=False with offline=True.")


class RemoteParquetStore:
    _store_dir_name: str = ""
    _parquet_file_name: str = ""
    _meta_file_name: str = "meta.json"
    _meta_version: int = 1
    _resource_label: str = "remote"
    _source_noun: str = "source"

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        ttl_hours: float = 24.0,
        timeout: float | None = None,
        validate_frame: Callable[[pd.DataFrame, str], None] | None = None,
    ) -> None:
        if float(ttl_hours) < 0.0:
            raise ValueError("ttl_hours must be non-negative")
        self._cache_dir_override: str | Path | None = cache_dir
        self.ttl_hours: float = float(ttl_hours)
        self._timeout_override: float | None = (
            float(timeout) if timeout is not None else None
        )
        self._validate_frame_fn = validate_frame

    @property
    def cache_dir(self) -> Path:
        return resolve_cache_dir(self._cache_dir_override)

    @property
    def _store_dir(self) -> Path:
        return self.cache_dir / self._store_dir_name

    @property
    def parquet_path(self) -> Path:
        return self._store_dir / self._parquet_file_name

    @property
    def meta_path(self) -> Path:
        return self._store_dir / self._meta_file_name

    def _resolve_url(self) -> str:
        raise NotImplementedError

    def _normalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return df

    def _validate_downloaded_frame(self, frame: pd.DataFrame, url: str) -> None:
        if self._validate_frame_fn is not None:
            self._validate_frame_fn(frame, url)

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
            "version": self._meta_version,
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
        atomic_write_text(self.meta_path, content)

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
                except ValueError:
                    fetched_at = None
        return is_file_fresh(target, self.ttl_hours, fetched_at=fetched_at)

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
                f"Failed to download {self._resource_label} parquet from {url!r}: {exc}"
            ) from exc

        status_code = getattr(response, "status_code", 200)
        if status_code >= 400:
            raise DataNotAvailableError(
                f"HTTP {status_code} downloading {self._resource_label} parquet from {url!r}"
            )

        content = getattr(response, "content", b"")
        if not content:
            raise DataNotAvailableError(
                f"Empty response downloading {self._resource_label} parquet from {url!r}"
            )

        try:
            frame = self._normalize_frame(pd.read_parquet(BytesIO(content)))
        except Exception as exc:
            raise DataNotAvailableError(
                f"Invalid {self._resource_label} parquet from {url!r}: {exc}"
            ) from exc

        self._validate_downloaded_frame(frame, url)

        if write_cache:
            atomic_write_bytes(self.parquet_path, content)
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
        url = self._resolve_url()
        local_path = resolve_local_path(url)
        if local_path is not None:
            if not local_path.is_file():
                raise DataNotAvailableError(
                    f"Local {self._resource_label} parquet not found: {local_path}"
                )
            return self._normalize_frame(pd.read_parquet(local_path))

        cached = self.parquet_path
        if offline:
            if cached.is_file():
                source = (self._load_meta() or {}).get("url")
                if isinstance(source, str) and source.strip() and source != url:
                    raise DataNotAvailableError(
                        f"The saved {self._resource_label} came from a different source. "
                        f"Use the original {self._source_noun} URL or download the selected "
                        f"{self._source_noun} online first."
                    )
                return self._normalize_frame(pd.read_parquet(cached))
            raise DataNotAvailableError(
                f"No cached {self._resource_label} parquet available at {cached} while offline=True."
            )

        if not cache:
            return self._download(url, write_cache=False, proxies=proxies, session=session)

        if not refresh and self._is_cache_fresh(url):
            return self._normalize_frame(pd.read_parquet(cached))

        return self._download(url, write_cache=True, proxies=proxies, session=session)
