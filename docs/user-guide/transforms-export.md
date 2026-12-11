# Transforms

<p class="page-lead">
Reshape observation tables into time-series matrices, summarize by Indian hydrological seasons, convert to GeoDataFrames, or export to tabular and GIS formats.
</p>

## Wide Matrix

`wris.to_wide()` pivots an observation table into a date-by-station (or reservoir) matrix. Time and identifier columns are detected automatically across all three datasets—select the variable with `value_col=` *(default `"depth_m"`)* and pass `freq=` to resample onto a regular time step.

=== "Groundwater"

    ```python
    import wrislib as wris

    gw = wris.groundwater(district="Nagpur", start=2022, end=2023)
    unflagged = gw[gw["qc_flag"].isna()]
    monthly = wris.to_wide(unflagged, value_col="depth_m", freq="ME")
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
        start="2026-12-01",
        end="2026-12-07",
    )
    daily = wris.to_wide(ops, value_col="inflow_cumecs", freq="D")
    ```

Omit `freq=` to keep original observation timestamps, and pass `agg=` *(default `"mean"`)* to choose how resampled bins or duplicate timestamps are aggregated. On non-CWC state reservoirs where `reservoir_id` is absent, `wris.to_wide()` automatically falls back to `reservoir_name` (emitting a `UserWarning`). It also emits a `UserWarning` if multiple `datatype_code` values collide per station (such as West Bengal `GGD` and `GGS` series) or if same-named reservoirs appear across different states. See [`wris.to_wide()`](../reference/api.md#wristo_wide) for all options.

## Seasonal Summaries

`wris.seasonal_summary()` aggregates observations across the four India Meteorological Department (IMD) hydrological seasons:

| Season | Months |
| --- | --- |
| `winter` | January – February |
| `pre_monsoon` | March – May |
| `monsoon` | June – September |
| `post_monsoon` | October – December |

Station and reservoir metadata columns (including `mode`, so manual and telemetric series stay separated) are preserved automatically. By default (`pivot=False`), each row reports `year`, `season`, `value`, and `count`; pass `pivot=True` to arrange seasons as chronologically ordered `{year}_{season}` columns.

=== "Groundwater"

    ```python
    import wrislib as wris

    gw = wris.groundwater(state="Goa", start=2021, end=2023)
    unflagged = gw[gw["qc_flag"].isna()]
    tidy = wris.seasonal_summary(unflagged)
    wide = wris.seasonal_summary(unflagged, agg="median", pivot=True)
    ```

=== "Reservoir Storage"

    ```python
    import wrislib as wris

    res = wris.reservoir(basin="Krishna", start=2018, end=2023)
    seasonal = wris.seasonal_summary(res, value_col="storage_bcm")
    ```

See [`wris.seasonal_summary()`](../reference/api.md#wrisseasonal_summary) for full details.

## GeoDataFrames

`wris.to_geodataframe()` converts any DataFrame containing `latitude` and `longitude` columns into a `geopandas.GeoDataFrame` with WGS84 (`EPSG:4326`) point geometries (requires optional `geopandas`). Rows with missing coordinates are kept with null geometry by default; pass `drop_missing=True` to exclude them.

```python
import wrislib as wris

dams = wris.reservoirs(basin="Krishna")
gdf = wris.to_geodataframe(dams, drop_missing=True)
```

See [`wris.to_geodataframe()`](../reference/api.md#wristo_geodataframe) for custom coordinate columns or CRS options.

## File Export

`wris.export()` writes any `DataFrame` or `GeoDataFrame` to **Parquet**, **CSV**, **JSON**, or **GeoJSON**, inferring the format from the file extension (or `fmt=`). Exporting a `GeoDataFrame` to `.json` drops the shapely `geometry` column automatically so tabular attributes serialize cleanly.

```python
import wrislib as wris

res = wris.reservoir(basin="Krishna")
wris.export(res, "outputs/krishna_latest.parquet")
wris.export(res, "outputs/krishna_latest.csv")
wris.export(res, "outputs/krishna_latest.json")
wris.export(res, "outputs/krishna_latest.geojson")
```

Wide matrices from `wris.to_wide()` can be exported directly; `wris.export()` automatically preserves `DatetimeIndex` and other named indices as columns:

```python
import wrislib as wris

gw = wris.groundwater(district="Nagpur", start=2022, end=2023)
unflagged = gw[gw["qc_flag"].isna()]
monthly = wris.to_wide(unflagged, freq="ME")
wris.export(monthly, "outputs/nagpur_monthly_wide.csv")
```

### Export During Fetch

Pass `out=` to `wris.groundwater()`, `wris.reservoir()`, or `wris.reservoir_operations()` to save downloads directly to disk while returning the DataFrame:

```python
import wrislib as wris

df = wris.groundwater(
    state="Goa",
    start=2018,
    end=2023,
    out="outputs/goa_gw.parquet",
)
```

See [`wris.export()`](../reference/api.md#wrisexport) for all supported formats and arguments.
