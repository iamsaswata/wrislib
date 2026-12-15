from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from ..config import DEFAULT_DATA_RELEASE_BASE_URL, resolve_bulletin_url
from ..core.store import RemoteParquetStore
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


class BulletinStore(RemoteParquetStore):
    _store_dir_name = _BULLETIN_DIR_NAME
    _parquet_file_name = _BULLETIN_FILE_NAME
    _meta_file_name = _MANIFEST_FILE_NAME
    _meta_version = _MANIFEST_VERSION
    _resource_label = "CWC weekly bulletin"
    _source_noun = "bulletin"

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        bulletin_url: str | Path | None = None,
        ttl_hours: float = 24.0,
        timeout: float | None = None,
    ) -> None:
        super().__init__(
            cache_dir=cache_dir,
            ttl_hours=ttl_hours,
            timeout=timeout,
        )
        self._bulletin_url_override: str | Path | None = bulletin_url

    @property
    def bulletin_url(self) -> str:
        resolved = resolve_bulletin_url(self._bulletin_url_override)
        return resolved if resolved is not None else DEFAULT_BULLETIN_URL

    @property
    def _bulletins_dir(self) -> Path:
        return self._store_dir

    @property
    def manifest_path(self) -> Path:
        return self.meta_path

    def _resolve_url(self) -> str:
        return self.bulletin_url

    def _load_manifest(self) -> dict[str, Any] | None:
        return self._load_meta()

    def _save_manifest(self, url: str, size_bytes: int, response: Any) -> None:
        self._save_meta(url, size_bytes, response)

    def _validate_downloaded_frame(self, frame: pd.DataFrame, url: str) -> None:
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
