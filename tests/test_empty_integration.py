import warnings
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

import wrislib as w
from wrislib.core import cache as cache_module
from wrislib.core.cache import ChunkCache
from wrislib.adapters.groundwater import GroundwaterAdapter

PARTS = ("admin", "Maharashtra", "Nagpur", "CGWB")


@pytest.fixture(scope="module")
def base_sample(sample_loader):
    return sample_loader("gw_cgwb_json_2024_sample.json")["data"][0]


@pytest.fixture
def sample(base_sample):
    return dict(base_sample)


def call(root, client, **kwargs):
    return w.groundwater(
        district="Nagpur", start=2024, end=2024, client=client,
        progress=False, cache_dir=root, **kwargs,
    )


def test_existing_empty_then_recover(tmp_path, sample):
    cache = ChunkCache(tmp_path)
    cache.write("groundwater", PARTS, 2024, GroundwaterAdapter().empty_frame(), groundwater_date_split=True)
    with w.WrisClient(sleep_fn=lambda _: None) as c, patch.object(c, "post_dataset", side_effect=[[], [sample]]) as post:
        with pytest.warns(UserWarning, match="may be incomplete"):
            assert call(tmp_path, c, offline=True).empty
        post.assert_not_called()
        df = call(tmp_path, c)
        assert len(df) == 1 and "unconfirmed_periods" not in df.attrs
        assert len(call(tmp_path, c, offline=True)) == 1
        assert post.call_count == 2


def test_temporarily_empty_warning_then_expire(tmp_path, sample):
    with w.WrisClient(sleep_fn=lambda _: None) as c, patch.object(c, "post_dataset", side_effect=[[], [], [], [sample]]) as post:
        for offline in [False, False, True]:
            with pytest.warns(UserWarning, match="may be incomplete") as caught:
                df = call(tmp_path, c, offline=offline)
            assert len(caught) == 1 and df.empty
            assert df.attrs["unconfirmed_periods"] == ("Nagpur/CGWB 2024",)
            assert post.call_count == 3
        with patch.object(ChunkCache, "groundwater_admin_recheck_due", return_value=True):
            assert len(call(tmp_path, c)) == 1
        assert post.call_count == 4


def test_mode_filter_is_not_an_upstream_empty(tmp_path, sample):
    with w.WrisClient(sleep_fn=lambda _: None) as c, patch.object(c, "post_dataset", return_value=[sample]) as post:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert call(tmp_path, c, mode="manual").empty
            assert len(call(tmp_path, c)) == 1
        post.assert_called_once()


def test_sparse_window_can_refresh_without_losing_known_keys(tmp_path, sample):
    cache = ChunkCache(tmp_path)
    data = GroundwaterAdapter().normalize_records([sample])
    cache.write("groundwater", PARTS, 2024, data, groundwater_date_split=True, groundwater_provisional=True)
    cache.write("groundwater", PARTS, 2024, data, groundwater_date_split=True, groundwater_provisional=True)
    other = GroundwaterAdapter().normalize_records([dict(sample, stationCode="other")])
    with pytest.raises(w.DataNotAvailableError):
        cache.write("groundwater", PARTS, 2024, other, groundwater_date_split=True)
    assert cache.read("groundwater", PARTS, 2024).equals(data)


@pytest.mark.parametrize("offline", [True, False])
def test_trusted_month_survives_empty_annual_file(tmp_path, sample, offline):
    cache = ChunkCache(tmp_path)
    adapter = GroundwaterAdapter()
    data = adapter.normalize_records([sample])
    month = data.datetime.iloc[0].strftime("%Y-%m")
    cache.write("groundwater", PARTS, month, data, groundwater_date_split=True)
    cache.write("groundwater", PARTS, 2024, adapter.empty_frame(), groundwater_date_split=True, groundwater_provisional=True)
    with w.WrisClient(sleep_fn=lambda _: None) as client, patch.object(client, "post_dataset") as post:
        result = w.groundwater(district="Nagpur", start=month + "-01", end=month + "-28", cache_dir=tmp_path, offline=offline, client=client, progress=False)
        post.assert_not_called()
    assert len(result) == 1
    assert "unconfirmed_periods" not in result.attrs


def test_offline_legacy_empty_warns_once_and_retains_status(tmp_path):
    cache = ChunkCache(tmp_path)
    cache.write("groundwater", PARTS, 2024, GroundwaterAdapter().empty_frame())
    with pytest.warns(UserWarning, match="Older downloads") as caught:
        result = call(tmp_path, None, offline=True)
    assert len(caught) == 1
    assert result.attrs["unconfirmed_periods"] == ("Nagpur/CGWB 2024",)


def test_genuinely_empty_historical_year_graduates_after_backoff(tmp_path, monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return now

    monkeypatch.setattr(cache_module, "datetime", Clock)
    cache = ChunkCache(tmp_path)
    with w.WrisClient(sleep_fn=lambda _: None) as c, patch.object(c, "post_dataset", return_value=[]) as post:
        with pytest.warns(UserWarning, match="may be incomplete"):
            df0 = call(tmp_path, c)
        assert df0.empty and df0.attrs["unconfirmed_periods"] == ("Nagpur/CGWB 2024",)
        assert post.call_count == 3
        assert cache.groundwater_admin_provisional_rechecks(PARTS, 2024) == 0

        now += timedelta(hours=1)
        with pytest.warns(UserWarning, match="may be incomplete"):
            df1 = call(tmp_path, c)
        assert df1.empty and df1.attrs["unconfirmed_periods"] == ("Nagpur/CGWB 2024",)
        assert post.call_count == 6
        assert cache.groundwater_admin_provisional_rechecks(PARTS, 2024) == 1

        now += timedelta(hours=23)
        with pytest.warns(UserWarning, match="may be incomplete"):
            df_wait = call(tmp_path, c)
        assert df_wait.empty
        assert post.call_count == 6

        now += timedelta(hours=1)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            df2 = call(tmp_path, c)
        assert df2.empty and "unconfirmed_periods" not in df2.attrs
        assert post.call_count == 9
        assert not cache.groundwater_admin_provisional(PARTS, 2024)

        now += timedelta(days=10)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert call(tmp_path, c).empty
            assert call(tmp_path, c, offline=True).empty
        assert post.call_count == 9


def test_partial_nonempty_historical_year_graduates_keeping_rows(tmp_path, monkeypatch, sample):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return now

    monkeypatch.setattr(cache_module, "datetime", Clock)
    cache = ChunkCache(tmp_path)
    h2_rows = [
        dict(sample, stationCode="H2_ONLY", dataTime="2024-09-15T00:00:00"),
        dict(sample, stationCode="H2_ONLY_2", dataTime="2024-10-15T00:00:00"),
    ]

    def handler(path, params):
        first, last = params["startdate"], params["enddate"]
        return [row for row in h2_rows if first <= row["dataTime"][:10] <= last]

    w.configure(page_size=2)
    with w.WrisClient(sleep_fn=lambda _: None) as c, patch.object(c, "post_dataset", side_effect=handler) as post:
        with pytest.warns(UserWarning, match="may be incomplete"):
            df0 = call(tmp_path, c)
        assert len(df0) == 2 and df0.attrs["unconfirmed_periods"] == ("Nagpur/CGWB 2024",)
        calls_after_0 = post.call_count

        now += timedelta(hours=1)
        with pytest.warns(UserWarning, match="may be incomplete"):
            df1 = call(tmp_path, c)
        assert len(df1) == 2 and cache.groundwater_admin_provisional_rechecks(PARTS, 2024) == 1
        assert post.call_count > calls_after_0

        now += timedelta(hours=24)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            df2 = call(tmp_path, c)
        assert len(df2) == 2 and "unconfirmed_periods" not in df2.attrs
        assert not cache.groundwater_admin_provisional(PARTS, 2024)
        calls_after_grad = post.call_count

        now += timedelta(days=5)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            df3 = call(tmp_path, c)
        assert len(df3) == 2
        assert post.call_count == calls_after_grad
