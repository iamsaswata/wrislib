from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as pq
import pytest
import requests

import wrislib
from wrislib.core import cache as cache_module
from wrislib.core.cache import (
    IST,
    ChunkCache,
    _WRITTEN_AT_KEY,
    check_observation_loss,
    ist_now,
    ist_today,
    period_end_exclusive_ist,
    utc_now,
    validate_cache_flags,
)
from wrislib.exceptions import DataNotAvailableError
from wrislib.groundwater.catalog import GroundwaterCatalog
from wrislib.reservoir.bulletins import BulletinStore


def _set_clock(monkeypatch: pytest.MonkeyPatch, get_now: Any) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            current = get_now()
            if tz is None:
                return current.replace(tzinfo=None)
            return current.astimezone(tz)

    monkeypatch.setattr(cache_module, "datetime", Clock)


def _parquet_bytes(df: pd.DataFrame) -> bytes:
    buf = BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue()


class _FakeResponse:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code
        self.headers: dict[str, str] = {"ETag": '"test-etag"'}


def test_ist_clock_and_period_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2025, 12, 31, 18, 29, 59, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    assert utc_now() == now
    assert ist_now() == datetime(2025, 12, 31, 23, 59, 59, tzinfo=IST)
    assert ist_today() == date(2025, 12, 31)

    cache = ChunkCache()
    assert cache._is_current_period(2025)
    assert cache._is_current_period("2025-12")
    assert not cache._is_current_period("2025-11")
    assert not cache._is_current_period(2024)

    now = datetime(2025, 12, 31, 18, 30, 0, tzinfo=timezone.utc)
    assert ist_now() == datetime(2026, 1, 1, 0, 0, 0, tzinfo=IST)
    assert ist_today() == date(2026, 1, 1)
    assert not cache._is_current_period(2025)
    assert not cache._is_current_period("2025-12")
    assert cache._is_current_period(2026)
    assert cache._is_current_period("2026-01")

    assert period_end_exclusive_ist("2024") == datetime(2025, 1, 1, 0, 0, tzinfo=IST)
    assert period_end_exclusive_ist(2024) == datetime(2025, 1, 1, 0, 0, tzinfo=IST)
    assert period_end_exclusive_ist("2024-02") == datetime(2024, 3, 1, 0, 0, tzinfo=IST)
    assert period_end_exclusive_ist("2024-12") == datetime(2025, 1, 1, 0, 0, tzinfo=IST)


def test_written_at_three_tier_priority_and_footer_preservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t1 = datetime(2026, 2, 1, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 2, 2, 10, 0, tzinfo=timezone.utc)
    t3 = datetime(2026, 2, 3, 10, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: t1)

    cache = ChunkCache(tmp_path)
    parts = ("station", "S1")
    df = pd.DataFrame({
        "station_code": ["S1"],
        "datetime": [pd.Timestamp("2024-01-01")],
        "depth_m": [4.5],
        "datatype_code": ["GGZ"],
    })
    path = cache.write("groundwater", parts, 2024, df)
    meta = pq.read_metadata(path).metadata or {}
    assert meta[_WRITTEN_AT_KEY] == t1.isoformat().encode("utf-8")

    manifest_path = tmp_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    key = path.relative_to(tmp_path).as_posix()
    manifest["entries"][key]["written_at"] = t2.isoformat()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    os.utime(path, (t3.timestamp(), t3.timestamp()))
    assert cache.written_at("groundwater", parts, 2024) == t1

    table = pq.read_table(path)
    stripped_meta = dict(table.schema.metadata or {})
    stripped_meta.pop(_WRITTEN_AT_KEY, None)
    pq.write_table(table.replace_schema_metadata(stripped_meta), path)
    os.utime(path, (t3.timestamp(), t3.timestamp()))
    assert cache.written_at("groundwater", parts, 2024) == t2

    manifest_path.unlink()
    assert cache.written_at("groundwater", parts, 2024) == t3

    assert cache.written_at("groundwater", parts, 2020) is None

    empty_path = cache.write("reservoir", ("cwc", "tehri"), 2024, pd.DataFrame())
    empty_path.unlink()
    assert cache.written_at("reservoir", ("cwc", "tehri"), 2024) == t1


def test_completion_boundary_freshness_and_incomplete_period(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 12, 31, 18, 29, 59, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache = ChunkCache(tmp_path)
    parts = ("cwc", "tehri")
    df = pd.DataFrame({"date": [pd.Timestamp("2024-06-01")], "storage_bcm": [1.2]})
    path = cache.write("reservoir", parts, 2024, df)
    key = path.relative_to(tmp_path).as_posix()

    assert cache.is_fresh(key, 2024, ttl_hours=24.0)
    assert not cache.is_incomplete_period("reservoir", parts, 2024)

    now = datetime(2024, 12, 31, 18, 30, 0, tzinfo=timezone.utc)
    assert not cache.is_fresh(key, 2024, ttl_hours=24.0)
    assert not cache.has("reservoir", parts, 2024)
    assert cache.has("reservoir", parts, 2024, allow_stale=True)
    assert cache.is_incomplete_period("reservoir", parts, 2024)

    cache.write("reservoir", parts, 2024, df)
    assert cache.is_fresh(key, 2024, ttl_hours=0.0)
    assert not cache.is_incomplete_period("reservoir", parts, 2024)

    now = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)
    assert cache.is_fresh(key, 2024, ttl_hours=0.0)
    assert not cache.is_incomplete_period("reservoir", parts, 2024)


def test_reconciled_period_and_pruning_behavior(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2025, 2, 1, 0, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache = ChunkCache(tmp_path)
    parts = ("cwc", "tehri")
    annual_df = pd.DataFrame({
        "date": [pd.Timestamp("2024-01-10"), pd.Timestamp("2024-02-10")],
        "storage_bcm": [1.0, 2.0],
    })
    cache.write("reservoir", parts, 2024, annual_df)
    assert cache.list_monthly_periods("reservoir", parts, 2024) == []
    assert not cache.has_newer_monthly("reservoir", parts, 2024)

    jan_from_annual = cache.read_reconciled_period("reservoir", parts, "2024-01", "date")
    assert jan_from_annual is not None
    assert list(jan_from_annual["storage_bcm"]) == [1.0]

    now = datetime(2025, 3, 1, 0, 0, tzinfo=timezone.utc)
    newer_jan = pd.DataFrame({
        "date": [pd.Timestamp("2024-01-10"), pd.Timestamp("2024-01-20")],
        "storage_bcm": [1.5, 1.8],
    })
    cache.write("reservoir", parts, "2024-01", newer_jan)
    assert cache.list_monthly_periods("reservoir", parts, 2024) == ["2024-01"]
    assert cache.has_newer_monthly("reservoir", parts, 2024)
    assert cache.has_newer_monthly("reservoir", parts, 2024, months=[1])
    assert not cache.has_newer_monthly("reservoir", parts, 2024, months=[2])

    reconciled_annual = cache.read_reconciled_period("reservoir", parts, 2024, "date")
    assert reconciled_annual is not None
    assert sorted(reconciled_annual["storage_bcm"].tolist()) == [1.5, 1.8, 2.0]

    reconciled_jan = cache.read_reconciled_period("reservoir", parts, "2024-01", "date")
    assert reconciled_jan is not None
    assert sorted(reconciled_jan["storage_bcm"].tolist()) == [1.5, 1.8]

    now = datetime(2025, 4, 1, 0, 0, tzinfo=timezone.utc)
    updated_annual = pd.DataFrame({
        "date": [pd.Timestamp("2024-01-10"), pd.Timestamp("2024-02-10")],
        "storage_bcm": [1.9, 2.1],
    })
    cache.write("reservoir", parts, 2024, updated_annual)
    assert cache.list_monthly_periods("reservoir", parts, 2024) == []
    assert not cache.chunk_path("reservoir", parts, "2024-01").exists()

    reconciled_jan_after = cache.read_reconciled_period("reservoir", parts, "2024-01", "date")
    assert reconciled_jan_after is not None
    assert reconciled_jan_after["storage_bcm"].tolist() == [1.9]
    assert cache.read_reconciled_period("reservoir", parts, 2020, "date") is None


def test_empty_overwrite_blocked_for_nonempty_chunks(tmp_path: Path) -> None:
    cache = ChunkCache(tmp_path)
    res_parts = ("cwc", "almatti")
    res_df = pd.DataFrame({"date": [pd.Timestamp("2024-05-01")], "storage_bcm": [2.5]})
    cache.write("reservoir", res_parts, "2024-05", res_df)
    with pytest.raises(DataNotAvailableError, match="original cache is unchanged"):
        cache.write("reservoir", res_parts, "2024-05", pd.DataFrame())
    with pytest.raises(DataNotAvailableError, match="original cache is unchanged"):
        cache.write("reservoir", res_parts, 2024, pd.DataFrame())
    assert len(cache.read("reservoir", res_parts, "2024-05")) == 1


def test_check_observation_loss_normalizes_dates_and_preserves_whitespace() -> None:
    prev = pd.DataFrame({
        "ffs_station_code": ["005-DDASL\t", "005-DDASL\t"],
        "datetime": pd.Series(
            [pd.Timestamp("2024-01-01 06:00:00"), pd.Timestamp("2024-01-02 06:00:00")],
            dtype="datetime64[us]",
        ),
        "datatype_code": ["HHS", "FIN"],
    })
    new = pd.DataFrame({
        "ffs_station_code": ["005-DDASL\t", "005-DDASL\t"],
        "datetime": [datetime(2024, 1, 2, 6, 0, 0), "2024-01-03T06:00:00"],
        "datatype_code": ["FIN", "HHS"],
    })
    missing, added = check_observation_loss(
        prev, new, ["ffs_station_code", "datetime", "datatype_code"]
    )
    assert (missing, added) == (1, 1)
    assert check_observation_loss(None, new, ["ffs_station_code", "datetime", "datatype_code"]) == (
        0,
        2,
    )
    assert check_observation_loss(prev, pd.DataFrame(), ["ffs_station_code", "datetime", "datatype_code"]) == (
        2,
        0,
    )


def test_validate_cache_flags_across_public_apis() -> None:
    validate_cache_flags(cache=True, offline=False, refresh=False)
    validate_cache_flags(cache=True, offline=True, refresh=False)
    validate_cache_flags(cache=True, offline=False, refresh=True)
    validate_cache_flags(cache=False, offline=False, refresh=False)

    invalid_combos = [
        {"cache": True, "offline": True, "refresh": True},
        {"cache": False, "offline": False, "refresh": True},
        {"cache": False, "offline": True, "refresh": False},
    ]
    for combo in invalid_combos:
        with pytest.raises(ValueError):
            validate_cache_flags(**combo)
        with pytest.raises(ValueError):
            wrislib.groundwater("S1", start=2024, end=2024, **combo)
        with pytest.raises(ValueError):
            wrislib.reservoir("Tehri", **combo)
        with pytest.raises(ValueError):
            wrislib.reservoir_operations("Tehri", start="2026-12-01", end="2026-12-02", **combo)
        with pytest.raises(ValueError):
            wrislib.stations("groundwater", **combo)
        with pytest.raises(ValueError):
            wrislib.stations("reservoir", **combo)


def test_groundwater_catalog_and_bulletin_store_cache_false_no_disk_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat_v1 = pd.DataFrame([{
        "station_code": "S1",
        "station_name": "Well 1",
        "agency": "CGWB",
        "latitude": 21.15,
        "longitude": 79.09,
        "mode": "Manual",
        "well_type": "Dug Well",
        "well_depth_m": 25.0,
        "aquifer_type": "Unconfined",
    }])
    cat_v2 = pd.DataFrame([{
        "station_code": "S2",
        "station_name": "Well 2",
        "agency": "CGWB",
        "latitude": 21.25,
        "longitude": 79.19,
        "mode": "Telemetric",
        "well_type": "Piezometer",
        "well_depth_m": 45.0,
        "aquifer_type": "Confined",
    }])
    cat_payload = [_parquet_bytes(cat_v1)]
    cat_calls: list[str] = []

    def fake_get_cat(url: str, **kwargs: Any) -> _FakeResponse:
        cat_calls.append(url)
        return _FakeResponse(cat_payload[0])

    monkeypatch.setattr(requests, "get", fake_get_cat)
    cat_cache_dir = tmp_path / "cat_cache"
    cat = GroundwaterCatalog(cache_dir=cat_cache_dir, catalog_url="https://example.test/cat.parquet")

    df_mem = cat.load(cache=False)
    assert list(df_mem["station_code"]) == ["S1"]
    assert len(cat_calls) == 1
    assert not cat.parquet_path.exists()
    assert not cat.meta_path.exists()

    df_cached = cat.load(cache=True)
    assert list(df_cached["station_code"]) == ["S1"]
    assert len(cat_calls) == 2
    assert cat.parquet_path.is_file()
    before_bytes = cat.parquet_path.read_bytes()

    cat_payload[0] = _parquet_bytes(cat_v2)
    df_mem_v2 = cat.load(cache=False)
    assert list(df_mem_v2["station_code"]) == ["S2"]
    assert len(cat_calls) == 3
    assert cat.parquet_path.read_bytes() == before_bytes

    df_refreshed = cat.load(cache=True, refresh=True)
    assert list(df_refreshed["station_code"]) == ["S2"]
    assert len(cat_calls) == 4
    assert list(pd.read_parquet(cat.parquet_path)["station_code"]) == ["S2"]

    bul_v1 = pd.DataFrame([{"date": "2026-12-03", "storage_bcm": 1.1}])
    bul_v2 = pd.DataFrame([{"date": "2026-12-10", "storage_bcm": 2.2}])
    bul_payload = [_parquet_bytes(bul_v1)]
    bul_calls: list[str] = []

    def fake_get_bul(url: str, **kwargs: Any) -> _FakeResponse:
        bul_calls.append(url)
        return _FakeResponse(bul_payload[0])

    monkeypatch.setattr(requests, "get", fake_get_bul)
    bul_cache_dir = tmp_path / "bul_cache"
    store = BulletinStore(cache_dir=bul_cache_dir, bulletin_url="https://example.test/bul.parquet")

    b_mem = store.load(cache=False)
    assert list(b_mem["storage_bcm"]) == [1.1]
    assert len(bul_calls) == 1
    assert not store.parquet_path.exists()
    assert not store.manifest_path.exists()

    b_cached = store.load(cache=True)
    assert list(b_cached["storage_bcm"]) == [1.1]
    assert len(bul_calls) == 2
    assert store.parquet_path.is_file()
    bul_before = store.parquet_path.read_bytes()

    bul_payload[0] = _parquet_bytes(bul_v2)
    b_mem_v2 = store.load(cache=False)
    assert list(b_mem_v2["storage_bcm"]) == [2.2]
    assert len(bul_calls) == 3
    assert store.parquet_path.read_bytes() == bul_before

    b_refreshed = store.load(cache=True, refresh=True)
    assert list(b_refreshed["storage_bcm"]) == [2.2]
    assert len(bul_calls) == 4
    assert list(pd.read_parquet(store.parquet_path)["storage_bcm"]) == [2.2]


def test_groundwater_catalog_and_bulletin_store_reject_invalid_cache_flags(
    tmp_path: Path,
) -> None:
    catalog = GroundwaterCatalog(
        cache_dir=tmp_path / "cat",
        catalog_url="https://example.test/cat.parquet",
    )
    bulletins = BulletinStore(
        cache_dir=tmp_path / "bul",
        bulletin_url="https://example.test/bul.parquet",
    )
    invalid_combos = [
        {"cache": False, "refresh": True},
        {"offline": True, "refresh": True},
        {"cache": False, "offline": True},
    ]
    for store in (catalog, bulletins):
        for flags in invalid_combos:
            with pytest.raises(ValueError):
                store.load(**flags)


def test_annual_covers_month_has_for_window_and_is_incomplete_subyear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2024, 7, 31, 14, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache = ChunkCache(tmp_path)
    parts = ("wris_cwc", "D00742")
    df = pd.DataFrame({
        "date": [pd.Timestamp("2024-07-01")],
        "storage_bcm": [1.5],
    })
    cache.write("reservoir", parts, 2024, df)

    now = datetime(2024, 8, 1, 5, 0, tzinfo=timezone.utc)
    assert not cache.annual_covers_month_freshly("reservoir", parts, 2024, 7)
    assert not cache.has_for_window(
        "reservoir",
        parts,
        2024,
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-07-31"),
    )
    assert cache.has_for_window(
        "reservoir",
        parts,
        2024,
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-08-15"),
    )
    assert cache.is_incomplete_period(
        "reservoir",
        parts,
        2024,
        window_end=pd.Timestamp("2024-07-31"),
    )
    assert not cache.is_incomplete_period(
        "reservoir",
        parts,
        2024,
        window_end=pd.Timestamp("2024-08-15"),
    )

    now = datetime(2024, 12, 10, 12, 0, tzinfo=timezone.utc)
    cache.write("reservoir", parts, 2024, df)
    now = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc)
    assert not cache.is_incomplete_period(
        "reservoir",
        parts,
        2024,
        window_end=pd.Timestamp("2024-07-31"),
    )
    assert cache.is_incomplete_period(
        "reservoir",
        parts,
        2024,
        window_end=pd.Timestamp("2024-12-31"),
    )


def test_chunk_cache_clear_removes_boundary_and_catalog_json_while_preserving_manifest(
    tmp_path: Path,
) -> None:
    cache = ChunkCache(tmp_path)
    df = pd.DataFrame([{"station_code": "S1", "datetime": pd.Timestamp("2024-01-01"), "depth_m": 5.0}])
    cache.write("groundwater", ("station", "s1"), 2024, df)

    bdy_dir = tmp_path / "boundaries" / "2026"
    bdy_dir.mkdir(parents=True)
    bdy_parquet = bdy_dir / "boundaries_2026_stations.parquet"
    bdy_index = bdy_dir / "boundaries_2026_index.json"
    bdy_meta = bdy_dir / "boundaries_2026_index.meta.json"
    df.to_parquet(bdy_parquet, index=False)
    bdy_index.write_text('{"meta": {}}', encoding="utf-8")
    bdy_meta.write_text('{"fetched_at": "2024-01-01T00:00:00Z"}', encoding="utf-8")

    cat_dir = tmp_path / "catalog"
    cat_dir.mkdir(parents=True)
    cat_parquet = cat_dir / "groundwater_catalog.parquet"
    cat_meta = cat_dir / "groundwater_catalog.meta.json"
    df.to_parquet(cat_parquet, index=False)
    cat_meta.write_text('{"fetched_at": "2024-01-01T00:00:00Z"}', encoding="utf-8")

    removed_bdy = cache.clear("boundaries")
    assert removed_bdy == 3
    assert not bdy_parquet.exists()
    assert not bdy_index.exists()
    assert not bdy_meta.exists()
    assert not (tmp_path / "boundaries").exists()
    assert cat_meta.exists()
    assert (tmp_path / "manifest.json").exists()

    removed_cat = cache.clear("catalog")
    assert removed_cat == 2
    assert not cat_parquet.exists()
    assert not cat_meta.exists()
    assert not (tmp_path / "catalog").exists()
    assert (tmp_path / "manifest.json").exists()

    bdy_dir.mkdir(parents=True)
    bdy_index.write_text('{"meta": {}}', encoding="utf-8")
    bdy_meta.write_text('{"fetched_at": "2024-01-01T00:00:00Z"}', encoding="utf-8")
    cat_dir.mkdir(parents=True)
    cat_meta.write_text('{"fetched_at": "2024-01-01T00:00:00Z"}', encoding="utf-8")

    removed_all = cache.clear()
    assert removed_all == 4
    assert not bdy_index.exists()
    assert not bdy_meta.exists()
    assert not cat_meta.exists()
    assert (tmp_path / "manifest.json").exists()


def test_cache_info_and_clear_ignore_unmanaged_user_files_and_dirs(tmp_path: Path) -> None:
    cache = ChunkCache(tmp_path)
    gw_df = pd.DataFrame(
        [{"station_code": "S1", "datetime": pd.Timestamp("2024-01-01"), "depth_m": 5.0}]
    )
    res_df = pd.DataFrame([{"date": pd.Timestamp("2024-01-01"), "storage_bcm": 1.5}])

    cache.write_many(
        "groundwater",
        ("station", "s1"),
        [(2023, pd.DataFrame()), (2024, gw_df)],
        write_empty_files=False,
        prune_months=False,
    )
    cache.write("reservoir", ("cwc", "tehri"), 2024, res_df)

    cat_dir = tmp_path / "catalog"
    cat_dir.mkdir(parents=True)
    gw_df.to_parquet(cat_dir / "groundwater_catalog.parquet", index=False)
    (cat_dir / "groundwater_catalog.meta.json").write_text("{}", encoding="utf-8")
    user_cat_extra = cat_dir / "extra.json"
    user_cat_extra.write_text('{"keep": true}', encoding="utf-8")

    bul_dir = tmp_path / "bulletins"
    bul_dir.mkdir(parents=True)
    res_df.to_parquet(bul_dir / "cwc_weekly_bulletins.parquet", index=False)
    (bul_dir / "manifest.json").write_text("{}", encoding="utf-8")

    bdy_dir = tmp_path / "boundaries" / "2026"
    bdy_dir.mkdir(parents=True)
    gw_df.to_parquet(bdy_dir / "boundaries_2026_stations.parquet", index=False)
    (bdy_dir / "boundaries_2026_stations.meta.json").write_text("{}", encoding="utf-8")
    (bdy_dir / "boundaries_2026_index.json").write_text("{}", encoding="utf-8")
    (bdy_dir / "boundaries_2026_index.meta.json").write_text("{}", encoding="utf-8")

    user_study_area = tmp_path / "boundaries" / "study_area.json"
    user_study_area.write_text('{"type": "FeatureCollection"}', encoding="utf-8")
    user_bdy_custom = bdy_dir / "custom.json"
    user_bdy_custom.write_text('{"custom": 1}', encoding="utf-8")

    exports_dir = tmp_path / "exports"
    exports_dir.mkdir(parents=True)
    user_export = exports_dir / "my_analysis.parquet"
    gw_df.to_parquet(user_export, index=False)
    user_empty_dir = exports_dir / "empty_sub"
    user_empty_dir.mkdir()

    user_gw_notes = tmp_path / "groundwater" / "my_notes.parquet"
    gw_df.to_parquet(user_gw_notes, index=False)

    summary = cache.info()
    assert summary["file_count"] == 10
    assert summary["datasets"] == [
        "boundaries",
        "bulletins",
        "catalog",
        "groundwater",
        "reservoir",
    ]
    assert "exports" not in summary["datasets"]

    assert cache.clear("boundaries") == 4
    assert user_study_area.is_file()
    assert user_bdy_custom.is_file()
    assert not (bdy_dir / "boundaries_2026_stations.parquet").exists()

    assert cache.clear("groundwater") == 1
    assert user_gw_notes.is_file()
    assert not cache.has("groundwater", ("station", "s1"), 2023)
    assert not cache.has("groundwater", ("station", "s1"), 2024)

    assert cache.clear() == 5
    assert cache.info()["file_count"] == 0
    assert cache.info()["datasets"] == []
    assert user_export.is_file()
    assert user_empty_dir.is_dir()
    assert user_study_area.is_file()
    assert user_bdy_custom.is_file()
    assert user_gw_notes.is_file()
    assert user_cat_extra.is_file()
    assert (tmp_path / "manifest.json").is_file()


def test_chunk_cache_batch_and_write_many_manifest_only_empty_semantics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2026, 2, 1, 10, 0, tzinfo=timezone.utc)
    _set_clock(monkeypatch, lambda: now)

    cache = ChunkCache(tmp_path)
    orig_write_text = cache_module._atomic_write_text
    manifest_writes: list[int] = []

    def tracked_write_text(path: Path, content: str) -> None:
        if path.name == "manifest.json":
            manifest_writes.append(len(content.encode("utf-8")))
        orig_write_text(path, content)

    monkeypatch.setattr(cache_module, "_atomic_write_text", tracked_write_text)

    parts = ("station", "s1")
    df_2024 = pd.DataFrame(
        [{"station_code": "S1", "datetime": pd.Timestamp("2024-06-01"), "depth_m": 4.2}]
    )

    with cache.batch():
        with cache.batch():
            cache.write_many(
                "groundwater",
                parts,
                [(2022, pd.DataFrame()), (2023, pd.DataFrame()), (2024, df_2024)],
                write_empty_files=False,
                prune_months=False,
            )
            assert manifest_writes == []
        assert manifest_writes == []
    assert len(manifest_writes) == 1

    assert not cache.chunk_path("groundwater", parts, 2022).exists()
    assert not cache.chunk_path("groundwater", parts, 2023).exists()
    assert cache.chunk_path("groundwater", parts, 2024).is_file()

    assert cache.has("groundwater", parts, 2022)
    assert cache.written_at("groundwater", parts, 2022) == now
    assert not cache.is_incomplete_period("groundwater", parts, 2022)
    read_empty = cache.read("groundwater", parts, 2022)
    assert read_empty is not None and read_empty.empty
    hit, fresh_empty = cache.read_fresh("groundwater", parts, 2022)
    assert hit is True and fresh_empty is not None and fresh_empty.empty

    with pytest.raises(DataNotAvailableError, match="original cache is unchanged"):
        cache.write_many(
            "groundwater",
            parts,
            [(2024, pd.DataFrame())],
            write_empty_files=False,
            prune_months=False,
        )
    preserved = cache.read("groundwater", parts, 2024)
    assert preserved is not None and len(preserved) == 1

    assert cache.delete_period("groundwater", parts, 2022) is True
    assert not cache.has("groundwater", parts, 2022)
    assert cache.delete_period("groundwater", parts, 2022) is False

    res_empty_path = cache.write("reservoir", ("cwc", "tehri"), 2021, pd.DataFrame())
    assert res_empty_path.is_file()


def test_chunk_cache_shared_lock_delta_batch_and_concurrent_clear(tmp_path: Path) -> None:
    cache_a = ChunkCache(tmp_path)
    cache_b = ChunkCache(tmp_path)
    assert cache_a._lock is cache_b._lock

    df_gw = pd.DataFrame([{"station_code": "S1", "datetime": pd.Timestamp("2024-01-01"), "depth_m": 4.0}])
    df_res = pd.DataFrame([{"date": pd.Timestamp("2024-01-01"), "storage_bcm": 2.0}])
    cache_a.write("reservoir", ("cwc", "tehri"), 2024, df_res)

    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker_a() -> None:
        try:
            with cache_a.batch():
                cache_a.write("groundwater", ("station", "s1"), 2024, df_gw)
                barrier.wait(timeout=5.0)
        except BaseException as exc:
            errors.append(exc)

    def worker_b() -> None:
        try:
            with cache_b.batch():
                cache_b.write("groundwater", ("station", "s2"), 2024, df_gw)
                barrier.wait(timeout=5.0)
        except BaseException as exc:
            errors.append(exc)

    t1 = threading.Thread(target=worker_a)
    t2 = threading.Thread(target=worker_b)
    t1.start()
    t2.start()
    t1.join(timeout=10.0)
    t2.join(timeout=10.0)
    assert errors == []
    assert cache_a.has("groundwater", ("station", "s1"), 2024)
    assert cache_a.has("groundwater", ("station", "s2"), 2024)

    with cache_a.batch():
        cache_a.write("groundwater", ("station", "s3"), 2024, df_gw)
        assert cache_b.clear("reservoir") == 1

    assert not cache_a.has("reservoir", ("cwc", "tehri"), 2024)
    assert cache_a.has("groundwater", ("station", "s3"), 2024)


def test_chunk_cache_write_many_atomic_no_partial_manifest_leak(tmp_path: Path) -> None:
    cache = ChunkCache(tmp_path)
    parts = ("station", "s_atomic")
    df_2024 = pd.DataFrame([{"station_code": "S1", "datetime": pd.Timestamp("2024-06-01"), "depth_m": 5.0}])
    cache.write("groundwater", parts, 2024, df_2024)
    stale_2023 = cache.write("groundwater", parts, 2023, pd.DataFrame())
    assert stale_2023.is_file()

    with pytest.raises(DataNotAvailableError):
        with cache.batch():
            cache.write_many(
                "groundwater",
                parts,
                [(2022, pd.DataFrame()), (2023, pd.DataFrame()), (2024, pd.DataFrame())],
                write_empty_files=False,
                prune_months=False,
            )

    assert not cache.has("groundwater", parts, 2022)
    assert stale_2023.is_file()
    preserved = cache.read("groundwater", parts, 2024)
    assert preserved is not None and len(preserved) == 1


def test_chunk_cache_corrupt_parquet_treated_as_miss_and_alias_clear(tmp_path: Path) -> None:
    cache = ChunkCache(tmp_path)
    gw_parts = ("station", "s_corrupt")
    ffs_parts = ("ffs", "001_lkdhyd")
    df_gw = pd.DataFrame([{"station_code": "S1", "datetime": pd.Timestamp("2024-06-01"), "depth_m": 3.5}])
    df_ffs = pd.DataFrame([{"ffs_station_code": "001", "datetime": pd.Timestamp("2024-06-01"), "value": 100.0}])

    gw_path = cache.write("groundwater", gw_parts, 2024, df_gw)
    ffs_path = cache.write("reservoir_operations", ffs_parts, 2024, df_ffs)

    for payload in (b"", b"PAR1truncated"):
        gw_path.write_bytes(payload)
        assert cache.written_at("groundwater", gw_parts, 2024) is None
        assert cache.has("groundwater", gw_parts, 2024) is False
        assert cache.has("groundwater", gw_parts, 2024, allow_stale=True) is False
        assert (
            cache.has_for_window(
                "groundwater",
                gw_parts,
                2024,
                pd.Timestamp("2024-01-01"),
                pd.Timestamp("2024-12-31"),
                allow_stale=True,
            )
            is False
        )
        assert cache.read("groundwater", gw_parts, 2024) is None
        assert cache.read_fresh("groundwater", gw_parts, 2024, allow_stale=True) == (False, None)
        assert cache.read_reconciled_period("groundwater", gw_parts, 2024, "datetime") is None

    cache.write("groundwater", gw_parts, 2024, df_gw)
    assert cache.has("groundwater", gw_parts, 2024)
    assert cache.clear("gw") == 1
    assert not gw_path.exists()
    assert ffs_path.is_file()
    assert cache.clear("ffs") == 1
    assert not ffs_path.exists()


def test_remote_file_store_self_heals_corrupt_cached_parquet(tmp_path: Path) -> None:
    good_df = pd.DataFrame(
        [
            {
                "station_code": "ST01",
                "station_name": "Well 1",
                "agency": "CGWB",
                "latitude": 21.1,
                "longitude": 79.1,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 20.0,
                "aquifer_type": "Basalt",
            }
        ]
    )
    payload = _parquet_bytes(good_df)
    downloads = 0

    class _FakeSession:
        def get(self, url: str, **kwargs: Any) -> _FakeResponse:
            nonlocal downloads
            downloads += 1
            return _FakeResponse(payload)

    catalog = GroundwaterCatalog(
        cache_dir=tmp_path,
        catalog_url="https://example.org/groundwater_catalog.parquet",
    )
    first = catalog._load_frame(cache=True, offline=False, refresh=False, session=_FakeSession())
    assert len(first) == 1
    assert downloads == 1

    catalog.file_path.write_bytes(b"corrupt-parquet-bytes")
    with pytest.raises(DataNotAvailableError):
        catalog._load_frame(cache=True, offline=True, refresh=False)

    healed = catalog._load_frame(cache=True, offline=False, refresh=False, session=_FakeSession())
    assert len(healed) == 1
    assert downloads == 2
    assert list(healed["station_code"]) == ["ST01"]
