from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch
import warnings

import pandas as pd
import pyarrow.parquet as pq
import pytest

import wrislib
from wrislib.adapters.base import clip_date_range
from wrislib.adapters.engine import _StreamingParquetSink, _resolve_date_bounds
from wrislib.core.cache import _atomic_write_parquet
from wrislib.core.dates import IST, parse_timestamps
from wrislib.core.store import atomic_write_bytes, atomic_write_text
from wrislib.reservoir.operations import FfsClient, get_ffs_registry


def _gw_row(ts: str, value: float, code: str = "HGZ") -> dict[str, Any]:
    return {
        "stationCode": "ST_A",
        "stationName": "Demo",
        "dataTime": ts,
        "agencyName": "CGWB",
        "datatypeCode": code,
        "dataAcquisitionMode": "Manual" if code == "HGZ" else "Telemetric",
        "dataValue": value,
        "latitude": 21.14,
        "longitude": 79.08,
    }


def _mock_post(rows: list[dict[str, Any]]):
    def _handler(_path: str, params: dict[str, Any], *_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        first = params["startdate"]
        last = params["enddate"]
        return [row for row in rows if first <= row["dataTime"][:10] <= last]

    return _handler


def test_parse_timestamps_iso_mixed_tz_and_no_ambiguous_guessing() -> None:
    mixed_iso = parse_timestamps(
        [
            "2024-02-28T23:59:59",
            "2024-02-29T09:00:00.500",
            "2024-06-01",
            "2024-06-02 06:00",
            None,
        ]
    )
    assert str(mixed_iso.dtype) == "datetime64[ns]"
    assert mixed_iso.iloc[0] == pd.Timestamp("2024-02-28 23:59:59")
    assert mixed_iso.iloc[1] == pd.Timestamp("2024-02-29 09:00:00.500")
    assert mixed_iso.iloc[2] == pd.Timestamp("2024-06-01 00:00:00")
    assert mixed_iso.iloc[3] == pd.Timestamp("2024-06-02 06:00:00")
    assert pd.isna(mixed_iso.iloc[4])

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        tz_mixed = parse_timestamps(
            [
                "2024-02-29T00:30:00Z",
                "2024-02-29T06:00:00+05:30",
                datetime(2024, 2, 29, 0, 30, tzinfo=timezone.utc),
                datetime(2024, 2, 29, 6, 0, tzinfo=IST),
                date(2024, 2, 29),
            ]
        )
    assert not caught
    assert str(tz_mixed.dtype) == "datetime64[ns]"
    assert tz_mixed.iloc[:4].tolist() == [pd.Timestamp("2024-02-29 06:00:00")] * 4
    assert tz_mixed.iloc[4] == pd.Timestamp("2024-02-29 00:00:00")

    non_iso = parse_timestamps(["15-Jan-2024", "01/02/2024", "01-02-2024", "not-a-date"])
    assert non_iso.iloc[0] == pd.Timestamp("2024-01-15 00:00:00")
    assert pd.isna(non_iso.iloc[1])
    assert pd.isna(non_iso.iloc[2])
    assert pd.isna(non_iso.iloc[3])


def test_groundwater_mixed_millisecond_precision_direct_cached_offline(tmp_path: Path) -> None:
    rows = [
        _gw_row("2024-02-28T23:59:59", 1.0),
        _gw_row("2024-02-29T09:00:00.500", 2.0),
        _gw_row("2024-02-29T23:59:59.999", 3.0),
    ]
    with (
        wrislib.WrisClient(sleep_fn=lambda _: None) as client,
        patch.object(client, "post_dataset", side_effect=_mock_post(rows)),
    ):
        for opts in ({"cache": False}, {}, {"offline": True}):
            df = wrislib.groundwater(
                district="Nagpur",
                state="Maharashtra",
                agency="CGWB",
                start="2024-02-29",
                end="2024-02-29",
                client=client,
                cache_dir=tmp_path,
                progress=False,
                **opts,
            )
            assert df["depth_m"].tolist() == [2.0, 3.0]
            assert str(df["datetime"].dtype) == "datetime64[ns]"


def test_groundwater_equivalent_utc_and_ist_query_bounds(tmp_path: Path) -> None:
    day = "2024-02-29"
    rows = [
        _gw_row(f"{day}T00:00:00", 2.0),
        _gw_row(f"{day}T06:00:00", 3.0),
        _gw_row(f"{day}T12:00:00", 4.0),
        _gw_row(f"{day}T23:59:59", 5.0),
    ]
    with (
        wrislib.WrisClient(sleep_fn=lambda _: None) as client,
        patch.object(client, "post_dataset", side_effect=_mock_post(rows)),
    ):
        for opts in ({"cache": False}, {}, {"offline": True}):
            utc_df = wrislib.groundwater(
                district="Nagpur",
                state="Maharashtra",
                agency="CGWB",
                start=f"{day}T00:30:00Z",
                end=f"{day}T06:30:00Z",
                client=client,
                cache_dir=tmp_path / "utc",
                progress=False,
                **opts,
            )
            ist_df = wrislib.groundwater(
                district="Nagpur",
                state="Maharashtra",
                agency="CGWB",
                start=f"{day}T06:00:00+05:30",
                end=f"{day}T12:00:00+05:30",
                client=client,
                cache_dir=tmp_path / "ist",
                progress=False,
                **opts,
            )
            assert utc_df["depth_m"].tolist() == [3.0, 4.0]
            assert ist_df["depth_m"].tolist() == [3.0, 4.0]


def test_same_day_time_start_with_date_only_end_and_explicit_midnight_reversal(
    tmp_path: Path,
) -> None:
    day = "2024-02-29"
    rows = [
        _gw_row(f"{day}T00:00:00", 2.0),
        _gw_row(f"{day}T06:00:00", 3.0),
        _gw_row(f"{day}T12:00:00", 4.0),
        _gw_row(f"{day}T23:59:59", 5.0),
    ]
    assert _resolve_date_bounds(f"{day} 06:00", day) == (
        pd.Timestamp(f"{day} 06:00:00"),
        pd.Timestamp(day),
    )
    with pytest.raises(ValueError, match="on or before"):
        _resolve_date_bounds(f"{day} 06:00", f"{day} 00:00:00")

    with (
        wrislib.WrisClient(sleep_fn=lambda _: None) as client,
        patch.object(client, "post_dataset", side_effect=_mock_post(rows)),
    ):
        for opts in ({"cache": False}, {}, {"offline": True}):
            df = wrislib.groundwater(
                district="Nagpur",
                state="Maharashtra",
                agency="CGWB",
                start=f"{day} 06:00",
                end=day,
                client=client,
                cache_dir=tmp_path,
                progress=False,
                **opts,
            )
            assert df["depth_m"].tolist() == [3.0, 4.0, 5.0]

        with pytest.raises(ValueError, match="on or before"):
            wrislib.groundwater(
                district="Nagpur",
                state="Maharashtra",
                agency="CGWB",
                start=f"{day} 06:00",
                end=f"{day} 00:00:00",
                client=client,
                cache_dir=tmp_path,
                progress=False,
                cache=False,
            )


def test_transforms_mixed_date_and_datetime_strings() -> None:
    df = pd.DataFrame(
        {
            "station_code": ["A", "A"],
            "agency": ["CGWB", "CGWB"],
            "mode": ["Telemetric", "Telemetric"],
            "datetime": ["2024-06-01", "2024-06-02 06:00"],
            "depth_m": [2.0, 8.0],
        }
    )
    seasonal = wrislib.seasonal_summary(df)
    assert len(seasonal) == 1
    assert seasonal["count"].tolist() == [2]
    assert seasonal["value"].tolist() == [pytest.approx(5.0)]

    wide = wrislib.to_wide(df)
    assert len(wide) == 2
    assert wide["A"].tolist() == [2.0, 8.0]


def test_seasonal_summary_categorical_station_code_observed_only() -> None:
    df = pd.DataFrame(
        {
            "station_code": pd.Categorical(["A", "B"]),
            "agency": ["CGWB", "StateGW"],
            "mode": ["Manual", "Telemetric"],
            "datetime": ["2023-01-15", "2024-06-15"],
            "depth_m": [2.0, 8.0],
        }
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        tidy = wrislib.seasonal_summary(df, pivot=False)
        pivoted = wrislib.seasonal_summary(df, pivot=True)

    assert not caught
    assert len(tidy) == 2
    assert tidy["count"].tolist() == [1, 1]
    assert tidy["value"].tolist() == [2.0, 8.0]
    assert len(pivoted) == 2
    assert list(pivoted.columns) == [
        "station_code",
        "agency",
        "mode",
        "2023_winter",
        "2024_monsoon",
    ]


def test_keyboard_interrupt_cleans_up_active_tmp_files_only(tmp_path: Path) -> None:
    sibling_tmp = tmp_path / "other.parquet.deadbeef.tmp"
    sibling_tmp.write_bytes(b"keep-me")

    target_pq = tmp_path / "export.parquet"
    pd.DataFrame({"old": [1]}).to_parquet(target_pq)
    old_pq_bytes = target_pq.read_bytes()

    rows = [_gw_row("2024-02-29T06:00:00", 3.0)]
    real_write = _StreamingParquetSink.write

    def _interrupt_sink(self: _StreamingParquetSink, frame: pd.DataFrame) -> None:
        real_write(self, frame)
        raise KeyboardInterrupt()

    with (
        wrislib.WrisClient(sleep_fn=lambda _: None) as client,
        patch.object(client, "post_dataset", side_effect=_mock_post(rows)),
        patch.object(_StreamingParquetSink, "write", _interrupt_sink),
    ):
        with pytest.raises(KeyboardInterrupt):
            wrislib.groundwater(
                district="Nagpur",
                state="Maharashtra",
                agency="CGWB",
                start="2024-02-29",
                end="2024-02-29",
                client=client,
                cache=False,
                progress=False,
                out=target_pq,
            )

    assert target_pq.read_bytes() == old_pq_bytes
    assert [p.name for p in tmp_path.glob("*.tmp")] == ["other.parquet.deadbeef.tmp"]

    cache_pq = tmp_path / "chunk.parquet"
    pd.DataFrame({"old": [2]}).to_parquet(cache_pq)
    old_cache_bytes = cache_pq.read_bytes()
    real_pq_write = pq.write_table

    def _interrupt_pq(table: Any, where: Any, *args: Any, **kwargs: Any) -> None:
        real_pq_write(table, where, *args, **kwargs)
        raise KeyboardInterrupt()

    with patch("wrislib.core.cache.pq.write_table", side_effect=_interrupt_pq):
        with pytest.raises(KeyboardInterrupt):
            _atomic_write_parquet(cache_pq, pd.DataFrame({"new": [3]}))

    assert cache_pq.read_bytes() == old_cache_bytes
    assert [p.name for p in tmp_path.glob("*.tmp")] == ["other.parquet.deadbeef.tmp"]

    bin_target = tmp_path / "blob.bin"
    bin_target.write_bytes(b"old-bin")
    with patch("wrislib.core.store.os.replace", side_effect=KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            atomic_write_bytes(bin_target, b"new-bin")
    assert bin_target.read_bytes() == b"old-bin"
    assert [p.name for p in tmp_path.glob("*.tmp")] == ["other.parquet.deadbeef.tmp"]

    txt_target = tmp_path / "manifest.json"
    txt_target.write_text("old-text", encoding="utf-8")
    with patch("wrislib.core.store.os.replace", side_effect=KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            atomic_write_text(txt_target, "new-text")
    assert txt_target.read_text(encoding="utf-8") == "old-text"
    assert [p.name for p in tmp_path.glob("*.tmp")] == ["other.parquet.deadbeef.tmp"]


def test_clip_date_range_explicit_midnight_vs_date_only() -> None:
    df = pd.DataFrame(
        {
            "datetime": pd.to_datetime(
                [
                    "2024-02-28 23:00:00",
                    "2024-02-29 00:00:00",
                    "2024-02-29 06:00:00",
                    "2024-02-29 18:00:00",
                    "2024-03-01 00:00:00",
                ]
            ),
            "val": [1, 2, 3, 4, 5],
        }
    )

    assert clip_date_range(df, "datetime", "2024-02-28T23:00", "2024-02-29")["val"].tolist() == [
        1,
        2,
        3,
        4,
    ]
    assert clip_date_range(
        df, "datetime", "2024-02-28T23:00", date(2024, 2, 29)
    )["val"].tolist() == [1, 2, 3, 4]
    assert clip_date_range(
        df, "datetime", "2024-02-28T23:00", "2024-02-29T00:00:00"
    )["val"].tolist() == [1, 2]
    assert clip_date_range(
        df, "datetime", "2024-02-28T23:00", "2024-02-28T18:30:00Z"
    )["val"].tolist() == [1, 2]
    assert clip_date_range(
        df,
        "datetime",
        pd.Timestamp("2024-02-28 23:00:00"),
        pd.Timestamp("2024-02-29 00:00:00"),
    )["val"].tolist() == [1, 2, 3, 4]
    assert clip_date_range(
        df,
        "datetime",
        pd.Timestamp("2024-02-28 23:00:00"),
        pd.Timestamp("2024-02-29 00:00:00"),
        end_inclusive_day=False,
    )["val"].tolist() == [1, 2]
    assert clip_date_range(
        df,
        "datetime",
        pd.Timestamp("2024-02-28 23:00:00"),
        pd.Timestamp("2024-02-29 12:00:00"),
        end_inclusive_day=True,
    )["val"].tolist() == [1, 2, 3, 4]


def test_explicit_midnight_end_vs_date_only_end_groundwater(tmp_path: Path) -> None:
    rows = [
        _gw_row("2024-02-28T23:00:00", 1.0, code="GGZ"),
        _gw_row("2024-02-29T00:00:00", 2.0, code="GGZ"),
        _gw_row("2024-02-29T06:00:00", 3.0, code="GGZ"),
        _gw_row("2024-02-29T18:00:00", 4.0, code="GGZ"),
        _gw_row("2024-03-01T00:00:00", 5.0, code="GGZ"),
    ]
    cases: list[tuple[Any, list[float], pd.Timestamp]] = [
        ("2024-02-29", [1.0, 2.0, 3.0, 4.0], pd.Timestamp("2024-02-29 18:00:00")),
        (date(2024, 2, 29), [1.0, 2.0, 3.0, 4.0], pd.Timestamp("2024-02-29 18:00:00")),
        ("2024-02-29T00:00:00", [1.0, 2.0], pd.Timestamp("2024-02-29 00:00:00")),
        ("2024-02-29T00:00:01", [1.0, 2.0], pd.Timestamp("2024-02-29 00:00:00")),
        ("2024-02-28T18:30:00Z", [1.0, 2.0], pd.Timestamp("2024-02-29 00:00:00")),
        ("2024-02-29T00:00:00+05:30", [1.0, 2.0], pd.Timestamp("2024-02-29 00:00:00")),
        (datetime(2024, 2, 29, 0, 0), [1.0, 2.0], pd.Timestamp("2024-02-29 00:00:00")),
        (pd.Timestamp("2024-02-29 00:00:00"), [1.0, 2.0], pd.Timestamp("2024-02-29 00:00:00")),
    ]
    with (
        wrislib.WrisClient(sleep_fn=lambda _: None) as client,
        patch.object(client, "post_dataset", side_effect=_mock_post(rows)),
    ):
        for end_val, expected_depths, expected_max in cases:
            for opts in ({"cache": False}, {}, {"offline": True}):
                df = wrislib.groundwater(
                    district="Nagpur",
                    state="Maharashtra",
                    agency="CGWB",
                    start="2024-02-28T23:00",
                    end=end_val,
                    client=client,
                    cache_dir=tmp_path,
                    progress=False,
                    **opts,
                )
                assert df["depth_m"].tolist() == expected_depths
                assert df["datetime"].max() == expected_max


def test_explicit_midnight_end_vs_date_only_end_reservoir_operations(tmp_path: Path) -> None:
    station = get_ffs_registry().list_stations()[0]
    raw_entries = [
        {
            "id": {
                "dataTime": ts,
                "datatypeCode": "HHS",
                "stationCode": station.station_code_raw,
            },
            "dataValidatedValue": val,
            "dataValue": val,
        }
        for ts, val in (
            ("2024-02-28T23:00:00", 101.0),
            ("2024-02-29T00:00:00", 102.0),
            ("2024-02-29T06:00:00", 103.0),
            ("2024-02-29T18:00:00", 104.0),
            ("2024-03-01T00:00:00", 105.0),
        )
    ]

    def _fetch_entries(
        _station_code_raw: str,
        start_dt: pd.Timestamp,
        end_dt_exclusive: pd.Timestamp,
        *,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        matched: list[dict[str, Any]] = []
        for entry in raw_entries:
            dt = pd.Timestamp(entry["id"]["dataTime"])
            if pd.Timestamp(start_dt) <= dt < pd.Timestamp(end_dt_exclusive):
                matched.append(entry)
        return matched

    cases: list[tuple[Any, list[float], pd.Timestamp]] = [
        ("2024-02-29", [101.0, 102.0, 103.0, 104.0], pd.Timestamp("2024-02-29 18:00:00")),
        (date(2024, 2, 29), [101.0, 102.0, 103.0, 104.0], pd.Timestamp("2024-02-29 18:00:00")),
        ("2024-02-29T00:00:00", [101.0, 102.0], pd.Timestamp("2024-02-29 00:00:00")),
        ("2024-02-28T18:30:00Z", [101.0, 102.0], pd.Timestamp("2024-02-29 00:00:00")),
        (datetime(2024, 2, 29, 0, 0), [101.0, 102.0], pd.Timestamp("2024-02-29 00:00:00")),
        (pd.Timestamp("2024-02-29 00:00:00"), [101.0, 102.0], pd.Timestamp("2024-02-29 00:00:00")),
    ]
    with (
        FfsClient(sleep_fn=lambda _: None) as client,
        patch.object(client, "fetch_station_entries", side_effect=_fetch_entries),
    ):
        for end_val, expected_levels, expected_max in cases:
            for opts in ({"cache": False}, {}, {"offline": True}):
                df = wrislib.reservoir_operations(
                    station_code=station.station_code,
                    start="2024-02-28T23:00",
                    end=end_val,
                    client=client,
                    cache_dir=tmp_path,
                    progress=False,
                    **opts,
                )
                assert df["level_m"].tolist() == expected_levels
                assert df["datetime"].max() == expected_max
