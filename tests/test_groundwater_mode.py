from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

import wrislib
from wrislib.adapters.engine import _apply_groundwater_read_filters, _enrich_station_chunk
from wrislib.adapters.groundwater import (
    GROUNDWATER_COLUMNS,
    GroundwaterAdapter,
    repair_cached_modes,
    resolve_groundwater_mode,
)
from wrislib.core.cache import ChunkCache
from wrislib.exceptions import DataNotAvailableError


class FakeWrisClient:
    def __init__(
        self,
        dataset_handler: Any = None,
        master_handler: Any = None,
    ) -> None:
        self._dataset_handler = dataset_handler
        self._master_handler = master_handler

    def post_dataset(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        if self._dataset_handler is None:
            return []
        return self._dataset_handler(path, params)

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        if self._master_handler is None:
            return []
        return self._master_handler(path, json_body)

    def close(self) -> None:
        return None


def _gw_record(
    *,
    station_code: str = "211830078330001",
    station_name: str = "Khangaon",
    data_time: str = "2002-05-20T00:00:00",
    data_value: Any = 6.4,
    mode: Any = "Telemetric",
    datatype_code: Any = "HGZ",
    description: str | None = None,
    agency: str = "CGWB",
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
        "tehsil": "Katol",
        "block": "Katol",
        "village": station_name,
        "latitude": 21.3083,
        "longitude": 78.55,
        "wellType": "Dug Well",
        "wellDepth": 18.0,
        "wellAquiferType": "Basalt",
        "stationStatus": "Active",
    }


def _nagpur_2002_records() -> list[dict[str, Any]]:
    return [
        _gw_record(
            station_code="211830078330001",
            station_name="Khangaon",
            data_time="2002-01-10T00:00:00",
            data_value=4.8,
            mode="Telemetric",
            datatype_code="HGZ",
        ),
        _gw_record(
            station_code="211830078330001",
            station_name="Khangaon",
            data_time="2002-05-20T00:00:00",
            data_value=8.2,
            mode="Telemetric",
            datatype_code="HGZ",
        ),
        _gw_record(
            station_code="204443079041101",
            station_name="Singori",
            data_time="2002-01-10T00:00:00",
            data_value=3.9,
            mode="Manual",
            datatype_code="HGZ",
        ),
        _gw_record(
            station_code="204443079041101",
            station_name="Singori",
            data_time="2002-05-20T00:00:00",
            data_value=6.1,
            mode="Manual",
            datatype_code="HGZ",
        ),
    ]


def test_resolve_groundwater_mode_precedence_and_fallback() -> None:
    df = pd.DataFrame(
        {
            "datatype_code": [
                "HGZ",
                " hgd ",
                "msl",
                "GGZ",
                " ggs ",
                "MS4",
                "WLX",
                "WLM",
                "WL_CUSTOM",
                "WL_BLANK",
                None,
                "",
            ],
            "mode": [
                "Telemetric",
                None,
                "Telemetric",
                "Manual",
                "",
                "Manual",
                "Telemetric",
                " manual ",
                "Custom",
                "   ",
                "Manual",
                np.nan,
            ],
        },
        index=[0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
    )
    resolved = resolve_groundwater_mode(df)
    assert resolved.tolist() == [
        "Manual",
        "Manual",
        "Manual",
        "Telemetric",
        "Telemetric",
        "Telemetric",
        "Telemetric",
        "Manual",
        "Custom",
        None,
        "Manual",
        None,
    ]
    assert list(resolved.index) == list(df.index)


def test_repair_cached_modes_noop_and_mutation_safety() -> None:
    canonical = pd.DataFrame({"datatype_code": ["HGZ", "GGZ", None], "mode": ["Manual", "Telemetric", None]})
    assert repair_cached_modes(canonical) is canonical

    conflicting = pd.DataFrame(
        {"datatype_code": ["HGZ", "MS4", "WLX"], "mode": ["Telemetric", "Manual", "  "]},
        index=[0, 0, 1],
    )
    repaired = repair_cached_modes(conflicting)
    assert repaired is not conflicting
    assert conflicting["mode"].tolist() == ["Telemetric", "Manual", "  "]
    assert repaired["mode"].tolist() == ["Manual", "Telemetric", None]


def test_unknown_and_missing_datatype_code_mode_handling() -> None:
    adapter = GroundwaterAdapter()
    records = [
        _gw_record(
            station_code="S_UNK_MAN",
            data_time="2024-01-01T00:00:00",
            data_value=5.0,
            mode="Manual",
            datatype_code="WLM",
            description="Custom Manual Level",
        ),
        _gw_record(
            station_code="S_UNK_TELE",
            data_time="2024-01-01T00:00:00",
            data_value=-6.0,
            mode="Telemetric",
            datatype_code="WLX",
            description="Custom Telemetric Level",
        ),
        _gw_record(
            station_code="S_UNK_NONE_DEPTH",
            data_time="2024-01-01T00:00:00",
            data_value=4.2,
            mode=None,
            datatype_code="WLU",
            description="Custom Unlabeled Level",
        ),
        _gw_record(
            station_code="S_MISS_BLANK_DEPTH",
            data_time="2024-01-01T00:00:00",
            data_value=3.7,
            mode="   ",
            datatype_code=None,
            description="Unlabeled Level",
        ),
        _gw_record(
            station_code="S_UNK_NONE_ELEV",
            data_time="2024-01-01T00:00:00",
            data_value=310.0,
            mode=None,
            datatype_code="WLE",
            description="Elevation (AMSL)",
        ),
        _gw_record(
            station_code="S_UNK_MAN_ELEV",
            data_time="2024-01-01T00:00:00",
            data_value=305.0,
            mode="Manual",
            datatype_code="",
            description="Elevation (AMSL)",
        ),
        _gw_record(
            station_code="S_UNK_TELE_ELEV",
            data_time="2024-01-01T00:00:00",
            data_value=302.0,
            mode="Telemetric",
            datatype_code="",
            description="Elevation (AMSL)",
        ),
    ]

    all_depth = adapter.normalize_records(records, mode="all", include_elevation=False).set_index("station_code")
    assert all_depth.loc["S_UNK_MAN", "mode"] == "Manual"
    assert all_depth.loc["S_UNK_TELE", "mode"] == "Telemetric"
    assert all_depth.loc["S_UNK_TELE", "depth_m"] == pytest.approx(6.0)
    assert all_depth.loc["S_UNK_NONE_DEPTH", "mode"] is None
    assert all_depth.loc["S_MISS_BLANK_DEPTH", "mode"] is None

    all_elev = adapter.normalize_records(records, mode="all", include_elevation=True).set_index("station_code")
    assert all_elev.loc["S_UNK_NONE_ELEV", "mode"] is None
    assert all_elev.loc["S_UNK_MAN_ELEV", "mode"] == "Manual"
    assert all_elev.loc["S_UNK_TELE_ELEV", "mode"] == "Telemetric"

    manual_depth = adapter.normalize_records(records, mode="manual", include_elevation=False)
    assert manual_depth["station_code"].tolist() == ["S_UNK_MAN"]

    manual_elev = adapter.normalize_records(records, mode="manual", include_elevation=True)
    assert sorted(manual_elev["station_code"].tolist()) == ["S_UNK_MAN", "S_UNK_MAN_ELEV"]

    tele_depth = adapter.normalize_records(records, mode="telemetric", include_elevation=False)
    assert tele_depth["station_code"].tolist() == ["S_UNK_TELE"]

    tele_elev = adapter.normalize_records(records, mode="telemetric", include_elevation=True)
    assert sorted(tele_elev["station_code"].tolist()) == ["S_UNK_TELE", "S_UNK_TELE_ELEV"]


def test_nagpur_2002_district_and_station_queries_agree_without_mixed_warning(
    tmp_path: Path,
) -> None:
    district_rows = _nagpur_2002_records()
    station_rows = [
        {
            "dataTime": "2002-01-10T00:00:00",
            "dataValue": 4.8,
            "unitCode": "m",
            "datatypeCode": "HGZ",
            "datatypeDescription": "MANUAL-Water Level",
        },
        {
            "dataTime": "2002-05-20T00:00:00",
            "dataValue": 8.2,
            "unitCode": "m",
            "datatypeCode": "HGZ",
            "datatypeDescription": "MANUAL-Water Level",
        },
    ]

    catalog_path = tmp_path / "catalog.parquet"
    pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "211830078330001",
                "station_name": "Khangaon",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Wainganga",
                "latitude": 21.3083,
                "longitude": 78.55,
                "mode": "Telemetric",
                "well_type": "Dug Well",
                "well_depth_m": 18.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            }
        ]
    ).to_parquet(catalog_path, index=False)

    client = FakeWrisClient(
        dataset_handler=lambda path, params: district_rows,
        master_handler=lambda path, body: station_rows,
    )
    cache_dir = tmp_path / "nagpur_2002_cache"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        df_all = wrislib.groundwater(
            district="Nagpur",
            start=2002,
            end=2002,
            mode="all",
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )
    assert not [w for w in caught if issubclass(w.category, UserWarning)]
    assert list(df_all.columns) == GROUNDWATER_COLUMNS
    assert len(df_all) == 4
    assert (df_all["mode"] == "Manual").all()
    assert (df_all["mode"] == "Telemetric").sum() == 0

    df_manual = wrislib.groundwater(
        district="Nagpur",
        start=2002,
        end=2002,
        mode="manual",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    expected_manual = df_all.loc[df_all["mode"] == "Manual"].reset_index(drop=True)
    pd.testing.assert_frame_equal(df_manual, expected_manual)

    df_tele = wrislib.groundwater(
        district="Nagpur",
        start=2002,
        end=2002,
        mode="telemetric",
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    assert df_tele.empty
    assert list(df_tele.columns) == GROUNDWATER_COLUMNS

    with warnings.catch_warnings(record=True) as st_caught:
        warnings.simplefilter("always")
        df_station = wrislib.groundwater(
            station="211830078330001",
            start=2002,
            end=2002,
            cache_dir=cache_dir,
            catalog_url=catalog_path,
            progress=False,
            client=client,
        )
    assert not [w for w in st_caught if issubclass(w.category, UserWarning)]
    assert len(df_station) == 2
    assert (df_station["mode"] == "Manual").all()
    khangaon_district = df_all.loc[df_all["station_code"] == "211830078330001"].reset_index(drop=True)
    assert df_station["mode"].tolist() == khangaon_district["mode"].tolist()
    assert df_station["depth_m"].tolist() == pytest.approx(khangaon_district["depth_m"].tolist())


def test_legacy_cached_parquet_repairs_conflicting_hgz_mode_and_exports_match(
    tmp_path: Path,
) -> None:
    adapter = GroundwaterAdapter()
    legacy_chunk = adapter.normalize_records(
        _nagpur_2002_records(),
        start=pd.Timestamp("2002-01-01"),
        end=pd.Timestamp("2002-12-31"),
        mode="all",
        include_elevation=True,
    )
    khangaon_mask = legacy_chunk["station_code"] == "211830078330001"
    legacy_chunk.loc[khangaon_mask, "mode"] = "Telemetric"
    assert set(legacy_chunk["mode"]) == {"Manual", "Telemetric"}

    cache_dir = tmp_path / "legacy_mode_cache"
    cache = ChunkCache(cache_dir=cache_dir)
    cache.write(
        "groundwater",
        ("admin", "Maharashtra", "Nagpur", "CGWB"),
        2002,
        legacy_chunk,
        groundwater_date_split=True,
    )

    parquet_out = tmp_path / "nagpur_2002.parquet"
    csv_out = tmp_path / "nagpur_2002.csv"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        df_all = wrislib.groundwater(
            district="Nagpur",
            start=2002,
            end=2002,
            mode="all",
            offline=True,
            cache_dir=cache_dir,
            progress=False,
            out=parquet_out,
        )
    assert not [w for w in caught if issubclass(w.category, UserWarning)]
    assert len(df_all) == 4
    assert (df_all["mode"] == "Manual").all()
    assert (df_all["mode"] == "Telemetric").sum() == 0

    df_csv_run = wrislib.groundwater(
        district="Nagpur",
        start=2002,
        end=2002,
        mode="all",
        offline=True,
        cache_dir=cache_dir,
        progress=False,
        out=csv_out,
    )
    pd.testing.assert_frame_equal(df_all, df_csv_run)

    pq_df = pd.read_parquet(parquet_out)
    assert pq_df["mode"].tolist() == df_all["mode"].tolist()
    assert pq_df["station_code"].tolist() == df_all["station_code"].tolist()

    csv_df = pd.read_csv(csv_out, dtype={"station_code": str})
    assert csv_df["mode"].tolist() == df_all["mode"].tolist()
    assert csv_df["station_code"].tolist() == df_all["station_code"].tolist()

    df_manual = wrislib.groundwater(
        district="Nagpur",
        start=2002,
        end=2002,
        mode="manual",
        offline=True,
        cache_dir=cache_dir,
        progress=False,
    )
    pd.testing.assert_frame_equal(
        df_manual,
        df_all.loc[df_all["mode"] == "Manual"].reset_index(drop=True),
    )

    df_tele = wrislib.groundwater(
        district="Nagpur",
        start=2002,
        end=2002,
        mode="telemetric",
        offline=True,
        cache_dir=cache_dir,
        progress=False,
    )
    assert df_tele.empty


def test_khangaon_2023_coinciding_hgz_and_ggz_preserved_and_warns_mixed(
    tmp_path: Path,
) -> None:
    shared_ts = "2023-05-20T00:00:00"
    rows = [
        _gw_record(
            station_code="211830078330001",
            station_name="Khangaon",
            data_time=shared_ts,
            data_value=9.4,
            mode="Telemetric",
            datatype_code="HGZ",
        ),
        _gw_record(
            station_code="211830078330001",
            station_name="Khangaon",
            data_time=shared_ts,
            data_value=-9.1,
            mode="Telemetric",
            datatype_code="GGZ",
        ),
    ]
    client = FakeWrisClient(dataset_handler=lambda path, params: rows)
    cache_dir = tmp_path / "khangaon_2023_cache"

    with pytest.warns(UserWarning, match="mixes Manual"):
        df_all = wrislib.groundwater(
            district="Nagpur",
            start=2023,
            end=2023,
            mode="all",
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )

    assert len(df_all) == 2
    by_code = df_all.set_index("datatype_code")
    assert by_code.loc["HGZ", "mode"] == "Manual"
    assert by_code.loc["HGZ", "depth_m"] == pytest.approx(9.4)
    assert by_code.loc["GGZ", "mode"] == "Telemetric"
    assert by_code.loc["GGZ", "depth_m"] == pytest.approx(9.1)

    with warnings.catch_warnings(record=True) as man_caught:
        warnings.simplefilter("always")
        df_manual = wrislib.groundwater(
            district="Nagpur",
            start=2023,
            end=2023,
            mode="manual",
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )
    assert not [w for w in man_caught if issubclass(w.category, UserWarning)]
    assert df_manual["datatype_code"].tolist() == ["HGZ"]
    assert df_manual["mode"].tolist() == ["Manual"]

    with warnings.catch_warnings(record=True) as tele_caught:
        warnings.simplefilter("always")
        df_tele = wrislib.groundwater(
            district="Nagpur",
            start=2023,
            end=2023,
            mode="telemetric",
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )
    assert not [w for w in tele_caught if issubclass(w.category, UserWarning)]
    assert df_tele["datatype_code"].tolist() == ["GGZ"]
    assert df_tele["mode"].tolist() == ["Telemetric"]


def test_enrich_station_chunk_does_not_overwrite_canonical_mode() -> None:
    adapter = GroundwaterAdapter()
    hgz_chunk = adapter.normalize_station_records(
        [
            {
                "dataTime": "2002-05-20T00:00:00",
                "dataValue": 8.2,
                "unitCode": "m",
                "datatypeCode": "HGZ",
                "datatypeDescription": "MANUAL-Water Level",
            }
        ],
        "211830078330001",
    )
    hgz_chunk.loc[0, "mode"] = "Telemetric"
    enriched = _enrich_station_chunk(
        hgz_chunk,
        {"station_name": "Khangaon", "mode": "Telemetric", "agency": "CGWB"},
    )
    assert enriched.loc[0, "mode"] == "Manual"
    assert enriched.loc[0, "station_name"] == "Khangaon"

    filtered = _apply_groundwater_read_filters(
        hgz_chunk,
        adapter,
        start=pd.Timestamp("2002-01-01"),
        end=pd.Timestamp("2002-12-31"),
        mode="manual",
        normalize_sign=False,
    )
    assert len(filtered) == 1
    assert filtered.loc[0, "mode"] == "Manual"
    assert filtered.loc[0, "depth_m"] == pytest.approx(8.2)


def _spatial_mode_catalog_parquet(tmp_path: Path) -> Path:
    catalog_path = tmp_path / "spatial_mode_catalog.parquet"
    pd.DataFrame(
        [
            {
                "dataset": "groundwater",
                "station_code": "211830078330001",
                "station_name": "Khangaon",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Wardha",
                "latitude": 21.3083,
                "longitude": 78.55,
                "mode": "Telemetric",
                "well_type": "Dug Well",
                "well_depth_m": 18.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            },
            {
                "dataset": "groundwater",
                "station_code": "204443079041101",
                "station_name": "Singori",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Weinganga",
                "latitude": 20.7453,
                "longitude": 79.0697,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 14.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            },
            {
                "dataset": "groundwater",
                "station_code": "211900078340001",
                "station_name": "Khangaon State",
                "agency": "Maharashtra GW",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Godavari",
                "sub_basin": "Wardha",
                "latitude": 21.31,
                "longitude": 78.552,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 16.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            },
            {
                "dataset": "groundwater",
                "station_code": "215000079300001",
                "station_name": "Outside Narmada",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "basin": "Narmada",
                "sub_basin": "Narmada Upper",
                "latitude": 21.85,
                "longitude": 79.45,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 15.0,
                "aquifer_type": "Basalt",
                "station_status": "Active",
            },
        ]
    ).to_parquet(catalog_path, index=False)
    return catalog_path


def _spatial_mode_dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    year = str(params["startdate"])[:4]
    agency = params["agencyName"]
    if year == "2002" and agency == "CGWB":
        return [
            _gw_record(
                station_code="211830078330001",
                station_name="Khangaon",
                data_time="2002-01-10T00:00:00",
                data_value=4.8,
                mode="Telemetric",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="211830078330001",
                station_name="Khangaon",
                data_time="2002-05-20T00:00:00",
                data_value=8.2,
                mode="Telemetric",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="211830078330001",
                station_name="Khangaon",
                data_time="2002-08-25T00:00:00",
                data_value=2.4,
                mode="Telemetric",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="211830078330001",
                station_name="Khangaon",
                data_time="2002-11-15T00:00:00",
                data_value=5.1,
                mode="Telemetric",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="204443079041101",
                station_name="Singori",
                data_time="2002-01-10T00:00:00",
                data_value=3.9,
                mode="Manual",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="204443079041101",
                station_name="Singori",
                data_time="2002-05-20T00:00:00",
                data_value=6.1,
                mode="Manual",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="215000079300001",
                station_name="Outside Narmada",
                data_time="2002-01-10T00:00:00",
                data_value=7.0,
                mode="Manual",
                datatype_code="HGZ",
            ),
        ]
    if year == "2002" and agency == "Maharashtra GW":
        return [
            _gw_record(
                station_code="211900078340001",
                station_name="Khangaon State",
                data_time="2002-01-10T00:00:00",
                data_value=5.5,
                mode="Manual",
                datatype_code="HGZ",
                agency="Maharashtra GW",
            ),
            _gw_record(
                station_code="211900078340001",
                station_name="Khangaon State",
                data_time="2002-05-20T00:00:00",
                data_value=9.0,
                mode="Manual",
                datatype_code="HGZ",
                agency="Maharashtra GW",
            ),
        ]
    if year == "2023" and agency == "CGWB":
        return [
            _gw_record(
                station_code="211830078330001",
                station_name="Khangaon",
                data_time="2023-01-10T00:00:00",
                data_value=5.2,
                mode="Telemetric",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="211830078330001",
                station_name="Khangaon",
                data_time="2023-05-20T00:00:00",
                data_value=9.4,
                mode="Telemetric",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="211830078330001",
                station_name="Khangaon",
                data_time="2023-05-20T00:00:00",
                data_value=-9.1,
                mode="Telemetric",
                datatype_code="GGZ",
            ),
            _gw_record(
                station_code="211830078330001",
                station_name="Khangaon",
                data_time="2023-05-21T00:00:00",
                data_value=-9.3,
                mode="Telemetric",
                datatype_code="GGZ",
            ),
            _gw_record(
                station_code="204443079041101",
                station_name="Singori",
                data_time="2023-05-20T00:00:00",
                data_value=6.7,
                mode="Manual",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="215000079300001",
                station_name="Outside Narmada",
                data_time="2023-05-20T00:00:00",
                data_value=7.3,
                mode="Manual",
                datatype_code="HGZ",
            ),
            _gw_record(
                station_code="215000079300001",
                station_name="Outside Narmada",
                data_time="2023-05-20T00:00:00",
                data_value=-7.5,
                mode="Telemetric",
                datatype_code="GGZ",
            ),
        ]
    if year == "2023" and agency == "Maharashtra GW":
        return [
            _gw_record(
                station_code="211900078340001",
                station_name="Khangaon State",
                data_time="2023-05-20T00:00:00",
                data_value=8.0,
                mode="Manual",
                datatype_code="HGZ",
                agency="Maharashtra GW",
            ),
            _gw_record(
                station_code="211900078340001",
                station_name="Khangaon State",
                data_time="2023-05-20T00:00:00",
                data_value=-8.4,
                mode="Telemetric",
                datatype_code="GGZ",
                agency="Maharashtra GW",
            ),
        ]
    return []


@pytest.mark.parametrize(
    ("route_name", "route_kwargs", "expected_stations"),
    [
        ("near", {"near": (21.3083, 78.55, 10.0)}, {"211830078330001"}),
        ("bbox", {"bbox": (78.50, 21.25, 78.60, 21.35)}, {"211830078330001"}),
        ("sub_basin", {"sub_basin": "Wardha"}, {"211830078330001"}),
        ("basin", {"basin": "Godavari"}, {"211830078330001", "204443079041101"}),
    ],
)
@pytest.mark.parametrize("year", [2002, 2023])
def test_catalog_routes_mode_filtering_matches_all_fresh_and_cached(
    tmp_path: Path,
    route_name: str,
    route_kwargs: dict[str, Any],
    expected_stations: set[str],
    year: int,
) -> None:
    catalog_path = _spatial_mode_catalog_parquet(tmp_path)
    client = FakeWrisClient(dataset_handler=_spatial_mode_dataset_handler)
    expected_cols = (
        [*GROUNDWATER_COLUMNS, "basin", "sub_basin", "distance_km"]
        if route_name == "near"
        else [*GROUNDWATER_COLUMNS, "basin", "sub_basin"]
    )

    fresh_cache_all = tmp_path / f"fresh_{route_name}_{year}_all"
    fresh_cache_manual = tmp_path / f"fresh_{route_name}_{year}_manual"
    fresh_cache_tele = tmp_path / f"fresh_{route_name}_{year}_tele"

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        df_all_fresh = wrislib.groundwater(
            start=year,
            end=year,
            mode="all",
            cache_dir=fresh_cache_all,
            catalog_url=catalog_path,
            progress=False,
            client=client,
            **route_kwargs,
        )
    df_manual_fresh = wrislib.groundwater(
        start=year,
        end=year,
        mode="manual",
        cache_dir=fresh_cache_manual,
        catalog_url=catalog_path,
        progress=False,
        client=client,
        **route_kwargs,
    )
    df_tele_fresh = wrislib.groundwater(
        start=year,
        end=year,
        mode="telemetric",
        cache_dir=fresh_cache_tele,
        catalog_url=catalog_path,
        progress=False,
        client=client,
        **route_kwargs,
    )

    assert list(df_all_fresh.columns) == expected_cols
    assert list(df_manual_fresh.columns) == expected_cols
    assert list(df_tele_fresh.columns) == expected_cols
    assert set(df_all_fresh["station_code"]) == expected_stations
    assert set(df_all_fresh["agency"]) == {"CGWB"}
    assert "215000079300001" not in set(df_all_fresh["station_code"])
    assert "211900078340001" not in set(df_all_fresh["station_code"])

    expected_manual = df_all_fresh.loc[df_all_fresh["mode"] == "Manual"].reset_index(drop=True)
    expected_tele = df_all_fresh.loc[df_all_fresh["mode"] == "Telemetric"].reset_index(drop=True)
    pd.testing.assert_frame_equal(df_manual_fresh, expected_manual)
    pd.testing.assert_frame_equal(df_tele_fresh, expected_tele)

    khangaon_manual = df_manual_fresh.loc[df_manual_fresh["station_code"] == "211830078330001"]
    khangaon_tele = df_tele_fresh.loc[df_tele_fresh["station_code"] == "211830078330001"]
    if year == 2002:
        assert len(khangaon_manual) == 4
        assert df_tele_fresh.empty
    else:
        assert len(khangaon_manual) == 2
        assert len(khangaon_tele) == 2

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        df_all_cached = wrislib.groundwater(
            start=year,
            end=year,
            mode="all",
            offline=True,
            cache_dir=fresh_cache_all,
            catalog_url=catalog_path,
            progress=False,
            **route_kwargs,
        )
    df_manual_cached = wrislib.groundwater(
        start=year,
        end=year,
        mode="manual",
        offline=True,
        cache_dir=fresh_cache_all,
        catalog_url=catalog_path,
        progress=False,
        **route_kwargs,
    )
    df_tele_cached = wrislib.groundwater(
        start=year,
        end=year,
        mode="telemetric",
        offline=True,
        cache_dir=fresh_cache_all,
        catalog_url=catalog_path,
        progress=False,
        **route_kwargs,
    )

    assert df_all_cached.attrs["chunks_cached"] > 0
    assert df_all_cached.attrs["chunks_fetched"] == 0
    assert df_manual_cached.attrs["chunks_cached"] > 0
    assert df_manual_cached.attrs["chunks_fetched"] == 0
    assert df_tele_cached.attrs["chunks_cached"] > 0
    assert df_tele_cached.attrs["chunks_fetched"] == 0
    pd.testing.assert_frame_equal(df_all_cached, df_all_fresh)
    pd.testing.assert_frame_equal(df_manual_cached, expected_manual)
    pd.testing.assert_frame_equal(df_tele_cached, expected_tele)


def test_near_upgraded_well_manual_history_agency_bounds_and_station_discovery(
    tmp_path: Path,
) -> None:
    catalog_path = _spatial_mode_catalog_parquet(tmp_path)
    client = FakeWrisClient(dataset_handler=_spatial_mode_dataset_handler)
    cache_dir = tmp_path / "near_khangaon_2002_cache"

    df_manual = wrislib.groundwater(
        near=(21.3083, 78.55, 10.0),
        start=2002,
        end=2002,
        mode="manual",
        cache_dir=cache_dir,
        catalog_url=catalog_path,
        progress=False,
        client=client,
    )
    assert len(df_manual) == 4
    assert set(df_manual["station_code"]) == {"211830078330001"}
    assert set(df_manual["mode"]) == {"Manual"}
    assert set(df_manual["agency"]) == {"CGWB"}
    assert df_manual["depth_m"].tolist() == pytest.approx([4.8, 8.2, 2.4, 5.1])
    assert df_manual["distance_km"].iloc[0] == pytest.approx(0.0, abs=1e-6)

    df_all_agencies = wrislib.groundwater(
        near=(21.3083, 78.55, 10.0),
        start=2002,
        end=2002,
        agency="all",
        mode="manual",
        cache_dir=cache_dir,
        catalog_url=catalog_path,
        progress=False,
        client=client,
    )
    assert len(df_all_agencies) == 6
    assert set(df_all_agencies["station_code"]) == {"211830078330001", "211900078340001"}
    assert set(df_all_agencies["agency"]) == {"CGWB", "Maharashtra GW"}
    assert "204443079041101" not in set(df_all_agencies["station_code"])
    assert "215000079300001" not in set(df_all_agencies["station_code"])

    with pytest.raises(DataNotAvailableError) as exc_info:
        wrislib.groundwater(
            basin="Cauvery",
            start=2002,
            end=2002,
            mode="manual",
            catalog_url=catalog_path,
            progress=False,
            client=client,
        )
    assert "Check the area and agency." in str(exc_info.value)
    assert "and mode" not in str(exc_info.value)

    st_manual_basin = wrislib.stations(
        "groundwater",
        basin="Godavari",
        mode="manual",
        catalog_url=catalog_path,
    )
    assert sorted(st_manual_basin["station_code"].tolist()) == [
        "204443079041101",
        "211900078340001",
    ]

    st_manual_near_cgwb = wrislib.stations(
        "groundwater",
        near=(21.3083, 78.55, 10.0),
        agency="CGWB",
        mode="manual",
        catalog_url=catalog_path,
    )
    assert st_manual_near_cgwb.empty

    st_tele_near_cgwb = wrislib.stations(
        "groundwater",
        near=(21.3083, 78.55, 10.0),
        agency="CGWB",
        mode="telemetric",
        catalog_url=catalog_path,
    )
    assert st_tele_near_cgwb["station_code"].tolist() == ["211830078330001"]
