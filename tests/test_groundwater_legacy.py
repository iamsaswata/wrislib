import json
import os
import warnings
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import pandas as pd
import pytest

import wrislib
from wrislib.config import get_config
from wrislib.core import cache as cache_module
from wrislib.core.cache import ChunkCache
from wrislib.adapters.groundwater import GroundwaterAdapter
from wrislib.exceptions import ApiError, DataNotAvailableError

PARTS = ("admin", "Maharashtra", "Nagpur", "CGWB")


@pytest.fixture(scope="module")
def base_rows(sample_loader):
    sample = sample_loader("gw_cgwb_json_2024_sample.json")["data"][0]
    return [dict(sample, stationCode=code) for code in ["A", "B", "C"]]


@pytest.fixture
def rows(base_rows):
    return [dict(row) for row in base_rows]


def normalized(rows):
    return GroundwaterAdapter().normalize_records(rows)


def query(root, client, start=2024, end=2024, offline=False):
    return wrislib.groundwater(
        district="Nagpur", start=start, end=end, cache_dir=root,
        progress=False, client=client, offline=offline,
    )


@pytest.mark.parametrize("period,start,end,old_count", [
    (2024, 2024, 2024, 1),
    (2024, "2024-01-01", "2024-01-02", 0),
    ("2024-01", "2024-01-01", "2024-01-02", 0),
])
def test_refresh_once_and_reuse_even_without_manifest(tmp_path, rows, period, start, end, old_count):
    cache = ChunkCache(tmp_path)
    path = cache.write("groundwater", PARTS, period, normalized(rows[:old_count]))
    client = Mock()
    client.post_dataset.return_value = rows
    assert len(query(tmp_path, client, start, end)) == 3
    assert client.post_dataset.call_args.args[1]["enddate"] == ("2024-12-31" if period == 2024 else "2024-01-31")
    manifest = tmp_path / "manifest.json"
    entry = json.loads(manifest.read_text())["entries"][path.relative_to(tmp_path).as_posix()]
    assert entry["pagination"] == "date-split-v1"
    manifest.unlink()
    assert len(query(tmp_path, client, start, end)) == 3
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert len(query(tmp_path, client, start, end, offline=True)) == 3
    client.post_dataset.assert_called_once()


def test_offline_legacy_aggregates_with_manifest_only_empty(tmp_path, rows):
    cache = ChunkCache(tmp_path)
    cache.write("groundwater", PARTS, 2022, pd.DataFrame()).unlink()
    cache.write("groundwater", PARTS, 2023, pd.DataFrame())
    cache.write("groundwater", PARTS, 2024, normalized(rows))
    client = Mock()
    with pytest.warns(UserWarning, match="Older downloads.*offline=False") as caught:
        result = query(tmp_path, client, 2022, 2024, offline=True)
    assert len(caught) == 1 and len(result) == 3
    assert "2022" in str(caught[0].message) and "2024" in str(caught[0].message)
    with pytest.warns(UserWarning, match="missing groundwater readings for Nagpur/CGWB 2024") as single:
        query(tmp_path, client, 2024, 2024, offline=True)
    assert "1 downloads" not in str(single[0].message)
    client.post_dataset.assert_not_called()


@pytest.mark.parametrize("failure", ["empty", "omitted", "request", "manifest", "replace"])
def test_failure_keeps_old_file_and_manifest(tmp_path, rows, failure, monkeypatch):
    cache = ChunkCache(tmp_path)
    path = cache.write("groundwater", PARTS, 2024, normalized(rows[:2]))
    manifest = tmp_path / "manifest.json"
    before = path.read_bytes(), manifest.read_bytes()
    client = Mock()
    client.post_dataset.return_value = rows
    expected = DataNotAvailableError
    if failure == "request":
        client.post_dataset.side_effect = ApiError("simulated failure")
        expected = ApiError
    elif failure == "manifest":
        monkeypatch.setattr(ChunkCache, "_save_manifest", Mock(side_effect=OSError("write failed")))
        expected = OSError
    elif failure == "replace":
        replace = os.replace

        def fail(src, dst):
            if dst == path:
                raise OSError("replace failed")
            return replace(src, dst)

        monkeypatch.setattr(os, "replace", fail)
        expected = OSError
    else:
        client.post_dataset.return_value = [] if failure == "empty" else rows[1:]
    with pytest.raises(expected) as caught:
        query(tmp_path, client)
    if expected is DataNotAvailableError:
        assert "cache=False" in str(caught.value) and "cache_dir" in str(caught.value)
    assert before == (path.read_bytes(), manifest.read_bytes())
    assert not list(tmp_path.rglob("*.tmp"))


def test_current_version_allows_revisions_and_keeps_empty_result(tmp_path, rows, monkeypatch):
    cache = ChunkCache(tmp_path)
    client = Mock()
    client.post_dataset.return_value = []
    assert query(tmp_path, client).empty
    assert query(tmp_path, client).empty
    client.post_dataset.assert_called_once()
    for selected in (rows[:2], rows[1:]):
        cache.write("groundwater", PARTS, 2024, normalized(selected), groundwater_date_split=True)
    assert set(query(tmp_path, client).station_code) == {"B", "C"}

    now = datetime(2024, 6, 15, 0, 0, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.replace(tzinfo=None) if tz is None else now.astimezone(tz)

    monkeypatch.setattr(cache_module, "datetime", Clock)
    rev_dir = tmp_path / "rev"
    rev_cache = ChunkCache(rev_dir)
    rev_cache.write("groundwater", PARTS, 2024, normalized(rows[:2]), groundwater_date_split=True)
    now = datetime(2025, 2, 1, 0, 0, tzinfo=timezone.utc)
    rev_client = Mock()
    rev_client.post_dataset.return_value = rows[1:]
    with pytest.warns(UserWarning, match="omitted 1 previously cached.*refresh=True"):
        kept = query(rev_dir, rev_client)
    assert set(kept.station_code) == {"A", "B"}
    assert set(rev_cache.read("groundwater", PARTS, 2024).station_code) == {"A", "B"}
    assert rev_client.post_dataset.call_count == 2

    with pytest.warns(UserWarning, match="replaced cached data.*1 previously cached"):
        replaced = wrislib.groundwater(
            district="Nagpur",
            start=2024,
            end=2024,
            cache_dir=rev_dir,
            progress=False,
            client=rev_client,
            refresh=True,
        )
    assert set(replaced.station_code) == {"B", "C"}
    assert set(rev_cache.read("groundwater", PARTS, 2024).station_code) == {"B", "C"}
    assert rev_client.post_dataset.call_count == 4


@pytest.mark.parametrize("progress", [True, False])
def test_refresh_explanation_once_per_query(tmp_path, rows, progress, capsys):
    cache = ChunkCache(tmp_path)
    cache.write("groundwater", PARTS, 2023, pd.DataFrame())
    cache.write("groundwater", PARTS, 2024, normalized(rows))
    client = Mock()
    client.post_dataset.return_value = rows
    with pytest.warns(UserWarning, match="may be incomplete"):
        wrislib.groundwater(
            district="Nagpur", start=2023, end=2024, cache_dir=tmp_path,
            client=client, progress=progress,
        )
    output = capsys.readouterr().err
    if progress:
        assert output.count("Refreshing older downloads") == 1
    else:
        assert not output


def test_incomplete_split_cannot_replace_or_create_cache(tmp_path, rows):
    client = Mock()
    source = dict(rows[0], dataTime="2024-02-01T00:00:00")
    other = dict(rows[1], dataTime="2024-10-01T00:00:00")
    cache = ChunkCache(tmp_path)
    path = cache.chunk_path("groundwater", PARTS, 2024)
    for legacy in (False, True):
        if legacy:
            cache.write("groundwater", PARTS, 2024, normalized([source]))
            before = path.read_bytes()
        client.post_dataset.side_effect = [[source, other], [source], []]

        with patch.object(get_config(), "page_size", 2):
            with pytest.raises(ApiError, match="after splitting"):
                query(tmp_path, client)
        if legacy:
            assert path.read_bytes() == before
        else:
            assert not path.exists()


def test_replacing_versioned_file_with_old_copy_triggers_refresh(tmp_path, rows):
    cache = ChunkCache(tmp_path)
    path = cache.write("groundwater", PARTS, 2024, normalized(rows), groundwater_date_split=True)
    normalized(rows[:1]).to_parquet(path, index=False)
    client = Mock()
    client.post_dataset.return_value = rows
    assert len(query(tmp_path, client)) == 3
    client.post_dataset.assert_called_once()
