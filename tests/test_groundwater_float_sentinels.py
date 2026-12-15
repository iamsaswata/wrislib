import numpy as np
import pandas as pd
import pytest

from wrislib.adapters.engine import _apply_groundwater_read_filters
from wrislib.adapters.groundwater import GroundwaterAdapter, repair_cached_sentinels


def test_station_sentinel_matches_only_exact_representations():
    decimals = [-99.9, -99.99, -999.0, -999.999, -9999.0, 999.0, 9999.0]
    values = []
    expected_na = []
    for decimal in decimals:
        binary = float(np.float32(decimal))
        values.extend([decimal, binary, np.nextafter(binary, -np.inf), np.nextafter(binary, np.inf)])
        expected_na.extend([True, True, False, False])
    records = [
        {"dataTime": f"2024-01-{i:02d}", "dataValue": value, "datatypeCode": "GGZ"}
        for i, value in enumerate(values, start=1)
    ]
    result = GroundwaterAdapter().normalize_station_records(records, "S")
    assert result.raw_value.tolist() == values
    assert result.depth_m.isna().tolist() == expected_na
    is_sentinel = pd.Series(expected_na)
    assert (result.loc[is_sentinel, "qc_flag"] == "SENTINEL_VALUE").all()
    assert result.loc[~is_sentinel, "depth_m"].tolist() == [abs(v) for v, na in zip(values, expected_na) if not na]


@pytest.mark.parametrize("normalize_sign", [True, False])
def test_cached_sentinel_repair_preserves_raw_elevations_and_coordinate_flags(normalize_sign):
    adapter = GroundwaterAdapter()
    binary = -999.9990234375
    rows = [
        {"dataTime": f"2024-01-0{i}", "dataValue": value, "datatypeCode": code}
        for i, (code, value) in enumerate([("GGZ", binary), ("MS4", binary), ("GGZ", -3.0)], start=1)
    ]
    cached = adapter.normalize_station_records(rows, "S", include_elevation=True)
    cached.loc[0, "depth_m"] = abs(binary)
    cached.loc[0, "qc_flag"] = "INVALID_COORDS,EXCEEDS_WELL_DEPTH,EXTREME_DEPTH,FLATLINE"
    cached.index = [0, 0, 1]
    result = _apply_groundwater_read_filters(
        cached, adapter, start=pd.Timestamp("2024-01-01"), end=pd.Timestamp("2024-01-31"),
        include_elevation=True, normalize_sign=normalize_sign,
    )
    assert cached.depth_m.iloc[0] == abs(binary)
    assert result.raw_value.tolist() == [binary, binary, -3.0]
    assert result.depth_m.isna().tolist() == [True, True, False]
    assert result.depth_m.iloc[2] == (3.0 if normalize_sign else -3.0)
    assert result.qc_flag.iloc[:2].tolist() == ["SENTINEL_VALUE,INVALID_COORDS", "NON_DEPTH_DATATYPE"]
    pd.testing.assert_frame_equal(result, repair_cached_sentinels(result))
