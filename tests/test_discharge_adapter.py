from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from wrislib.core.transforms import seasonal_summary
from wrislib.discharge.adapter import (
    CUSEC_TO_CUMECS,
    DISCHARGE_COLUMNS,
    _parse_nwdp_timestamps,
    attach_catalog_metadata,
    filter_cached_observations,
    normalize_nwdp_records,
    normalize_wris_records,
    validate_mode,
)


def test_validate_mode() -> None:
    assert validate_mode("ALL") == "all"
    assert validate_mode("Manual") == "manual"
    assert validate_mode("telemetric") == "telemetric"
    with pytest.raises(ValueError, match="Invalid mode"):
        validate_mode("daily")


def test_nwdp_schemas_units_sentinels_and_raw_spikes() -> None:
    records = [
        {
            "Station": "Karad",
            "Data Acquisition Time": "15-07-2025 08:00",
            "Manual Daily River Water Discharge (m3/sec)": "125.5",
        },
        {
            "Station": "Karad",
            "Data Acquisition Time": "16-07-2025 08:00",
            "Manual Daily River Water Discharge (m3/sec)": "-999.0",
        },
        {
            "Station": "Karad",
            "Data Acquisition Time": "17-07-2025 08:00",
            "Manual Daily River Water Discharge (m3/sec)": "NaN",
        },
        {
            "Station": "Karad",
            "Data Acquisition Time": "18-07-2025 08:00",
            "Manual Daily River Water Discharge (m3/sec)": "-4.2",
        },
        {
            "Station": "Karad",
            "Data Acquisition Time": "19-07-2025 08:00",
            "Manual Daily River Water Discharge (m3/sec)": "850891.0",
        },
    ]
    df = normalize_nwdp_records(
        records,
        "ST001",
        mode="Manual",
        start=pd.Timestamp("2025-07-01"),
        end=pd.Timestamp("2025-07-31"),
        end_inclusive_day=True,
    )
    assert len(df) == 5
    assert df.loc[0, "datetime"] == pd.Timestamp("2025-07-15 08:00:00")
    assert df.loc[0, "discharge_cumecs"] == pytest.approx(125.5)
    assert df.loc[0, "raw_unit"] == "m3/sec"
    assert df.loc[0, "source"] == "nwdp"
    assert pd.isna(df.loc[1, "discharge_cumecs"])
    assert df.loc[1, "raw_value"] == pytest.approx(-999.0)
    assert pd.isna(df.loc[2, "discharge_cumecs"])
    assert pd.isna(df.loc[2, "raw_value"])
    assert df.loc[3, "discharge_cumecs"] == pytest.approx(-4.2)
    assert df.loc[4, "discharge_cumecs"] == pytest.approx(850891.0)


def test_nwdp_dynamic_cusec_header_and_date_only_schemas() -> None:
    cusec_records = [
        {
            "Site": "TestSite",
            "Date": "05-08-2024",
            "Discharge (cusec)": "1000.0",
        }
    ]
    df = normalize_nwdp_records(cusec_records, "BIH01", mode="Manual")
    assert len(df) == 1
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-08-05 00:00:00")
    assert df.loc[0, "raw_unit"] == "cusec"
    assert df.loc[0, "raw_value"] == pytest.approx(1000.0)
    assert df.loc[0, "discharge_cumecs"] == pytest.approx(1000.0 * CUSEC_TO_CUMECS)


def test_exact_duplicates_dropped_but_conflicting_values_kept() -> None:
    records = [
        {
            "Station": "Abna",
            "Data Acquisition Time": "01-09-2026 08:00",
            "Manual Daily River Water Discharge (m3/sec)": "0.0",
        },
        {
            "Station": "Abna",
            "Data Acquisition Time": "01-09-2026 08:00",
            "Manual Daily River Water Discharge (m3/sec)": "0.0",
        },
        {
            "Station": "Abna",
            "Data Acquisition Time": "01-09-2026 08:00",
            "Manual Daily River Water Discharge (m3/sec)": "8.663",
        },
    ]
    df = normalize_nwdp_records(records, "MP01", mode="Manual")
    assert len(df) == 2
    assert sorted(df["discharge_cumecs"].tolist()) == pytest.approx([0.0, 8.663])


def test_wris_cusec_float32_sentinel_and_end_plus_one_clip() -> None:
    records = [
        {
            "dataTime": "2025-06-01T08:00:00",
            "dataValue": 35.3146667,
            "unitCode": "cusec",
            "datatypeCode": "IQ0",
        },
        {
            "dataTime": "2025-06-02T08:00:00",
            "dataValue": float(np.float32(-999.99)),
            "unitCode": "m3/sec",
            "datatypeCode": "QOB",
        },
        {
            "dataTime": "2025-06-04T00:00:00",
            "dataValue": 50.0,
            "unitCode": "m3/sec",
            "datatypeCode": "QOB",
        },
    ]
    df = normalize_wris_records(
        records,
        "WR01",
        start=pd.Timestamp("2025-06-01"),
        end=pd.Timestamp("2025-06-03"),
        end_inclusive_day=True,
    )
    assert len(df) == 2
    assert df.loc[0, "mode"] == "Telemetric"
    assert df.loc[0, "discharge_cumecs"] == pytest.approx(1.0, rel=1e-5)
    assert df.loc[0, "source"] == "wris"
    assert df.loc[1, "mode"] == "Manual"
    assert pd.isna(df.loc[1, "discharge_cumecs"])


def test_filter_cached_normalizes_pandas_string_dtype_and_attaches_metadata() -> None:
    cached = pd.DataFrame(
        {
            "station_code": pd.Series(["ST001"], dtype="string"),
            "datetime": pd.Series([pd.Timestamp("2025-07-15 08:00:00")]),
            "discharge_cumecs": pd.Series([12.5], dtype="float64"),
            "raw_value": pd.Series([12.5], dtype="float64"),
            "raw_unit": pd.Series(["m3/sec"], dtype="string"),
            "mode": pd.Series(["Manual"], dtype="string"),
            "source": pd.Series(["nwdp"], dtype="string"),
        }
    )
    filtered = filter_cached_observations(cached, mode="manual")
    for col in ("station_code", "raw_unit", "mode", "source"):
        assert filtered[col].dtype == object

    cat = pd.DataFrame(
        [
            {
                "station_code": "ST001",
                "station_name": "Karad",
                "agency": "CWC",
                "river": "Krishna",
                "latitude": 17.285,
                "longitude": 74.181,
                "mode": "Manual",
            }
        ]
    )
    out = attach_catalog_metadata(filtered, cat)
    assert list(out.columns) == DISCHARGE_COLUMNS
    assert out.loc[0, "river"] == "Krishna"
    assert out["station_code"].dtype == object
    assert out["river"].dtype == object


def test_parse_nwdp_timestamps_per_row_mixed_dmy_iso_and_slash() -> None:
    mixed = pd.Series(
        [
            "2025-07-01 08:00:00",
            "02-07-2025 08:00",
            "3-7-2025 8:00",
            "04/07/2025 08:00",
            "12-01-2025",
            None,
        ]
    )
    parsed = _parse_nwdp_timestamps(mixed)
    assert parsed.iloc[0] == pd.Timestamp("2025-07-01 08:00:00")
    assert parsed.iloc[1] == pd.Timestamp("2025-07-02 08:00:00")
    assert parsed.iloc[2] == pd.Timestamp("2025-07-03 08:00:00")
    assert parsed.iloc[3] == pd.Timestamp("2025-07-04 08:00:00")
    assert parsed.iloc[4] == pd.Timestamp("2025-01-12 00:00:00")
    assert pd.isna(parsed.iloc[5])


def test_seasonal_summary_blocks_mixed_raw_units_only_for_raw_value() -> None:
    df = pd.DataFrame(
        {
            "station_code": ["S1", "S1"],
            "datetime": [pd.Timestamp("2024-07-01"), pd.Timestamp("2024-07-02")],
            "discharge_cumecs": [10.0, 20.0],
            "raw_value": [10.0, 706.29],
            "raw_unit": ["m3/sec", "cusec"],
            "mode": ["Manual", "Manual"],
            "source": ["wris", "wris"],
        }
    )
    std = seasonal_summary(df)
    assert std.loc[0, "value"] == pytest.approx(15.0)
    with pytest.raises(ValueError, match="mixed raw_unit"):
        seasonal_summary(df, value_col="raw_value")
