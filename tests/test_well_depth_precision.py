import numpy as np
import pandas as pd
import pytest

from wrislib.adapters.engine import _apply_groundwater_read_filters, _enrich_station_chunk
from wrislib.adapters.groundwater import GroundwaterAdapter

LIMIT = 12.6
PROJECTED = float(np.float32(LIMIT))
META = dict(state="Kerala", district="PALAKKAD", agency="CGWB", station_name="Agali_1",
            latitude=11.1, longitude=76.6, well_depth_m=12.1)


def reading(depth):
    return dict(dataTime="2024-02-02T06:00:00", dataValue=-depth, datatypeCode="GGZ",
                datatypeDescription="GPRS-Water Level", unitCode="m")


def station(depth, normalize_sign=True):
    frame = GroundwaterAdapter().normalize_station_records(
        [reading(depth)], "CGWBNG0394", normalize_sign=normalize_sign,
    )
    return _enrich_station_chunk(frame, META, normalize_sign=normalize_sign)


def test_palakkad_station_and_district_agree_at_well_depth_limit():
    district = GroundwaterAdapter().normalize_records([dict(
        reading(LIMIT), stationCode="CGWBNG0394", stationName="Agali_1", wellDepth=12.1,
        state="Kerala", district="PALAKKAD", agencyName="CGWB", unit="m",
        dataAcquisitionMode="Telemetric", latitude=11.1, longitude=76.6,
    )])
    projected = station(PROJECTED)
    assert pd.isna(district.qc_flag.iloc[0]) and pd.isna(projected.qc_flag.iloc[0])
    assert district.depth_m.iloc[0] == LIMIT
    assert projected.depth_m.iloc[0] == PROJECTED and projected.raw_value.iloc[0] == -PROJECTED
    assert station(PROJECTED, normalize_sign=False).qc_flag.iloc[0] == "NEGATIVE_DEPTH"


def test_actual_excess_keeps_flag():
    depths = [
        np.nextafter(PROJECTED, LIMIT),
        np.nextafter(PROJECTED, np.inf),
        float(np.nextafter(np.float32(LIMIT), np.float32(np.inf))),
        12.601,
    ]
    for depth in depths:
        assert depth > LIMIT
        assert station(depth).qc_flag.iloc[0] == "EXCEEDS_WELL_DEPTH"


@pytest.mark.parametrize("old,expected", [
    ("EXCEEDS_WELL_DEPTH", None),
    ("INVALID_COORDS,EXCEEDS_WELL_DEPTH,FLATLINE", "INVALID_COORDS,FLATLINE"),
])
def test_read_old_cache_without_altering_measurements_or_other_flags(old, expected):
    stale = station(PROJECTED)
    stale["qc_flag"] = old
    result = _apply_groundwater_read_filters(
        stale, GroundwaterAdapter(), start=pd.Timestamp("2024-01-01"), end=pd.Timestamp("2024-12-31"),
    )
    assert result.qc_flag.iloc[0] == expected
    assert result.depth_m.iloc[0] == PROJECTED
    assert stale.qc_flag.iloc[0] == old


def test_offline_station_cache_corrects_old_flag_only_in_result(tmp_path):
    import wrislib
    from wrislib.core.cache import ChunkCache

    old = station(PROJECTED)
    old["qc_flag"] = "EXCEEDS_WELL_DEPTH"
    cache = ChunkCache(tmp_path)
    path = cache.write("groundwater", ("station", "CGWBNG0394"), 2024, old)
    before = path.read_bytes()
    result = wrislib.groundwater(
        station="CGWBNG0394", start=2024, end=2024, cache_dir=tmp_path,
        catalog_url=tmp_path / "missing.parquet", offline=True, progress=False,
    )
    assert result.attrs["chunks_cached"] == 1
    assert pd.isna(result.qc_flag.iloc[0])
    assert result.depth_m.iloc[0] == PROJECTED
    assert path.read_bytes() == before
