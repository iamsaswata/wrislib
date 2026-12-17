from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_UNSET: Any = object()
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
DEFAULT_DATA_RELEASE_BASE_URL: str = (
    "https://github.com/iamsaswata/wrislib/releases/download/data-latest"
)
DEFAULT_BOUNDARY_VERSION: str = "2026"
MAX_WORKERS_LIMIT: int = 32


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
    boundary_version: str = DEFAULT_BOUNDARY_VERSION
    boundary_url: str | None = None
    timeout: float = 45.0
    verify_ssl: bool | str | Path = True
    rate_limit: float = 10.0
    max_retries: int = 3
    max_workers: int = 4
    progress: bool = True


_CONFIG: WrisConfig = WrisConfig()
_BOUNDARY_VERSION_CONFIGURED: bool = False


def get_config() -> WrisConfig:
    return _CONFIG


def validate_max_workers(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"max_workers must be an int, got {type(value).__name__}")
    if value < 1 or value > MAX_WORKERS_LIMIT:
        raise ValueError(
            f"max_workers must be between 1 and {MAX_WORKERS_LIMIT}, got {value}"
        )
    return value


def validate_boundary_version(version: Any) -> str:
    if not isinstance(version, str):
        raise ValueError(
            f"Invalid boundary version {version!r}. Expected a non-empty string."
        )
    cleaned = version.strip()
    if not cleaned or not _VERSION_RE.fullmatch(cleaned):
        raise ValueError(
            f"Invalid boundary version {version!r}. "
            "Use alphanumeric, hyphen, or underscore characters."
        )
    return cleaned


def _clean_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _resolve_optional_str(
    override: Any,
    configured: str | None,
    env_var: str,
) -> str | None:
    if override is not None:
        return _clean_optional_str(override)
    if configured is not None:
        return configured
    return _clean_optional_str(os.environ.get(env_var))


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
    boundary_version: Any = _UNSET,
    boundary_url: Any = _UNSET,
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
        _CONFIG.proxy = _clean_optional_str(proxy)
    if cache_dir is not _UNSET:
        _CONFIG.cache_dir = None if cache_dir is None else Path(cache_dir).expanduser()
    if bulletin_url is not _UNSET:
        _CONFIG.bulletin_url = _clean_optional_str(bulletin_url)
    if catalog_url is not _UNSET:
        _CONFIG.catalog_url = _clean_optional_str(catalog_url)
    if boundary_version is not _UNSET:
        global _BOUNDARY_VERSION_CONFIGURED
        if boundary_version is None:
            _CONFIG.boundary_version = DEFAULT_BOUNDARY_VERSION
            _BOUNDARY_VERSION_CONFIGURED = False
        else:
            _CONFIG.boundary_version = validate_boundary_version(boundary_version)
            _BOUNDARY_VERSION_CONFIGURED = True
    if boundary_url is not _UNSET:
        _CONFIG.boundary_url = _clean_optional_str(boundary_url)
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
        _CONFIG.max_workers = validate_max_workers(max_workers)
    if progress is not _UNSET:
        _CONFIG.progress = bool(progress)
    return _CONFIG


def reset_config() -> WrisConfig:
    global _CONFIG, _BOUNDARY_VERSION_CONFIGURED
    _CONFIG = WrisConfig()
    _BOUNDARY_VERSION_CONFIGURED = False
    return _CONFIG


def resolve_proxy(override: str | None = None) -> str | None:
    return _resolve_optional_str(override, _CONFIG.proxy, "WRIS_PROXY")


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
    return _resolve_optional_str(override, _CONFIG.bulletin_url, "WRIS_BULLETIN_URL")


def resolve_catalog_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(override, _CONFIG.catalog_url, "WRIS_CATALOG_URL")


def resolve_boundary_version(override: str | None = None) -> str:
    if override is not None:
        return validate_boundary_version(override)
    if _BOUNDARY_VERSION_CONFIGURED or _CONFIG.boundary_version != DEFAULT_BOUNDARY_VERSION:
        return validate_boundary_version(_CONFIG.boundary_version)
    env_val = _clean_optional_str(os.environ.get("WRIS_BOUNDARY_VERSION"))
    if env_val is not None:
        return validate_boundary_version(env_val)
    return validate_boundary_version(_CONFIG.boundary_version)


def resolve_boundary_url(override: str | Path | None = None) -> str:
    resolved = _resolve_optional_str(
        override,
        _CONFIG.boundary_url,
        "WRIS_BOUNDARY_URL",
    )
    return resolved if resolved is not None else DEFAULT_DATA_RELEASE_BASE_URL
