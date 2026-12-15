from __future__ import annotations

import json
import os
import uuid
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
    resolve_bulletin_url,
    resolve_cache_dir,
)
from ..core.cache import validate_cache_flags
from ..core.tls import resolve_verify_ssl
from ..exceptions import DataNotAvailableError

DEFAULT_BULLETIN_URL: str = (
    f"{DEFAULT_DATA_RELEASE_BASE_URL}/cwc_weekly_bulletins.parquet"
)
_BULLETIN_DIR_NAME: str = "bulletins"
_BULLETIN_FILE_NAME: str = "cwc_weekly_bulletins.parquet"
_MANIFEST_FILE_NAME: str = "manifest.json"
_MANIFEST_VERSION: int = 1
_DATE_COLUMNS: tuple[str, ...] = ("date", "bulletin_date", "latest_date")
_STORAGE_COLUMNS: tuple[str, ...] = ("storage_bcm", "current_storage_bcm", "storage")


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


class BulletinStore:
    def __init__(
        self,
        cache_dir: str | Path | None = None,
        bulletin_url: str | Path | None = None,
        ttl_hours: float = 24.0,
        timeout: float | None = None,
    ) -> None:
        if float(ttl_hours) < 0.0:
            raise ValueError("ttl_hours must be non-negative")
        self._cache_dir_override: str | Path | None = cache_dir
        self._bulletin_url_override: str | Path | None = bulletin_url
        self.ttl_hours: float = float(ttl_hours)
        self._timeout_override: float | None = float(timeout) if timeout is not None else None

    @property
    def cache_dir(self) -> Path:
        return resolve_cache_dir(self._cache_dir_override)

    @property
    def bulletin_url(self) -> str:
        resolved = resolve_bulletin_url(self._bulletin_url_override)
        return resolved if resolved is not None else DEFAULT_BULLETIN_URL

    @property
    def _bulletins_dir(self) -> Path:
        return self.cache_dir / _BULLETIN_DIR_NAME

    @property
    def parquet_path(self) -> Path:
        return self._bulletins_dir / _BULLETIN_FILE_NAME

    @property
    def manifest_path(self) -> Path:
        return self._bulletins_dir / _MANIFEST_FILE_NAME

    def _load_manifest(self) -> dict[str, Any] | None:
        path = self.manifest_path
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    def _save_manifest(self, url: str, size_bytes: int, response: Any) -> None:
        headers = getattr(response, "headers", None) or {}
        manifest: dict[str, Any] = {
            "version": _MANIFEST_VERSION,
            "url": url,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "size_bytes": int(size_bytes),
        }
        etag = headers.get("ETag") or headers.get("etag")
        if etag:
            manifest["etag"] = str(etag)
        last_modified = headers.get("Last-Modified") or headers.get("last-modified")
        if last_modified:
            manifest["last_modified"] = str(last_modified)
        content = json.dumps(manifest, indent=2, sort_keys=True)
        _atomic_write_text(self.manifest_path, content)

    def _is_cache_fresh(self, url: str) -> bool:
        target = self.parquet_path
        if not target.is_file():
            return False
        manifest = self._load_manifest()
        fetched_at: datetime | None = None
        if manifest is not None:
            manifest_url = manifest.get("url")
            if isinstance(manifest_url, str) and manifest_url != url:
                return False
            raw_ts = manifest.get("fetched_at")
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
                f"Failed to download CWC weekly bulletin parquet from {url!r}: {exc}"
            ) from exc

        status_code = getattr(response, "status_code", 200)
        if status_code >= 400:
            raise DataNotAvailableError(
                f"HTTP {status_code} downloading CWC weekly bulletin parquet from {url!r}"
            )

        content = getattr(response, "content", b"")
        if not content:
            raise DataNotAvailableError(
                f"Empty response downloading CWC weekly bulletin parquet from {url!r}"
            )

        try:
            frame = pd.read_parquet(BytesIO(content))
        except Exception as exc:
            raise DataNotAvailableError(
                f"Invalid CWC weekly bulletin parquet from {url!r}: {exc}"
            ) from exc

        if frame.empty:
            raise DataNotAvailableError(
                f"Invalid CWC weekly bulletin parquet from {url!r}: parquet contains no rows."
            )
        has_date = any(col in frame.columns for col in _DATE_COLUMNS)
        has_storage = any(col in frame.columns for col in _STORAGE_COLUMNS)
        if not (has_date and has_storage):
            raise DataNotAvailableError(
                f"Invalid CWC weekly bulletin parquet from {url!r}: "
                "missing required date or storage column."
            )

        if write_cache:
            _atomic_write_bytes(self.parquet_path, content)
            self._save_manifest(url, len(content), response)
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
        url = self.bulletin_url
        local_path = _resolve_local_path(url)
        if local_path is not None:
            if not local_path.is_file():
                raise DataNotAvailableError(
                    f"Local CWC weekly bulletin parquet not found: {local_path}"
                )
            return pd.read_parquet(local_path)

        cached = self.parquet_path
        if offline:
            if cached.is_file():
                source = (self._load_manifest() or {}).get("url")
                if isinstance(source, str) and source.strip() and source != url:
                    raise DataNotAvailableError(
                        "The saved CWC weekly bulletin came from a different source. "
                        "Use the original bulletin URL or download the selected bulletin online first."
                    )
                return pd.read_parquet(cached)
            raise DataNotAvailableError(
                f"No cached CWC weekly bulletin parquet available at {cached} while offline=True."
            )

        if not cache:
            return self._download(url, write_cache=False, proxies=proxies, session=session)

        if not refresh and self._is_cache_fresh(url):
            return pd.read_parquet(cached)

        return self._download(url, write_cache=True, proxies=proxies, session=session)
