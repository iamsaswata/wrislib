from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ..config import get_config, resolve_cache_dir
from ..core.store import (
    FileMemoCache,
    RemoteParquetStore,
    _fetch_remote_bytes,
    _path_lock,
    atomic_write_bytes,
    atomic_write_text,
    is_file_fresh,
    resolve_local_path,
    validate_cache_flags,
)
from ..exceptions import DataNotAvailableError
from .constants import (
    DEFAULT_SWQ_CATALOG_URL,
    DEFAULT_SWQ_DATA_URL,
    DEFAULT_SWQ_PARAMETERS_URL,
    SWQ_CATALOG_FILE_NAME,
    SWQ_CATALOG_REQUIRED_COLUMNS,
    SWQ_DATA_FILE_NAME,
    SWQ_METADATA_COLUMNS,
    SWQ_PARAMETERS_FILE_NAME,
    SWQ_PARAMETER_REQUIRED_COLUMNS,
    SWQ_STORE_DIR_NAME,
)

_SWQ_CATALOG_MEMO = FileMemoCache(maxsize=8)
_SWQ_PARAMETERS_MEMO = FileMemoCache(maxsize=8)


def _clean_optional_url(value: str | Path | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def resolve_swq_url(
    override: str | Path | None,
    *,
    config_attr: str | None = None,
    env_var: str,
    default_url: str,
) -> str:
    explicit = _clean_optional_url(override)
    if explicit is not None:
        return explicit
    if config_attr is not None:
        configured = _clean_optional_url(getattr(get_config(), config_attr, None))
        if configured is not None:
            return configured
    from_env = _clean_optional_url(os.environ.get(env_var))
    if from_env is not None:
        return from_env
    return default_url


class SwqCatalogStore(RemoteParquetStore):
    _store_dir_name = SWQ_STORE_DIR_NAME
    _parquet_file_name = SWQ_CATALOG_FILE_NAME
    _meta_file_name = "swq_catalog.meta.json"
    _meta_version = 1
    _resource_label = "SWQ catalog"
    _source_noun = "catalog"

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        catalog_url: str | Path | None = None,
        ttl_hours: float = 168.0,
        timeout: float | None = None,
    ) -> None:
        super().__init__(
            cache_dir=cache_dir,
            ttl_hours=ttl_hours,
            timeout=timeout,
            memo=_SWQ_CATALOG_MEMO,
        )
        self._catalog_url_override: str | Path | None = catalog_url

    @property
    def catalog_url(self) -> str:
        return resolve_swq_url(
            self._catalog_url_override,
            config_attr="swq_catalog_url",
            env_var="WRIS_SWQ_CATALOG_URL",
            default_url=DEFAULT_SWQ_CATALOG_URL,
        )

    def _resolve_url(self) -> str:
        return self.catalog_url

    def _normalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        missing = [col for col in SWQ_CATALOG_REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise DataNotAvailableError(
                f"Invalid SWQ catalog: missing required column(s): {missing}"
            )
        return df

    def _validate_downloaded_frame(self, frame: pd.DataFrame, url: str) -> None:
        codes = frame["station_code"].fillna("").astype(str).str.strip()
        if not (codes != "").any():
            raise DataNotAvailableError(
                f"Invalid SWQ catalog from {url!r}: no row with station_code."
            )

    def load(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        return super().load(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=proxies,
            session=session,
        ).copy()


class SwqParametersStore(RemoteParquetStore):
    _store_dir_name = SWQ_STORE_DIR_NAME
    _parquet_file_name = SWQ_PARAMETERS_FILE_NAME
    _meta_file_name = "swq_parameters.meta.json"
    _meta_version = 1
    _resource_label = "SWQ parameters"
    _source_noun = "parameters"

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        parameters_url: str | Path | None = None,
        ttl_hours: float = 168.0,
        timeout: float | None = None,
    ) -> None:
        super().__init__(
            cache_dir=cache_dir,
            ttl_hours=ttl_hours,
            timeout=timeout,
            memo=_SWQ_PARAMETERS_MEMO,
        )
        self._parameters_url_override: str | Path | None = parameters_url

    @property
    def parameters_url(self) -> str:
        return resolve_swq_url(
            self._parameters_url_override,
            config_attr="swq_parameters_url",
            env_var="WRIS_SWQ_PARAMETERS_URL",
            default_url=DEFAULT_SWQ_PARAMETERS_URL,
        )

    def _resolve_url(self) -> str:
        return self.parameters_url

    def _normalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        missing = [col for col in SWQ_PARAMETER_REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise DataNotAvailableError(
                f"Invalid SWQ parameters table: missing required column(s): {missing}"
            )
        return df

    def _validate_downloaded_frame(self, frame: pd.DataFrame, url: str) -> None:
        names = frame["parameter"].fillna("").astype(str).str.strip()
        if not (names != "").any():
            raise DataNotAvailableError(
                f"Invalid SWQ parameters table from {url!r}: no row with parameter."
            )

    def load(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> pd.DataFrame:
        return super().load(
            cache=cache,
            offline=offline,
            refresh=refresh,
            proxies=proxies,
            session=session,
        ).copy()


class SwqDataStore:
    _store_dir_name: str = SWQ_STORE_DIR_NAME
    _parquet_file_name: str = SWQ_DATA_FILE_NAME
    _meta_file_name: str = "swq_data.meta.json"
    _meta_version: int = 1
    _resource_label: str = "SWQ data"

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        data_url: str | Path | None = None,
        ttl_hours: float = 168.0,
        timeout: float | None = None,
    ) -> None:
        if float(ttl_hours) < 0.0:
            raise ValueError("ttl_hours must be non-negative")
        self._cache_dir_override: str | Path | None = cache_dir
        self._data_url_override: str | Path | None = data_url
        self.ttl_hours: float = float(ttl_hours)
        self._timeout_override: float | None = (
            float(timeout) if timeout is not None else None
        )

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

    @property
    def data_url(self) -> str:
        return resolve_swq_url(
            self._data_url_override,
            config_attr="swq_data_url",
            env_var="WRIS_SWQ_DATA_URL",
            default_url=DEFAULT_SWQ_DATA_URL,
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
        atomic_write_text(self.meta_path, json.dumps(meta, indent=2, sort_keys=True))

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

    def _validate_parquet_schema(self, source: Path | BytesIO, label: str) -> pa.Schema:
        if isinstance(source, BytesIO):
            source.seek(0)
        try:
            schema = pq.ParquetFile(source).schema_arrow
        except Exception as exc:
            raise DataNotAvailableError(
                f"Invalid {self._resource_label} parquet from {label}: {exc}"
            ) from exc
        names = set(schema.names)
        missing = [col for col in SWQ_METADATA_COLUMNS if col not in names]
        if missing:
            raise DataNotAvailableError(
                f"Invalid {self._resource_label} parquet from {label}: "
                f"missing required column(s): {missing}"
            )
        return schema

    def _download(
        self,
        url: str,
        *,
        write_cache: bool,
        proxies: dict[str, str] | None,
        session: Any | None,
    ) -> Path | BytesIO:
        cfg = get_config()
        timeout = (
            self._timeout_override if self._timeout_override is not None else cfg.timeout
        )
        content, response = _fetch_remote_bytes(
            url,
            timeout=timeout,
            proxies=proxies,
            session=session,
            resource_label=self._resource_label,
            format_label="parquet",
        )
        buf = BytesIO(content)
        self._validate_parquet_schema(buf, repr(url))
        if write_cache:
            atomic_write_bytes(self.parquet_path, content)
            self._save_meta(url, len(content), response)
            return self.parquet_path
        buf.seek(0)
        return buf

    def resolve_source(
        self,
        *,
        cache: bool = True,
        offline: bool = False,
        refresh: bool = False,
        proxies: dict[str, str] | None = None,
        session: Any | None = None,
    ) -> Path | BytesIO:
        validate_cache_flags(cache=cache, offline=offline, refresh=refresh)
        url = self.data_url
        local_path = resolve_local_path(url)
        if local_path is not None:
            if not local_path.is_file():
                raise DataNotAvailableError(
                    f"Local {self._resource_label} parquet not found: {local_path}"
                )
            return local_path

        cached = self.parquet_path
        if offline:
            if cached.is_file():
                source_url = (self._load_meta() or {}).get("url")
                if isinstance(source_url, str) and source_url.strip() and source_url != url:
                    raise DataNotAvailableError(
                        "The saved SWQ data came from a different source. "
                        "Use the original data URL or download the selected data online first."
                    )
                return cached
            raise DataNotAvailableError(
                f"No cached {self._resource_label} parquet available at {cached} while offline=True."
            )

        if not cache:
            return self._download(url, write_cache=False, proxies=proxies, session=session)

        with _path_lock(cached):
            if not refresh and self._is_cache_fresh(url):
                try:
                    self._validate_parquet_schema(cached, str(cached))
                    return cached
                except (DataNotAvailableError, OSError):
                    pass
            return self._download(url, write_cache=True, proxies=proxies, session=session)

    def read_arrow_schema(self, source: Path | BytesIO) -> pa.Schema:
        label = str(source) if isinstance(source, Path) else self.data_url
        return self._validate_parquet_schema(source, label)

    def read_schema_columns(self, source: Path | BytesIO) -> list[str]:
        return list(self.read_arrow_schema(source).names)

    def read_projected(
        self,
        source: Path | BytesIO,
        *,
        columns: list[str],
        filters: Any = None,
    ) -> pd.DataFrame:
        if isinstance(source, BytesIO):
            source.seek(0)
        try:
            table = pq.read_table(source, columns=columns, filters=filters)
            return table.to_pandas()
        except DataNotAvailableError:
            raise
        except Exception as exc:
            label = str(source) if isinstance(source, Path) else self.data_url
            raise DataNotAvailableError(
                f"Failed to read {self._resource_label} parquet from {label}: {exc}"
            ) from exc


__all__ = [
    "SwqCatalogStore",
    "SwqDataStore",
    "SwqParametersStore",
    "resolve_swq_url",
]
