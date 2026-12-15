from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import pytest

from wrislib.adapters.groundwater import GROUNDWATER_COLUMNS, GroundwaterAdapter


def _synthetic_record(
    *,
    station_code: str = "ST001",
    data_time: str = "2024-01-01T00:00:00",
    data_value: Any = -5.0,
    mode: str = "Telemetric",
    datatype_code: str | None = "GGZ",
    description: str | None = None,
    agency: str = "CGWB",
    latitude: Any = 21.1458,
    longitude: Any = 79.0882,
    well_depth: Any = 30.0,
    tehsil: Any = "NAGPUR",
    block: Any = "NAGPUR",
    village: Any = "TestVillage",
    well_type: Any = "Piezometer",
    aquifer_type: Any = "Unconfined",
) -> dict[str, Any]:
    if description is None:
        if datatype_code == "MSL":
            resolved_desc = "Manual Water Level - AMSL"
        elif datatype_code == "MS4":
            resolved_desc = "GPRS Water Level - AMSL4"
        elif datatype_code == "GGZ":
            resolved_desc = "GPRS-Water Level"
        else:
            resolved_desc = "MANUAL-Water Level"
    else:
        resolved_desc = description
    return {
        "stationCode": station_code,
        "stationName": f"Station {station_code}",
        "dataTime": data_time,
        "dataValue": data_value,
        "unit": "m",
        "dataAcquisitionMode": mode,
        "datatypeCode": datatype_code,
        "description": resolved_desc,
        "agencyName": agency,
        "state": "Maharashtra",
        "district": "Nagpur",
        "tehsil": tehsil,
        "block": block,
        "village": village,
        "latitude": latitude,
        "longitude": longitude,
        "wellType": well_type,
        "wellDepth": well_depth,
        "wellAquiferType": aquifer_type,
        "stationStatus": "Active",
    }


def test_telemetric_2024_fixture_sign_flip_and_sentinels(sample_loader: Any) -> None:
    payload = sample_loader("gw_cgwb_json_2024_sample.json")
    adapter = GroundwaterAdapter()

    df = adapter.normalize_records(payload["data"])

    assert list(df.columns) == GROUNDWATER_COLUMNS
    assert len(df) == 500
    assert (df["mode"] == "Telemetric").all()
    assert (df["raw_value"] < 0).all()
    assert (df["depth_m"] > 0).all()
    assert np.allclose(df["depth_m"], -df["raw_value"])
    assert df["tehsil"].isna().all()
    assert df["qc_flag"].isna().all()
    assert str(df["qc_flag"].dtype) == "object"


def test_manual_2018_fixture_preserves_positive_depth_and_cleans_sentinels(
    sample_loader: Any,
) -> None:
    payload = sample_loader("gw_cgwb_json_2018_manual_check.json")
    adapter = GroundwaterAdapter()

    df = adapter.normalize_records(payload["data"])

    assert list(df.columns) == GROUNDWATER_COLUMNS
    assert len(df) == 220
    assert (df["mode"] == "Manual").all()
    assert np.allclose(df["depth_m"], df["raw_value"])
    assert (df["depth_m"] > 0).all()
    assert "" not in set(df["aquifer_type"].dropna().tolist())
    assert (df["qc_flag"] == "EXCEEDS_WELL_DEPTH").sum() == 2


def test_off_by_one_enddate_clipping_on_station_and_dataset_fixtures(
    sample_loader: Any,
) -> None:
    adapter = GroundwaterAdapter()

    station_payload = sample_loader("verified_station_data_nagpur.json")
    raw_station_times = [row["dataTime"] for row in station_payload["data"]]
    assert "2024-01-06T00:00:00" in raw_station_times

    station_df = adapter.normalize_station_records(
        station_payload["data"],
        "CGWBNG0558",
        start=pd.Timestamp("2024-01-01"),
        end=pd.Timestamp("2024-01-05"),
    )
    assert len(station_df) == 20
    assert station_df["datetime"].max() == pd.Timestamp("2024-01-05 18:00:00")
    assert pd.Timestamp("2024-01-06 00:00:00") not in set(station_df["datetime"])
    assert (station_df["station_code"] == "CGWBNG0558").all()
    assert (station_df["mode"] == "Telemetric").all()
    assert (station_df["depth_m"] > 0).all()
    assert np.allclose(station_df["depth_m"], -station_df["raw_value"])
    assert station_df["qc_flag"].isna().all()

    dataset_payload = sample_loader("gw_cgwb_json_2024_sample.json")
    dataset_df = adapter.normalize_records(
        dataset_payload["data"],
        start=pd.Timestamp("2024-01-01"),
        end=pd.Timestamp("2024-01-05"),
    )
    assert len(dataset_df) == 20
    assert dataset_df["datetime"].max() == pd.Timestamp("2024-01-05 18:00:00")
    assert pd.Timestamp("2024-01-06 00:00:00") not in set(dataset_df["datetime"])


def test_mode_filtering_and_validation(sample_loader: Any) -> None:
    tele_records = sample_loader("gw_cgwb_json_2024_sample.json")["data"]
    manual_records = sample_loader("gw_cgwb_json_2018_manual_check.json")["data"]
    combined = tele_records + manual_records
    adapter = GroundwaterAdapter()

    df_all = adapter.normalize_records(combined, mode="all")
    assert len(df_all) == 720

    df_tele = adapter.normalize_records(combined, mode="telemetric")
    assert len(df_tele) == 500
    assert (df_tele["mode"] == "Telemetric").all()

    df_manual = adapter.normalize_records(combined, mode="manual")
    assert len(df_manual) == 220
    assert (df_manual["mode"] == "Manual").all()

    with pytest.raises(ValueError, match="Invalid mode"):
        adapter.normalize_records(combined, mode="satellite")


def test_sentinel_cleanup_and_zero_sign_normalization() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _synthetic_record(
            station_code="S_TEXT_1",
            data_value=-0.0,
            tehsil=" - ",
            block="",
            village="Not Available",
            well_type="N/A",
            aquifer_type="not_available",
        ),
        _synthetic_record(
            station_code="S_TEXT_2",
            data_value=0.0,
            tehsil="NA",
            block="null",
            village="None",
            well_type="   ",
            aquifer_type="NOT AVAILABLE",
        ),
    ]
    df = adapter.normalize_records(records)
    assert df.loc[0, "depth_m"] == 0.0
    assert not np.signbit(df.loc[0, "depth_m"])
    for idx in (0, 1):
        for col in ("tehsil", "block", "village", "well_type", "aquifer_type"):
            assert pd.isna(df.loc[idx, col])


def test_qc_flags_negative_exceeds_extreme_and_missing() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _synthetic_record(
            station_code="S2",
            data_time="2024-01-01T00:00:00",
            data_value=-10.5,
            mode="Telemetric",
            well_depth=10.0,
        ),
        _synthetic_record(
            station_code="S3",
            data_time="2024-01-01T00:00:00",
            data_value=-10.51,
            mode="Telemetric",
            well_depth=10.0,
        ),
        _synthetic_record(
            station_code="S4",
            data_time="2024-01-01T00:00:00",
            data_value=-550.0,
            mode="Telemetric",
            well_depth=100.0,
        ),
        _synthetic_record(
            station_code="S5",
            data_time="2024-01-01T00:00:00",
            data_value=-550.0,
            mode="Telemetric",
            well_depth=None,
        ),
        _synthetic_record(
            station_code="S6",
            data_time="2024-01-01T00:00:00",
            data_value=None,
            mode="Telemetric",
            well_depth=20.0,
        ),
        _synthetic_record(
            station_code="S_ZERO_WD",
            data_time="2024-01-01T00:00:00",
            data_value=-8.0,
            well_depth=0.0,
        ),
        _synthetic_record(
            station_code="S_NEG_WD",
            data_time="2024-01-01T00:00:00",
            data_value=-8.0,
            well_depth=-5.0,
        ),
    ]

    df = adapter.normalize_records(records).set_index("station_code")
    assert pd.isna(df.loc["S2", "qc_flag"])
    assert df.loc["S3", "qc_flag"] == "EXCEEDS_WELL_DEPTH"
    assert df.loc["S4", "qc_flag"] == "EXCEEDS_WELL_DEPTH,EXTREME_DEPTH"
    assert df.loc["S5", "qc_flag"] == "EXTREME_DEPTH"
    assert df.loc["S6", "qc_flag"] == "MISSING_VALUE"
    assert pd.isna(df.loc["S6", "depth_m"])
    assert pd.isna(df.loc["S_ZERO_WD", "well_depth_m"])
    assert pd.isna(df.loc["S_ZERO_WD", "qc_flag"])
    assert pd.isna(df.loc["S_NEG_WD", "well_depth_m"])
    assert pd.isna(df.loc["S_NEG_WD", "qc_flag"])

    neg_df = adapter.normalize_records(
        [
            _synthetic_record(
                station_code="S1",
                data_time="2024-01-01T00:00:00",
                data_value=-2.5,
                mode="Telemetric",
                well_depth=20.0,
            )
        ],
        normalize_sign=False,
    )
    assert neg_df.loc[0, "depth_m"] == pytest.approx(-2.5)
    assert neg_df.loc[0, "qc_flag"] == "NEGATIVE_DEPTH"


def test_bihar_positive_ggz_stays_positive_and_ok() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _synthetic_record(
            station_code="BR_001",
            data_time="2024-01-01T00:00:00",
            data_value=7.0,
            mode="Telemetric",
            datatype_code="GGZ",
            agency="Bihar GW",
            well_depth=40.0,
        )
    ]

    df = adapter.normalize_records(records)
    assert len(df) == 1
    assert df.loc[0, "depth_m"] == pytest.approx(7.0)
    assert df.loc[0, "raw_value"] == pytest.approx(7.0)
    assert pd.isna(df.loc[0, "qc_flag"])


def test_numeric_sentinel_values_set_nan_depth_and_flag() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _synthetic_record(
            station_code="KL_SENT",
            data_time="2024-01-01T00:00:00",
            data_value=-99.90,
            mode="Telemetric",
            datatype_code="GGZ",
            agency="Kerala GW",
            well_depth=20.0,
        ),
        _synthetic_record(
            station_code="SENT_9999",
            data_time="2024-01-01T00:00:00",
            data_value=-9999.0,
            mode="Manual",
            datatype_code="HGZ",
            well_depth=20.0,
        ),
        _synthetic_record(
            station_code="SENT_POS_999",
            data_time="2024-01-01T00:00:00",
            data_value=999.0,
            mode="Manual",
            datatype_code="HGZ",
            well_depth=20.0,
        ),
    ]

    df = adapter.normalize_records(records).set_index("station_code")
    assert pd.isna(df.loc["KL_SENT", "depth_m"])
    assert df.loc["KL_SENT", "raw_value"] == pytest.approx(-99.9)
    assert df.loc["KL_SENT", "qc_flag"] == "SENTINEL_VALUE"
    assert pd.isna(df.loc["SENT_9999", "depth_m"])
    assert df.loc["SENT_9999", "qc_flag"] == "SENTINEL_VALUE"
    assert pd.isna(df.loc["SENT_POS_999", "depth_m"])
    assert df.loc["SENT_POS_999", "qc_flag"] == "SENTINEL_VALUE"

    df_raw = adapter.normalize_records(records, normalize_sign=False).set_index("station_code")
    assert pd.isna(df_raw.loc["KL_SENT", "depth_m"])
    assert df_raw.loc["KL_SENT", "raw_value"] == pytest.approx(-99.9)
    assert df_raw.loc["KL_SENT", "qc_flag"] == "SENTINEL_VALUE"


def test_zero_island_and_out_of_india_coords() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _synthetic_record(
            station_code="ZERO_ISLAND",
            data_time="2024-01-01T00:00:00",
            data_value=-6.3,
            latitude=0.0,
            longitude=0.0,
        ),
        _synthetic_record(
            station_code="OUT_BOUNDS",
            data_time="2024-01-01T00:00:00",
            data_value=-4.1,
            latitude=45.0,
            longitude=79.0,
        ),
        _synthetic_record(
            station_code="MISSING_COORDS",
            data_time="2024-01-01T00:00:00",
            data_value=-5.0,
            latitude=None,
            longitude=None,
        ),
    ]

    df = adapter.normalize_records(records).set_index("station_code")
    assert pd.isna(df.loc["ZERO_ISLAND", "latitude"])
    assert pd.isna(df.loc["ZERO_ISLAND", "longitude"])
    assert df.loc["ZERO_ISLAND", "depth_m"] == pytest.approx(6.3)
    assert df.loc["ZERO_ISLAND", "qc_flag"] == "INVALID_COORDS"

    assert df.loc["OUT_BOUNDS", "latitude"] == pytest.approx(45.0)
    assert df.loc["OUT_BOUNDS", "longitude"] == pytest.approx(79.0)
    assert df.loc["OUT_BOUNDS", "depth_m"] == pytest.approx(4.1)
    assert df.loc["OUT_BOUNDS", "qc_flag"] == "INVALID_COORDS"

    assert pd.isna(df.loc["MISSING_COORDS", "latitude"])
    assert pd.isna(df.loc["MISSING_COORDS", "longitude"])
    assert pd.isna(df.loc["MISSING_COORDS", "qc_flag"])


def test_empty_records_and_deduplication() -> None:
    adapter = GroundwaterAdapter()
    empty = adapter.normalize_records([])
    assert empty.empty
    assert list(empty.columns) == GROUNDWATER_COLUMNS
    assert str(empty["datetime"].dtype) == "datetime64[ns]"

    dup_a = _synthetic_record(station_code="DUP1", data_time="2024-01-01T00:00:00", data_value=-4.0)
    dup_b = _synthetic_record(station_code="DUP1", data_time="2024-01-01T00:00:00", data_value=-4.5)
    df = adapter.normalize_records([dup_a, dup_b])
    assert len(df) == 1
    assert df.loc[0, "depth_m"] == pytest.approx(4.5)


def test_elevation_rows_msl_and_ms4_excluded_by_default_and_flagged_when_included() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _synthetic_record(
            station_code="GOA1",
            data_time="2024-01-01T00:00:00",
            data_value=-5.2,
            mode="Telemetric",
            datatype_code="GGZ",
        ),
        _synthetic_record(
            station_code="GOA1",
            data_time="2024-01-01T00:00:00",
            data_value=42.8,
            mode="Manual",
            datatype_code="MSL",
            description="Manual Water Level - AMSL",
            well_depth=20.0,
        ),
        _synthetic_record(
            station_code="GOA_MS4",
            data_time="2024-01-01T00:00:00",
            data_value=112.4,
            mode="Telemetric",
            datatype_code="MS4",
            description="GPRS Water Level - AMSL4",
            well_depth=20.0,
        ),
        _synthetic_record(
            station_code="GOA2",
            data_time="2024-01-02T00:00:00",
            data_value=38.5,
            mode="Manual",
            datatype_code="",
            description="Elevation (AMSL)",
            well_depth=20.0,
        ),
    ]

    df_default = adapter.normalize_records(records)
    assert len(df_default) == 1
    assert df_default.loc[0, "datatype_code"] == "GGZ"
    assert df_default.loc[0, "depth_m"] == pytest.approx(5.2)

    df_with_elev = adapter.normalize_records(records, include_elevation=True)
    assert len(df_with_elev) == 4
    elev_rows = df_with_elev.loc[df_with_elev["datatype_code"] != "GGZ"]
    assert len(elev_rows) == 3
    assert elev_rows["depth_m"].isna().all()
    assert (elev_rows["qc_flag"] == "NON_DEPTH_DATATYPE").all()
    assert sorted(elev_rows["raw_value"].tolist()) == pytest.approx([38.5, 42.8, 112.4])

    df_raw_with_elev = adapter.normalize_records(
        records,
        normalize_sign=False,
        include_elevation=True,
    )
    elev_raw_rows = df_raw_with_elev.loc[df_raw_with_elev["datatype_code"] != "GGZ"]
    assert elev_raw_rows["depth_m"].isna().all()
    assert (elev_raw_rows["qc_flag"] == "NON_DEPTH_DATATYPE").all()

    station_records = [
        {
            "dataTime": "2024-01-01T00:00:00",
            "dataValue": -4.0,
            "unitCode": "m",
            "datatypeCode": "GGZ",
            "datatypeDescription": "GPRS-Water Level",
        },
        {
            "dataTime": "2024-01-01T00:00:00",
            "dataValue": 55.0,
            "unitCode": "m",
            "datatypeCode": "MSL",
            "datatypeDescription": "Manual Water Level - AMSL",
        },
        {
            "dataTime": "2024-01-01T06:00:00",
            "dataValue": 120.5,
            "unitCode": "m",
            "datatypeCode": "MS4",
            "datatypeDescription": "GPRS Water Level - AMSL4",
        },
    ]
    st_default = adapter.normalize_station_records(station_records, "ST_GOA")
    assert len(st_default) == 1
    assert st_default.loc[0, "depth_m"] == pytest.approx(4.0)

    st_elev = adapter.normalize_station_records(
        station_records,
        "ST_GOA",
        include_elevation=True,
    )
    assert len(st_elev) == 3
    st_msl_row = st_elev.loc[st_elev["datatype_code"] == "MSL"].iloc[0]
    assert pd.isna(st_msl_row["depth_m"])
    assert st_msl_row["raw_value"] == pytest.approx(55.0)
    assert st_msl_row["qc_flag"] == "NON_DEPTH_DATATYPE"
    st_ms4_row = st_elev.loc[st_elev["datatype_code"] == "MS4"].iloc[0]
    assert pd.isna(st_ms4_row["depth_m"])
    assert st_ms4_row["raw_value"] == pytest.approx(120.5)
    assert st_ms4_row["qc_flag"] == "NON_DEPTH_DATATYPE"
    assert st_ms4_row["mode"] == "Telemetric"


def test_runtime_coordinate_repair_and_state_bbox_qc_flag() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _synthetic_record(
            station_code="SWAPPED_MH",
            data_time="2024-01-01T00:00:00",
            data_value=-6.2,
            latitude=79.0882,
            longitude=21.1458,
        ),
        {
            **_synthetic_record(
                station_code="WRONG_STATE_TS",
                data_time="2024-01-01T00:00:00",
                data_value=-11.5,
                latitude=37.91,
                longitude=77.05,
            ),
            "state": "Telangana",
            "district": "Hyderabad",
        },
    ]

    df = adapter.normalize_records(records).set_index("station_code")
    assert df.loc["SWAPPED_MH", "latitude"] == pytest.approx(21.1458)
    assert df.loc["SWAPPED_MH", "longitude"] == pytest.approx(79.0882)
    assert pd.isna(df.loc["SWAPPED_MH", "qc_flag"])
    assert df.loc["WRONG_STATE_TS", "qc_flag"] == "INVALID_COORDS"


def test_sign_normalization_preserves_manual_artesian_and_exceeds_with_normalize_sign_false() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _synthetic_record(
            station_code="ARTESIAN_MAN",
            data_time="2024-01-01T00:00:00",
            data_value=-1.75,
            mode="Manual",
            datatype_code="HGZ",
            well_depth=25.0,
        ),
        _synthetic_record(
            station_code="TELE_NEG",
            data_time="2024-01-01T00:00:00",
            data_value=-25.0,
            mode="Telemetric",
            datatype_code="GGZ",
            well_depth=10.0,
        ),
    ]

    df_norm = adapter.normalize_records(records, normalize_sign=True).set_index("station_code")
    assert df_norm.loc["ARTESIAN_MAN", "depth_m"] == pytest.approx(-1.75)
    assert df_norm.loc["ARTESIAN_MAN", "qc_flag"] == "NEGATIVE_DEPTH"
    assert df_norm.loc["TELE_NEG", "depth_m"] == pytest.approx(25.0)
    assert df_norm.loc["TELE_NEG", "qc_flag"] == "EXCEEDS_WELL_DEPTH"

    df_raw = adapter.normalize_records(records, normalize_sign=False).set_index("station_code")
    assert df_raw.loc["TELE_NEG", "depth_m"] == pytest.approx(-25.0)
    assert df_raw.loc["TELE_NEG", "qc_flag"] == "NEGATIVE_DEPTH,EXCEEDS_WELL_DEPTH"
