from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

import wrislib
from wrislib.adapters.groundwater import (
    GROUNDWATER_COLUMNS,
    GroundwaterAdapter,
    _compute_flatline_mask,
    recompute_flatline_flags,
)
from wrislib.core.cache import ChunkCache


class FakeWrisClient:
    def __init__(
        self,
        dataset_handler: Any = None,
        master_handler: Any = None,
    ) -> None:
        self._dataset_handler = dataset_handler
        self._master_handler = master_handler
        self.dataset_calls: list[dict[str, Any]] = []
        self.master_calls: list[dict[str, Any]] = []

    def post_dataset(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        self.dataset_calls.append(dict(params))
        if self._dataset_handler is None:
            return []
        return self._dataset_handler(path, params)

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        self.master_calls.append(dict(json_body))
        if self._master_handler is None:
            return []
        return self._master_handler(path, json_body)

    def close(self) -> None:
        return None


def _gw_record(
    *,
    station_code: str = "MAHGW254",
    station_name: str = "Station 254",
    data_time: str = "2023-12-27T00:00:00",
    data_value: Any = -2.48,
    mode: Any = "Telemetric",
    datatype_code: Any = "GGZ",
    description: str | None = None,
    agency: str = "Maharashtra GW",
    latitude: Any = 21.15,
    longitude: Any = 79.09,
    well_depth: Any = 30.0,
) -> dict[str, Any]:
    if description is None:
        code = str(datatype_code or "").strip().upper()
        if code == "MSL":
            resolved_desc = "Manual Water Level - AMSL"
        elif code == "MS4":
            resolved_desc = "GPRS Water Level - AMSL4"
        elif code.startswith("GG"):
            resolved_desc = "GPRS-Water Level"
        else:
            resolved_desc = "MANUAL-Water Level"
    else:
        resolved_desc = description
    return {
        "stationCode": station_code,
        "stationName": station_name,
        "dataTime": data_time,
        "dataValue": data_value,
        "unit": "m",
        "dataAcquisitionMode": mode,
        "datatypeCode": datatype_code,
        "description": resolved_desc,
        "agencyName": agency,
        "state": "Maharashtra",
        "district": "Nagpur",
        "tehsil": "Nagpur",
        "block": "Nagpur",
        "village": station_name,
        "latitude": latitude,
        "longitude": longitude,
        "wellType": "Piezometer",
        "wellDepth": well_depth,
        "wellAquiferType": "Basalt",
        "stationStatus": "Active",
    }


def _station_record(
    *,
    data_time: str,
    data_value: Any = -2.48,
    datatype_code: str = "GGZ",
    description: str = "GPRS-Water Level",
) -> dict[str, Any]:
    return {
        "dataTime": data_time,
        "dataValue": data_value,
        "unitCode": "m",
        "datatypeCode": datatype_code,
        "datatypeDescription": description,
    }


def _mahgw_254_cross_year_times() -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    dec_times = pd.date_range("2023-12-27T00:00:00", periods=20, freq="6h")
    jan_times = pd.date_range("2024-01-01T00:00:00", periods=18, freq="6h")
    assert dec_times[-1] == pd.Timestamp("2023-12-31T18:00:00")
    assert jan_times[0] == pd.Timestamp("2024-01-01T00:00:00")
    assert jan_times[-1] == pd.Timestamp("2024-01-05T06:00:00")
    return dec_times, jan_times


def _filter_records_by_window(
    records: list[dict[str, Any]],
    start_str: str,
    end_str: str,
) -> list[dict[str, Any]]:
    return [row for row in records if start_str <= row["dataTime"][:10] <= end_str]


def _has_flatline(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.contains("FLATLINE", regex=False)


def _normalize_timestamps(
    timestamps: list[pd.Timestamp],
    *,
    values: list[float] | None = None,
    station_code: str = "TELE_GAP",
    agency: str = "CGWB",
    datatype_code: str = "GGZ",
) -> pd.DataFrame:
    adapter = GroundwaterAdapter()
    vals = [-5.25] * len(timestamps) if values is None else values
    records = [
        _gw_record(
            station_code=station_code,
            data_time=ts.isoformat(),
            data_value=val,
            datatype_code=datatype_code,
            agency=agency,
        )
        for ts, val in zip(timestamps, vals)
    ]
    return adapter.normalize_records(records)


def test_mahgw_254_cross_year_fresh_fetch_flags_all_38(tmp_path: Path) -> None:
    dec_times, jan_times = _mahgw_254_cross_year_times()
    all_records = [
        _gw_record(
            station_code="MAHGW254",
            data_time=ts.isoformat(),
            data_value=-2.48,
            agency="Maharashtra GW",
        )
        for ts in dec_times.append(jan_times)
    ]

    def handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        return _filter_records_by_window(
            all_records,
            params["startdate"],
            params["enddate"],
        )

    client = FakeWrisClient(dataset_handler=handler)
    df = wrislib.groundwater(
        district="Nagpur",
        start="2023-12-27",
        end="2024-01-05",
        agency="Maharashtra GW",
        cache_dir=tmp_path / "fresh_cache",
        progress=False,
        client=client,
    )

    assert len(df) == 38
    assert df.attrs["chunks_fetched"] == 2
    assert np.allclose(df["depth_m"], 2.48)
    assert (df["qc_flag"] == "FLATLINE").all()

    df_raw_sign = wrislib.groundwater(
        district="Nagpur",
        start="2023-12-27",
        end="2024-01-05",
        agency="Maharashtra GW",
        normalize_sign=False,
        cache_dir=tmp_path / "fresh_cache",
        offline=True,
        progress=False,
    )
    assert len(df_raw_sign) == 38
    assert np.allclose(df_raw_sign["depth_m"], -2.48)
    assert (df_raw_sign["qc_flag"] == "NEGATIVE_DEPTH,FLATLINE").all()


def test_mahgw_254_precached_annual_chunks_and_exports_match(tmp_path: Path) -> None:
    dec_times, jan_times = _mahgw_254_cross_year_times()
    adapter = GroundwaterAdapter()

    chunk_2023 = adapter.normalize_records(
        [
            _gw_record(
                station_code="MAHGW254",
                data_time=ts.isoformat(),
                data_value=-2.48,
                agency="Maharashtra GW",
            )
            for ts in dec_times
        ],
        include_elevation=True,
    )
    chunk_2024 = adapter.normalize_records(
        [
            _gw_record(
                station_code="MAHGW254",
                data_time=ts.isoformat(),
                data_value=-2.48,
                agency="Maharashtra GW",
            )
            for ts in jan_times
        ],
        include_elevation=True,
    )
    assert chunk_2023["qc_flag"].isna().all()
    assert chunk_2024["qc_flag"].isna().all()

    cache_dir = tmp_path / "annual_cache"
    cache = ChunkCache(cache_dir=cache_dir)
    parts = ("admin", "Maharashtra", "Nagpur", "Maharashtra GW")
    cache.write("groundwater", parts, 2023, chunk_2023, groundwater_date_split=True)
    cache.write("groundwater", parts, 2024, chunk_2024, groundwater_date_split=True)

    parquet_out = tmp_path / "mahgw254.parquet"
    csv_out = tmp_path / "mahgw254.csv"

    df_pq = wrislib.groundwater(
        district="Nagpur",
        start=2023,
        end=2024,
        agency="Maharashtra GW",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
        out=parquet_out,
    )
    df_csv = wrislib.groundwater(
        district="Nagpur",
        start=2023,
        end=2024,
        agency="Maharashtra GW",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
        out=csv_out,
    )

    assert len(df_pq) == 38
    assert df_pq.attrs["chunks_cached"] == 2
    assert df_pq.attrs["chunks_fetched"] == 0
    assert (df_pq["qc_flag"] == "FLATLINE").all()
    assert list(df_pq.columns) == GROUNDWATER_COLUMNS
    pd.testing.assert_frame_equal(df_pq, df_csv)

    pq_written = pd.read_parquet(parquet_out)
    assert list(pq_written.columns) == GROUNDWATER_COLUMNS
    assert pq_written["qc_flag"].tolist() == df_pq["qc_flag"].tolist()
    assert pq_written["datetime"].tolist() == df_pq["datetime"].tolist()

    csv_written = pd.read_csv(csv_out, dtype={"station_code": str})
    assert csv_written["qc_flag"].tolist() == df_pq["qc_flag"].tolist()
    assert len(csv_written) == 38


def test_mahgw_254_station_route_cross_year_flags_all_38(tmp_path: Path) -> None:
    dec_times, jan_times = _mahgw_254_cross_year_times()
    all_rows = [
        _station_record(data_time=ts.isoformat(), data_value=-2.48)
        for ts in dec_times.append(jan_times)
    ]

    def master_handler(path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        return _filter_records_by_window(
            all_rows,
            body["starttime"],
            body["endtime"],
        )

    client = FakeWrisClient(master_handler=master_handler)
    cache_dir = tmp_path / "station_cache"
    df = wrislib.groundwater(
        station="MAHGW254",
        start=2023,
        end=2024,
        cache_dir=cache_dir,
        catalog_url=tmp_path / "missing_catalog.parquet",
        progress=False,
        client=client,
    )

    assert len(df) == 38
    assert df.attrs["chunks_fetched"] == 2
    assert (df["qc_flag"] == "FLATLINE").all()

    df_cached = wrislib.groundwater(
        station="MAHGW254",
        start=2023,
        end=2024,
        cache_dir=cache_dir,
        catalog_url=tmp_path / "missing_catalog.parquet",
        offline=True,
        progress=False,
    )
    assert df_cached.attrs["chunks_cached"] == 2
    assert (df_cached["qc_flag"] == "FLATLINE").all()


def test_mahgw_254_catalog_basin_route_preserves_extra_columns(tmp_path: Path) -> None:
    dec_times, jan_times = _mahgw_254_cross_year_times()
    adapter = GroundwaterAdapter()
    chunk_2023 = adapter.normalize_records(
        [
            _gw_record(
                station_code="MAHGW254",
                data_time=ts.isoformat(),
                data_value=-2.48,
                agency="Maharashtra GW",
            )
            for ts in dec_times
        ],
        include_elevation=True,
    )
    chunk_2024 = adapter.normalize_records(
        [
            _gw_record(
                station_code="MAHGW254",
                data_time=ts.isoformat(),
                data_value=-2.48,
                agency="Maharashtra GW",
            )
            for ts in jan_times
        ],
        include_elevation=True,
    )

    cache_dir = tmp_path / "basin_cache"
    cache = ChunkCache(cache_dir=cache_dir)
    parts = ("admin", "Maharashtra", "Nagpur", "Maharashtra GW")
    cache.write("groundwater", parts, 2023, chunk_2023, groundwater_date_split=True)
    cache.write("groundwater", parts, 2024, chunk_2024, groundwater_date_split=True)

    catalog_path = tmp_path / "station_catalog.parquet"
    pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "MAHGW254",
                "station_name": "Station 254",
                "agency": "Maharashtra GW",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Wainganga",
                "latitude": 21.15,
                "longitude": 79.09,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 30.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            }
        ]
    ).to_parquet(catalog_path, index=False)

    df = wrislib.groundwater(
        basin="Godavari",
        start=2023,
        end=2024,
        agency="Maharashtra GW",
        cache_dir=cache_dir,
        catalog_url=catalog_path,
        offline=True,
        progress=False,
    )

    assert len(df) == 38
    assert list(df.columns) == [*GROUNDWATER_COLUMNS, "basin", "sub_basin"]
    assert (df["qc_flag"] == "FLATLINE").all()
    assert (df["basin"] == "Godavari").all()
    assert (df["sub_basin"] == "Wainganga").all()


def test_three_day_cached_slice_strips_stale_flatline_and_keeps_other_flags(
    tmp_path: Path,
) -> None:
    dec_times = pd.date_range("2023-12-20T00:00:00", periods=48, freq="6h")
    adapter = GroundwaterAdapter()
    records = [
        _gw_record(
            station_code="MAHGW_STALE_A",
            data_time=ts.isoformat(),
            data_value=-2.48,
            agency="Maharashtra GW",
            well_depth=30.0,
        )
        for ts in dec_times
    ] + [
        _gw_record(
            station_code="MAHGW_STALE_B",
            data_time=ts.isoformat(),
            data_value=-25.0,
            agency="Maharashtra GW",
            well_depth=10.0,
        )
        for ts in dec_times
    ]
    chunk_2023 = adapter.normalize_records(records, include_elevation=True)
    assert (
        chunk_2023.loc[chunk_2023["station_code"] == "MAHGW_STALE_A", "qc_flag"]
        == "FLATLINE"
    ).all()
    assert (
        chunk_2023.loc[chunk_2023["station_code"] == "MAHGW_STALE_B", "qc_flag"]
        == "EXCEEDS_WELL_DEPTH,FLATLINE"
    ).all()

    cache_dir = tmp_path / "slice_cache"
    cache = ChunkCache(cache_dir=cache_dir)
    parts = ("admin", "Maharashtra", "Nagpur", "Maharashtra GW")
    cache.write("groundwater", parts, 2023, chunk_2023, groundwater_date_split=True)

    parquet_out = tmp_path / "slice.parquet"
    csv_out = tmp_path / "slice.csv"
    df_slice = wrislib.groundwater(
        district="Nagpur",
        start="2023-12-28",
        end="2023-12-30",
        agency="Maharashtra GW",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
        out=parquet_out,
    )
    wrislib.groundwater(
        district="Nagpur",
        start="2023-12-28",
        end="2023-12-30",
        agency="Maharashtra GW",
        cache_dir=cache_dir,
        offline=True,
        progress=False,
        out=csv_out,
    )

    assert len(df_slice) == 24
    assert not _has_flatline(df_slice["qc_flag"]).any()
    assert df_slice.loc[df_slice["station_code"] == "MAHGW_STALE_A", "qc_flag"].isna().all()
    assert (
        df_slice.loc[df_slice["station_code"] == "MAHGW_STALE_B", "qc_flag"]
        == "EXCEEDS_WELL_DEPTH"
    ).all()

    pq_written = pd.read_parquet(parquet_out)
    assert pq_written["qc_flag"].isna().sum() == 12
    assert (
        pq_written.loc[pq_written["station_code"] == "MAHGW_STALE_B", "qc_flag"]
        == "EXCEEDS_WELL_DEPTH"
    ).all()

    csv_written = pd.read_csv(csv_out, dtype={"station_code": str})
    assert csv_written["qc_flag"].isna().sum() == 12
    assert (
        csv_written.loc[csv_written["station_code"] == "MAHGW_STALE_B", "qc_flag"]
        == "EXCEEDS_WELL_DEPTH"
    ).all()


@pytest.mark.parametrize(
    ("gap", "expected_flagged"),
    [
        (pd.Timedelta(hours=48), 28),
        (pd.Timedelta(hours=48, seconds=1), 0),
        (pd.Timedelta(hours=54), 0),
        (pd.Timedelta(days=16), 0),
    ],
)
def test_gap_boundary_thresholds(gap: pd.Timedelta, expected_flagged: int) -> None:
    part1 = list(pd.date_range("2024-01-01T00:00:00", periods=16, freq="6h"))
    part2_start = part1[-1] + gap
    part2 = list(pd.date_range(part2_start, periods=12, freq="6h"))
    df = _normalize_timestamps(part1 + part2)

    assert len(df) == 28
    assert _has_flatline(df["qc_flag"]).sum() == expected_flagged


def test_chacher_pattern_30h_bridges_and_78h_breaks() -> None:
    bridged_a = list(pd.date_range("2024-02-01T00:00:00", periods=14, freq="6h"))
    bridged_b = list(pd.date_range(bridged_a[-1] + pd.Timedelta(hours=30), periods=14, freq="6h"))
    df_bridged = _normalize_timestamps(bridged_a + bridged_b, station_code="CHACHER_30H")
    assert len(df_bridged) == 28
    assert (df_bridged["qc_flag"] == "FLATLINE").all()

    broken_a = list(pd.date_range("2024-03-01T00:00:00", periods=14, freq="6h"))
    broken_b = list(pd.date_range(broken_a[-1] + pd.Timedelta(hours=78), periods=14, freq="6h"))
    df_broken = _normalize_timestamps(broken_a + broken_b, station_code="CHACHER_78H")
    assert len(df_broken) == 28
    assert df_broken["qc_flag"].isna().all()


def test_ramtek_pattern_breaks_sparse_bursts_and_keeps_contiguous_block() -> None:
    burst_1 = list(pd.date_range("2024-01-01T00:00:00", periods=10, freq="6h"))
    burst_2 = list(
        pd.date_range(burst_1[-1] + pd.Timedelta(days=13, hours=6), periods=12, freq="6h")
    )
    burst_3 = list(
        pd.date_range(burst_2[-1] + pd.Timedelta(days=13, hours=6), periods=10, freq="6h")
    )
    solid_block = list(
        pd.date_range(burst_3[-1] + pd.Timedelta(days=13, hours=6), periods=36, freq="6h")
    )
    timestamps = burst_1 + burst_2 + burst_3 + solid_block
    df = _normalize_timestamps(timestamps, station_code="RAMTEK")

    assert len(df) == 68
    assert df.iloc[:32]["qc_flag"].isna().all()
    assert (df.iloc[32:]["qc_flag"] == "FLATLINE").all()


def test_maragsur_pattern_24_plus_9d6h_gap_plus_4_not_flagged() -> None:
    block_1 = list(pd.date_range("2024-04-01T00:00:00", periods=24, freq="6h"))
    block_2 = list(
        pd.date_range(block_1[-1] + pd.Timedelta(days=9, hours=6), periods=4, freq="6h")
    )
    df = _normalize_timestamps(block_1 + block_2, station_code="MARAGSUR")

    assert len(df) == 28
    assert df["qc_flag"].isna().all()


def test_edge_27_vs_28_readings() -> None:
    times_27 = list(pd.date_range("2024-05-01T00:00:00", periods=27, freq="6h"))
    times_28 = list(pd.date_range("2024-05-01T00:00:00", periods=28, freq="6h"))

    df_27 = _normalize_timestamps(times_27, station_code="S27")
    df_28 = _normalize_timestamps(times_28, station_code="S28")

    assert df_27["qc_flag"].isna().all()
    assert (df_28["qc_flag"] == "FLATLINE").all()


def test_missing_depth_and_sentinel_break_flatline_run() -> None:
    times = list(pd.date_range("2024-06-01T00:00:00", periods=29, freq="6h"))

    nan_values: list[Any] = [-6.0] * 14 + [None] + [-6.0] * 14
    df_nan = _normalize_timestamps(times, values=nan_values, station_code="S_NAN")
    assert not _has_flatline(df_nan["qc_flag"]).any()
    assert df_nan.iloc[14]["qc_flag"] == "MISSING_VALUE"

    sentinel_values: list[Any] = [-6.0] * 14 + [-999.9990234375] + [-6.0] * 14
    df_sent = _normalize_timestamps(times, values=sentinel_values, station_code="S_SENT")
    assert not _has_flatline(df_sent["qc_flag"]).any()
    assert df_sent.iloc[14]["qc_flag"] == "SENTINEL_VALUE"


def test_duplicate_timestamp_deduplicates_before_flatline_count(tmp_path: Path) -> None:
    times_27 = pd.date_range("2024-07-01T00:00:00", periods=27, freq="6h")
    records = [
        _gw_record(
            station_code="DUP_TELE",
            data_time=ts.isoformat(),
            data_value=-4.5,
            agency="CGWB",
        )
        for ts in times_27
    ]
    records.append(
        _gw_record(
            station_code="DUP_TELE",
            data_time=times_27[10].isoformat(),
            data_value=-4.5,
            agency="CGWB",
        )
    )

    client = FakeWrisClient(dataset_handler=lambda path, params: records)
    df = wrislib.groundwater(
        district="Nagpur",
        start=2024,
        end=2024,
        agency="CGWB",
        cache_dir=tmp_path / "dup_cache",
        progress=False,
        client=client,
    )

    assert len(df) == 27
    assert df["qc_flag"].isna().all()


def test_single_changed_value_and_missing_datetime_break_run() -> None:
    times = list(pd.date_range("2024-08-01T00:00:00", periods=29, freq="6h"))
    changed_values = [-5.0] * 14 + [-5.01] + [-5.0] * 14
    df_changed = _normalize_timestamps(times, values=changed_values, station_code="S_CHANGE")
    assert df_changed["qc_flag"].isna().all()

    times_28 = list(pd.date_range("2024-08-01T00:00:00", periods=28, freq="6h"))
    df_27_valid_1_nat = _normalize_timestamps(times_28, station_code="S_NAT_27")
    df_27_valid_1_nat.loc[14, "datetime"] = pd.NaT
    assert not _compute_flatline_mask(df_27_valid_1_nat).any()

    df_all_nat = _normalize_timestamps(times_28, station_code="S_NAT_ALL")
    df_all_nat["datetime"] = pd.NaT
    assert not _compute_flatline_mask(df_all_nat).any()

    df_28_valid_1_nat = _normalize_timestamps(times, station_code="S_NAT_28")
    df_28_valid_1_nat.loc[14, "datetime"] = pd.NaT
    mask_28 = _compute_flatline_mask(df_28_valid_1_nat)
    assert not mask_28.loc[14]
    assert mask_28.sum() == 28


def test_separate_agencies_same_station_and_datatype_do_not_combine() -> None:
    times_a = pd.date_range("2024-09-01T00:00:00", periods=20, freq="6h")
    times_b = pd.date_range("2024-09-06T00:00:00", periods=20, freq="6h")
    records = [
        _gw_record(
            station_code="SHARED_STN",
            data_time=ts.isoformat(),
            data_value=-8.0,
            datatype_code="GGZ",
            agency="CGWB",
        )
        for ts in times_a
    ] + [
        _gw_record(
            station_code="SHARED_STN",
            data_time=ts.isoformat(),
            data_value=-8.0,
            datatype_code="GGZ",
            agency="Maharashtra GW",
        )
        for ts in times_b
    ]
    df = GroundwaterAdapter().normalize_records(records)
    assert len(df) == 40
    assert df["qc_flag"].isna().all()

    recomputed = recompute_flatline_flags(df)
    assert recomputed["qc_flag"].isna().all()


def test_interleaved_datatype_codes_evaluated_independently() -> None:
    adapter = GroundwaterAdapter()
    times_28 = pd.date_range("2024-10-01T00:00:00", periods=28, freq="6h")
    mixed_hgz_ggz = [
        _gw_record(
            station_code="INTER_HGZ",
            data_time=ts.isoformat(),
            data_value=-4.2,
            datatype_code="GGZ",
            agency="CGWB",
        )
        for ts in times_28
    ] + [
        _gw_record(
            station_code="INTER_HGZ",
            data_time=(ts + pd.Timedelta(hours=3)).isoformat(),
            data_value=4.2,
            datatype_code="HGZ",
            agency="CGWB",
        )
        for ts in times_28
    ]
    df_hgz = adapter.normalize_records(mixed_hgz_ggz)
    assert (df_hgz.loc[df_hgz["datatype_code"] == "GGZ", "qc_flag"] == "FLATLINE").all()
    assert df_hgz.loc[df_hgz["datatype_code"] == "HGZ", "qc_flag"].isna().all()

    times_20_ggz = pd.date_range("2024-11-01T00:00:00", periods=20, freq="6h")
    times_20_ggd = pd.date_range("2024-11-01T03:00:00", periods=20, freq="6h")
    mixed_short = [
        _gw_record(
            station_code="INTER_SHORT",
            data_time=ts.isoformat(),
            data_value=-7.0,
            datatype_code="GGZ",
            agency="CGWB",
        )
        for ts in times_20_ggz
    ] + [
        _gw_record(
            station_code="INTER_SHORT",
            data_time=ts.isoformat(),
            data_value=-7.0,
            datatype_code="GGD",
            agency="CGWB",
        )
        for ts in times_20_ggd
    ]
    df_short = adapter.normalize_records(mixed_short)
    assert len(df_short) == 40
    assert df_short["qc_flag"].isna().all()

    times_28_ggd = pd.date_range("2024-11-01T03:00:00", periods=28, freq="6h")
    mixed_both = [
        _gw_record(
            station_code="INTER_BOTH",
            data_time=ts.isoformat(),
            data_value=-7.0,
            datatype_code="GGZ",
            agency="CGWB",
        )
        for ts in times_28
    ] + [
        _gw_record(
            station_code="INTER_BOTH",
            data_time=ts.isoformat(),
            data_value=-7.0,
            datatype_code="GGD",
            agency="CGWB",
        )
        for ts in times_28_ggd
    ]
    df_both = adapter.normalize_records(mixed_both)
    assert (df_both["qc_flag"] == "FLATLINE").all()


def test_recompute_preserves_other_flags_and_exclusive_non_depth() -> None:
    adapter = GroundwaterAdapter()
    times_28 = pd.date_range("2024-12-01T00:00:00", periods=28, freq="6h")

    records = [
        _gw_record(
            station_code="FLAG_COMBO",
            data_time=ts.isoformat(),
            data_value=-600.0,
            agency="CGWB",
            latitude=0.0,
            longitude=0.0,
            well_depth=20.0,
        )
        for ts in times_28
    ] + [
        _gw_record(
            station_code="ELEV_STN",
            data_time=ts.isoformat(),
            data_value=310.0,
            datatype_code="MS4",
            agency="CGWB",
        )
        for ts in times_28
    ]

    df_raw = adapter.normalize_records(
        records,
        normalize_sign=False,
        include_elevation=True,
    )
    combo_mask = df_raw["station_code"] == "FLAG_COMBO"
    elev_mask = df_raw["station_code"] == "ELEV_STN"

    expected_full = "INVALID_COORDS,NEGATIVE_DEPTH,EXCEEDS_WELL_DEPTH,EXTREME_DEPTH,FLATLINE"
    expected_stripped = "INVALID_COORDS,NEGATIVE_DEPTH,EXCEEDS_WELL_DEPTH,EXTREME_DEPTH"

    assert (df_raw.loc[combo_mask, "qc_flag"] == expected_full).all()
    assert (df_raw.loc[elev_mask, "qc_flag"] == "NON_DEPTH_DATATYPE").all()

    without_flatline = df_raw.copy()
    without_flatline.loc[combo_mask, "qc_flag"] = expected_stripped
    added_back = recompute_flatline_flags(without_flatline)
    assert (added_back.loc[combo_mask, "qc_flag"] == expected_full).all()
    assert (added_back.loc[elev_mask, "qc_flag"] == "NON_DEPTH_DATATYPE").all()
    assert list(added_back.columns) == list(df_raw.columns)

    shortened = df_raw.loc[
        (df_raw["datetime"] < pd.Timestamp("2024-12-03T00:00:00"))
    ].reset_index(drop=True)
    stripped = recompute_flatline_flags(shortened)
    assert (
        stripped.loc[stripped["station_code"] == "FLAG_COMBO", "qc_flag"]
        == expected_stripped
    ).all()
    assert (
        stripped.loc[stripped["station_code"] == "ELEV_STN", "qc_flag"]
        == "NON_DEPTH_DATATYPE"
    ).all()
