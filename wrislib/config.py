from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_UNSET: Any = object()
DEFAULT_DATA_RELEASE_BASE_URL: str = (
    "https://github.com/iamsaswata/wrislib/releases/download/data-latest"
)


def _default_cache_dir() -> Path:
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        return base / "wrislib" / "Cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "wrislib"
    xdg_cache = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg_cache) if xdg_cache else Path.home() / ".cache"
    return base / "wrislib"


@dataclass
class WrisConfig:
    base_url: str = "https://indiawris.gov.in"
    proxy: str | None = None
    cache_dir: Path | None = None
    bulletin_url: str | None = None
    catalog_url: str | None = None
    timeout: float = 45.0
    verify_ssl: bool | str | Path = True
    rate_limit: float = 10.0
    max_retries: int = 3
    max_workers: int = 4
    progress: bool = True


_CONFIG: WrisConfig = WrisConfig()


def get_config() -> WrisConfig:
    return _CONFIG


def _tls_setting(value: Any) -> bool | str:
    if isinstance(value, bool):
        return value
    if isinstance(value, (str, Path)) and str(value).strip():
        return str(value)
    raise ValueError("verify_ssl must be a boolean or a path to a CA bundle")


def configure(
    *,
    base_url: Any = _UNSET,
    proxy: Any = _UNSET,
    cache_dir: Any = _UNSET,
    bulletin_url: Any = _UNSET,
    catalog_url: Any = _UNSET,
    timeout: Any = _UNSET,
    verify_ssl: Any = _UNSET,
    rate_limit: Any = _UNSET,
    max_retries: Any = _UNSET,
    max_workers: Any = _UNSET,
    progress: Any = _UNSET,
) -> WrisConfig:
    if base_url is not _UNSET:
        _CONFIG.base_url = str(base_url).rstrip("/")
    if proxy is not _UNSET:
        if proxy is None:
            _CONFIG.proxy = None
        else:
            cleaned = str(proxy).strip()
            _CONFIG.proxy = cleaned or None
    if cache_dir is not _UNSET:
        _CONFIG.cache_dir = None if cache_dir is None else Path(cache_dir).expanduser()
    if bulletin_url is not _UNSET:
        if bulletin_url is None:
            _CONFIG.bulletin_url = None
        else:
            cleaned = str(bulletin_url).strip()
            _CONFIG.bulletin_url = cleaned or None
    if catalog_url is not _UNSET:
        if catalog_url is None:
            _CONFIG.catalog_url = None
        else:
            cleaned = str(catalog_url).strip()
            _CONFIG.catalog_url = cleaned or None
    if timeout is not _UNSET:
        timeout_val = float(timeout)
        if timeout_val <= 0:
            raise ValueError("timeout must be positive")
        _CONFIG.timeout = timeout_val
    if verify_ssl is not _UNSET:
        _CONFIG.verify_ssl = _tls_setting(verify_ssl)
    if rate_limit is not _UNSET:
        rate_val = float(rate_limit)
        if rate_val < 0:
            raise ValueError("rate_limit must be non-negative")
        _CONFIG.rate_limit = rate_val
    if max_retries is not _UNSET:
        retries_val = int(max_retries)
        if retries_val < 0:
            raise ValueError("max_retries must be non-negative")
        _CONFIG.max_retries = retries_val
    if max_workers is not _UNSET:
        workers_val = int(max_workers)
        if workers_val < 1:
            raise ValueError("max_workers must be at least 1")
        _CONFIG.max_workers = workers_val
    if progress is not _UNSET:
        _CONFIG.progress = bool(progress)
    return _CONFIG


def reset_config() -> WrisConfig:
    global _CONFIG
    _CONFIG = WrisConfig()
    return _CONFIG


def resolve_proxy(override: str | None = None) -> str | None:
    if override is not None:
        cleaned = override.strip()
        return cleaned or None
    if _CONFIG.proxy is not None:
        return _CONFIG.proxy
    env_proxy = os.environ.get("WRIS_PROXY")
    if env_proxy is not None:
        cleaned = env_proxy.strip()
        return cleaned or None
    return None


def resolve_cache_dir(override: str | Path | None = None) -> Path:
    if override is not None:
        return Path(override).expanduser()
    if _CONFIG.cache_dir is not None:
        return Path(_CONFIG.cache_dir).expanduser()
    env_cache = os.environ.get("WRIS_CACHE_DIR")
    if env_cache:
        return Path(env_cache).expanduser()
    return _default_cache_dir()


def resolve_bulletin_url(override: str | Path | None = None) -> str | None:
    if override is not None:
        cleaned = str(override).strip()
        return cleaned or None
    if _CONFIG.bulletin_url is not None:
        return _CONFIG.bulletin_url
    env_val = os.environ.get("WRIS_BULLETIN_URL")
    if env_val is not None:
        cleaned = env_val.strip()
        return cleaned or None
    return None


def resolve_catalog_url(override: str | Path | None = None) -> str | None:
    if override is not None:
        cleaned = str(override).strip()
        return cleaned or None
    if _CONFIG.catalog_url is not None:
        return _CONFIG.catalog_url
    env_val = os.environ.get("WRIS_CATALOG_URL")
    if env_val is not None:
        cleaned = env_val.strip()
        return cleaned or None
    return None
