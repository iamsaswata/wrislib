from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import pytest

from wrislib.groundwater.adapter import (
    CACHE_COLUMNS,
    GROUNDWATER_COLUMNS,
    attach_catalog_metadata,
    backfill_missing_mode,
    empty_cache_frame,
    empty_groundwater_frame,
    filter_cached_observations,
    normalize_station_records,
    resolve_mode,
)


def test_schema_columns_and_empty_frames() -> None:
    assert GROUNDWATER_COLUMNS == [
        "station_code",
        "station_name",
        "agency",
        "latitude",
        "longitude",
        "datetime",
        "depth_m",
        "raw_value",
        "unit",
        "datatype_code",
        "mode",
        "well_type",
        "well_depth_m",
        "aquifer_type",
    ]
    assert CACHE_COLUMNS == [
        "station_code",
        "datetime",
        "depth_m",
        "raw_value",
        "unit",
        "datatype_code",
        "mode",
        "is_elevation",
    ]
    assert "qc_flag" not in GROUNDWATER_COLUMNS
    assert "description" not in GROUNDWATER_COLUMNS
    assert "is_elevation" not in GROUNDWATER_COLUMNS

    empty_cache = empty_cache_frame()
    assert list(empty_cache.columns) == CACHE_COLUMNS
    assert str(empty_cache["datetime"].dtype) == "datetime64[ns]"
    assert str(empty_cache["depth_m"].dtype) == "float64"
    assert str(empty_cache["is_elevation"].dtype) == "bool"

    empty_gw = empty_groundwater_frame()
    assert list(empty_gw.columns) == GROUNDWATER_COLUMNS
    assert str(empty_gw["datetime"].dtype) == "datetime64[ns]"
    assert str(empty_gw["latitude"].dtype) == "float64"


def test_sentinels_elevation_sign_and_midnight_clipping() -> None:
    sentinels = [
        -99.9,
        -99.99,
        -999.0,
        -999.999,
        -9999.0,
        999.0,
        9999.0,
        float(np.float32(-99.9)),
        float(np.float32(-99.99)),
        float(np.float32(-999.999)),
    ]
    records = [
        {
            "dataTime": f"2024-01-{idx + 1:02d}T00:00:00",
            "dataValue": val,
            "unitCode": "m",
            "datatypeCode": "GGZ",
            "datatypeDescription": "GPRS-Water Level",
        }
        for idx, val in enumerate(sentinels)
    ]
    records.extend(
        [
            {
                "dataTime": "2024-02-01T00:00:00",
                "dataValue": -6.25,
                "unitCode": "m",
                "datatypeCode": "GGZ",
                "datatypeDescription": "GPRS-Water Level",
            },
            {
                "dataTime": "2024-02-01T06:00:00",
                "dataValue": -0.0,
                "unitCode": "m",
                "datatypeCode": "GGZ",
                "datatypeDescription": "GPRS-Water Level",
            },
            {
                "dataTime": "2024-02-02T00:00:00",
                "dataValue": -1.75,
                "unitCode": "m",
                "datatypeCode": "HGZ",
                "datatypeDescription": "MANUAL-Water Level",
            },
            {
                "dataTime": "2024-02-03T00:00:00",
                "dataValue": 8.5,
                "unitCode": "m",
                "datatypeCode": "HGZ",
                "datatypeDescription": "MANUAL-Water Level",
            },
            {
                "dataTime": "2024-02-04T00:00:00",
                "dataValue": 310.4,
                "unitCode": "m",
                "datatypeCode": "MSL",
                "datatypeDescription": "Manual Water Level MSL",
            },
            {
                "dataTime": "2024-02-05T00:00:00",
                "dataValue": 312.1,
                "unitCode": "m",
                "datatypeCode": "MS4",
                "datatypeDescription": "Telemetric Water Level MSL",
            },
            {
                "dataTime": "2024-02-06T00:00:00",
                "dataValue": 315.0,
                "unitCode": "m",
                "datatypeCode": "CUSTOM",
                "datatypeDescription": "Water level in m amsl",
            },
            {
                "dataTime": "2024-02-07T00:00:00",
                "dataValue": -4.0,
                "unitCode": "m",
                "datatypeCode": "GGZ",
                "datatypeDescription": "GPRS-Water Level",
            },
        ]
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        df_default = normalize_station_records(
            records,
            "ST_01",
            start=pd.Timestamp("2024-01-01"),
            end=pd.Timestamp("2024-02-06"),
            end_inclusive_day=True,
            mode="all",
            include_elevation=False,
        )
        df_with_elev = normalize_station_records(
            records,
            "ST_01",
            start=pd.Timestamp("2024-01-01"),
            end=pd.Timestamp("2024-02-06"),
            end_inclusive_day=True,
            mode="all",
            include_elevation=True,
        )

    assert caught == []
    assert list(df_default.columns) == CACHE_COLUMNS
    assert len(df_default) == len(sentinels) + 4
    assert df_default["datetime"].max() == pd.Timestamp("2024-02-03 00:00:00")

    sentinel_rows = df_default.iloc[: len(sentinels)]
    assert sentinel_rows["depth_m"].isna().all()
    assert sentinel_rows["raw_value"].notna().all()

    tele_row = df_default.loc[df_default["datetime"] == pd.Timestamp("2024-02-01 00:00:00")].iloc[0]
    assert tele_row["mode"] == "Telemetric"
    assert tele_row["raw_value"] == pytest.approx(-6.25)
    assert tele_row["depth_m"] == pytest.approx(6.25)

    zero_row = df_default.loc[df_default["datetime"] == pd.Timestamp("2024-02-01 06:00:00")].iloc[0]
    assert zero_row["depth_m"] == 0.0
    assert not np.signbit(zero_row["depth_m"])

    artesian_row = df_default.loc[
        df_default["datetime"] == pd.Timestamp("2024-02-02 00:00:00")
    ].iloc[0]
    assert artesian_row["mode"] == "Manual"
    assert artesian_row["raw_value"] == pytest.approx(-1.75)
    assert artesian_row["depth_m"] == pytest.approx(-1.75)

    manual_pos = df_default.loc[
        df_default["datetime"] == pd.Timestamp("2024-02-03 00:00:00")
    ].iloc[0]
    assert manual_pos["depth_m"] == pytest.approx(8.5)

    assert len(df_with_elev) == len(sentinels) + 7
    elev_rows = df_with_elev.loc[df_with_elev["datatype_code"].isin({"MSL", "MS4", "CUSTOM"})]
    assert len(elev_rows) == 3
    assert elev_rows["depth_m"].isna().all()
    assert elev_rows["raw_value"].tolist() == [310.4, 312.1, 315.0]

    filtered_from_cache = filter_cached_observations(
        df_with_elev,
        start=pd.Timestamp("2024-01-01"),
        end=pd.Timestamp("2024-02-06"),
        end_inclusive_day=True,
        mode="all",
        include_elevation=False,
    )
    pd.testing.assert_frame_equal(filtered_from_cache, df_default)

    tele_only = filter_cached_observations(df_with_elev, mode="telemetric", include_elevation=False)
    assert set(tele_only["mode"]) == {"Telemetric"}
    assert "MS4" not in set(tele_only["datatype_code"])

    manual_only = filter_cached_observations(df_with_elev, mode="manual", include_elevation=False)
    assert set(manual_only["mode"]) == {"Manual"}
    assert "MSL" not in set(manual_only["datatype_code"])


def test_dedup_mode_resolution_and_attach_catalog_metadata() -> None:
    modes = resolve_mode(
        pd.Series(["GGZ", "GGD", "MS4", "HGZ", "MSL", "OTHER"]),
        fallback_mode="manual",
    )
    assert modes.tolist() == [
        "Telemetric",
        "Telemetric",
        "Telemetric",
        "Manual",
        "Manual",
        "Manual",
    ]

    records = [
        {
            "dataTime": "2024-05-01T00:00:00",
            "dataValue": -5.0,
            "unitCode": "m",
            "datatypeCode": "GGZ",
        },
        {
            "dataTime": "2024-05-01T00:00:00",
            "dataValue": -5.5,
            "unitCode": "m",
            "datatypeCode": "GGZ",
        },
        {
            "dataTime": "2024-04-01T00:00:00",
            "dataValue": 4.2,
            "unitCode": "m",
            "datatypeCode": "UNKNOWN",
        },
    ]
    obs_a = normalize_station_records(records, "ST_KNOWN")
    obs_b = normalize_station_records(records[:1], "ST_UNCATALOGED")
    combined = pd.concat([obs_a, obs_b], ignore_index=True)

    catalog_df = pd.DataFrame(
        [
            {
                "station_code": "ST_KNOWN",
                "station_name": "Known Well",
                "agency": "CGWB",
                "latitude": 21.15,
                "longitude": 79.09,
                "mode": "Manual",
                "well_type": "Piezometer",
                "well_depth_m": 50.0,
                "aquifer_type": "Basalt",
            }
        ]
    )
    enriched = attach_catalog_metadata(combined, catalog_df)
    assert list(enriched.columns) == GROUNDWATER_COLUMNS
    assert len(enriched) == 3

    known_rows = enriched.loc[enriched["station_code"] == "ST_KNOWN"].reset_index(drop=True)
    assert known_rows.loc[0, "mode"] == "Manual"
    assert known_rows.loc[1, "depth_m"] == pytest.approx(5.5)
    assert known_rows.loc[1, "station_name"] == "Known Well"
    assert known_rows.loc[1, "agency"] == "CGWB"
    assert known_rows.loc[1, "latitude"] == pytest.approx(21.15)
    assert known_rows.loc[1, "well_depth_m"] == pytest.approx(50.0)

    unk_row = enriched.loc[enriched["station_code"] == "ST_UNCATALOGED"].iloc[0]
    assert unk_row["station_name"] is None
    assert unk_row["agency"] is None
    assert pd.isna(unk_row["latitude"])
    assert pd.isna(unk_row["longitude"])
    assert pd.isna(unk_row["well_depth_m"])
    assert unk_row["well_type"] is None
    assert unk_row["aquifer_type"] is None


def test_non_msl_amsl_elevation_with_null_or_sentinel_not_leaked_on_cache_readback() -> None:
    records = [
        {
            "dataTime": "2024-03-01T00:00:00",
            "dataValue": None,
            "unitCode": "m",
            "datatypeCode": "CUSTOM_NULL",
            "datatypeDescription": "Water level in m amsl",
        },
        {
            "dataTime": "2024-03-02T00:00:00",
            "dataValue": -999.0,
            "unitCode": "m",
            "datatypeCode": "CUSTOM_SENT",
            "datatypeDescription": "Groundwater Level (AMSL)",
        },
        {
            "dataTime": "2024-03-03T00:00:00",
            "dataValue": -999.0,
            "unitCode": "m",
            "datatypeCode": "GGZ",
            "datatypeDescription": "GPRS-Water Level",
        },
        {
            "dataTime": "2024-03-04T00:00:00",
            "dataValue": -7.5,
            "unitCode": "m",
            "datatypeCode": "GGZ",
            "datatypeDescription": "GPRS-Water Level",
        },
    ]

    cached = normalize_station_records(records, "ST_ELEV", include_elevation=True)
    assert list(cached.columns) == CACHE_COLUMNS
    assert cached["is_elevation"].tolist() == [True, True, False, False]

    readback_no_elev = filter_cached_observations(cached, include_elevation=False)
    assert readback_no_elev["datatype_code"].tolist() == ["GGZ", "GGZ"]
    assert readback_no_elev["datetime"].tolist() == [
        pd.Timestamp("2024-03-03 00:00:00"),
        pd.Timestamp("2024-03-04 00:00:00"),
    ]
    assert pd.isna(readback_no_elev.loc[0, "depth_m"])
    assert readback_no_elev.loc[1, "depth_m"] == pytest.approx(7.5)

    readback_with_elev = filter_cached_observations(cached, include_elevation=True)
    assert len(readback_with_elev) == 4

    public = attach_catalog_metadata(readback_no_elev, None)
    assert list(public.columns) == GROUNDWATER_COLUMNS
    assert "is_elevation" not in public.columns


def test_non_finite_raw_values_masked_and_backfill_telemetric_recomputes_depth() -> None:
    records = [
        {
            "dataTime": "2024-06-01T00:00:00",
            "dataValue": float("inf"),
            "unitCode": "m",
            "datatypeCode": "GGZ",
        },
        {
            "dataTime": "2024-06-02T00:00:00",
            "dataValue": float("-inf"),
            "unitCode": "m",
            "datatypeCode": "HGZ",
        },
    ]
    normalized = normalize_station_records(records, "ST_INF")
    assert normalized["depth_m"].isna().all()
    assert np.isposinf(normalized.loc[0, "raw_value"])
    assert np.isneginf(normalized.loc[1, "raw_value"])

    obs_df = pd.DataFrame(
        [
            {
                "station_code": "ST_TELE",
                "datetime": pd.Timestamp("2024-06-01 00:00:00"),
                "depth_m": -12.5,
                "raw_value": -12.5,
                "unit": "m",
                "datatype_code": "UNK",
                "mode": None,
                "is_elevation": False,
            },
            {
                "station_code": "ST_TELE",
                "datetime": pd.Timestamp("2024-06-02 00:00:00"),
                "depth_m": -0.0,
                "raw_value": -0.0,
                "unit": "m",
                "datatype_code": "UNK",
                "mode": None,
                "is_elevation": False,
            },
            {
                "station_code": "ST_TELE",
                "datetime": pd.Timestamp("2024-06-03 00:00:00"),
                "depth_m": np.nan,
                "raw_value": 310.0,
                "unit": "m",
                "datatype_code": "CUSTOM_AMSL",
                "mode": None,
                "is_elevation": True,
            },
            {
                "station_code": "ST_TELE",
                "datetime": pd.Timestamp("2024-06-04 00:00:00"),
                "depth_m": np.nan,
                "raw_value": -999.0,
                "unit": "m",
                "datatype_code": "UNK",
                "mode": None,
                "is_elevation": False,
            },
            {
                "station_code": "ST_TELE",
                "datetime": pd.Timestamp("2024-06-05 00:00:00"),
                "depth_m": float("-inf"),
                "raw_value": float("-inf"),
                "unit": "m",
                "datatype_code": "UNK",
                "mode": None,
                "is_elevation": False,
            },
            {
                "station_code": "ST_MAN",
                "datetime": pd.Timestamp("2024-06-01 00:00:00"),
                "depth_m": -1.5,
                "raw_value": -1.5,
                "unit": "m",
                "datatype_code": "UNK",
                "mode": None,
                "is_elevation": False,
            },
        ]
    )
    catalog_df = pd.DataFrame(
        [
            {"station_code": "ST_TELE", "mode": "Telemetric"},
            {"station_code": "ST_MAN", "mode": "Manual"},
        ]
    )
    filled = backfill_missing_mode(obs_df, catalog_df)
    assert filled.loc[0, "mode"] == "Telemetric"
    assert filled.loc[0, "depth_m"] == pytest.approx(12.5)
    assert filled.loc[1, "depth_m"] == 0.0
    assert not np.signbit(filled.loc[1, "depth_m"])
    assert pd.isna(filled.loc[2, "depth_m"])
    assert pd.isna(filled.loc[3, "depth_m"])
    assert pd.isna(filled.loc[4, "depth_m"])
    assert filled.loc[5, "mode"] == "Manual"
    assert filled.loc[5, "depth_m"] == pytest.approx(-1.5)
