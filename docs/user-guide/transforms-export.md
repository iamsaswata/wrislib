# Reshaping and Export

<p class="page-lead">
Reshape observation tables with dates as rows and stations as columns, summarize by Indian hydrological seasons, convert to GIS layers, or export to tabular and spatial file formats.
</p>

| Function | Purpose | Output |
| --- | --- | --- |
| `wris.to_wide()` | Pivot observations into a table with dates as rows and stations (or reservoirs) as columns | `DataFrame` |
| `wris.seasonal_summary()` | Summarize observations across Indian hydrological seasons | `DataFrame` (long or pivoted) |
| `wris.to_geodataframe()` | Convert latitude and longitude columns into GIS point layers | `GeoDataFrame` (`EPSG:4326` default) |
| `wris.export()` | Write DataFrames or GeoDataFrames to Parquet, CSV, JSON, or GeoJSON | Output `Path` |

## Dates as Rows, Stations as Columns

`wris.to_wide()` pivots an observation table into a table with dates as rows and stations (or reservoirs) as columns. Time (`datetime` or `date`), identifier (`station_code`, `ffs_station_code`, `reservoir_id`, or `reservoir_name`), and primary value (`discharge_cumecs`, `depth_m`, `storage_bcm`, or `inflow_cumecs`) columns are detected automatically; pass `value_col=` to choose a different variable and `freq=` to resample onto a regular time step. For surface water quality tables from `wris.swq()` and groundwater quality tables from `wris.gwq()`, pass `value_col=` to choose which parameter column to pivot.

=== "River Discharge"

    ```python
    import wrislib as wris

    karna = wris.discharge(
        station="017-HGDDDN",
        start="2023-09-05",
        end="2023-09-30",
    )
    daily = wris.to_wide(karna, freq="D")
    ```

=== "Groundwater"

    ```python
    import wrislib as wris

    gw = wris.groundwater(
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-31",
        mode="telemetric",
    )
    daily = wris.to_wide(gw, freq="D")
    ```

=== "Surface Water Quality"

    ```python
    import wrislib as wris

    wq = wris.swq(
        basin="Ganga",
        parameters=["_do", "bod3_27"],
        start=2022,
        end=2024,
    )
    monthly_do = wris.to_wide(wq, value_col="_do", freq="MS")
    ```

=== "Groundwater Quality"

    ```python
    import wrislib as wris

    df = wris.gwq(
        state="Rajasthan",
        district="Nagaur",
        parameters=["ec_gen", "f"],
        start=2020,
        end=2023,
    )
    annual_f = wris.to_wide(df, value_col="f", freq="YE")
    ```

=== "Reservoir Storage"

    ```python
    import wrislib as wris

    res = wris.reservoir(basin="Krishna", start=2020, end=2023)
    pct = wris.to_wide(
        res,
        value_col="storage_pct",
        columns_col="reservoir_name",
    )
    ```

=== "Reservoir Operations"

    ```python
    import wrislib as wris

    ops = wris.reservoir_operations(
        basin="Krishna",
        start="2025-08-01",
        end="2025-08-07",
    )
    daily = wris.to_wide(ops, value_col="inflow_cumecs", freq="D")
    ```

Omit `freq=` to keep original observation timestamps, and pass `agg=` *(default `"mean"`)* to choose how resampled intervals or duplicate timestamps are aggregated. `wris.to_wide()` emits a `UserWarning` in three cases: when auto-detection falls back from `reservoir_id` to `reservoir_name` due to missing IDs (common in state-agency reservoir tables); when multiple `datatype_code` values overlap for a station at the same timestamp or resampling interval (filter to a single `mode=` or `datatype_code` first to avoid averaging distinct series); and when pivoting by `reservoir_name` merges identically named reservoirs across multiple states. See [`wris.to_wide()`](../reference/api.md#wristo_wide) for all options.

## Seasonal Summaries

`wris.seasonal_summary()` computes per-station summaries across the four India Meteorological Department (IMD) seasons:

| Season | Months |
| --- | --- |
| `winter` | January to February |
| `pre_monsoon` | March to May |
| `monsoon` | June to September |
| `post_monsoon` | October to December |

The primary value column (`discharge_cumecs`, `depth_m`, `storage_bcm`, or `inflow_cumecs`) and time column (`datetime` or `date`) are detected automatically; pass `value_col=` to summarize another variable (required for surface water quality tables from `wris.swq()` and groundwater quality tables from `wris.gwq()`). Station or reservoir metadata (including `mode` when present, so manual and telemetric series remain separate) is preserved. By default (`agg="mean"`, `pivot=False`), each row reports `year`, `season`, `value`, and `count`; pass `pivot=True` to pivot `value` into chronologically ordered `<year>_<season>` columns.

=== "River Discharge"

    ```python
    import wrislib as wris

    brahmani = wris.discharge(river="Brahmani", start=2023, end=2023)
    seasonal = wris.seasonal_summary(brahmani, pivot=True)
    ```

=== "Groundwater"

    ```python
    import wrislib as wris

    gw = wris.groundwater(state="Goa", start=2021, end=2023)
    summary = wris.seasonal_summary(gw)
    wide = wris.seasonal_summary(gw, agg="median", pivot=True)
    ```

=== "Surface Water Quality"

    ```python
    import wrislib as wris

    wq = wris.swq(basin="Ganga", parameters=["_do", "ph_gen"], start=2022, end=2024)
    seasonal_do = wris.seasonal_summary(wq, value_col="_do", pivot=True)
    ```

=== "Groundwater Quality"

    ```python
    import wrislib as wris

    kl_wq = wris.gwq(state="Kerala", parameters=["ec_gen", "no3"], start=2020, end=2023)
    seasonal_ec = wris.seasonal_summary(kl_wq, value_col="ec_gen", pivot=True)
    ```

=== "Reservoir Storage"

    ```python
    import wrislib as wris

    res = wris.reservoir(basin="Krishna", start=2018, end=2023)
    seasonal = wris.seasonal_summary(res, value_col="storage_bcm")
    ```

`wris.seasonal_summary()` verifies that non-null observations share a single measurement type and raises `ValueError` if rows mix units (`unit` or `raw_unit`), variables, or incompatible `datatype_code` values. For example, it raises `ValueError` when summarizing `raw_value` with `include_elevation=True` (mixing depths and elevations), when discharge `raw_value` mixes `m3/sec` and `cusec`, or when given raw multi-variable output from `wris.reservoir_operations(..., raw=True)`. Filter to one variable or `datatype_code` first. See [`wris.seasonal_summary()`](../reference/api.md#wrisseasonal_summary) for full details.

## GIS Layers (GeoDataFrames)

`wris.to_geodataframe()` converts any DataFrame with `latitude` and `longitude` columns (customizable via `lat_col=` and `lon_col=`) into a `geopandas.GeoDataFrame` of point locations in WGS84 (`EPSG:4326`); pass `crs=` to override. Rows with missing or invalid coordinates are kept with null geometry unless `drop_missing=True` is passed.

```python
import wrislib as wris

dams = wris.reservoirs(basin="Krishna")
gdf = wris.to_geodataframe(dams, drop_missing=True)
```

See [`wris.to_geodataframe()`](../reference/api.md#wristo_geodataframe) for custom coordinate columns or coordinate reference system (CRS) options.

## File Export

`wris.export()` writes any DataFrame or GeoDataFrame to Parquet (`.parquet`), CSV (`.csv`), JSON (`.json`), or GeoJSON (`.geojson`), inferring the format from the file extension (override with `fmt=`) and creating missing parent directories automatically. Parquet preserves column types (including leading-zero station codes), whereas CSV stores plain text. For GeoJSON, a plain DataFrame builds point features from `latitude` and `longitude`, while a GeoDataFrame writes its active geometry reprojected to `EPSG:4326`. Exporting a GeoDataFrame to JSON omits the geometry column and writes tabular attributes only.

```python
import wrislib as wris

res = wris.reservoir(basin="Krishna")
wris.export(res, "outputs/krishna_latest.parquet")
wris.export(res, "outputs/krishna_latest.csv")
wris.export(res, "outputs/krishna_latest.json")
wris.export(res, "outputs/krishna_latest.geojson")
```

`wris.export()` keeps the date index and any named index as regular columns, so pivoted tables from `wris.to_wide()` export directly with their timestamps intact:

```python
import wrislib as wris

res = wris.reservoir(basin="Cauvery", start=2023, end=2024)
wide = wris.to_wide(
    res,
    value_col="storage_pct",
    columns_col="reservoir_name",
)
wris.export(wide, "outputs/cauvery_storage_wide.csv")
```

### Save While Downloading

Pass `out=` to `wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.gwq()`, `wris.reservoir()`, or `wris.reservoir_operations()` to save results directly to a file while returning the DataFrame:

```python
import wrislib as wris

df = wris.groundwater(
    state="Goa",
    start=2021,
    end=2023,
    out="outputs/goa_gw.parquet",
)
```

See [`wris.export()`](../reference/api.md#wrisexport) for all supported formats and arguments.
