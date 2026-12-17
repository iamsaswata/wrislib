from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import wrislib


def _sample_timeseries_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "station_name": "Nagpur Central",
                "state": "Maharashtra",
                "district": "Nagpur",
                "agency": "CGWB",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "datetime": pd.Timestamp("2023-07-10 00:00:00"),
                "depth_m": 6.0,
                "mode": "Telemetric",
            },
            {
                "station_code": "ST1",
                "station_name": "Nagpur Central",
                "state": "Maharashtra",
                "district": "Nagpur",
                "agency": "CGWB",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "datetime": pd.Timestamp("2023-07-10 12:00:00"),
                "depth_m": 8.0,
                "mode": "Telemetric",
            },
            {
                "station_code": "ST1",
                "station_name": "Nagpur Central",
                "state": "Maharashtra",
                "district": "Nagpur",
                "agency": "CGWB",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "datetime": pd.Timestamp("2023-11-15 06:00:00"),
                "depth_m": 4.0,
                "mode": "Telemetric",
            },
            {
                "station_code": "ST1",
                "station_name": "Nagpur Central",
                "state": "Maharashtra",
                "district": "Nagpur",
                "agency": "CGWB",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "datetime": pd.Timestamp("2024-01-20 06:00:00"),
                "depth_m": 5.0,
                "mode": "Telemetric",
            },
            {
                "station_code": "ST1",
                "station_name": "Nagpur Central",
                "state": "Maharashtra",
                "district": "Nagpur",
                "agency": "CGWB",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "datetime": pd.Timestamp("2024-04-15 06:00:00"),
                "depth_m": 9.0,
                "mode": "Telemetric",
            },
            {
                "station_code": "ST2",
                "station_name": "Wardha East",
                "state": "Maharashtra",
                "district": "Wardha",
                "agency": "CGWB",
                "latitude": 20.7453,
                "longitude": 78.6022,
                "datetime": pd.Timestamp("2023-07-10 00:00:00"),
                "depth_m": 10.0,
                "mode": "Manual",
            },
            {
                "station_code": "ST2",
                "station_name": "Wardha East",
                "state": "Maharashtra",
                "district": "Wardha",
                "agency": "CGWB",
                "latitude": 20.7453,
                "longitude": 78.6022,
                "datetime": pd.Timestamp("2024-01-20 06:00:00"),
                "depth_m": 12.0,
                "mode": "Manual",
            },
        ]
    )


def test_to_wide_exact_and_freq_resample() -> None:
    df = _sample_timeseries_df()

    wide = wrislib.to_wide(df)
    assert isinstance(wide.index, pd.DatetimeIndex)
    assert wide.index.name == "datetime"
    assert wide.columns.name == "station_code"
    assert list(wide.columns) == ["ST1", "ST2"]
    assert wide.loc[pd.Timestamp("2023-07-10 00:00:00"), "ST1"] == pytest.approx(6.0)
    assert wide.loc[pd.Timestamp("2023-07-10 00:00:00"), "ST2"] == pytest.approx(10.0)

    daily = wrislib.to_wide(df, freq="D", agg="mean")
    assert daily.loc[pd.Timestamp("2023-07-10"), "ST1"] == pytest.approx(7.0)
    assert daily.loc[pd.Timestamp("2023-07-10"), "ST2"] == pytest.approx(10.0)

    daily_max = wrislib.to_wide(df, freq="D", agg="max")
    assert daily_max.loc[pd.Timestamp("2023-07-10"), "ST1"] == pytest.approx(8.0)

    empty_wide = wrislib.to_wide(df.iloc[0:0])
    assert empty_wide.empty
    assert isinstance(empty_wide.index, pd.DatetimeIndex)

    with pytest.raises(KeyError, match="Missing required column"):
        wrislib.to_wide(df.drop(columns=["depth_m"]))


def test_to_wide_auto_detects_reservoir_and_operations_columns() -> None:
    res_df = pd.DataFrame(
        [
            {
                "reservoir_id": "D00742",
                "reservoir_name": "Tehri",
                "date": pd.Timestamp("2023-07-13"),
                "storage_pct": 62.5,
            },
            {
                "reservoir_id": "D04310",
                "reservoir_name": "Almatti",
                "date": pd.Timestamp("2023-07-13"),
                "storage_pct": 48.0,
            },
            {
                "reservoir_id": "D00742",
                "reservoir_name": "Tehri",
                "date": pd.Timestamp("2023-07-20"),
                "storage_pct": 70.0,
            },
        ]
    )

    wide_res = wrislib.to_wide(res_df, value_col="storage_pct")
    assert wide_res.index.name == "date"
    assert wide_res.columns.name == "reservoir_id"
    assert list(wide_res.columns) == ["D00742", "D04310"]
    assert wide_res.loc[pd.Timestamp("2023-07-13"), "D00742"] == pytest.approx(62.5)
    assert wide_res.loc[pd.Timestamp("2023-07-13"), "D04310"] == pytest.approx(48.0)

    wide_res_named = wrislib.to_wide(
        res_df,
        value_col="storage_pct",
        columns_col="reservoir_name",
    )
    assert wide_res_named.index.name == "date"
    assert wide_res_named.columns.name == "reservoir_name"
    assert list(wide_res_named.columns) == ["Almatti", "Tehri"]
    assert wide_res_named.loc[pd.Timestamp("2023-07-20"), "Tehri"] == pytest.approx(70.0)

    subset_df = res_df[["date", "reservoir_name", "storage_pct"]].copy()
    wide_subset = wrislib.to_wide(subset_df, value_col="storage_pct")
    assert wide_subset.index.name == "date"
    assert wide_subset.columns.name == "reservoir_name"
    assert list(wide_subset.columns) == ["Almatti", "Tehri"]
    assert wide_subset.loc[pd.Timestamp("2023-07-13"), "Almatti"] == pytest.approx(48.0)

    ops_df = pd.DataFrame(
        [
            {
                "reservoir_id": "D04310",
                "ffs_station_code": "029-MGD1",
                "reservoir_name": "Almatti",
                "datetime": pd.Timestamp("2025-08-01 06:00:00"),
                "inflow_cumecs": 100.0,
            },
            {
                "reservoir_id": "D04310",
                "ffs_station_code": "029-MGD1",
                "reservoir_name": "Almatti",
                "datetime": pd.Timestamp("2025-08-01 18:00:00"),
                "inflow_cumecs": 200.0,
            },
            {
                "reservoir_id": None,
                "ffs_station_code": "099-UNM1",
                "reservoir_name": "Unmapped Dam",
                "datetime": pd.Timestamp("2025-08-01 12:00:00"),
                "inflow_cumecs": 55.0,
            },
        ]
    )

    daily_ops = wrislib.to_wide(ops_df, value_col="inflow_cumecs", freq="D")
    assert daily_ops.index.name == "datetime"
    assert daily_ops.columns.name == "ffs_station_code"
    assert list(daily_ops.columns) == ["029-MGD1", "099-UNM1"]
    assert daily_ops.loc[pd.Timestamp("2025-08-01"), "029-MGD1"] == pytest.approx(150.0)
    assert daily_ops.loc[pd.Timestamp("2025-08-01"), "099-UNM1"] == pytest.approx(55.0)


def test_seasonal_summary_tidy_and_pivoted() -> None:
    df = _sample_timeseries_df()

    tidy = wrislib.seasonal_summary(df)
    st1 = tidy.loc[tidy["station_code"] == "ST1"].reset_index(drop=True)
    assert list(zip(st1["year"], st1["season"])) == [
        (2023, "monsoon"),
        (2023, "post_monsoon"),
        (2024, "winter"),
        (2024, "pre_monsoon"),
    ]
    assert st1.loc[0, "value"] == pytest.approx(7.0)
    assert int(st1.loc[0, "count"]) == 2
    assert st1.loc[1, "value"] == pytest.approx(4.0)
    assert st1.loc[2, "value"] == pytest.approx(5.0)
    assert st1.loc[3, "value"] == pytest.approx(9.0)

    pivoted = wrislib.seasonal_summary(df, pivot=True)
    period_cols = ["2023_monsoon", "2023_post_monsoon", "2024_winter", "2024_pre_monsoon"]
    assert list(pivoted.columns[-4:]) == period_cols
    st1_row = pivoted.loc[pivoted["station_code"] == "ST1"].iloc[0]
    assert st1_row["2023_monsoon"] == pytest.approx(7.0)
    assert st1_row["2024_pre_monsoon"] == pytest.approx(9.0)
    st2_row = pivoted.loc[pivoted["station_code"] == "ST2"].iloc[0]
    assert pd.isna(st2_row["2023_post_monsoon"])
    assert st2_row["2024_winter"] == pytest.approx(12.0)

    empty_tidy = wrislib.seasonal_summary(df.iloc[0:0])
    assert empty_tidy.empty
    assert {"year", "season", "value", "count"}.issubset(empty_tidy.columns)

    empty_pivoted = wrislib.seasonal_summary(df.iloc[0:0], pivot=True)
    assert empty_pivoted.empty

    minimal = df[["datetime", "depth_m"]].copy()
    minimal_pivoted = wrislib.seasonal_summary(minimal, pivot=True)
    assert list(minimal_pivoted.columns) == period_cols


def test_seasonal_summary_preserves_reservoir_and_basin_metadata() -> None:
    res_df = pd.DataFrame(
        [
            {
                "reservoir_id": "D00742",
                "reservoir_name": "Tehri",
                "state": "Uttarakhand",
                "district": "Tehri Garhwal",
                "basin": "Ganga",
                "sub_basin": "Bhagirathi",
                "agency": "CWC",
                "latitude": 30.377,
                "longitude": 78.48,
                "date": pd.Timestamp("2023-07-13"),
                "storage_bcm": 2.1,
            },
            {
                "reservoir_id": "D04310",
                "reservoir_name": "Almatti",
                "state": "Karnataka",
                "district": "Bagalkot",
                "basin": "Krishna",
                "sub_basin": "Upper Krishna",
                "agency": "CWC",
                "latitude": 16.33,
                "longitude": 75.89,
                "date": pd.Timestamp("2023-07-13"),
                "storage_bcm": 1.8,
            },
        ]
    )
    summary_auto = wrislib.seasonal_summary(
        res_df,
        value_col="storage_bcm",
    )
    assert {"reservoir_id", "reservoir_name", "basin", "sub_basin"}.issubset(summary_auto.columns)
    assert set(summary_auto["reservoir_id"]) == {"D00742", "D04310"}
    assert set(summary_auto["reservoir_name"]) == {"Tehri", "Almatti"}

    summary_explicit = wrislib.seasonal_summary(
        res_df,
        value_col="storage_bcm",
        datetime_col="date",
    )
    assert summary_auto.equals(summary_explicit)


def test_export_csv_parquet_json_and_geojson(tmp_path: Path) -> None:
    df = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-01-01 06:00:00"),
                "depth_m": 4.25,
                "latitude": 21.1458,
                "longitude": 79.0882,
            },
            {
                "station_code": "ST2",
                "datetime": pd.Timestamp("2024-01-02 06:00:00"),
                "depth_m": np.nan,
                "latitude": np.nan,
                "longitude": np.nan,
            },
        ]
    )

    csv_path = wrislib.export(df, tmp_path / "exports" / "gw.csv")
    csv_back = pd.read_csv(csv_path)
    assert len(csv_back) == 2
    assert list(csv_back["station_code"]) == ["ST1", "ST2"]

    parquet_path = wrislib.export(df, tmp_path / "exports" / "gw.parquet")
    parquet_back = pd.read_parquet(parquet_path)
    assert len(parquet_back) == 2
    assert parquet_back.loc[0, "depth_m"] == pytest.approx(4.25)

    json_path = wrislib.export(df, tmp_path / "exports" / "gw.json")
    json_back = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(json_back) == 2
    assert json_back[0]["station_code"] == "ST1"
    assert "2024-01-01" in json_back[0]["datetime"]

    geojson_path = wrislib.export(df, tmp_path / "exports" / "gw.geojson")
    geojson_back = json.loads(geojson_path.read_text(encoding="utf-8"))
    assert geojson_back["type"] == "FeatureCollection"
    assert len(geojson_back["features"]) == 2
    f0 = geojson_back["features"][0]
    assert f0["geometry"] == {"type": "Point", "coordinates": [79.0882, 21.1458]}
    assert f0["properties"]["datetime"] == "2024-01-01T06:00:00"
    f1 = geojson_back["features"][1]
    assert f1["geometry"] is None
    assert f1["properties"]["depth_m"] is None

    explicit_fmt_path = wrislib.export(df, tmp_path / "exports" / "custom.dat", fmt="csv")
    assert len(pd.read_csv(explicit_fmt_path)) == 2

    with pytest.raises(ValueError, match="Unsupported export format"):
        wrislib.export(df, tmp_path / "exports" / "bad.xml")

    with pytest.raises(ValueError, match="GeoJSON export requires"):
        wrislib.export(df.drop(columns=["latitude"]), tmp_path / "exports" / "no_lat.geojson")


def test_filter_spatial_near_haversine_and_bbox() -> None:
    df = pd.DataFrame(
        [
            {"station_code": "ORIGIN", "latitude": 21.0, "longitude": 79.0},
            {"station_code": "NORTH_1DEG", "latitude": 22.0, "longitude": 79.0},
            {"station_code": "FAR_PUNE", "latitude": 18.52, "longitude": 73.85},
            {"station_code": "NO_COORDS", "latitude": np.nan, "longitude": np.nan},
        ]
    )

    near_df = wrislib.filter_spatial(df, near=(21.0, 79.0, 120.0))
    assert list(near_df["station_code"]) == ["ORIGIN", "NORTH_1DEG"]
    assert near_df.loc[0, "distance_km"] == pytest.approx(0.0, abs=1e-9)
    assert near_df.loc[1, "distance_km"] == pytest.approx(111.195, abs=0.1)

    bbox_df = wrislib.filter_spatial(df, bbox=(78.5, 20.5, 79.5, 22.0))
    assert list(bbox_df["station_code"]) == ["ORIGIN", "NORTH_1DEG"]
    assert "distance_km" not in bbox_df.columns

    combined = wrislib.filter_spatial(
        df,
        near=(21.0, 79.0, 120.0),
        bbox=(78.5, 20.5, 79.5, 21.5),
    )
    assert list(combined["station_code"]) == ["ORIGIN"]

    empty_near = wrislib.filter_spatial(df.iloc[0:0], near=(21.0, 79.0, 50.0))
    assert empty_near.empty
    assert "distance_km" in empty_near.columns

    with pytest.raises(ValueError, match="radius_km"):
        wrislib.filter_spatial(df, near=(21.0, 79.0, -5.0))
    with pytest.raises(ValueError, match="latitude out of range"):
        wrislib.filter_spatial(df, near=(95.0, 79.0, 10.0))
    with pytest.raises(ValueError, match="min_lon"):
        wrislib.filter_spatial(df, bbox=(80.0, 20.0, 78.0, 22.0))
    with pytest.raises(KeyError, match="Missing required coordinate"):
        wrislib.filter_spatial(df.drop(columns=["longitude"]), near=(21.0, 79.0, 10.0))


def test_stations_from_dataframe_deduplicates_prefers_coords_and_filters() -> None:
    df = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "station_name": "Alpha",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "latitude": np.nan,
                "longitude": np.nan,
                "mode": "Telemetric",
                "depth_m": 4.0,
            },
            {
                "station_code": "ST1",
                "station_name": "Alpha",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Nagpur",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "mode": "Telemetric",
                "depth_m": 4.2,
            },
            {
                "station_code": "ST2",
                "station_name": "Beta",
                "agency": "CGWB",
                "state": "Maharashtra",
                "district": "Pune",
                "latitude": 18.5204,
                "longitude": 73.8567,
                "mode": "Manual",
                "depth_m": 8.5,
            },
        ]
    )

    stations_df = wrislib.stations.from_dataframe(df)
    assert list(stations_df["station_code"]) == ["ST1", "ST2"]
    assert "depth_m" not in stations_df.columns
    assert stations_df.loc[0, "latitude"] == pytest.approx(21.1458)

    near_stations = wrislib.stations.from_dataframe(df, near=(21.1458, 79.0882, 25.0))
    assert list(near_stations["station_code"]) == ["ST1"]
    assert near_stations.loc[0, "distance_km"] == pytest.approx(0.0, abs=1e-9)

    bbox_stations = wrislib.stations.from_dataframe(df, bbox=(73.0, 18.0, 74.5, 19.0))
    assert list(bbox_stations["station_code"]) == ["ST2"]

    with pytest.raises(KeyError, match="station_code"):
        wrislib.stations.from_dataframe(df.drop(columns=["station_code"]))


def test_stations_from_dataframe_autodetects_reservoir_and_ffs_ids() -> None:
    ffs_df = pd.DataFrame(
        [
            {
                "ffs_station_code": "001-LKDHYD",
                "reservoir_id": "D04310",
                "reservoir_name": "Almatti",
                "state": "Karnataka",
                "district": "Bagalkot",
                "basin": "Krishna",
                "river": "Krishna",
                "frl_m": 519.6,
                "mwl_m": 519.6,
                "latitude": 16.33,
                "longitude": 75.88,
                "level_m": 515.0,
            },
            {
                "ffs_station_code": "001-LKDHYD",
                "reservoir_id": "D04310",
                "reservoir_name": "Almatti",
                "state": "Karnataka",
                "district": "Bagalkot",
                "basin": "Krishna",
                "river": "Krishna",
                "frl_m": 519.6,
                "mwl_m": 519.6,
                "latitude": 16.33,
                "longitude": 75.88,
                "level_m": 516.0,
            },
        ]
    )
    ffs_stations = wrislib.stations.from_dataframe(ffs_df)
    assert len(ffs_stations) == 1
    assert ffs_stations.loc[0, "ffs_station_code"] == "001-LKDHYD"
    assert ffs_stations.loc[0, "river"] == "Krishna"
    assert ffs_stations.loc[0, "mwl_m"] == pytest.approx(519.6)
    assert "level_m" not in ffs_stations.columns

    res_df = pd.DataFrame(
        [
            {
                "reservoir_id": "D00742",
                "reservoir_name": "Tehri",
                "agency": "CWC",
                "state": "Uttarakhand",
                "basin": "Ganga",
                "sub_basin": "Bhagirathi",
                "frl_m": 830.0,
                "live_cap_bcm": 2.615,
                "latitude": 30.37,
                "longitude": 78.48,
                "storage_bcm": 1.5,
            },
            {
                "reservoir_id": "D00742",
                "reservoir_name": "Tehri",
                "agency": "CWC",
                "state": "Uttarakhand",
                "basin": "Ganga",
                "sub_basin": "Bhagirathi",
                "frl_m": 830.0,
                "live_cap_bcm": 2.615,
                "latitude": 30.37,
                "longitude": 78.48,
                "storage_bcm": 1.6,
            },
        ]
    )
    res_stations = wrislib.stations.from_dataframe(res_df)
    assert len(res_stations) == 1
    assert res_stations.loc[0, "reservoir_id"] == "D00742"
    assert res_stations.loc[0, "sub_basin"] == "Bhagirathi"
    assert res_stations.loc[0, "live_cap_bcm"] == pytest.approx(2.615)
    assert "storage_bcm" not in res_stations.columns

    name_only_df = pd.DataFrame(
        [
            {"reservoir_name": "Dam A", "state": "Maharashtra", "storage_bcm": 0.4},
            {"reservoir_name": "Dam A", "state": "Maharashtra", "storage_bcm": 0.5},
            {"reservoir_name": "Dam B", "state": "Maharashtra", "storage_bcm": 0.2},
        ]
    )
    name_stations = wrislib.stations.from_dataframe(name_only_df)
    assert list(name_stations["reservoir_name"]) == ["Dam A", "Dam B"]


def test_export_preserves_meaningful_index_and_handles_geodataframe_and_river(
    tmp_path: Path,
) -> None:
    wide = wrislib.to_wide(_sample_timeseries_df(), value_col="depth_m")

    wide_csv = wrislib.export(wide, tmp_path / "wide.csv")
    csv_back = pd.read_csv(wide_csv)
    assert "datetime" in csv_back.columns
    assert len(csv_back) == len(wide)

    wide_parquet = wrislib.export(wide, tmp_path / "wide.parquet")
    pq_back = pd.read_parquet(wide_parquet)
    assert "datetime" in pq_back.columns
    assert len(pq_back) == len(wide)

    wide_json = wrislib.export(wide, tmp_path / "wide.json")
    json_back = json.loads(wide_json.read_text(encoding="utf-8"))
    assert "datetime" in json_back[0]

    multi_df = pd.DataFrame(
        {"val": [1.0, 2.0]},
        index=pd.MultiIndex.from_tuples(
            [("ST1", 2023), ("ST2", 2024)],
            names=["station_code", "year"],
        ),
    )
    multi_csv = wrislib.export(multi_df, tmp_path / "multi.csv")
    multi_back = pd.read_csv(multi_csv)
    assert list(multi_back.columns) == ["station_code", "year", "val"]

    named_idx_df = pd.DataFrame(
        {"val": [10.0, 20.0]},
        index=pd.Index(["A", "B"], name="site_id"),
    )
    named_csv = wrislib.export(named_idx_df, tmp_path / "named.csv")
    named_back = pd.read_csv(named_csv)
    assert list(named_back.columns) == ["site_id", "val"]

    plain_df = pd.DataFrame({"val": [10.0, 20.0]})
    plain_csv = wrislib.export(plain_df, tmp_path / "plain.csv")
    assert list(pd.read_csv(plain_csv).columns) == ["val"]

    gdf = wrislib.to_geodataframe(_sample_timeseries_df())
    gdf_geojson = wrislib.export(gdf, tmp_path / "gdf.geojson")
    payload = json.loads(gdf_geojson.read_text(encoding="utf-8"))
    assert payload["type"] == "FeatureCollection"
    assert len(payload["features"]) == len(gdf)
    for feature in payload["features"]:
        assert "geometry" not in feature["properties"]
        assert feature["geometry"]["type"] == "Point"

    ffs_obs = pd.DataFrame(
        [
            {
                "ffs_station_code": "001-LKDHYD",
                "reservoir_id": "D04310",
                "reservoir_name": "Almatti",
                "state": "Karnataka",
                "district": "Bagalkot",
                "basin": "Krishna",
                "river": "Krishna",
                "latitude": 16.33,
                "longitude": 75.88,
                "datetime": pd.Timestamp("2026-07-10 08:00:00"),
                "level_m": 514.0,
            }
        ]
    )
    seasonal = wrislib.seasonal_summary(ffs_obs, value_col="level_m")
    assert "river" in seasonal.columns
    assert seasonal.loc[0, "river"] == "Krishna"


def test_filter_spatial_geometry_and_include_distance_false(tmp_path: Path) -> None:
    import geopandas as gpd
    from shapely.geometry import MultiPolygon, Polygon

    df = pd.DataFrame(
        [
            {"station_code": "INSIDE", "latitude": 21.15, "longitude": 79.09},
            {"station_code": "EDGE", "latitude": 21.0, "longitude": 79.0},
            {"station_code": "OUTSIDE", "latitude": 18.52, "longitude": 73.85},
            {"station_code": "SECOND_POLY", "latitude": 19.07, "longitude": 72.88},
            {"station_code": "NO_COORDS", "latitude": np.nan, "longitude": np.nan},
        ]
    )

    poly = Polygon([(78.5, 20.5), (79.5, 20.5), (79.5, 21.5), (78.5, 21.5), (78.5, 20.5)])
    res_poly = wrislib.filter_spatial(df, geometry=poly)
    assert list(res_poly["station_code"]) == ["INSIDE", "EDGE"]

    poly2 = Polygon([(72.5, 18.8), (73.2, 18.8), (73.2, 19.3), (72.5, 19.3), (72.5, 18.8)])
    multi = MultiPolygon([poly, poly2])
    res_multi = wrislib.filter_spatial(df, geometry=multi)
    assert list(res_multi["station_code"]) == ["INSIDE", "EDGE", "SECOND_POLY"]

    gs_projected = gpd.GeoSeries([poly], crs="EPSG:4326").to_crs("EPSG:32644")
    res_gs = wrislib.filter_spatial(df, geometry=gs_projected)
    assert list(res_gs["station_code"]) == ["INSIDE", "EDGE"]

    gdf_projected = gpd.GeoDataFrame({"name": ["nagpur"]}, geometry=[poly], crs="EPSG:4326").to_crs(
        "EPSG:3857"
    )
    res_gdf = wrislib.filter_spatial(df, geometry=gdf_projected)
    assert list(res_gdf["station_code"]) == ["INSIDE", "EDGE"]

    geojson_path = tmp_path / "aoi.geojson"
    gpd.GeoDataFrame({"name": ["nagpur"]}, geometry=[poly], crs="EPSG:4326").to_file(
        geojson_path, driver="GeoJSON"
    )
    res_file = wrislib.filter_spatial(df, geometry=geojson_path)
    assert list(res_file["station_code"]) == ["INSIDE", "EDGE"]

    no_dist = wrislib.filter_spatial(df, near=(21.15, 79.09, 50.0), include_distance=False)
    assert list(no_dist["station_code"]) == ["INSIDE", "EDGE"]
    assert "distance_km" not in no_dist.columns

    empty_no_dist = wrislib.filter_spatial(
        df.iloc[0:0], near=(21.15, 79.09, 50.0), include_distance=False
    )
    assert empty_no_dist.empty
    assert "distance_km" not in empty_no_dist.columns

    with pytest.raises(ValueError, match="cannot be empty"):
        wrislib.filter_spatial(df, geometry=Polygon())
    with pytest.raises(FileNotFoundError):
        wrislib.filter_spatial(df, geometry=tmp_path / "missing.geojson")
    with pytest.raises(TypeError, match="Unsupported geometry type"):
        wrislib.filter_spatial(df, geometry=12345)


def test_to_wide_reservoir_id_null_fallback_and_collision_warnings() -> None:
    mixed_res = pd.DataFrame(
        [
            {
                "reservoir_id": "D00742",
                "reservoir_name": "Tehri",
                "state": "Uttarakhand",
                "date": pd.Timestamp("2024-07-01"),
                "storage_bcm": 2.0,
            },
            {
                "reservoir_id": None,
                "reservoir_name": "State Dam",
                "state": "Maharashtra",
                "date": pd.Timestamp("2024-07-01"),
                "storage_bcm": 0.5,
            },
        ]
    )
    with pytest.warns(UserWarning, match="reservoir_id"):
        wide_res = wrislib.to_wide(mixed_res, value_col="storage_bcm")
    assert wide_res.columns.name == "reservoir_name"
    assert sorted(wide_res.columns.tolist()) == ["State Dam", "Tehri"]
    assert wide_res.loc[pd.Timestamp("2024-07-01"), "State Dam"] == pytest.approx(0.5)

    dup_name_res = pd.DataFrame(
        [
            {
                "reservoir_id": None,
                "reservoir_name": "Common Dam",
                "state": "Maharashtra",
                "date": pd.Timestamp("2024-07-01"),
                "storage_bcm": 1.0,
            },
            {
                "reservoir_id": None,
                "reservoir_name": "Common Dam",
                "state": "Karnataka",
                "date": pd.Timestamp("2024-07-01"),
                "storage_bcm": 3.0,
            },
        ]
    )
    with pytest.warns(UserWarning, match="multiple states"):
        wide_dup = wrislib.to_wide(dup_name_res, value_col="storage_bcm")
    assert wide_dup.loc[pd.Timestamp("2024-07-01"), "Common Dam"] == pytest.approx(2.0)

    dual_dt = pd.DataFrame(
        [
            {
                "station_code": "WB1",
                "datetime": pd.Timestamp("2024-01-01 00:00:00"),
                "datatype_code": "GGD",
                "depth_m": 12.0,
            },
            {
                "station_code": "WB1",
                "datetime": pd.Timestamp("2024-01-01 00:00:00"),
                "datatype_code": "GGS",
                "depth_m": 4.0,
            },
        ]
    )
    with pytest.warns(UserWarning, match="datatype_code"):
        wide_dt = wrislib.to_wide(dual_dt, value_col="depth_m")
    assert wide_dt.loc[pd.Timestamp("2024-01-01 00:00:00"), "WB1"] == pytest.approx(8.0)

    mixed_freq_dt = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-01-01 00:00:00"),
                "datatype_code": "GGZ",
                "depth_m": 5.0,
            },
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-01-02 00:00:00"),
                "datatype_code": "HGZ",
                "depth_m": 7.0,
            },
        ]
    )
    with warnings.catch_warnings(record=True) as caught_daily:
        warnings.simplefilter("always")
        wrislib.to_wide(mixed_freq_dt, value_col="depth_m", freq="D")
    assert caught_daily == []

    with pytest.warns(UserWarning, match="datatype_code"):
        wrislib.to_wide(mixed_freq_dt, value_col="depth_m", freq="ME")


def test_export_geodataframe_to_json_and_seasonal_summary_preserves_mode(tmp_path: Path) -> None:
    df = _sample_timeseries_df()
    gdf = wrislib.to_geodataframe(df)
    json_path = wrislib.export(gdf, tmp_path / "gdf.json")
    records = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(records) == len(gdf)
    assert "geometry" not in records[0]
    assert records[0]["station_code"] == "ST1"

    tidy = wrislib.seasonal_summary(df)
    assert "mode" in tidy.columns
    assert set(tidy.loc[tidy["station_code"] == "ST1", "mode"]) == {"Telemetric"}
    assert set(tidy.loc[tidy["station_code"] == "ST2", "mode"]) == {"Manual"}

    pivoted = wrislib.seasonal_summary(df, pivot=True)
    assert "mode" in pivoted.columns
    assert pivoted.loc[pivoted["station_code"] == "ST1", "mode"].iloc[0] == "Telemetric"
    assert pivoted.loc[pivoted["station_code"] == "ST2", "mode"].iloc[0] == "Manual"


def test_stations_from_dataframe_universal_completeness_stats() -> None:
    gw_df = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "agency": "CGWB",
                "datetime": pd.Timestamp("2024-01-01 00:00:00"),
                "depth_m": 5.0,
                "qc_flag": None,
            },
            {
                "station_code": "ST1",
                "agency": "CGWB",
                "datetime": pd.Timestamp("2024-01-10 00:00:00"),
                "depth_m": 40.0,
                "qc_flag": "EXCEEDS_WELL_DEPTH",
            },
            {
                "station_code": "ST2",
                "agency": "CGWB",
                "datetime": pd.Timestamp("2024-02-01 00:00:00"),
                "depth_m": 6.0,
                "qc_flag": None,
            },
        ]
    )
    gw_st = wrislib.stations.from_dataframe(gw_df).set_index("station_code")
    assert str(gw_st["n_obs"].dtype) == "int64"
    assert str(gw_st["first_date"].dtype) == "datetime64[ns]"
    assert str(gw_st["last_date"].dtype) == "datetime64[ns]"
    assert str(gw_st["n_flagged"].dtype) == "int64"
    assert gw_st.loc["ST1", "n_obs"] == 2
    assert gw_st.loc["ST1", "first_date"] == pd.Timestamp("2024-01-01 00:00:00")
    assert gw_st.loc["ST1", "last_date"] == pd.Timestamp("2024-01-10 00:00:00")
    assert gw_st.loc["ST1", "n_flagged"] == 1
    assert gw_st.loc["ST2", "n_obs"] == 1
    assert gw_st.loc["ST2", "n_flagged"] == 0

    res_df = pd.DataFrame(
        [
            {"reservoir_id": "D1", "reservoir_name": "Dam1", "date": pd.Timestamp("2024-07-01"), "storage_bcm": 1.0},
            {"reservoir_id": "D1", "reservoir_name": "Dam1", "date": pd.Timestamp("2024-07-15"), "storage_bcm": 1.5},
        ]
    )
    res_st = wrislib.stations.from_dataframe(res_df)
    assert res_st.loc[0, "n_obs"] == 2
    assert res_st.loc[0, "first_date"] == pd.Timestamp("2024-07-01")
    assert res_st.loc[0, "last_date"] == pd.Timestamp("2024-07-15")
    assert "n_flagged" not in res_st.columns

    res_flagged_df = res_df.assign(qc_flag=[None, "EXCEEDS_FRL"])
    res_flagged_st = wrislib.stations.from_dataframe(res_flagged_df)
    assert res_flagged_st.loc[0, "n_flagged"] == 1

    empty_st = wrislib.stations.from_dataframe(gw_df.iloc[0:0])
    assert empty_st.empty
    assert {"n_obs", "first_date", "last_date", "n_flagged"}.issubset(empty_st.columns)
    assert str(empty_st["n_obs"].dtype) == "int64"
    assert str(empty_st["first_date"].dtype) == "datetime64[ns]"
    assert str(empty_st["last_date"].dtype) == "datetime64[ns]"
    assert str(empty_st["n_flagged"].dtype) == "int64"

    empty_no_qc = wrislib.stations.from_dataframe(res_df.iloc[0:0])
    assert "n_flagged" not in empty_no_qc.columns


def test_to_wide_index_safety_groundwater_duplicate_custom_and_invalid_dates() -> None:
    gw_a = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "datetime": "2024-01-01 00:00:00",
                "datatype_code": "GGZ",
                "depth_m": 6.0,
            },
            {
                "station_code": "ST1",
                "datetime": "not-a-date",
                "datatype_code": "HGZ",
                "depth_m": 99.0,
            },
            {
                "station_code": "ST2",
                "datetime": "2024-02-10 00:00:00",
                "datatype_code": "GGZ",
                "depth_m": 10.0,
            },
        ]
    )
    gw_b = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "datetime": "2024-01-01 12:00:00",
                "datatype_code": "GGZ",
                "depth_m": 8.0,
            },
            {
                "station_code": "ST1",
                "datetime": pd.NaT,
                "datatype_code": "GGD",
                "depth_m": 50.0,
            },
            {
                "station_code": "ST2",
                "datetime": "2024-01-01 00:00:00",
                "datatype_code": "GGZ",
                "depth_m": 12.0,
            },
        ]
    )

    dup_idx_df = pd.concat([gw_a, gw_b])
    clean_df = pd.concat([gw_a, gw_b], ignore_index=True)

    custom_str_df = clean_df.copy()
    custom_str_df.index = pd.Index(
        [f"row_{idx}" for idx in range(len(clean_df) - 1, -1, -1)]
    )

    reversed_int_df = clean_df.copy()
    reversed_int_df.index = pd.Index([100 - idx * 7 for idx in range(len(clean_df))])

    for freq in (None, "D", "ME"):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            expected = wrislib.to_wide(clean_df, value_col="depth_m", freq=freq)
            got_dup = wrislib.to_wide(dup_idx_df, value_col="depth_m", freq=freq)
            got_str = wrislib.to_wide(custom_str_df, value_col="depth_m", freq=freq)
            got_rev = wrislib.to_wide(reversed_int_df, value_col="depth_m", freq=freq)

        assert caught == []
        pd.testing.assert_frame_equal(got_dup, expected)
        pd.testing.assert_frame_equal(got_str, expected)
        pd.testing.assert_frame_equal(got_rev, expected)

    col_a = pd.DataFrame(
        [
            {
                "station_code": "WB1",
                "datetime": "2024-01-01 00:00:00",
                "datatype_code": "GGD",
                "depth_m": 12.0,
            },
            {
                "station_code": "WB1",
                "datetime": "bad-date",
                "datatype_code": "XYZ",
                "depth_m": 100.0,
            },
        ]
    )
    col_b = pd.DataFrame(
        [
            {
                "station_code": "WB1",
                "datetime": "2024-01-01 00:00:00",
                "datatype_code": "GGS",
                "depth_m": 4.0,
            },
        ]
    )
    dup_collision = pd.concat([col_a, col_b])
    clean_collision = pd.concat([col_a, col_b], ignore_index=True)

    for freq in (None, "D"):
        with pytest.warns(UserWarning, match="datatype_code"):
            expected_col = wrislib.to_wide(clean_collision, value_col="depth_m", freq=freq)
        with pytest.warns(UserWarning, match="datatype_code"):
            got_col = wrislib.to_wide(dup_collision, value_col="depth_m", freq=freq)
        pd.testing.assert_frame_equal(got_col, expected_col)
        assert got_col.loc[pd.Timestamp("2024-01-01"), "WB1"] == pytest.approx(8.0)


def test_to_wide_index_safety_reservoir_duplicate_custom_and_invalid_dates() -> None:
    res_a = pd.DataFrame(
        [
            {
                "reservoir_name": "Tehri",
                "state": "Uttarakhand",
                "date": "2024-07-01",
                "storage_bcm": 2.0,
            },
            {
                "reservoir_name": "Tehri",
                "state": "Karnataka",
                "date": "invalid-date",
                "storage_bcm": 9.9,
            },
        ]
    )
    res_b = pd.DataFrame(
        [
            {
                "reservoir_name": "Tehri",
                "state": "Uttarakhand",
                "date": "2024-07-01",
                "storage_bcm": 4.0,
            },
            {
                "reservoir_name": "Almatti",
                "state": "Karnataka",
                "date": "2024-08-05",
                "storage_bcm": 1.5,
            },
            {
                "reservoir_name": "Almatti",
                "state": "Maharashtra",
                "date": pd.NaT,
                "storage_bcm": 7.7,
            },
        ]
    )

    dup_res = pd.concat([res_a, res_b])
    clean_res = pd.concat([res_a, res_b], ignore_index=True)

    custom_res = clean_res.copy()
    custom_res.index = pd.Index(
        [f"dam_{idx}" for idx in range(len(clean_res) - 1, -1, -1)]
    )

    for freq in (None, "D", "ME"):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            expected = wrislib.to_wide(clean_res, value_col="storage_bcm", freq=freq)
            got_dup = wrislib.to_wide(dup_res, value_col="storage_bcm", freq=freq)
            got_custom = wrislib.to_wide(custom_res, value_col="storage_bcm", freq=freq)

        assert caught == []
        pd.testing.assert_frame_equal(got_dup, expected)
        pd.testing.assert_frame_equal(got_custom, expected)

    dup_state_a = pd.DataFrame(
        [
            {
                "reservoir_name": "Common Dam",
                "state": "Maharashtra",
                "date": "2024-07-01",
                "storage_bcm": 1.0,
            },
            {
                "reservoir_name": "Common Dam",
                "state": "Gujarat",
                "date": "bad-date",
                "storage_bcm": 50.0,
            },
        ]
    )
    dup_state_b = pd.DataFrame(
        [
            {
                "reservoir_name": "Common Dam",
                "state": "Karnataka",
                "date": "2024-07-01",
                "storage_bcm": 3.0,
            },
        ]
    )
    dup_state_df = pd.concat([dup_state_a, dup_state_b])
    clean_state_df = pd.concat([dup_state_a, dup_state_b], ignore_index=True)

    for freq in (None, "D", "ME"):
        with pytest.warns(UserWarning, match="multiple states"):
            expected_state = wrislib.to_wide(
                clean_state_df, value_col="storage_bcm", freq=freq
            )
        with pytest.warns(UserWarning, match="multiple states"):
            got_state = wrislib.to_wide(
                dup_state_df, value_col="storage_bcm", freq=freq
            )
        pd.testing.assert_frame_equal(got_state, expected_state)
        assert got_state["Common Dam"].iloc[0] == pytest.approx(2.0)


def test_export_geojson_geodataframe_edited_geometry_and_immutability(
    tmp_path: Path,
) -> None:
    from shapely.geometry import Point

    df = pd.DataFrame(
        [
            {
                "station_code": "NGP1",
                "district": "Nagpur",
                "latitude": 20.6792,
                "longitude": 79.1625,
                "depth_m": 5.4,
            },
            {
                "station_code": "NGP2",
                "district": "Nagpur",
                "latitude": 21.1458,
                "longitude": 79.0882,
                "depth_m": 7.1,
            },
        ]
    )
    gdf = wrislib.to_geodataframe(df)
    gdf.loc[0, "geometry"] = Point(79.1725, 20.6792)

    orig_lon = gdf.loc[0, "longitude"]
    orig_lat = gdf.loc[0, "latitude"]
    orig_crs = gdf.crs

    out = wrislib.export(gdf, tmp_path / "edited.geojson")
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["type"] == "FeatureCollection"
    assert len(payload["features"]) == 2

    f0 = payload["features"][0]
    assert f0["geometry"]["type"] == "Point"
    assert f0["geometry"]["coordinates"] == pytest.approx([79.1725, 20.6792])
    assert f0["properties"]["longitude"] == pytest.approx(79.1725)
    assert f0["properties"]["latitude"] == pytest.approx(20.6792)
    assert "geometry" not in f0["properties"]

    f1 = payload["features"][1]
    assert f1["geometry"] == {"type": "Point", "coordinates": [79.0882, 21.1458]}
    assert f1["properties"]["longitude"] == pytest.approx(79.0882)
    assert f1["properties"]["latitude"] == pytest.approx(21.1458)

    assert gdf.loc[0, "longitude"] == pytest.approx(orig_lon)
    assert gdf.loc[0, "latitude"] == pytest.approx(orig_lat)
    assert gdf.crs == orig_crs


def test_export_geojson_geodataframe_projected_crs_and_missing_crs(
    tmp_path: Path,
) -> None:
    import geopandas as gpd
    from shapely.geometry import Point

    base_df = pd.DataFrame(
        [
            {
                "station_code": "NGP1",
                "latitude": 20.6792,
                "longitude": 79.1625,
            }
        ]
    )
    wgs_gdf = wrislib.to_geodataframe(base_df)

    for epsg in ("EPSG:32644", "EPSG:3857"):
        proj_gdf = wgs_gdf.to_crs(epsg)
        proj_gdf.loc[0, "longitude"] = 0.0
        proj_gdf.loc[0, "latitude"] = 0.0
        before_geom = proj_gdf.geometry.iloc[0]

        out = wrislib.export(proj_gdf, tmp_path / f"proj_{epsg.replace(':', '_')}.geojson")
        payload = json.loads(out.read_text(encoding="utf-8"))
        feat = payload["features"][0]
        assert feat["geometry"]["type"] == "Point"
        assert feat["geometry"]["coordinates"][0] == pytest.approx(79.1625, abs=1e-6)
        assert feat["geometry"]["coordinates"][1] == pytest.approx(20.6792, abs=1e-6)
        assert feat["properties"]["longitude"] == pytest.approx(79.1625, abs=1e-6)
        assert feat["properties"]["latitude"] == pytest.approx(20.6792, abs=1e-6)

        assert proj_gdf.crs.equals(epsg)
        assert proj_gdf.geometry.iloc[0].equals(before_geom)
        assert proj_gdf.loc[0, "longitude"] == pytest.approx(0.0)
        assert proj_gdf.loc[0, "latitude"] == pytest.approx(0.0)

    no_crs_gdf = gpd.GeoDataFrame(
        {"station_code": ["ST1"]},
        geometry=[Point(79.1625, 20.6792)],
    )
    assert no_crs_gdf.crs is None
    with pytest.raises(ValueError, match="CRS"):
        wrislib.export(no_crs_gdf, tmp_path / "no_crs.geojson")


def test_export_geojson_geodataframe_null_empty_and_non_finite_geometries(
    tmp_path: Path,
) -> None:
    import geopandas as gpd
    from shapely import wkt
    from shapely.geometry import Point

    gdf = gpd.GeoDataFrame(
        {
            "station_code": ["VALID", "NULL_GEOM", "EMPTY_GEOM"],
            "latitude": [21.1458, 20.0, 19.0],
            "longitude": [79.0882, 78.0, 77.0],
        },
        geometry=[Point(79.0882, 21.1458), None, wkt.loads("POINT EMPTY")],
        crs="EPSG:4326",
    )

    out = wrislib.export(gdf, tmp_path / "null_empty.geojson")
    payload = json.loads(out.read_text(encoding="utf-8"))
    features = payload["features"]
    assert len(features) == 3

    assert features[0]["geometry"] == {"type": "Point", "coordinates": [79.0882, 21.1458]}
    assert features[0]["properties"]["longitude"] == pytest.approx(79.0882)
    assert features[0]["properties"]["latitude"] == pytest.approx(21.1458)

    assert features[1]["geometry"] is None
    assert features[1]["properties"]["longitude"] is None
    assert features[1]["properties"]["latitude"] is None

    assert features[2]["geometry"] is None
    assert features[2]["properties"]["longitude"] is None
    assert features[2]["properties"]["latitude"] is None

    assert gdf.loc[1, "latitude"] == pytest.approx(20.0)
    assert gdf.loc[2, "longitude"] == pytest.approx(77.0)

    nan_gdf = gpd.GeoDataFrame(
        {"station_code": ["BAD_NAN"]},
        geometry=[Point(79.0, float("nan"))],
        crs="EPSG:4326",
    )
    with pytest.raises(ValueError, match="non-finite"):
        wrislib.export(nan_gdf, tmp_path / "nan.geojson")

    inf_gdf = gpd.GeoDataFrame(
        {"station_code": ["BAD_INF"]},
        geometry=[Point(float("inf"), 21.0)],
        crs="EPSG:4326",
    )
    with pytest.raises(ValueError, match="non-finite"):
        wrislib.export(inf_gdf, tmp_path / "inf.geojson")


def test_export_geojson_geodataframe_non_point_custom_geom_and_plain_dataframe(
    tmp_path: Path,
) -> None:
    import geopandas as gpd
    from shapely.geometry import LineString, Point, Polygon

    unedited_gdf = wrislib.to_geodataframe(_sample_timeseries_df().iloc[:2].copy())
    unedited_out = wrislib.export(unedited_gdf, tmp_path / "unedited.geojson")
    unedited_payload = json.loads(unedited_out.read_text(encoding="utf-8"))
    assert len(unedited_payload["features"]) == 2
    assert unedited_payload["features"][0]["geometry"] == {
        "type": "Point",
        "coordinates": [79.0882, 21.1458],
    }
    assert unedited_payload["features"][0]["properties"]["longitude"] == pytest.approx(79.0882)
    assert unedited_payload["features"][0]["properties"]["latitude"] == pytest.approx(21.1458)

    poly = Polygon([(78.0, 20.0), (79.0, 20.0), (79.0, 21.0), (78.0, 21.0), (78.0, 20.0)])
    line = LineString([(78.5, 20.2), (79.2, 20.8)])
    shapes_gdf = gpd.GeoDataFrame(
        {
            "name": ["basin_a", "river_b"],
            "shape": [poly, line],
            "centroid_geom": gpd.GeoSeries(
                [Point(78.5, 20.5), Point(78.85, 20.5)],
                crs="EPSG:4326",
            ),
        },
        geometry="shape",
        crs="EPSG:4326",
    )
    shapes_out = wrislib.export(shapes_gdf, tmp_path / "shapes.geojson")
    shapes_payload = json.loads(shapes_out.read_text(encoding="utf-8"))
    assert len(shapes_payload["features"]) == 2
    assert shapes_payload["features"][0]["geometry"]["type"] == "Polygon"
    assert shapes_payload["features"][0]["geometry"]["coordinates"] == [
        [[78.0, 20.0], [79.0, 20.0], [79.0, 21.0], [78.0, 21.0], [78.0, 20.0]]
    ]
    assert shapes_payload["features"][0]["properties"] == {"name": "basin_a"}
    assert shapes_payload["features"][1]["geometry"]["type"] == "LineString"
    assert shapes_payload["features"][1]["geometry"]["coordinates"] == [
        [78.5, 20.2],
        [79.2, 20.8],
    ]
    assert shapes_payload["features"][1]["properties"] == {"name": "river_b"}

    poly_with_meta = gpd.GeoDataFrame(
        {
            "name": ["basin_meta"],
            "latitude": [20.5],
            "longitude": [78.5],
        },
        geometry=[poly],
        crs="EPSG:4326",
    )
    poly_meta_out = wrislib.export(poly_with_meta, tmp_path / "poly_meta.geojson")
    poly_meta_payload = json.loads(poly_meta_out.read_text(encoding="utf-8"))
    assert poly_meta_payload["features"][0]["geometry"]["type"] == "Polygon"
    assert poly_meta_payload["features"][0]["properties"]["latitude"] == pytest.approx(20.5)
    assert poly_meta_payload["features"][0]["properties"]["longitude"] == pytest.approx(78.5)

    plain_df = pd.DataFrame(
        [
            {"station_code": "P1", "latitude": 21.1458, "longitude": 79.0882},
            {"station_code": "P2", "latitude": np.nan, "longitude": 79.0882},
        ]
    )
    plain_out = wrislib.export(plain_df, tmp_path / "plain.geojson")
    plain_payload = json.loads(plain_out.read_text(encoding="utf-8"))
    assert plain_payload["features"][0]["geometry"] == {
        "type": "Point",
        "coordinates": [79.0882, 21.1458],
    }
    assert plain_payload["features"][1]["geometry"] is None
    assert plain_payload["features"][1]["properties"]["latitude"] is None
    assert plain_payload["features"][1]["properties"]["longitude"] == pytest.approx(79.0882)


def test_stations_from_dataframe_all_none_agency_uncataloged() -> None:
    uncataloged = pd.DataFrame(
        [
            {
                "station_code": "UNC001",
                "station_name": None,
                "agency": None,
                "latitude": np.nan,
                "longitude": np.nan,
                "datetime": pd.Timestamp("2024-06-01"),
                "depth_m": 10.5,
            },
            {
                "station_code": "UNC001",
                "station_name": None,
                "agency": None,
                "latitude": np.nan,
                "longitude": np.nan,
                "datetime": pd.Timestamp("2024-06-10"),
                "depth_m": 11.2,
            },
            {
                "station_code": "UNC002",
                "station_name": None,
                "agency": None,
                "latitude": np.nan,
                "longitude": np.nan,
                "datetime": pd.Timestamp("2024-06-05"),
                "depth_m": 8.0,
            },
        ]
    )
    stations = wrislib.stations.from_dataframe(uncataloged)
    assert list(stations["station_code"]) == ["UNC001", "UNC002"]
    assert list(stations["n_obs"]) == [2, 1]
    assert stations["agency"].isna().all()
    assert stations.loc[0, "first_date"] == pd.Timestamp("2024-06-01")
    assert stations.loc[0, "last_date"] == pd.Timestamp("2024-06-10")


def test_filter_spatial_repairs_invalid_bowtie_geometry_and_enforces_bbox_bounds() -> None:
    import geopandas as gpd
    from shapely.geometry import Polygon

    bowtie = Polygon([(73.0, 18.0), (75.0, 20.0), (75.0, 18.0), (73.0, 20.0), (73.0, 18.0)])
    assert not bowtie.is_valid

    points_df = pd.DataFrame(
        [
            {"station_code": "LEFT_LOBE", "latitude": 19.0, "longitude": 73.2},
            {"station_code": "RIGHT_LOBE", "latitude": 19.0, "longitude": 74.8},
            {"station_code": "OUTSIDE", "latitude": 19.8, "longitude": 74.0},
        ]
    )
    direct = wrislib.filter_spatial(points_df, geometry=bowtie)
    assert list(direct["station_code"]) == ["LEFT_LOBE", "RIGHT_LOBE"]

    gdf = gpd.GeoDataFrame({"name": ["bowtie"]}, geometry=[bowtie], crs="EPSG:4326")
    from_gdf = wrislib.filter_spatial(points_df, geometry=gdf)
    assert list(from_gdf["station_code"]) == ["LEFT_LOBE", "RIGHT_LOBE"]

    for bad_bbox in (
        (-181.0, 10.0, 80.0, 20.0),
        (70.0, 10.0, 181.0, 20.0),
        (70.0, -91.0, 80.0, 20.0),
        (70.0, 10.0, 80.0, 91.0),
    ):
        with pytest.raises(ValueError, match="out of range"):
            wrislib.filter_spatial(points_df, bbox=bad_bbox)


def test_spatial_validation_rejects_bad_types_geos_errors_and_missing_active_geom() -> None:
    import geopandas as gpd
    from shapely.geometry import Polygon

    from wrislib.core.spatial import validate_bbox, validate_geometry, validate_near

    for bad_near in (
        "123",
        b"123",
        {0: 21.0, 1: 79.0, 2: 10.0},
        (True, 79.0, 10.0),
        ("21.0", 79.0, 10.0),
        (21.0, b"79", 10.0),
        (21.0, 79.0, {}),
    ):
        with pytest.raises(TypeError):
            validate_near(bad_near)

    for bad_bbox in (
        "1234",
        b"1234",
        {0: 70.0, 1: 10.0, 2: 80.0, 3: 20.0},
        (False, 10.0, 80.0, 20.0),
        ("70.0", 10.0, 80.0, 20.0),
        (70.0, b"10", 80.0, 20.0),
        (70.0, 10.0, {}, 20.0),
    ):
        with pytest.raises(TypeError):
            validate_bbox(bad_bbox)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        nan_poly = Polygon([(78.0, 20.0), (79.0, float("nan")), (79.0, 21.0), (78.0, 20.0)])
    with pytest.raises(ValueError, match="Invalid geometry"):
        validate_geometry(nan_poly)

    no_geom_gdf = gpd.GeoDataFrame({"station_code": ["ST1"]})
    with pytest.raises(ValueError, match="active geometry column"):
        validate_geometry(no_geom_gdf)


def test_transforms_json_scalar_index_collision_coords_and_seasonal_homogeneity(
    tmp_path: Path,
) -> None:
    import datetime

    from wrislib.core.transforms import _to_json_scalar

    assert _to_json_scalar(datetime.date(2024, 6, 15)) == "2024-06-15"
    assert _to_json_scalar(datetime.datetime(2024, 6, 15, 8, 30)) == "2024-06-15T08:30:00"
    assert _to_json_scalar(np.datetime64("2024-06-15")) == "2024-06-15"
    assert _to_json_scalar(np.datetime64("2024-06-15T08:30:00")) == "2024-06-15T08:30:00"
    assert _to_json_scalar(np.datetime64("2024-06-15T08:30:00", "ns")) == "2024-06-15T08:30:00"
    assert _to_json_scalar(np.datetime64("NaT")) is None

    date_df = pd.DataFrame(
        {
            "station_code": ["ST1"],
            "obs_date": [datetime.date(2024, 6, 15)],
            "np_day": pd.Series([np.datetime64("2024-06-15", "D")], dtype="object"),
            "np_ts": pd.Series([np.datetime64("2024-06-15", "D")]),
            "latitude": ["21.1458"],
            "longitude": ["79.0882"],
        }
    )
    gj_path = wrislib.export(date_df, tmp_path / "str_coords_and_dates.geojson")
    gj_payload = json.loads(gj_path.read_text(encoding="utf-8"))
    feat = gj_payload["features"][0]
    assert feat["geometry"] == {"type": "Point", "coordinates": [79.0882, 21.1458]}
    assert feat["properties"]["obs_date"] == "2024-06-15"
    assert feat["properties"]["np_day"] == "2024-06-15"
    assert feat["properties"]["np_ts"] == "2024-06-15T00:00:00"

    inf_df = pd.DataFrame(
        [
            {"station_code": "OK", "latitude": "21.1458", "longitude": "79.0882"},
            {"station_code": "INF", "latitude": float("inf"), "longitude": 79.0},
            {"station_code": "NEGINF", "latitude": 21.0, "longitude": float("-inf")},
        ]
    )
    gdf = wrislib.to_geodataframe(inf_df)
    assert gdf.geometry.iloc[0] is not None
    assert gdf.geometry.iloc[1] is None
    assert gdf.geometry.iloc[2] is None

    inf_gj_path = wrislib.export(inf_df, tmp_path / "inf_coords.geojson")
    inf_payload = json.loads(inf_gj_path.read_text(encoding="utf-8"))
    assert inf_payload["features"][0]["geometry"] == {
        "type": "Point",
        "coordinates": [79.0882, 21.1458],
    }
    assert inf_payload["features"][1]["geometry"] is None
    assert inf_payload["features"][2]["geometry"] is None

    dup_idx_same = pd.DataFrame(
        {"station_code": ["ST1", "ST2"], "depth_m": [4.0, 5.0]},
        index=pd.Index(["ST1", "ST2"], name="station_code"),
    )
    same_csv = wrislib.export(dup_idx_same, tmp_path / "same_idx.csv")
    same_back = pd.read_csv(same_csv)
    assert list(same_back.columns) == ["station_code", "depth_m"]

    dup_idx_diff = pd.DataFrame(
        {"station_code": ["ST1", "ST2"], "depth_m": [4.0, 5.0]},
        index=pd.Index(["ROW_A", "ROW_B"], name="station_code"),
    )
    diff_csv = wrislib.export(dup_idx_diff, tmp_path / "diff_idx.csv")
    diff_back = pd.read_csv(diff_csv)
    assert "station_code_index" in diff_back.columns
    assert list(diff_back["station_code"]) == ["ST1", "ST2"]

    years_apart_df = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2018-06-01 00:00:00"),
                "datatype_code": "HG1",
                "depth_m": 6.0,
            },
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-06-01 00:00:00"),
                "datatype_code": "GG1",
                "depth_m": 8.0,
            },
        ]
    )
    for freq in ("D", "ME"):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            wide = wrislib.to_wide(years_apart_df, value_col="depth_m", freq=freq)
        assert caught == []
        assert not wide.empty

    same_bucket_df = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-06-01 00:00:00"),
                "datatype_code": "HG1",
                "depth_m": 6.0,
            },
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-06-01 12:00:00"),
                "datatype_code": "GG1",
                "depth_m": 8.0,
            },
        ]
    )
    with pytest.warns(UserWarning, match="datatype_code"):
        wrislib.to_wide(same_bucket_df, value_col="depth_m", freq="D")

    gw_with_elev = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-06-15"),
                "depth_m": 6.0,
                "raw_value": -6.0,
                "unit": "m",
                "datatype_code": "GGZ",
                "mode": "Telemetric",
            },
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-06-16"),
                "depth_m": np.nan,
                "raw_value": 310.0,
                "unit": "m",
                "datatype_code": "MS4",
                "mode": "Telemetric",
            },
        ]
    )
    ok_depth = wrislib.seasonal_summary(gw_with_elev, value_col="depth_m")
    assert ok_depth["value"].tolist() == [pytest.approx(6.0)]
    with pytest.raises(ValueError, match="datatype_code"):
        wrislib.seasonal_summary(gw_with_elev, value_col="raw_value")

    ffs_mixed = pd.DataFrame(
        [
            {
                "ffs_station_code": "001-LKDHYD",
                "datetime": pd.Timestamp("2024-07-01 06:00:00"),
                "datatype_code": "HHS",
                "value": 515.0,
            },
            {
                "ffs_station_code": "001-LKDHYD",
                "datetime": pd.Timestamp("2024-07-01 06:00:00"),
                "datatype_code": "FIN",
                "value": 120.0,
            },
        ]
    )
    with pytest.raises(ValueError, match="datatype_code"):
        wrislib.seasonal_summary(ffs_mixed, value_col="value")

    mixed_unit = pd.DataFrame(
        [
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-07-01"),
                "value": 5.0,
                "unit": "m",
            },
            {
                "station_code": "ST1",
                "datetime": pd.Timestamp("2024-07-02"),
                "value": 120.0,
                "unit": "cumecs",
            },
        ]
    )
    with pytest.raises(ValueError, match="mixed units"):
        wrislib.seasonal_summary(mixed_unit, value_col="value")
