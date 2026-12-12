from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from wrislib.core import cache as cache_module
from wrislib.core.cache import ChunkCache
from wrislib.exceptions import DataNotAvailableError

PARTS = ("admin", "Maharashtra", "Nagpur", "CGWB")


@pytest.mark.parametrize("period", [2010, "2024-05"])
@pytest.mark.parametrize("partial", [False, True])
def test_provisional_ttl_uses_footer_without_manifest(tmp_path, monkeypatch, period, partial):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return now

    monkeypatch.setattr(cache_module, "datetime", Clock)
    cache = ChunkCache(tmp_path)
    refreshed = pd.DataFrame({
        "station_code": ["A", "B"],
        "datetime": pd.Timestamp(str(period) + "-01" if isinstance(period, str) else str(period) + "-01-01"),
        "agency": "CGWB",
        "datatype_code": "GGZ",
    })
    frame = refreshed.iloc[:1] if partial else refreshed.iloc[:0]
    cache.write("groundwater", PARTS, period, frame, groundwater_date_split=True, groundwater_provisional=True)
    (tmp_path / "manifest.json").unlink()
    assert cache.groundwater_admin_current(PARTS, period)
    assert cache.groundwater_admin_provisional(PARTS, period)
    now += timedelta(minutes=59, seconds=59)
    assert not cache.groundwater_admin_recheck_due(PARTS, period)
    now += timedelta(seconds=1)
    assert cache.groundwater_admin_recheck_due(PARTS, period)
    assert cache.has("groundwater", PARTS, period, allow_stale=True)
    cache.write("groundwater", PARTS, period, refreshed, groundwater_date_split=True)
    assert not cache.groundwater_admin_provisional(PARTS, period)
    assert not cache.groundwater_admin_recheck_due(PARTS, period)


@pytest.mark.parametrize("split", [True, False])
@pytest.mark.parametrize("manifest_only", [True, False])
def test_unmarked_empty_retry_immediately(tmp_path, split, manifest_only):
    cache = ChunkCache(tmp_path)
    path = cache.write("groundwater", PARTS, 2024, pd.DataFrame(), groundwater_date_split=split)
    if manifest_only:
        path.unlink()
    assert cache.groundwater_admin_provisional(PARTS, 2024)
    assert cache.groundwater_admin_recheck_due(PARTS, 2024)


@pytest.mark.parametrize("previous", ["legacy", "split", "partial"])
@pytest.mark.parametrize("partial", [False, True])
def test_provisional_cannot_replace_nonempty(tmp_path, previous, partial):
    cache = ChunkCache(tmp_path)
    path = cache.write(
        "groundwater", PARTS, 2024, pd.DataFrame({"station_code": ["A"]}),
        groundwater_date_split=previous != "legacy", groundwater_provisional=previous == "partial",
    )
    manifest = tmp_path / "manifest.json"
    before = path.read_bytes(), manifest.read_bytes()
    frame = pd.DataFrame({"station_code": ["A", "B"] if partial else []})
    with pytest.raises(DataNotAvailableError, match="original cache is unchanged"):
        cache.write("groundwater", PARTS, 2024, frame, groundwater_date_split=True, groundwater_provisional=True)
    assert before == (path.read_bytes(), manifest.read_bytes())


def test_missing_station_and_other_dataset_not_provisional(tmp_path):
    cache = ChunkCache(tmp_path)
    station = ("station", "A")
    cache.write("groundwater", station, 2024, pd.DataFrame())
    cache.write("rainfall", PARTS, 2024, pd.DataFrame())
    for parts in (station, PARTS):
        assert not cache.groundwater_admin_provisional(parts, 2024)
        assert not cache.groundwater_admin_recheck_due(parts, 2024)
    with pytest.raises(ValueError):
        cache.write("rainfall", PARTS, 2024, pd.DataFrame(), groundwater_provisional=True)
