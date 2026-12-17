from __future__ import annotations

import json
import os
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse, urlsplit
from urllib.request import url2pathname

import pandas as pd
import requests

from ..config import get_config, resolve_cache_dir
from ..exceptions import DataNotAvailableError
from .tls import mount_wris_tls, resolve_verify_ssl

_WRIS_HOST: str = "indiawris.gov.in"
_DOWNLOAD_LOCKS_GUARD = threading.Lock()
_DOWNLOAD_LOCKS: dict[Path, threading.Lock] = {}


def _path_lock(path: Path) -> threading.Lock:
    key = path.resolve()
    with _DOWNLOAD_LOCKS_GUARD:
        lock = _DOWNLOAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _DOWNLOAD_LOCKS[key] = lock
        return lock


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
    atomic_write_bytes(path, text.encode("utf-8"))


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


class FileMemoCache:
    def __init__(self, maxsize: int = 8) -> None:
        self._maxsize: int = max(1, int(maxsize))
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, int, int], Any] = {}

    @staticmethod
    def key_for(path: Path) -> tuple[str, int, int]:
        resolved = path.resolve()
        st = resolved.stat()
        return (str(resolved), st.st_mtime_ns, st.st_size)

    def get(self, key: tuple[str, int, int]) -> Any:
        with self._lock:
            return self._entries.get(key)

    def set(self, key: tuple[str, int, int], value: Any) -> None:
        with self._lock:
            if key in self._entries:
                del self._entries[key]
            elif len(self._entries) >= self._maxsize:
                oldest = next(iter(self._entries))
                del self._entries[oldest]
            self._entries[key] = value

    def read(
        self,
        path: Path,
        loader: Callable[[Path], Any],
        *,
        use_memo: bool,
        update_memo: bool,
    ) -> Any:
        resolved = path.resolve()
        key = self.key_for(resolved)
        if use_memo:
            cached = self.get(key)
            if cached is not None:
                return cached
        value = loader(resolved)
        if update_memo:
            self.set(key, value)
        return value


def _fetch_remote_bytes(
    url: str,
    *,
    timeout: float,
    proxies: dict[str, str] | None,
    session: Any | None,
    resource_label: str,
    format_label: str,
) -> tuple[bytes, Any]:
    cfg = get_config()
    verify = resolve_verify_ssl(cfg.verify_ssl, session=session)
    request_kwargs: dict[str, Any] = {"timeout": timeout, "verify": verify}
    if proxies is not None:
        request_kwargs["proxies"] = proxies

    try:
        if session is not None:
            response = session.get(url, **request_kwargs)
        else:
            parsed = urlsplit(url)
            if parsed.scheme.lower() == "https" and parsed.hostname == _WRIS_HOST:
                with requests.Session() as tls_session:
                    mount_wris_tls(tls_session, url)
                    response = tls_session.get(url, **request_kwargs)
            else:
                response = requests.get(url, **request_kwargs)
    except requests.RequestException as exc:
        raise DataNotAvailableError(
            f"Failed to download {resource_label} {format_label} from {url!r}: {exc}"
        ) from exc

    status_code = getattr(response, "status_code", 200)
    if status_code >= 400:
        raise DataNotAvailableError(
            f"HTTP {status_code} downloading {resource_label} {format_label} from {url!r}"
        )

    content = getattr(response, "content", b"")
    if not content:
        raise DataNotAvailableError(
            f"Empty response downloading {resource_label} {format_label} from {url!r}"
        )
    return content, response


class _RemoteFileStore:
    _store_dir_name: str = ""
    _file_name: str = ""
    _meta_file_name: str = "meta.json"
    _meta_version: int = 1
    _resource_label: str = "remote"
    _source_noun: str = "source"
    _format_label: str = "file"

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        ttl_hours: float = 24.0,
        timeout: float | None = None,
        memo: FileMemoCache | None = None,
    ) -> None:
        if float(ttl_hours) < 0.0:
            raise ValueError("ttl_hours must be non-negative")
        self._cache_dir_override: str | Path | None = cache_dir
        self.ttl_hours: float = float(ttl_hours)
        self._timeout_override: float | None = (
            float(timeout) if timeout is not None else None
        )
        self._memo: FileMemoCache | None = memo

    @property
    def cache_dir(self) -> Path:
        return resolve_cache_dir(self._cache_dir_override)

    @property
    def _store_dir(self) -> Path:
        return self.cache_dir / self._store_dir_name

    @property
    def file_path(self) -> Path:
        return self._store_dir / self._file_name

    @property
    def meta_path(self) -> Path:
        return self._store_dir / self._meta_file_name

    def _resolve_url(self) -> str:
        raise NotImplementedError

    def _parse_bytes(self, content: bytes, url: str) -> Any:
        raise NotImplementedError

    def _read_file(self, path: Path) -> Any:
        raise NotImplementedError

    def _validate_downloaded(self, value: Any, url: str) -> None:
        return None

    def _read_local(self, path: Path, *, use_memo: bool, update_memo: bool) -> Any:
        if self._memo is None:
            return self._read_file(path)
        return self._memo.read(
            path,
            self._read_file,
            use_memo=use_memo,
            update_memo=update_memo,
        )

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
        target = self.file_path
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
    ) -> Any:
        cfg = get_config()
        timeout = (
            self._timeout_override
            if self._timeout_override is not None
            else cfg.timeout
        )
        content, response = _fetch_remote_bytes(
            url,
            timeout=timeout,
            proxies=proxies,
            session=session,
            resource_label=self._resource_label,
            format_label=self._format_label,
        )
        value = self._parse_bytes(content, url)
        self._validate_downloaded(value, url)
        if write_cache:
            atomic_write_bytes(self.file_path, content)
            self._save_meta(url, len(content), response)
            if self._memo is not None and self.file_path.is_file():
                self._memo.set(self._memo.key_for(self.file_path), value)
        return value

    def load(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> Any:
        validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
        url = self._resolve_url()
        local_path = resolve_local_path(url)
        if local_path is not None:
            if not local_path.is_file():
                raise DataNotAvailableError(
                    f"Local {self._resource_label} {self._format_label} not found: {local_path}"
                )
            return self._read_local(
                local_path,
                use_memo=cache and not refresh,
                update_memo=cache,
            )

        cached = self.file_path
        if offline:
            if cached.is_file():
                source = (self._load_meta() or {}).get("url")
                if isinstance(source, str) and source.strip() and source != url:
                    raise DataNotAvailableError(
                        f"The saved {self._resource_label} came from a different source. "
                        f"Use the original {self._source_noun} URL or download the selected "
                        f"{self._source_noun} online first."
                    )
                return self._read_local(cached, use_memo=True, update_memo=True)
            raise DataNotAvailableError(
                f"No cached {self._resource_label} {self._format_label} available at {cached} while offline=True."
            )

        if not cache:
            return self._download(url, write_cache=False, proxies=proxies, session=session)

        with _path_lock(cached):
            if not refresh and self._is_cache_fresh(url):
                try:
                    return self._read_local(cached, use_memo=True, update_memo=True)
                except (DataNotAvailableError, OSError):
                    pass
            return self._download(url, write_cache=True, proxies=proxies, session=session)


class RemoteParquetStore(_RemoteFileStore):
    _parquet_file_name: str = ""
    _format_label: str = "parquet"

    @property
    def file_path(self) -> Path:
        return self._store_dir / (self._parquet_file_name or self._file_name)

    @property
    def parquet_path(self) -> Path:
        return self.file_path

    def _normalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return df

    def _validate_downloaded_frame(self, frame: pd.DataFrame, url: str) -> None:
        return None

    def _parse_bytes(self, content: bytes, url: str) -> pd.DataFrame:
        try:
            return self._normalize_frame(pd.read_parquet(BytesIO(content)))
        except DataNotAvailableError:
            raise
        except Exception as exc:
            raise DataNotAvailableError(
                f"Invalid {self._resource_label} parquet from {url!r}: {exc}"
            ) from exc

    def _read_file(self, path: Path) -> pd.DataFrame:
        try:
            return self._normalize_frame(pd.read_parquet(path))
        except DataNotAvailableError:
            raise
        except Exception as exc:
            raise DataNotAvailableError(
                f"Invalid {self._resource_label} parquet at {path}: {exc}"
            ) from exc

    def _validate_downloaded(self, value: Any, url: str) -> None:
        self._validate_downloaded_frame(value, url)


class RemoteJsonStore(_RemoteFileStore):
    _json_file_name: str = ""
    _format_label: str = "JSON"

    @property
    def file_path(self) -> Path:
        return self._store_dir / (self._json_file_name or self._file_name)

    @property
    def json_path(self) -> Path:
        return self.file_path

    def _normalize_payload(self, payload: Any) -> Any:
        return payload

    def _parse_bytes(self, content: bytes, url: str) -> Any:
        try:
            return self._normalize_payload(json.loads(content.decode("utf-8")))
        except DataNotAvailableError:
            raise
        except Exception as exc:
            raise DataNotAvailableError(
                f"Invalid {self._resource_label} JSON from {url!r}: {exc}"
            ) from exc

    def _read_file(self, path: Path) -> Any:
        try:
            return self._normalize_payload(json.loads(path.read_text(encoding="utf-8")))
        except DataNotAvailableError:
            raise
        except Exception as exc:
            raise DataNotAvailableError(
                f"Invalid {self._resource_label} JSON at {path}: {exc}"
            ) from exc
