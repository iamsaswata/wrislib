from __future__ import annotations

import math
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
    discharge_catalog_url: str | None = None
    swq_data_url: str | None = None
    swq_catalog_url: str | None = None
    swq_parameters_url: str | None = None
    gwq_data_url: str | None = None
    gwq_catalog_url: str | None = None
    gwq_parameters_url: str | None = None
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


def _validate_base_url(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("base_url must be a non-empty string")
    cleaned = value.strip().rstrip("/")
    if not cleaned:
        raise ValueError("base_url must be a non-empty string")
    return cleaned


def _validate_cache_dir(value: Any) -> Path | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("cache_dir cannot be empty")
        return Path(cleaned).expanduser()
    if isinstance(value, Path):
        if not str(value).strip():
            raise ValueError("cache_dir cannot be empty")
        return value.expanduser()
    raise TypeError(f"cache_dir must be a str, Path, or None, got {type(value).__name__}")


def _validate_positive_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise TypeError(f"{name} must be a number, not bool")
    val = float(value)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f"{name} must be a finite positive number")
    return val


def _validate_non_negative_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise TypeError(f"{name} must be a number, not bool")
    val = float(value)
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f"{name} must be a finite non-negative number")
    return val


def _validate_non_negative_int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise TypeError(f"{name} must be an int, not bool")
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError(f"{name} must be a non-negative integer")
        val = int(value)
    elif isinstance(value, int):
        val = value
    else:
        try:
            val = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be a non-negative integer") from exc
    if val < 0:
        raise ValueError(f"{name} must be non-negative")
    return val


def configure(
    *,
    base_url: Any = _UNSET,
    proxy: Any = _UNSET,
    cache_dir: Any = _UNSET,
    bulletin_url: Any = _UNSET,
    catalog_url: Any = _UNSET,
    discharge_catalog_url: Any = _UNSET,
    swq_data_url: Any = _UNSET,
    swq_catalog_url: Any = _UNSET,
    swq_parameters_url: Any = _UNSET,
    gwq_data_url: Any = _UNSET,
    gwq_catalog_url: Any = _UNSET,
    gwq_parameters_url: Any = _UNSET,
    boundary_version: Any = _UNSET,
    boundary_url: Any = _UNSET,
    timeout: Any = _UNSET,
    verify_ssl: Any = _UNSET,
    rate_limit: Any = _UNSET,
    max_retries: Any = _UNSET,
    max_workers: Any = _UNSET,
    progress: Any = _UNSET,
) -> WrisConfig:
    global _BOUNDARY_VERSION_CONFIGURED
    new_base_url = _validate_base_url(base_url) if base_url is not _UNSET else _UNSET
    new_proxy = _clean_optional_str(proxy) if proxy is not _UNSET else _UNSET
    new_cache_dir = _validate_cache_dir(cache_dir) if cache_dir is not _UNSET else _UNSET
    new_bulletin_url = _clean_optional_str(bulletin_url) if bulletin_url is not _UNSET else _UNSET
    new_catalog_url = _clean_optional_str(catalog_url) if catalog_url is not _UNSET else _UNSET
    new_discharge_catalog_url = (
        _clean_optional_str(discharge_catalog_url)
        if discharge_catalog_url is not _UNSET
        else _UNSET
    )
    new_swq_data_url = _clean_optional_str(swq_data_url) if swq_data_url is not _UNSET else _UNSET
    new_swq_catalog_url = (
        _clean_optional_str(swq_catalog_url) if swq_catalog_url is not _UNSET else _UNSET
    )
    new_swq_parameters_url = (
        _clean_optional_str(swq_parameters_url)
        if swq_parameters_url is not _UNSET
        else _UNSET
    )
    new_gwq_data_url = _clean_optional_str(gwq_data_url) if gwq_data_url is not _UNSET else _UNSET
    new_gwq_catalog_url = (
        _clean_optional_str(gwq_catalog_url) if gwq_catalog_url is not _UNSET else _UNSET
    )
    new_gwq_parameters_url = (
        _clean_optional_str(gwq_parameters_url)
        if gwq_parameters_url is not _UNSET
        else _UNSET
    )
    if boundary_version is _UNSET:
        new_boundary_version: Any = _UNSET
        new_boundary_configured: Any = _UNSET
    elif boundary_version is None:
        new_boundary_version = DEFAULT_BOUNDARY_VERSION
        new_boundary_configured = False
    else:
        new_boundary_version = validate_boundary_version(boundary_version)
        new_boundary_configured = True
    new_boundary_url = _clean_optional_str(boundary_url) if boundary_url is not _UNSET else _UNSET
    new_timeout = (
        _validate_positive_finite_float(timeout, "timeout")
        if timeout is not _UNSET
        else _UNSET
    )
    new_verify_ssl = _tls_setting(verify_ssl) if verify_ssl is not _UNSET else _UNSET
    new_rate_limit = (
        _validate_non_negative_finite_float(rate_limit, "rate_limit")
        if rate_limit is not _UNSET
        else _UNSET
    )
    new_max_retries = (
        _validate_non_negative_int(max_retries, "max_retries")
        if max_retries is not _UNSET
        else _UNSET
    )
    new_max_workers = validate_max_workers(max_workers) if max_workers is not _UNSET else _UNSET
    new_progress = bool(progress) if progress is not _UNSET else _UNSET

    if new_base_url is not _UNSET:
        _CONFIG.base_url = new_base_url
    if new_proxy is not _UNSET:
        _CONFIG.proxy = new_proxy
    if new_cache_dir is not _UNSET:
        _CONFIG.cache_dir = new_cache_dir
    if new_bulletin_url is not _UNSET:
        _CONFIG.bulletin_url = new_bulletin_url
    if new_catalog_url is not _UNSET:
        _CONFIG.catalog_url = new_catalog_url
    if new_discharge_catalog_url is not _UNSET:
        _CONFIG.discharge_catalog_url = new_discharge_catalog_url
    if new_swq_data_url is not _UNSET:
        _CONFIG.swq_data_url = new_swq_data_url
    if new_swq_catalog_url is not _UNSET:
        _CONFIG.swq_catalog_url = new_swq_catalog_url
    if new_swq_parameters_url is not _UNSET:
        _CONFIG.swq_parameters_url = new_swq_parameters_url
    if new_gwq_data_url is not _UNSET:
        _CONFIG.gwq_data_url = new_gwq_data_url
    if new_gwq_catalog_url is not _UNSET:
        _CONFIG.gwq_catalog_url = new_gwq_catalog_url
    if new_gwq_parameters_url is not _UNSET:
        _CONFIG.gwq_parameters_url = new_gwq_parameters_url
    if new_boundary_version is not _UNSET:
        _CONFIG.boundary_version = new_boundary_version
        _BOUNDARY_VERSION_CONFIGURED = new_boundary_configured
    if new_boundary_url is not _UNSET:
        _CONFIG.boundary_url = new_boundary_url
    if new_timeout is not _UNSET:
        _CONFIG.timeout = new_timeout
    if new_verify_ssl is not _UNSET:
        _CONFIG.verify_ssl = new_verify_ssl
    if new_rate_limit is not _UNSET:
        _CONFIG.rate_limit = new_rate_limit
    if new_max_retries is not _UNSET:
        _CONFIG.max_retries = new_max_retries
    if new_max_workers is not _UNSET:
        _CONFIG.max_workers = new_max_workers
    if new_progress is not _UNSET:
        _CONFIG.progress = new_progress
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
        validated = _validate_cache_dir(override)
        assert validated is not None
        return validated
    if _CONFIG.cache_dir is not None:
        return Path(_CONFIG.cache_dir).expanduser()
    env_cache = _clean_optional_str(os.environ.get("WRIS_CACHE_DIR"))
    if env_cache:
        return Path(env_cache).expanduser()
    return _default_cache_dir()


def resolve_bulletin_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(override, _CONFIG.bulletin_url, "WRIS_BULLETIN_URL")


def resolve_catalog_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(override, _CONFIG.catalog_url, "WRIS_CATALOG_URL")


def resolve_discharge_catalog_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(
        override,
        _CONFIG.discharge_catalog_url,
        "WRIS_DISCHARGE_CATALOG_URL",
    )


def resolve_swq_data_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(
        override,
        _CONFIG.swq_data_url,
        "WRIS_SWQ_DATA_URL",
    )


def resolve_swq_catalog_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(
        override,
        _CONFIG.swq_catalog_url,
        "WRIS_SWQ_CATALOG_URL",
    )


def resolve_swq_parameters_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(
        override,
        _CONFIG.swq_parameters_url,
        "WRIS_SWQ_PARAMETERS_URL",
    )


def resolve_gwq_data_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(
        override,
        _CONFIG.gwq_data_url,
        "WRIS_GWQ_DATA_URL",
    )


def resolve_gwq_catalog_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(
        override,
        _CONFIG.gwq_catalog_url,
        "WRIS_GWQ_CATALOG_URL",
    )


def resolve_gwq_parameters_url(override: str | Path | None = None) -> str | None:
    return _resolve_optional_str(
        override,
        _CONFIG.gwq_parameters_url,
        "WRIS_GWQ_PARAMETERS_URL",
    )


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
