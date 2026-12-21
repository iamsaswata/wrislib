# API Reference

<p class="page-lead">
Reference for all functions, settings helpers, catalog and boundary classes, HTTP clients, and exceptions in <code>wrislib</code>.
</p>

Import everything directly from the top-level package (`import wrislib as wris`), and check the installed version with `wris.__version__`.

For dataset guides and examples, see [River Discharge](../datasets/discharge.md), [Groundwater](../datasets/groundwater.md), [Surface Water Quality](../datasets/swq.md), [Groundwater Quality](../datasets/gwq.md), [Reservoir Storage](../datasets/reservoir-storage.md), [Reservoir Operations](../datasets/reservoir-operations.md), [Finding Stations](../user-guide/discovery.md), [Reshaping and Export](../user-guide/transforms-export.md), and [Caching and Settings](../user-guide/caching-config.md).

## Summary

<p class="schema-group-title">Data Retrieval</p>

| Name | Summary |
| --- | --- |
| [`wris.discharge()`](#wrisdischarge) | Daily and sub-hourly river discharge (`m³/s`) from the National Water Data Portal (NWDP) and India-WRIS |
| [`wris.groundwater()`](#wrisgroundwater) | Groundwater depth below ground from India-WRIS |
| [`wris.swq()`](#wrisswq) | Field and laboratory surface water quality observations from India-WRIS |
| [`wris.gwq()`](#wrisgwq) | Field and laboratory groundwater quality observations from India-WRIS and NWDP |
| [`wris.reservoir()`](#wrisreservoir) | Multi-decade weekly and historical daily reservoir live storage |
| [`wris.reservoir_operations()`](#wrisreservoir_operations) | Hourly and sub-daily level, inflows, outflows, rainfall, and operational storage |

<p class="schema-group-title">Finding Stations and Spatial Filtering</p>

| Name | Summary |
| --- | --- |
| [`wris.locations()`](#wrislocations) | Browse states, districts, basins, sub-basins, and rivers by dataset |
| [`wris.agencies()`](#wrisagencies) | Offline lookup of reporting agencies by dataset and state |
| [`wris.parameters()`](#wrisparameters) | Browse India-WRIS surface and groundwater quality parameter names, units, and coverage |
| [`wris.reservoirs()`](#wrisreservoirs) | Offline search across Central Water Commission (CWC) storage and Flood Forecast System (FFS) operational reservoir lists |
| [`wris.stations()`](#wrisstations) | Find monitoring stations for river discharge, groundwater, surface water quality, groundwater quality, or reservoirs |
| [`wris.stations.from_dataframe()`](#wrisstationsfrom_dataframe) | Summarize unique stations or reservoirs from a downloaded DataFrame (alias `wris.stations_from_dataframe()`) |
| [`wris.filter_spatial()`](#wrisfilter_spatial) | Filter any table with coordinates by radius (`near=`), bounding box (`bbox=`), or polygon (`geometry=`) |
| [`wris.list_datasets()`](#wrislist_datasets) | List all registered dataset names |

<p class="schema-group-title">Reshaping and Export</p>

| Name | Summary |
| --- | --- |
| [`wris.to_wide()`](#wristo_wide) | Pivot observations into a table with dates as rows and stations as columns |
| [`wris.seasonal_summary()`](#wrisseasonal_summary) | Summarize observations across the four India Meteorological Department (IMD) hydrological seasons |
| [`wris.to_geodataframe()`](#wristo_geodataframe) | Convert tables with coordinates to a GeoPandas GeoDataFrame |
| [`wris.export()`](#wrisexport) | Export tables and GeoDataFrames to CSV, Parquet, JSON, or GeoJSON |

<p class="schema-group-title">Caching and Settings</p>

| Name | Summary |
| --- | --- |
| [`wris.configure()`](#wrisconfigure) | Update session settings (`proxy`, `cache_dir`, `boundary_version`, `max_workers`, etc.) |
| [`wris.get_config()`](#wrisget_config-and-wrisreset_config) / [`wris.reset_config()`](#wrisget_config-and-wrisreset_config) | Inspect or reset active session settings |
| [`wris.cache`](#wriscache) | Inspect (`info`, `get_dir`) or clear (`clear`) managed local cache files |

<p class="schema-group-title">Catalog, Boundaries, Clients, and Exceptions</p>

| Name | Summary |
| --- | --- |
| [`DischargeCatalog`](#dischargecatalog) | Cached river discharge station catalog loader and filter helper |
| [`GroundwaterCatalog`](#groundwatercatalog) | Cached groundwater station catalog loader and filter helper |
| [`SwqCatalog`](#swqcatalog) | Cached surface water quality station catalog loader and filter helper |
| [`GwqCatalog`](#gwqcatalog) | Cached groundwater quality station catalog loader and filter helper |
| [`BoundaryPlugin`](#boundaryplugin) | Versioned administrative and basin boundary lookup and station resolver |
| [`NwdpClient`](#nwdpclient) / [`WrisClient`](#wrisclient) / [`FfsClient`](#ffsclient) | Reusable HTTP clients for NWDP, India-WRIS, and CWC FFS batch queries |
| [`Exceptions`](#exceptions) | `WrisError` hierarchy (`LocationNotFoundError`, `DataNotAvailableError`, `GeoBlockError`, etc.) |

## Data Retrieval

### `wris.discharge`

Download daily manual and sub-hourly telemetric river discharge observations (`m³/s`) from publicly available gauges via the National Water Data Portal (NWDP, accessible globally without a proxy) and India-WRIS. Iterable filter parameters (`station`, `state`, `district`, `basin`, `sub_basin`, `river`, `agency`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array; `station` also accepts a `pd.DataFrame` containing a `station_code` column (such as the output of [`wris.stations("discharge", ...)`](#wrisstations)).

```python
wris.discharge(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
    max_workers: int | None = None,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: WrisClient | None = None,
    nwdp_client: NwdpClient | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `station` | <code>str &#124; Iterable[str] &#124; pd.DataFrame &#124; None</code> | `None` | One or more station codes (e.g. `"023-ERDBWN"`), or a `DataFrame` with a string `station_code` column. Numeric `station_code` entries raise `TypeError`. Can be combined with river, boundary, spatial, and agency filters to narrow the selection. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)` applied against the discharge station catalog. Does not append a `distance_km` column to the returned observation table. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive bounding box `(min_lon, min_lat, max_lon, max_lat)` applied against the discharge station catalog. |
| `geometry` | `Any` | `None` | Polygon or spatial boundary (`shapely` geometry, `GeoSeries`, `GeoDataFrame`, or vector file path such as `.geojson`, `.gpkg`, or `.shp`). Reprojected to `EPSG:4326` and repaired automatically when needed. |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | State or Union Territory name(s) resolved via [`BoundaryPlugin`](#boundaryplugin) (supports common aliases). Attaches `state` and `district` columns to the result. |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | District name(s) resolved via [`BoundaryPlugin`](#boundaryplugin) (disambiguate duplicate names with `state=`). Attaches `state` and `district` columns to the result. |
| `basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River basin name(s) or alias(es) resolved via [`BoundaryPlugin`](#boundaryplugin). Attaches `basin` and `sub_basin` columns to the result. |
| `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River sub-basin name(s) resolved via [`BoundaryPlugin`](#boundaryplugin) (disambiguate duplicate names with `basin=`). Attaches `basin` and `sub_basin` columns to the result. |
| `river` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River name(s) matched case-insensitively against the discharge station catalog (list names with `wris.locations("discharge", level="river")`). |
| `start` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp</code> | *(required)* | Start date (`"2023-07-01"`, `"2023-07"`, `"2023"`, `2023`, or date/timestamp). Required; `start` after `end` raises `ValueError`. |
| `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | End date (inclusive). If `None`, resolves to today's date. |
| `agency` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Reporting agency name(s) (e.g. `"CWC"`). `None` and `"all"` include all agencies matching the selected stations. |
| `mode` | `str` | `"all"` | Observation mode filter: `"all"`, `"manual"`, or `"telemetric"`. |
| `max_workers` | <code>int &#124; None</code> | `None` | Maximum worker threads for concurrent per-station requests (`None` uses `wris.get_config().max_workers`). |
| `boundary` | <code>str &#124; None</code> | `None` | Boundary version tag used when resolving `state`, `district`, `basin`, or `sub_basin` (`None` uses `wris.get_config().boundary_version`). |
| `boundary_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the boundary plugin base URL or local directory. |
| `cache` | `bool` | `True` | Read and write yearly per-station Parquet chunks, station catalog metadata, NWDP resource listings, and boundary files. Setting `cache=False` downloads fresh data without reading or updating the local cache. |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory for this call. |
| `catalog_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the discharge catalog Parquet URL or local file path (overrides `wris.configure(discharge_catalog_url=...)` and `WRIS_DISCHARGE_CATALOG_URL`). |
| `offline` | `bool` | `False` | Serve strictly from local cache without network calls. |
| `refresh` | `bool` | `False` | Download fresh observations, catalog metadata, NWDP resource listings, and boundary files and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy` | <code>str &#124; None</code> | `None` | Per-call proxy URL applied when contacting India-WRIS, NWDP, station catalog, or boundary servers. Not needed for NWDP stations. |
| `progress` | <code>bool &#124; None</code> | `None` | Show or hide the progress bar (`None` uses `wris.get_config().progress`). |
| `out` | <code>str &#124; Path &#124; None</code> | `None` | Export output path (`.parquet`, `.csv`, `.json`, `.geojson`). |
| `client` | <code>WrisClient &#124; None</code> | `None` | Optional reusable [`WrisClient`](#wrisclient) instance for India-WRIS stations or fallback. |
| `nwdp_client` | <code>NwdpClient &#124; None</code> | `None` | Optional reusable [`NwdpClient`](#nwdpclient) instance for NWDP stations. |

At least one selector (`station`, `state`, `district`, `basin`, `sub_basin`, `river`, `near`, `bbox`, or `geometry`) is required.

**Returns:** `pd.DataFrame` sorted by `["station_code", "datetime", "mode", "source"]` with 12 base columns:

`station_code`, `station_name`, `agency`, `river`, `latitude`, `longitude`, `datetime`, `discharge_cumecs`, `raw_value`, `raw_unit`, `mode`, `source`.

Location columns are inserted immediately after `agency` based on the filters used:

- Passing `state` or `district` inserts `state`, `district`.
- Passing `basin` or `sub_basin` inserts `basin`, `sub_basin`.
- Passing both administrative and watershed filters inserts `state`, `district`, `basin`, `sub_basin`.

See [River Discharge: Data Notes](../datasets/discharge.md#data-notes) for unit conversion, missing-value codes, and duplicate handling.

**`df.attrs`:** `dataset` (`"river_discharge"`), `sources` (list of sources present, e.g. `["nwdp"]`), `start`, `end`, `stations_requested`, `stations_fetched`, `stations_cached` (plus `boundary_version` when any boundary filter is used).

**Raises:** `ValueError` (missing selector, invalid date range, invalid `mode`, invalid cache flags, empty `station` input, or invalid spatial bounds), `TypeError` (including numeric `station_code` values), `KeyError` (`DataFrame` passed to `station=` without a `"station_code"` column), `FileNotFoundError` (missing `geometry` file path), [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

### `wris.groundwater`

Download groundwater depth-below-ground observations from India-WRIS (Central Ground Water Board, CGWB, and state groundwater boards). Iterable filter parameters (`station`, `state`, `district`, `basin`, `sub_basin`, `agency`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array; `station` also accepts a `pd.DataFrame` containing a `station_code` column (such as the output of [`wris.stations()`](#wrisstations)).

```python
wris.groundwater(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
    include_elevation: bool = False,
    max_workers: int | None = None,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: WrisClient | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `station` | <code>str &#124; Iterable[str] &#124; pd.DataFrame &#124; None</code> | `None` | One or more station codes (e.g. `"CGW0001"`), or a `DataFrame` with a string `station_code` column. Numeric `station_code` entries raise `TypeError` to preserve leading zeros. Can be combined with boundary, spatial, and agency filters to narrow the selection. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)` applied against the groundwater station catalog. Does not append a `distance_km` column to the returned observation table. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive bounding box `(min_lon, min_lat, max_lon, max_lat)` applied against the groundwater station catalog. |
| `geometry` | `Any` | `None` | Polygon or spatial boundary (`shapely` geometry, `GeoSeries`, `GeoDataFrame`, or vector file path such as `.geojson`, `.gpkg`, or `.shp`). Reprojected to `EPSG:4326` and repaired automatically when needed. |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | State or Union Territory name(s) resolved via [`BoundaryPlugin`](#boundaryplugin) (supports common aliases). Attaches `state` and `district` columns to the result. |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | District name(s) resolved via [`BoundaryPlugin`](#boundaryplugin) (supports aliases and spelling variants; disambiguate duplicate names with `state=`). Attaches `state` and `district` columns to the result. |
| `basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River basin name(s) or alias(es) resolved via [`BoundaryPlugin`](#boundaryplugin). Attaches `basin` and `sub_basin` columns to the result. |
| `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River sub-basin name(s) resolved via [`BoundaryPlugin`](#boundaryplugin) (disambiguate duplicate names with `basin=`). Attaches `basin` and `sub_basin` columns to the result. |
| `start` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp</code> | *(required)* | Start date (`"2023-01-01"`, `"2023-06"`, `"2023"`, `2023`, or date/timestamp). Required; `start` after `end` raises `ValueError`. |
| `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | End date (inclusive). If `None`, resolves to today's date (pass an explicit `end` such as `end=2023` or `end="2023-06"` to bound a single year or month). |
| `agency` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Reporting agency name(s) (e.g. `"CGWB"`). `None` and `"all"` both include all agencies matching the selected stations. |
| `mode` | `str` | `"all"` | Observation mode filter: `"all"`, `"manual"`, or `"telemetric"`. |
| `include_elevation` | `bool` | `False` | Include Mean Sea Level elevation rows (`MSL`, `MS4`, or `AMSL` descriptions). When `True`, they appear with `depth_m=NaN` and the original value preserved in `raw_value`. |
| `max_workers` | <code>int &#124; None</code> | `None` | Maximum worker threads for concurrent per-station requests (`None` uses `wris.get_config().max_workers`). |
| `boundary` | <code>str &#124; None</code> | `None` | Boundary version tag (e.g. `"2026"`, `"2011"`, `"2001"`, `"1991"`) used when resolving `state`, `district`, `basin`, or `sub_basin` (`None` uses `wris.get_config().boundary_version`). |
| `boundary_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the boundary plugin base URL or local directory (overrides `wris.configure(boundary_url=...)` and `WRIS_BOUNDARY_URL`). |
| `cache` | `bool` | `True` | Read and write yearly per-station Parquet chunks, station catalog metadata, and boundary files. Setting `cache=False` downloads fresh data without reading or updating the local cache. |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory for this call. |
| `catalog_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the groundwater catalog Parquet URL or local file path (overrides `wris.configure(catalog_url=...)` and `WRIS_CATALOG_URL`). |
| `offline` | `bool` | `False` | Serve strictly from local cache (cached station chunks, catalog, and boundary files) without network calls. |
| `refresh` | `bool` | `False` | Download fresh observations, catalog metadata, and boundary files and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy` | <code>str &#124; None</code> | `None` | Per-call proxy URL (e.g. `"socks5h://host:port"`), applied to India-WRIS API calls, catalog downloads, and boundary downloads. |
| `progress` | <code>bool &#124; None</code> | `None` | Show or hide the progress bar (`None` uses `wris.get_config().progress`). |
| `out` | <code>str &#124; Path &#124; None</code> | `None` | Export output path (`.parquet`, `.csv`, `.json`, `.geojson`). |
| `client` | <code>WrisClient &#124; None</code> | `None` | Optional reusable [`WrisClient`](#wrisclient) instance. |

At least one selector (`station`, `state`, `district`, `basin`, `sub_basin`, `near`, `bbox`, or `geometry`) is required.

**Returns:** `pd.DataFrame` sorted by `["station_code", "datetime", "datatype_code"]` with 14 base columns:

`station_code`, `station_name`, `agency`, `latitude`, `longitude`, `datetime`, `depth_m`, `raw_value`, `unit`, `datatype_code`, `mode`, `well_type`, `well_depth_m`, `aquifer_type`.

Location columns are inserted immediately after `agency` based on the filters used:

- Passing `state` or `district` inserts `state`, `district`.
- Passing `basin` or `sub_basin` inserts `basin`, `sub_basin`.
- Passing both administrative and watershed filters inserts `state`, `district`, `basin`, `sub_basin`.

See [Groundwater: Data Notes](../datasets/groundwater.md#data-notes) for depth sign conventions, missing-value handling, and elevation rows.

**`df.attrs`:** `dataset` (`"groundwater"`), `source` (`"indiawris.gov.in"`), `start`, `end`, `stations_requested`, `stations_fetched`, `stations_cached` (plus `boundary_version` when any boundary filter is used).

**Raises:** `ValueError` (missing selector, invalid date range, invalid `mode`, invalid cache flags, empty `station` input, or invalid spatial bounds), `TypeError` (including numeric `station_code` values in a DataFrame or iterable), `KeyError` (`DataFrame` passed to `station=` without a `"station_code"` column), `FileNotFoundError` (missing `geometry` file path), [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

### `wris.swq`

Download field and laboratory surface water quality observations from India-WRIS (CWC, Central Pollution Control Board, CPCB, and state agencies). Returns 12 station and sample metadata columns followed by each requested India-WRIS parameter column as published. Iterable filter parameters (`station`, `state`, `district`, `basin`, `sub_basin`, `agency`, `parameters`) accept a single string or an iterable of strings; `station` also accepts a `pd.DataFrame` containing a string `station_code` column.

```python
wris.swq(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    agency: str | Iterable[str] | None = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    near: tuple[float, float] | tuple[float, float, float] | None = None,
    radius_km: float | None = None,
    parameters: str | Iterable[str] | None = None,
    drop_empty: bool = True,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    out: str | Path | None = None,
    format: str | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    data_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    session: Any | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `station` | <code>str &#124; Iterable[str] &#124; pd.DataFrame &#124; None</code> | `None` | India-WRIS station code(s) or a `DataFrame` with a string `station_code` column. Keeps leading zeros, casing, and exact characters unchanged. |
| `state`, `district`, `basin`, `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Administrative or river-basin filter(s) resolved via [`BoundaryPlugin`](#boundaryplugin). |
| `agency` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Reporting agency name(s) (e.g. `"CWC"`, `"CPCB"`). `None` and `"all"` include all agencies. |
| `start`, `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | Optional lower and upper sample-date bounds. Date-only `end=` values are full-day inclusive; timestamp `end=` values apply an exact `<=` cutoff. Passing `pd.NaT` raises `ValueError`. |
| `near`, `radius_km` | spatial filter | `None` | Radius filter as `near=(lat, lon, radius_km)` or `near=(lat, lon)` with `radius_km=`. |
| `bbox`, `geometry` | spatial filters | `None` | Inclusive WGS84 bounding box `(min_lon, min_lat, max_lon, max_lat)` or polygon/`GeoDataFrame`/vector file path. |
| `parameters` | <code>str &#124; Iterable[str]</code> | *(required)* | India-WRIS parameter name (case-sensitive, e.g. `"_do"`), sequence of names, or `"all"` for all available parameters. Call [`wris.parameters("swq")`](#wrisparameters) to list valid names. |
| `drop_empty` | `bool` | `True` | When `True` and `parameters != "all"`, drops rows where all selected parameter columns are `NaN`. Ignored when `parameters="all"`. |
| `boundary`, `boundary_url` | <code>str &#124; Path &#124; None</code> | `None` | Boundary version and base URL/directory override for name resolution. |
| `out`, `format` | <code>str &#124; Path &#124; None</code> | `None` | Optional export destination and explicit format override (`"csv"`, `"parquet"`, `"json"`, `"geojson"`). |
| `cache`, `cache_dir`, `data_url`, `offline`, `refresh`, `proxy`, `session` | cache and network controls | `True` / `None` / `False` | Local caching (cached for 7 days), URL override (`wris.configure(swq_data_url=...)` / `WRIS_SWQ_DATA_URL`), offline use, proxy, and optional HTTP session. |

**Returns:** `pd.DataFrame` sorted by `["station_code", "datetime", "objectid"]` with 12 leading metadata columns (`station_code`, `station_name`, `state`, `district`, `basin`, `sub_basin`, `agency`, `latitude`, `longitude`, `datetime`, `sample_collection_id`, `objectid`) followed by the requested parameter column(s). Valid filters with zero matching rows return an empty DataFrame with the same columns.

See [Surface Water Quality: Data Notes](../datasets/swq.md#data-notes) for parameter conventions, missing values, and replicate records.

**`df.attrs`:** `dataset` (`"swq"`), `parameters`, `is_all_parameters`, `drop_empty`, `n_rows`, `n_stations`.

**Raises:** `ValueError` (missing/unknown `parameters=`, `NaT` or inverted dates, invalid `near`/`radius_km`/`bbox`/`geometry`, `format=` without `out=`, invalid cache flags), `TypeError`, `KeyError` (`station=` DataFrame missing `"station_code"`), `FileNotFoundError`, [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions).

### `wris.gwq`

Download field and laboratory groundwater quality observations from India-WRIS and NWDP (CGWB, CPCB, and state groundwater agencies). Returns 12 station and sample metadata columns followed by each requested India-WRIS parameter column as published. Iterable filter parameters (`station`, `state`, `district`, `basin`, `sub_basin`, `agency`, `parameters`) accept a single string or an iterable of strings; `station` also accepts a `pd.DataFrame` containing a string `station_code` column.

```python
wris.gwq(
    station: str | Iterable[str] | pd.DataFrame | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    agency: str | Iterable[str] | None = None,
    search: str | None = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    near: tuple[float, float] | tuple[float, float, float] | None = None,
    radius_km: float | None = None,
    parameters: str | Iterable[str] | None = None,
    drop_empty: bool = True,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    out: str | Path | None = None,
    format: str | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    data_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    session: Any | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `station` | <code>str &#124; Iterable[str] &#124; pd.DataFrame &#124; None</code> | `None` | Monitoring well station code(s) or a `DataFrame` with a string `station_code` column. Keeps leading zeros, casing, and exact characters unchanged. |
| `state`, `district`, `basin`, `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Administrative or river-basin filter(s) resolved via [`BoundaryPlugin`](#boundaryplugin). |
| `agency` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Reporting agency name(s) (e.g. `"CGWB"`, `"CPCB"`, `"Rajasthan GW"`). `None` and `"all"` include all agencies. |
| `search` | <code>str &#124; None</code> | `None` | Case-insensitive substring filter across well names and station codes. |
| `start`, `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | Optional lower and upper sample-date bounds. Date-only `end=` values are full-day inclusive; timestamp `end=` values apply an exact `<=` cutoff. Passing `pd.NaT` raises `ValueError`. |
| `near`, `radius_km` | spatial filter | `None` | Radius filter as `near=(lat, lon, radius_km)` or `near=(lat, lon)` with `radius_km=`. |
| `bbox`, `geometry` | spatial filters | `None` | Inclusive WGS84 bounding box `(min_lon, min_lat, max_lon, max_lat)` or polygon/`GeoDataFrame`/vector file path. |
| `parameters` | <code>str &#124; Iterable[str]</code> | *(required)* | India-WRIS parameter name (case-sensitive, e.g. `"f"`, `"no3"`, `"ec_gen"`), sequence of names, or `"all"` for all populated parameters. Call [`wris.parameters("gwq")`](#wrisparameters) to list valid names. |
| `drop_empty` | `bool` | `True` | When `True` and `parameters != "all"`, drops rows where all selected parameter columns are `NaN`. Ignored when `parameters="all"`. |
| `boundary`, `boundary_url` | <code>str &#124; Path &#124; None</code> | `None` | Boundary version and base URL/directory override for name resolution. |
| `out`, `format` | <code>str &#124; Path &#124; None</code> | `None` | Optional export destination and explicit format override (`"csv"`, `"parquet"`, `"json"`, `"geojson"`). |
| `cache`, `cache_dir`, `data_url`, `offline`, `refresh`, `proxy`, `session` | cache and network controls | `True` / `None` / `False` | Local caching (cached for 7 days), URL override (`wris.configure(gwq_data_url=...)` / `WRIS_GWQ_DATA_URL`), offline use, proxy, and optional HTTP session. |

**Returns:** `pd.DataFrame` sorted by `["station_code", "datetime", "objectid"]` with 12 leading metadata columns (`station_code`, `station_name`, `state`, `district`, `basin`, `sub_basin`, `agency`, `latitude`, `longitude`, `datetime`, `sample_collection_id`, `objectid`) followed by the requested parameter column(s). Valid filters with zero matching rows return an empty DataFrame with the same columns.

See [Groundwater Quality: Data Notes](../datasets/gwq.md#data-notes) for parameter conventions, missing values, and screening checks.

**`df.attrs`:** `dataset` (`"gwq"`), `parameters`, `is_all_parameters`, `drop_empty`, `n_rows`, `n_stations`.

**Raises:** `ValueError` (missing/unknown `parameters=`, `NaT` or inverted dates, invalid `near`/`radius_km`/`bbox`/`geometry`, `format=` without `out=`, invalid cache flags), `TypeError`, `KeyError` (`station=` DataFrame missing `"station_code"`), `FileNotFoundError`, [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions).

### `wris.reservoir`

Download reservoir level and live storage time series. For `agency="CWC"` (default), combines historical India-WRIS daily records (`1991` through `2025-07-11`) with CWC weekly bulletins (`2024` to present). Iterable filter parameters (`name`, `state`, `district`, `basin`, `sub_basin`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array.

```python
wris.reservoir(
    name: str | Iterable[str] | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    freq: str = "weekly",
    source: str = "auto",
    agency: str = "CWC",
    cache: bool = True,
    cache_dir: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    bulletin_url: str | Path | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: WrisClient | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `name` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Reservoir name(s), aliases, or National Register of Large Dams (NRLD) `reservoir_id`(s) (e.g. `"Tehri"`, `"D00742"`). If all location and spatial filters are `None`, downloads pan-India CWC reservoirs. |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by state name(s). |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by district name(s). |
| `basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by river basin name(s) (aliases like `"Kaveri"`, `"Tapti"` supported). |
| `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by sub-basin name(s). |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)`. Filters reservoirs within the radius and attaches a `distance_km` column. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive bounding box `(min_lon, min_lat, max_lon, max_lat)`. Can be combined with `near`, `geometry`, and location filters. |
| `geometry` | `Any` | `None` | Polygon or spatial boundary (`shapely` geometry, `GeoSeries`, `GeoDataFrame`, or vector file path). Reprojected to `EPSG:4326` and repaired automatically when needed. |
| `start` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | Start date. Omitting both `start` and `end` returns the latest CWC weekly bulletin snapshot (`agency="CWC"`, `freq="weekly"`, `source != "wris"`). Omitting `start` when `end` is supplied, or with `freq="daily"`, `source="wris"`, or a non-CWC `agency`, raises `ValueError`. |
| `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | End date (inclusive). If `start` is given and `end` is `None`, resolves to today's date (pass an explicit `end` to bound a single year or month). Passing `end` without `start` raises `ValueError`. |
| `freq` | `str` | `"weekly"` | `"weekly"` (uniform weekly Thursday series combining India-WRIS daily observations and CWC bulletins) or `"daily"` (India-WRIS daily rows only). |
| `source` | `str` | `"auto"` | `"auto"` (combines India-WRIS and bulletins with priority `rsms_bulletin > cwc_bulletin > wris`), `"wris"`, or `"bulletin"`. |
| `agency` | `str` | `"CWC"` | Reservoir reporting agency (`"CWC"`, `"APWRIMS"`, `"Gujarat"`, etc.). Non-CWC agencies query India-WRIS directly. |
| `cache` | `bool` | `True` | Enable local Parquet chunk caching for India-WRIS queries and local caching for the weekly bulletin archive. Setting `cache=False` downloads fresh data without reading or updating the local cache. |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory. |
| `offline` | `bool` | `False` | Use cached Parquet chunks and cached or local bulletin files only. |
| `refresh` | `bool` | `False` | Download fresh India-WRIS chunks and weekly bulletin data and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy` | <code>str &#124; None</code> | `None` | Per-call proxy URL applied to both India-WRIS API calls and weekly bulletin downloads. |
| `bulletin_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the weekly bulletin Parquet URL or local file path (overrides `wris.configure(bulletin_url=...)` and `WRIS_BULLETIN_URL`). |
| `progress` | <code>bool &#124; None</code> | `None` | Show or hide the progress bar. |
| `out` | <code>str &#124; Path &#124; None</code> | `None` | Export output path (`.parquet`, `.csv`, `.json`, `.geojson`). |
| `client` | <code>WrisClient &#124; None</code> | `None` | Optional reusable [`WrisClient`](#wrisclient) instance. |

**Returns:** `pd.DataFrame` sorted by `["reservoir_id", "reservoir_name", "state", "district", "date"]` with 20 columns (plus `distance_km` when `near` is specified):

`reservoir_id`, `reservoir_name`, `date`, `level_m`, `storage_bcm`, `storage_pct`, `live_cap_bcm`, `frl_m`, `last_year_storage_bcm`, `normal_10yr_storage_bcm`, `agency`, `state`, `district`, `basin`, `sub_basin`, `latitude`, `longitude`, `source`, `cadence`, `raw_name`.

See [Reservoir Storage: Data Notes](../datasets/reservoir-storage.md#data-notes) for weekly alignment, source priority, and missing-value rules.

**`df.attrs`:** `dataset` (`"reservoir"`), `agency`, `freq`, `sources`, `start`, `end`, `reservoir_count`, `chunks_cached`, `chunks_fetched`.

**Warnings and Raises:** Emits `UserWarning` when a CWC `freq="daily"` query overlaps the `2024-05-27` to `2025-05-26` blackout or crosses `2025-07-11`, when a non-CWC `agency=` is combined with `near`, `bbox`, `geometry`, `basin`, or `sub_basin` (non-CWC India-WRIS records typically lack coordinate and basin metadata), or when `offline=True` reads an incomplete cached period. Raises `ValueError`, `TypeError`, `FileNotFoundError` (missing `geometry` file), [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

### `wris.reservoir_operations`

Download hourly and sub-daily operational reservoir hydrology (level, inflow, total reported and component outflows, rainfall, operational storage) from CWC's Flood Forecast System (`ffs.india-water.gov.in`). Iterable filter parameters (`name`, `state`, `district`, `basin`, `river`, `station_code`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array.

```python
wris.reservoir_operations(
    name: str | Iterable[str] | None = None,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    station_code: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    raw: bool = False,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: FfsClient | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `name` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Dam name(s), aliases, NRLD `reservoir_id`(s), or FFS station code(s). |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter FFS stations by state name(s). |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter FFS stations by district name(s). |
| `basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter FFS stations by basin name(s). |
| `river` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter FFS stations by river name(s). |
| `station_code` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Explicit FFS station code(s) (e.g. `"029-MGD1"`). Trailing whitespace in FFS identifiers is handled transparently. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)`. Filters matching FFS stations within the radius and attaches a `distance_km` column. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive bounding box `(min_lon, min_lat, max_lon, max_lat)`. Can be combined with `near`, `geometry`, and location filters. |
| `geometry` | `Any` | `None` | Polygon or spatial boundary (`shapely` geometry, `GeoSeries`, `GeoDataFrame`, or vector file path). Reprojected to `EPSG:4326` and repaired automatically when needed. |
| `start` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | Start date or timestamp. Omitting both `start` and `end` returns the trailing 7 calendar days (`today - 6 days` at `00:00:00` through `today 23:59:59`). Passing `end` without `start` raises `ValueError`. |
| `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | End date or timestamp (inclusive; date-only inputs expand to `23:59:59`). If `start` is given and `end` is `None`, resolves to today at `23:59:59`. Passing `end` without `start` raises `ValueError`. |
| `raw` | `bool` | `False` | If `False`, returns one row per timestamp with separate columns for each core hydrology variable (`level_m`, `inflow_cumecs`, `outflow_cumecs`, `outflow_fou_cumecs`, `outflow_fol_cumecs`, `rainfall_mm`, `storage_mcm`). If `True`, returns one row per timestamp and portal sensor code (reuses the same monthly cache). |
| `cache` | `bool` | `True` | Enable monthly per-station Parquet caching (refreshed after 1 hour for the current month; kept cached once completed). Setting `cache=False` downloads fresh data without reading or updating the local cache. |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory. |
| `offline` | `bool` | `False` | Read strictly from cached monthly chunks. |
| `refresh` | `bool` | `False` | Download fresh monthly data and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy` | <code>str &#124; None</code> | `None` | Per-call proxy URL. |
| `progress` | <code>bool &#124; None</code> | `None` | Show or hide the progress bar. |
| `out` | <code>str &#124; Path &#124; None</code> | `None` | Export output path (`.parquet`, `.csv`, `.json`, `.geojson`). |
| `client` | <code>FfsClient &#124; None</code> | `None` | Optional reusable [`FfsClient`](#ffsclient) instance. |

**Returns:** `pd.DataFrame` (plus `distance_km` when `near` is specified):

- **`raw=False` (20 columns, sorted by `["ffs_station_code", "datetime"]`):** `reservoir_id`, `ffs_station_code`, `reservoir_name`, `datetime`, `level_m`, `inflow_cumecs`, `outflow_cumecs`, `outflow_fou_cumecs`, `outflow_fol_cumecs`, `rainfall_mm`, `storage_mcm`, `frl_m`, `mwl_m`, `state`, `district`, `basin`, `river`, `latitude`, `longitude`, `source`.
- **`raw=True` (17 columns, sorted by `["ffs_station_code", "datetime", "datatype_code"]`):** `reservoir_id`, `ffs_station_code`, `reservoir_name`, `datetime`, `datatype_code`, `value`, `validated_value`, `raw_value`, `frl_m`, `mwl_m`, `state`, `district`, `basin`, `river`, `latitude`, `longitude`, `source`.

See [Reservoir Operations: Data Notes](../datasets/reservoir-operations.md#data-notes) for datatype mappings, outflow columns, and timestamp filtering.

**`df.attrs`:** `dataset` (`"reservoir_operations"`), `source` (`"ffs"`), `raw`, `start`, `end`, `station_count`, `chunks_cached`, `chunks_fetched`.

**Warnings and Raises:** Emits `UserWarning` when `offline=True` reads an incomplete cached month. Raises `ValueError`, `TypeError`, `FileNotFoundError` (missing `geometry` file), [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions) (including when a valid CWC reservoir has no FFS inflow station or valid filters match zero stations), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

## Finding Stations and Spatial Filtering

### `wris.locations`

Browse and search states, districts, basins, sub-basins, and rivers for a dataset. For `"reservoir"` and `"reservoir_operations"`, reads built-in lists offline with no network calls. For `"discharge"` (`"river_discharge"`), `"groundwater"`, `"swq"` (`"surface_water_quality"`), and `"gwq"` (`"groundwater_quality"`), reads the cached boundary index via [`BoundaryPlugin`](#boundaryplugin) (along with [`DischargeCatalog`](#dischargecatalog) for `level="river"`, [`SwqCatalog`](#swqcatalog) for `"swq"`, and [`GwqCatalog`](#gwqcatalog) for `"gwq"`).

```python
wris.locations(
    dataset: str,
    level: str | None = None,
    *,
    state: str | None = None,
    basin: str | None = None,
    search: str | None = None,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `dataset` | `str` | *(required)* | Dataset name or alias: `"discharge"` (`"river_discharge"`), `"groundwater"`, `"swq"` (`"surface_water_quality"`), `"gwq"` (`"groundwater_quality"`), `"reservoir"`, or `"reservoir_operations"`. Other registered datasets without a location directory raise [`DataNotAvailableError`](#exceptions). |
| `level` | <code>str &#124; None</code> | `None` | Geographic level to list; valid values depend on `dataset` (see table below). When `None`, inferred as `"district"` if `state` is given, `"sub_basin"` (or `"river"` for `"reservoir_operations"`) if `basin` is given, and `"state"` otherwise. |
| `state` | <code>str &#124; None</code> | `None` | Restrict results to a single state (aliases supported). Infers `level="district"` when `level` is `None`. |
| `basin` | <code>str &#124; None</code> | `None` | Restrict results to a single river basin (aliases supported). Infers `level="sub_basin"` (or `"river"` for `"reservoir_operations"`) when `level` is `None`. |
| `search` | <code>str &#124; None</code> | `None` | Case-insensitive substring and alias filter. |
| `boundary` | <code>str &#124; None</code> | `None` | Boundary version tag for `"discharge"`, `"groundwater"`, `"swq"`, and `"gwq"` (e.g. `"2026"`, `"2011"`). |
| `boundary_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the boundary plugin base URL or local directory for `"discharge"`, `"groundwater"`, `"swq"`, and `"gwq"`. |
| `cache` | `bool` | `True` | Read and write the locally cached boundary index or station catalog (`"discharge"`, `"swq"`, and `"gwq"`). |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory for boundary or catalog files. |
| `catalog_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the station catalog URL or local file path for `"discharge"` (`level="river"`), `"swq"`, or `"gwq"`. |
| `offline` | `bool` | `False` | Serve boundary and catalog locations strictly from local cache without network calls. |
| `refresh` | `bool` | `False` | Download a fresh boundary index or station catalog (`"discharge"`, `"swq"`, and `"gwq"`) and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy` | <code>str &#124; None</code> | `None` | Per-call proxy URL applied when downloading boundary or catalog files. |

**Supported Datasets, Levels, and Returned Columns (`pd.DataFrame`):**

| Dataset | `level` | Returned Columns |
| --- | --- | --- |
| `"river_discharge"` (`"discharge"`) | `"state"` *(default)* | `state`, `district_count` |
| `"river_discharge"` (`"discharge"`) | `"district"` | `state`, `district`, `lgd_code` |
| `"river_discharge"` (`"discharge"`) | `"basin"` | `basin`, `sub_basin_count` |
| `"river_discharge"` (`"discharge"`) | `"sub_basin"` | `basin`, `sub_basin` |
| `"river_discharge"` (`"discharge"`) | `"river"` | `river`, `basin`, `station_count` |
| `"groundwater"` | `"state"` *(default)* | `state`, `district_count` |
| `"groundwater"` | `"district"` | `state`, `district`, `lgd_code` |
| `"groundwater"` | `"basin"` | `basin`, `sub_basin_count` |
| `"groundwater"` | `"sub_basin"` | `basin`, `sub_basin` |
| `"swq"` | `"state"` *(default)* | `state`, `station_count` |
| `"swq"` | `"district"` | `state`, `district`, `station_count` |
| `"swq"` | `"basin"` | `basin`, `station_count` |
| `"swq"` | `"sub_basin"` | `basin`, `sub_basin`, `station_count` |
| `"gwq"` | `"state"` *(default)* | `state`, `station_count` |
| `"gwq"` | `"district"` | `state`, `district`, `station_count` |
| `"gwq"` | `"basin"` | `basin`, `station_count` |
| `"gwq"` | `"sub_basin"` | `basin`, `sub_basin`, `station_count` |
| `"reservoir"` | `"state"` *(default)* | `state`, `reservoir_count` |
| `"reservoir"` | `"district"` | `state`, `district`, `reservoir_count` |
| `"reservoir"` | `"basin"` | `basin`, `reservoir_count` |
| `"reservoir"` | `"sub_basin"` | `basin`, `sub_basin`, `reservoir_count` |
| `"reservoir_operations"` | `"state"` *(default)* | `state`, `station_count` |
| `"reservoir_operations"` | `"district"` | `state`, `district`, `station_count` |
| `"reservoir_operations"` | `"basin"` | `basin`, `station_count` |
| `"reservoir_operations"` | `"river"` | `river`, `station_count` |

**Raises:** `ValueError` (unknown `dataset`, unsupported `level`, invalid cache flags, incompatible `state=`/`basin=` and `level=`, or both `state=` and `basin=` with `level=None`), `TypeError`, [`DataNotAvailableError`](#exceptions) (dataset without a location directory yet, or offline boundary cache miss), [`LocationNotFoundError`](#exceptions) (unknown `state` or `basin`).

### `wris.agencies`

Browse and search built-in reporting agency lists offline for a dataset (no network calls).

```python
wris.agencies(
    dataset: str,
    *,
    state: str | Iterable[str] | None = None,
    search: str | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `dataset` | `str` | *(required)* | Dataset name or alias: `"discharge"` (`"river_discharge"`), `"groundwater"`, `"swq"` (`"surface_water_quality"`), `"gwq"` (`"groundwater_quality"`), `"reservoir"`, or `"reservoir_operations"`. Registered datasets without a bundled agency directory yet raise [`DataNotAvailableError`](#exceptions). |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Restrict results to one or more states (aliases supported). |
| `search` | <code>str &#124; None</code> | `None` | Case-insensitive substring filter across agency and state names. |

**Returns:** `pd.DataFrame` sorted by `["state", "agency"]` with 2 columns: `agency`, `state`.

**Raises:** `ValueError` (unknown `dataset`), `TypeError`, [`DataNotAvailableError`](#exceptions) (dataset without a bundled agency directory yet), [`LocationNotFoundError`](#exceptions) (unknown `state`).

### `wris.parameters`

List India-WRIS surface water quality or groundwater quality parameter names, display labels, reported units, categories, observation and station counts, date spans, and reporting notes.

```python
wris.parameters(
    dataset: str = "swq",
    *,
    search: str | None = None,
    category: str | Iterable[str] | None = None,
    include_empty: bool | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    parameters_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `dataset` | `str` | `"swq"` | Water quality dataset name or alias: `"swq"` (`"surface_water_quality"`, `"water_quality"`, `"wq"`) or `"gwq"` (`"groundwater_quality"`). Other datasets raise `ValueError`. |
| `search` | <code>str &#124; None</code> | `None` | Case-insensitive substring search across `parameter`, `wris_label`, `reported_unit`, `category`, and `note` (normalizes `u`/`µ`/`μ`). |
| `category` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by one or more thematic categories (case-insensitive exact match). |
| `include_empty` | <code>bool &#124; None</code> | `None` | When `None`, returns the full parameter directory for `"swq"` and only populated parameters (`n_rows > 0`) for `"gwq"`. Pass `include_empty=True` to include unpopulated India-WRIS water-quality columns, or `include_empty=False` to keep only populated rows. |
| `cache`, `cache_dir`, `parameters_url`, `offline`, `refresh`, `proxy` | cache and network controls | `True` / `None` / `False` | Cache, offline, refresh, URL override (`swq_parameters_url` / `WRIS_SWQ_PARAMETERS_URL` or `gwq_parameters_url` / `WRIS_GWQ_PARAMETERS_URL`), and proxy controls. |

**Returns:** `pd.DataFrame` with 9 columns: `parameter`, `wris_label`, `reported_unit`, `category`, `n_rows`, `n_stations`, `date_min`, `date_max`, `note`.

**Raises:** `ValueError` (unsupported `dataset`, invalid cache flags), `TypeError`, [`DataNotAvailableError`](#exceptions).

### `wris.reservoirs`

Browse and spatially filter the built-in CWC storage reservoir list (`operations=False`) or the CWC FFS operational inflow station list (`operations=True`) offline with no network calls. Iterable filter parameters (`state`, `district`, `basin`, `sub_basin`, `river`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array.

```python
wris.reservoirs(
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    search: str | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    operations: bool = False,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by state name(s) or alias(es). |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by district name(s) or alias(es). |
| `basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by river basin name(s) or alias(es). |
| `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by sub-basin name(s) (`operations=False` only; raises `ValueError` when `operations=True`). |
| `river` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by river name(s) (`operations=True` only; raises `ValueError` when `operations=False`). |
| `search` | <code>str &#124; None</code> | `None` | Substring filter across names, aliases, IDs, states, districts, basins, and rivers. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)`. Adds `distance_km` and sorts nearest-first. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive bounding box `(min_lon, min_lat, max_lon, max_lat)`. |
| `geometry` | `Any` | `None` | Polygon or spatial boundary (`shapely` geometry, `GeoSeries`, `GeoDataFrame`, or vector file path). Reprojected to `EPSG:4326` and repaired automatically when needed. |
| `operations` | `bool` | `False` | If `False`, returns the CWC storage reservoir list. If `True`, returns the CWC FFS operational inflow station list. |

**Returns:** `pd.DataFrame` (plus `distance_km` when `near` is specified):

- **`operations=False` (13 columns):** `reservoir_id`, `reservoir_name`, `state`, `district`, `basin`, `sub_basin`, `frl_m`, `live_cap_bcm`, `latitude`, `longitude`, `wris_name`, `has_wris_history`, `ffs_station_code`.
- **`operations=True` (11 columns):** `ffs_station_code`, `reservoir_id`, `reservoir_name`, `state`, `district`, `basin`, `river`, `frl_m`, `mwl_m`, `latitude`, `longitude`.

**Raises:** [`LocationNotFoundError`](#exceptions), `ValueError` (invalid `near`/`bbox`/`geometry` or mismatched `river=`/`sub_basin=`), `TypeError`, `FileNotFoundError` (missing `geometry` file).

### `wris.stations`

Find monitoring stations for `"discharge"` (`"river_discharge"`), `"groundwater"` (default), `"swq"` (`"surface_water_quality"`), `"gwq"` (`"groundwater_quality"`), `"reservoir"`, or `"reservoir_operations"`. For `"reservoir"` and `"reservoir_operations"`, reads offline from [`wris.reservoirs()`](#wrisreservoirs). For `"discharge"`, `"groundwater"`, `"swq"`, and `"gwq"`, queries [`DischargeCatalog`](#dischargecatalog), [`GroundwaterCatalog`](#groundwatercatalog), [`SwqCatalog`](#swqcatalog), or [`GwqCatalog`](#gwqcatalog) (and [`BoundaryPlugin`](#boundaryplugin) when administrative or watershed filters are supplied).

```python
wris.stations(
    dataset: str = "groundwater",
    *,
    station: str | Iterable[str] | pd.DataFrame | None = None,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    river: str | Iterable[str] | None = None,
    search: str | None = None,
    agency: str | Iterable[str] | None = None,
    parameter: str | Iterable[str] | None = None,
    mode: str = "all",
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    boundary: str | None = None,
    boundary_url: str | Path | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `dataset` | `str` | `"groundwater"` | Dataset name or alias: `"discharge"` (`"river_discharge"`), `"groundwater"`, `"swq"` (`"surface_water_quality"`), `"gwq"` (`"groundwater_quality"`), `"reservoir"`, or `"reservoir_operations"`. Other registered datasets raise [`DataNotAvailableError`](#exceptions). |
| `station` | <code>str &#124; Iterable[str] &#124; pd.DataFrame &#124; None</code> | `None` | Station code(s) or a `DataFrame` with a string `station_code` column (`"discharge"`, `"groundwater"`, `"swq"`, and `"gwq"` only; raises `ValueError` for reservoir datasets). |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | State name(s). Omit all location and spatial filters to return the full pan-India catalog. |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | District name(s). |
| `basin`, `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River basin and sub-basin filter(s). Passing `sub_basin` with `"reservoir_operations"` raises `ValueError`. |
| `river` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River name filter(s) (`"discharge"` and `"reservoir_operations"` only; raises `ValueError` for `"groundwater"`, `"swq"`, `"gwq"`, and `"reservoir"`). |
| `search` | <code>str &#124; None</code> | `None` | Case-insensitive substring filter across station names and codes (plus river names for `"discharge"`, and location/alias fields on reservoir catalogs). |
| `agency` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Agency filter (`"discharge"`, `"groundwater"`, `"swq"`, and `"gwq"` only; `None` and `"all"` return all agencies; raises `ValueError` for reservoir datasets). |
| `parameter` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | India-WRIS water-quality parameter filter (case-sensitive; `"swq"` and `"gwq"` only; keeps stations measuring any listed parameter; raises `ValueError` on other datasets or unknown parameter names). |
| `mode` | `str` | `"all"` | `"all"`, `"manual"`, or `"telemetric"` (`"discharge"` and `"groundwater"` only; values other than `"all"` raise `ValueError` for `"swq"`, `"gwq"`, and reservoir datasets). |
| `start`, `end` | <code>date-like &#124; None</code> | `None` | Not accepted for `"discharge"`, `"groundwater"`, `"swq"`, or `"gwq"` (raises `ValueError`). For `"reservoir"` and `"reservoir_operations"`, ignored with a `UserWarning`. |
| `near`, `bbox`, `geometry` | spatial filters | `None` | Radius `(lat, lon, radius_km)`, bounding box `(min_lon, min_lat, max_lon, max_lat)`, or polygon/`GeoDataFrame`/vector file filter. |
| `boundary`, `boundary_url` | <code>str &#124; Path &#124; None</code> | `None` | Boundary version and base URL override (`"discharge"`, `"groundwater"`, `"swq"`, and `"gwq"` only; raises `ValueError` for reservoir datasets). |
| `cache`, `cache_dir`, `catalog_url`, `offline`, `refresh`, `proxy` | cache and network controls | `True` / `None` / `False` | Cache, offline, refresh, catalog URL, and proxy overrides for `"discharge"`, `"groundwater"`, `"swq"`, and `"gwq"` catalog and boundary files. |

**Returns:** `pd.DataFrame`:

- `dataset="river_discharge"` (`"discharge"`): 12 columns (`station_code`, `station_name`, `agency`, `state`, `district`, `basin`, `sub_basin`, `river`, `latitude`, `longitude`, `mode`, `source`). Filtering by `near=` sorts matching stations nearest-first without adding a `distance_km` column.
- `dataset="groundwater"`: 9 base columns (`station_code`, `station_name`, `agency`, `latitude`, `longitude`, `mode`, `well_type`, `well_depth_m`, `aquifer_type`). Passing `state`/`district` inserts `state`, `district` immediately after `agency`; passing `basin`/`sub_basin` inserts `basin`, `sub_basin` immediately after `agency` (or after `district`). Filtering by `near=` sorts matching stations nearest-first without adding a `distance_km` column.
- `dataset="swq"` (`"surface_water_quality"`): 14 station catalog columns (`station_code`, `station_name`, `state`, `district`, `basin`, `sub_basin`, `agency`, `latitude`, `longitude`, `n_samples`, `date_min`, `date_max`, `n_parameters`, `parameters`). Filtering by `near=` sorts matching stations nearest-first without adding a `distance_km` column.
- `dataset="gwq"` (`"groundwater_quality"`): 17 station catalog columns (`station_code`, `station_name`, `state`, `district`, `basin`, `sub_basin`, `agency`, `latitude`, `longitude`, `well_type`, `aquifer_type`, `well_depth_m`, `n_samples`, `date_min`, `date_max`, `n_parameters`, `parameters`). Filtering by `near=` sorts matching stations nearest-first without adding a `distance_km` column.
- `dataset="reservoir"`: same 13 columns as [`wris.reservoirs()`](#wrisreservoirs) (plus `distance_km` when `near` is specified).
- `dataset="reservoir_operations"`: same 11 columns as [`wris.reservoirs(operations=True)`](#wrisreservoirs) (plus `distance_km` when `near` is specified).

**Warnings and Raises:** Emits `UserWarning` when `start` or `end` is supplied for `"reservoir"` or `"reservoir_operations"`. Raises `ValueError` (including `start`/`end` on `"discharge"`, `"groundwater"`, `"swq"`, or `"gwq"`, or unsupported filters on dataset types), `TypeError`, `KeyError` (`DataFrame` passed to `station=` without `"station_code"`), `FileNotFoundError` (missing `geometry` file), [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions).

#### `wris.stations.from_dataframe`

Build a one-row-per-station (or reservoir) summary table from an already-downloaded observation `DataFrame` (no network calls). Also available directly at the top level as `wris.stations_from_dataframe()`. Automatically detects the identifier column across river discharge, groundwater, surface water quality, and groundwater quality (`station_code`), reservoir operations (`ffs_station_code`), and reservoir storage (`reservoir_id`, falling back to `reservoir_name` when `reservoir_id` is absent or entirely null).

```python
wris.stations.from_dataframe(
    df: pd.DataFrame,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Observation frame containing at least one recognized identifier column (`station_code`, `ffs_station_code`, `reservoir_id`, or `reservoir_name`). |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Optional radius filter `(latitude, longitude, radius_km)`. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Optional bounding box `(min_lon, min_lat, max_lon, max_lat)`. |
| `geometry` | `Any` | `None` | Optional polygon, `GeoSeries`, `GeoDataFrame`, or vector file path filter. |

**Returns:** One-row-per-station `pd.DataFrame` grouped by the detected identifier column (plus `agency` when present, and `reservoir_name` if `reservoir_id` has missing values), preferring rows with valid coordinates. Preserves whichever metadata columns exist in `df` from `("station_code", "station_name", "ffs_station_code", "reservoir_id", "reservoir_name", "agency", "state", "district", "basin", "sub_basin", "river", "latitude", "longitude", "frl_m", "mwl_m", "live_cap_bcm", "well_type", "well_depth_m", "aquifer_type", "mode")`, appends per-station completeness columns `n_obs` (`int64`), `first_date` (`datetime64[ns]`), and `last_date` (`datetime64[ns]`), and appends `distance_km` if `near` is specified.

**Raises:** `KeyError` (no recognized identifier column present), `ValueError` (invalid `near`/`bbox`/`geometry`), `TypeError`, `FileNotFoundError` (missing `geometry` file).

### `wris.filter_spatial`

Filter any `DataFrame` with latitude and longitude columns by Haversine radius (`near`), bounding box (`bbox`), and/or polygon boundary (`geometry`).

```python
wris.filter_spatial(
    df: pd.DataFrame,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    geometry: Any = None,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    include_distance: bool = True,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Input table containing coordinate columns. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | `(latitude, longitude, radius_km)` using mean Earth radius `6371.0088 km`. Sorts matches nearest-first and adds `distance_km` when `include_distance=True`. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive `(min_lon, min_lat, max_lon, max_lat)` filter. Can be combined with `near` and `geometry`. |
| `geometry` | `Any` | `None` | `shapely` geometry, `GeoSeries`, `GeoDataFrame`, or path (`str` or `Path`) to a vector file. Automatically reprojects to `EPSG:4326`, repairs invalid geometries, and includes points on boundaries (`shapely.covers`). |
| `lat_col` | `str` | `"latitude"` | Name of the latitude column. |
| `lon_col` | `str` | `"longitude"` | Name of the longitude column. |
| `include_distance` | `bool` | `True` | When `near` is given, include the computed `distance_km` column in the returned frame. |

**Returns:** Filtered `pd.DataFrame` copy with reset index (and `distance_km` column when `near` is used with `include_distance=True`). Rows with missing or non-numeric coordinates are excluded when any spatial filter is applied.

**Raises:** `ValueError` (invalid `near`/`bbox` bounds or empty/invalid `geometry`), `TypeError`, `KeyError` (missing coordinate columns), `FileNotFoundError` (missing `geometry` file path).

### `wris.list_datasets`

List all official dataset names registered in `wrislib`.

```python
wris.list_datasets() -> list[str]
```

**Returns:** `list[str]` of registered dataset keys:

`["groundwater", "reservoir", "reservoir_operations", "river_level", "river_discharge", "swq", "gwq", "rainfall", "soil_moisture", "evapotranspiration", "snowfall", "suspended_sediment", "temperature", "relative_humidity", "atmospheric_pressure", "solar_radiation", "wind_direction"]`.

## Reshaping and Export

### `wris.to_wide`

Pivot an observation `DataFrame` into a table with dates as rows and stations (or reservoirs) as columns, optionally resampling to a regular frequency.

```python
wris.to_wide(
    df: pd.DataFrame,
    *,
    value_col: str | None = None,
    index_col: str | None = None,
    columns_col: str | None = None,
    freq: str | None = None,
    agg: str = "mean",
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Input observation table. |
| `value_col` | <code>str &#124; None</code> | `None` | Numeric value column to pivot. When `None`, auto-detects in order: `"depth_m"` → `"discharge_cumecs"` → `"storage_bcm"` → `"inflow_cumecs"`. Required on surface water quality (`wris.swq()`) and groundwater quality (`wris.gwq()`) tables (omitting it or passing a metadata column raises `ValueError`). |
| `index_col` | <code>str &#124; None</code> | `None` | Timestamp or date column. When `None`, auto-detects in order: `"datetime"` → `"date"`. |
| `columns_col` | <code>str &#124; None</code> | `None` | Identifier column becoming output columns. When `None`, auto-detects in order: `"station_code"` → `"ffs_station_code"` → `"reservoir_id"` → `"reservoir_name"`, automatically falling back from `"reservoir_id"` to `"reservoir_name"` (with `UserWarning`) when `"reservoir_id"` contains missing values. |
| `freq` | <code>str &#124; None</code> | `None` | Optional pandas resample rule (e.g. `"D"`, `"W"`, `"ME"`, `"QE"`). |
| `agg` | `str` | `"mean"` | Aggregation function name (`"mean"`, `"median"`, `"min"`, `"max"`, `"last"`, etc.). |

**Returns:** `pd.DataFrame` with a sorted `DatetimeIndex` named after the resolved `index_col` and columns named after the resolved `columns_col`.

**Warnings and Raises:** Emits `UserWarning` when `reservoir_id` has missing values and falls back to `reservoir_name`, when multiple `datatype_code` values overlap per station (such as West Bengal `GGD` and `GGS` series), or when duplicate `reservoir_name` values span multiple states. Raises `KeyError` (missing resolved `index_col`, `columns_col`, or `value_col`) and `ValueError` (omitting `value_col` or passing a metadata column on surface or groundwater quality tables).

### `wris.seasonal_summary`

Summarize observations into India's four IMD hydrological seasons (`winter`: Jan to Feb, `pre_monsoon`: Mar to May, `monsoon`: Jun to Sep, `post_monsoon`: Oct to Dec).

```python
wris.seasonal_summary(
    df: pd.DataFrame,
    *,
    value_col: str | None = None,
    datetime_col: str | None = None,
    agg: str = "mean",
    pivot: bool = False,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Input observation table. |
| `value_col` | <code>str &#124; None</code> | `None` | Numeric value column to aggregate. When `None`, auto-detects in order: `"depth_m"` → `"discharge_cumecs"` → `"storage_bcm"` → `"inflow_cumecs"`. Required on surface water quality (`wris.swq()`) and groundwater quality (`wris.gwq()`) tables (omitting it or passing a metadata column raises `ValueError`). |
| `datetime_col` | <code>str &#124; None</code> | `None` | Timestamp or date column. When `None`, auto-detects in order: `"datetime"` → `"date"`. |
| `agg` | `str` | `"mean"` | Aggregation applied within each `(station, year, season)` group. |
| `pivot` | `bool` | `False` | If `False`, returns one row per station, year, and season with `year`, `season`, `value`, and `count` columns. If `True`, pivots seasons into chronologically ordered `{year}_{season}` columns. |

**Returns:** `pd.DataFrame` preserving any present metadata columns from `("station_code", "station_name", "reservoir_id", "reservoir_name", "ffs_station_code", "state", "district", "basin", "sub_basin", "river", "agency", "mode", "latitude", "longitude")`:

- `pivot=False`: `[*meta_cols, "year", "season", "value", "count"]`.
- `pivot=True`: `[*meta_cols, "<year>_<season>", ...]`.

**Raises:** `KeyError` (missing resolved `datetime_col` or `value_col`), `ValueError` (omitting `value_col` or passing a metadata column on surface or groundwater quality tables, or when non-null rows in `value_col` mix multiple `unit` values, multiple `raw_unit` values when summarizing `raw_value`, multiple `variable` values, or incompatible `datatype_code` groups: for example, mixing groundwater depth and elevation rows when summarizing `raw_value`, or passing multi-variable output from `wris.reservoir_operations(..., raw=True)`).

### `wris.to_geodataframe`

Convert a `DataFrame` with latitude and longitude columns into a `geopandas.GeoDataFrame` of `Point` geometries.

```python
wris.to_geodataframe(
    df: pd.DataFrame,
    *,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    crs: str = "EPSG:4326",
    drop_missing: bool = False,
) -> geopandas.GeoDataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Input table with coordinates. |
| `lat_col` | `str` | `"latitude"` | Latitude column name. |
| `lon_col` | `str` | `"longitude"` | Longitude column name. |
| `crs` | `str` | `"EPSG:4326"` | Coordinate reference system (CRS) string. |
| `drop_missing` | `bool` | `False` | If `True`, drops rows with missing or invalid coordinates. If `False`, retains them with `None` geometry. |

**Returns:** `geopandas.GeoDataFrame` with `Point(lon, lat)` geometries.

**Raises:** `KeyError` (missing coordinate columns).

### `wris.export`

Write any `DataFrame` or `GeoDataFrame` to CSV, Parquet, JSON, or GeoJSON. Automatically preserves meaningful indices (`DatetimeIndex`, `MultiIndex`, or any named index) as regular columns so outputs from `wris.to_wide()` retain their timestamp index across all formats.

- For a `DataFrame`, `"geojson"` builds `Point` geometries from `lat_col` and `lon_col` and skips any `"geometry"` column in feature `properties`.
- For a `geopandas.GeoDataFrame`, `"json"` drops the active geometry column automatically so tabular attributes are written cleanly; `"geojson"` requires an active geometry column and a CRS, reprojects automatically to `EPSG:4326` if needed, writes the active geometry directly, excludes geometry columns from `properties`, and syncs `lat_col`/`lon_col` properties for `Point` features.

```python
wris.export(
    df: pd.DataFrame,
    path: str | Path,
    *,
    fmt: str | None = None,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
) -> Path
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Table or `GeoDataFrame` to export. |
| `path` | <code>str &#124; Path</code> | *(required)* | Destination file path (parent directories are created automatically). |
| `fmt` | <code>str &#124; None</code> | `None` | Format override: `"csv"`, `"parquet"`, `"json"`, or `"geojson"`. Inferred from file suffix when `None`. |
| `lat_col` | `str` | `"latitude"` | Latitude column used for plain `DataFrame` `"geojson"` export (and synced for `GeoDataFrame` `Point` properties). |
| `lon_col` | `str` | `"longitude"` | Longitude column used for plain `DataFrame` `"geojson"` export (and synced for `GeoDataFrame` `Point` properties). |

**Returns:** `pathlib.Path` pointing to the written file.

**Raises:** `ValueError` (unsupported format, missing `lat_col`/`lon_col` on plain `DataFrame` GeoJSON export, missing active geometry column or CRS on `GeoDataFrame` GeoJSON export, or non-finite geometry coordinates).

## Caching and Settings

### `wris.configure`

Update session settings and return the active `WrisConfig` object. Unspecified parameters keep their current values.

```python
wris.configure(
    *,
    base_url: str = ...,
    proxy: str | None = ...,
    cache_dir: str | Path | None = ...,
    bulletin_url: str | Path | None = ...,
    catalog_url: str | Path | None = ...,
    discharge_catalog_url: str | Path | None = ...,
    swq_data_url: str | Path | None = ...,
    swq_catalog_url: str | Path | None = ...,
    swq_parameters_url: str | Path | None = ...,
    gwq_data_url: str | Path | None = ...,
    gwq_catalog_url: str | Path | None = ...,
    gwq_parameters_url: str | Path | None = ...,
    boundary_version: str | None = ...,
    boundary_url: str | Path | None = ...,
    timeout: float = ...,
    verify_ssl: bool | str | Path = ...,
    rate_limit: float = ...,
    max_retries: int = ...,
    max_workers: int = ...,
    progress: bool = ...,
) -> WrisConfig
```

| Setting | Default | Env Var | Description |
| --- | --- | --- | --- |
| `base_url` | `"https://indiawris.gov.in"` | None | India-WRIS API base URL. |
| `proxy` | `None` | `WRIS_PROXY` | HTTP/SOCKS proxy URL (e.g. `"socks5h://127.0.0.1:1080"`), applied to India-WRIS, NWDP, CWC FFS, water quality, weekly bulletin, station catalog, and boundary requests. |
| `cache_dir` | OS cache dir | `WRIS_CACHE_DIR` | Root directory for local Parquet chunks, bulletins, station catalogs, and boundary files (see [Local Cache](../user-guide/caching-config.md#local-cache)). |
| `bulletin_url` | `None` | `WRIS_BULLETIN_URL` | Custom URL or local path for `cwc_weekly_bulletins.parquet`. |
| `catalog_url` | `None` | `WRIS_CATALOG_URL` | Custom URL or local path for `groundwater_catalog.parquet`. |
| `discharge_catalog_url` | `None` | `WRIS_DISCHARGE_CATALOG_URL` | Custom URL or local path for `discharge_catalog.parquet`. |
| `swq_data_url` | `None` | `WRIS_SWQ_DATA_URL` | Custom URL or local path for surface water quality observations. |
| `swq_catalog_url` | `None` | `WRIS_SWQ_CATALOG_URL` | Custom URL or local path for the surface water quality station catalog. |
| `swq_parameters_url` | `None` | `WRIS_SWQ_PARAMETERS_URL` | Custom URL or local path for the surface water quality parameter directory. |
| `gwq_data_url` | `None` | `WRIS_GWQ_DATA_URL` | Custom URL or local path for groundwater quality observations. |
| `gwq_catalog_url` | `None` | `WRIS_GWQ_CATALOG_URL` | Custom URL or local path for the groundwater quality station catalog. |
| `gwq_parameters_url` | `None` | `WRIS_GWQ_PARAMETERS_URL` | Custom URL or local path for the groundwater quality parameter directory. |
| `boundary_version` | `"2026"` | `WRIS_BOUNDARY_VERSION` | Default boundary plugin version tag (e.g. `"2026"`, `"2011"`, `"2001"`, `"1991"`). Passing `None` resets to `"2026"` (or `WRIS_BOUNDARY_VERSION`). |
| `boundary_url` | `None` | `WRIS_BOUNDARY_URL` | Custom base URL or local directory for versioned boundary plugin files. |
| `timeout` | `45.0` | None | HTTP request timeout in seconds (finite, `> 0`). |
| `verify_ssl` | `True` | None | SSL certificate verification (<code>bool &#124; str &#124; Path</code>, default `True`), applied across India-WRIS (with a bundled intermediate certificate), NWDP, CWC FFS, water quality, catalog, bulletin, and boundary downloads. Pass a certificate authority (CA) bundle path or `False` to disable verification (see [Custom SSL Certificates](../user-guide/caching-config.md#custom-ssl-certificates)). |
| `rate_limit` | `10.0` | None | Maximum HTTP requests per second (finite `>= 0`; `0` disables throttling). |
| `max_retries` | `3` | None | Retry attempts on transient network or 5xx errors (`>= 0`). |
| `max_workers` | `4` | None | Default worker thread count for concurrent station downloads (integer `1` to `32`). |
| `progress` | `True` | None | Display progress bars during multi-item downloads. |

**Precedence:** Per-call keyword argument > `wris.configure(...)` > environment variable > built-in default.

**Raises:** `ValueError` or `TypeError` for invalid types or bounds (`timeout <= 0`, `rate_limit < 0`, `max_retries < 0`, out-of-range `max_workers`, invalid `boundary_version`, or empty `base_url`/`cache_dir`).

### `wris.get_config` and `wris.reset_config`

```python
wris.get_config() -> WrisConfig
wris.reset_config() -> WrisConfig
```

- `get_config()` returns the current active `WrisConfig` instance.
- `reset_config()` replaces the active configuration with a fresh `WrisConfig()` with default values and returns it.

### `wris.cache`

Cache inspection and management helpers operating strictly on `wrislib`-managed files inside the resolved cache directory (leaving unrelated user files untouched).

```python
wris.cache.info() -> dict[str, Any]
wris.cache.clear(dataset: str | None = None) -> int
wris.cache.get_dir() -> Path
```

| Function | Parameters | Returns | Description |
| --- | --- | --- | --- |
| `wris.cache.info()` | None | `dict[str, Any]` | Summary dictionary over managed cache files with keys `"cache_dir"` (`str`), `"file_count"` (`int`), `"total_bytes"` (`int`), and `"datasets"` (`list[str]`, including `"catalog"`, `"bulletins"`, and `"boundaries"` when present). |
| `wris.cache.clear(dataset=None)` | <code>dataset: str &#124; None = None</code> | `int` | Deletes only `wrislib`-managed cache files for all cached data or a single dataset or cache group (e.g. `"river_discharge"` / `"discharge"`, `"groundwater"`, `"swq"` / `"surface_water_quality"`, `"gwq"` / `"groundwater_quality"`, `"reservoir"`, `"reservoir_operations"`, `"catalog"`, `"bulletins"`, `"boundaries"`), prunes empty managed directories, and returns the number of deleted files. |
| `wris.cache.get_dir()` | None | `Path` | Returns the active resolved cache directory path. |

## Catalog, Boundaries, and Clients

### `DischargeCatalog`

Cached loader and filter helper for the river discharge station catalog (`discharge_catalog.parquet`), used internally by [`wris.stations("discharge", ...)`](#wrisstations), [`wris.locations("discharge", level="river")`](#wrislocations), and [`wris.discharge()`](#wrisdischarge).

```python
wris.DischargeCatalog(
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    ttl_hours: float = 168.0,
    timeout: float | None = None,
)
```

**Attributes and Properties:** `ttl_hours` (`float`), `catalog_url` (`str`), `cache_dir` (`Path`), `parquet_path` / `file_path` (`Path`), `meta_path` (`Path`).

| Method | Description |
| --- | --- |
| `load` | `load(*, include_routing=False, cache=True, offline=False, refresh=False, proxies=None, session=None) -> pd.DataFrame`<br>Loads and returns a cleaned copy of the 12-column public discharge station catalog. |
| `query` | `query(df=None, *, station=None, states=None, districts=None, basins=None, sub_basins=None, river=None, agency=None, mode="all", search=None, near=None, bbox=None, geometry=None, include_routing=False, cache=True, offline=False, refresh=False, proxies=None) -> pd.DataFrame`<br>Filters the catalog by station code, area, river, agency, mode, text search, and spatial filters. |
| `locations_frame` | `locations_frame(level="river", *, state=None, basin=None, search=None, cache=True, offline=False, refresh=False, proxies=None) -> pd.DataFrame`<br>Lists monitored rivers with basin name and station counts (`river`, `basin`, `station_count`). |
| `empty_frame` | `empty_frame(*, include_routing=False) -> pd.DataFrame`<br>Static method returning an empty typed DataFrame with the 12 public catalog columns. |

### `GroundwaterCatalog`

Cached loader and filter helper for the groundwater station catalog (`groundwater_catalog.parquet`), used internally by [`wris.stations()`](#wrisstations) and [`wris.groundwater()`](#wrisgroundwater).

```python
wris.GroundwaterCatalog(
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    ttl_hours: float = 168.0,
    timeout: float | None = None,
)
```

**Attributes and Properties:** `ttl_hours` (`float`), `catalog_url` (`str`), `cache_dir` (`Path`), `parquet_path` / `file_path` (`Path`), `meta_path` (`Path`).

| Method | Description |
| --- | --- |
| `load` | `load(*, cache=True, offline=False, refresh=False, proxies=None, session=None) -> pd.DataFrame`<br>Loads and returns a cleaned copy of the 9-column groundwater station catalog. |
| `query` | `query(df=None, *, station=None, agency=None, mode="all", search=None, near=None, bbox=None, geometry=None, cache=True, offline=False, refresh=False, proxies=None) -> pd.DataFrame`<br>Filters the catalog (or a provided frame) by station code, agency, mode, text search, and spatial filters. |
| `empty_frame` | `empty_frame() -> pd.DataFrame`<br>Static method returning an empty typed DataFrame with the 9 catalog columns. |

### `SwqCatalog`

Cached loader and filter helper for the surface water quality station catalog, used internally by [`wris.stations("swq", ...)`](#wrisstations) and [`wris.locations("swq", ...)`](#wrislocations).

```python
wris.SwqCatalog(
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    ttl_hours: float = 168.0,
    timeout: float | None = None,
)
```

**Attributes and Properties:** `catalog_url` (`str`), `parquet_path` (`Path`).

| Method | Description |
| --- | --- |
| `load` | `load(*, cache=True, offline=False, refresh=False, proxies=None, session=None) -> pd.DataFrame`<br>Loads and returns a cleaned copy of the SWQ station catalog. |
| `query` | `query(df=None, *, station=None, state=None, district=None, basin=None, sub_basin=None, agency=None, parameter=None, search=None, near=None, bbox=None, geometry=None, boundary=None, boundary_url=None, cache=True, cache_dir=None, offline=False, refresh=False, proxy=None, session=None) -> pd.DataFrame`<br>Filters the SWQ catalog by station code, geography, agency, measured parameter, text search, and spatial filters. |
| `locations_frame` | `locations_frame(level="state", *, state=None, basin=None, search=None, boundary=None, boundary_url=None, cache=True, cache_dir=None, offline=False, refresh=False, proxy=None, session=None) -> pd.DataFrame`<br>Lists states, districts, basins, or sub-basins with SWQ station counts. |
| `empty_frame` | `empty_frame(columns=None) -> pd.DataFrame`<br>Static method returning an empty typed DataFrame with SWQ catalog columns. |

### `GwqCatalog`

Cached loader and filter helper for the groundwater quality station catalog, used internally by [`wris.stations("gwq", ...)`](#wrisstations) and [`wris.locations("gwq", ...)`](#wrislocations).

```python
wris.GwqCatalog(
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    ttl_hours: float = 168.0,
    timeout: float | None = None,
)
```

**Attributes and Properties:** `catalog_url` (`str`), `parquet_path` (`Path`).

| Method | Description |
| --- | --- |
| `load` | `load(*, cache=True, offline=False, refresh=False, proxies=None, session=None) -> pd.DataFrame`<br>Loads and returns a cleaned copy of the GWQ station catalog (including `well_type`, `aquifer_type`, and `well_depth_m`). |
| `query` | `query(df=None, *, station=None, state=None, district=None, basin=None, sub_basin=None, agency=None, parameter=None, search=None, near=None, bbox=None, geometry=None, boundary=None, boundary_url=None, cache=True, cache_dir=None, offline=False, refresh=False, proxy=None, session=None) -> pd.DataFrame`<br>Filters the GWQ catalog by station code, geography, agency, measured parameter, text search, and spatial filters. |
| `locations_frame` | `locations_frame(level="state", *, state=None, basin=None, search=None, boundary=None, boundary_url=None, cache=True, cache_dir=None, offline=False, refresh=False, proxy=None, session=None) -> pd.DataFrame`<br>Lists states, districts, basins, or sub-basins with GWQ station counts. |
| `empty_frame` | `empty_frame(columns=None) -> pd.DataFrame`<br>Static method returning an empty typed DataFrame with GWQ catalog columns. |

### `BoundaryPlugin`

Versioned administrative (`state`, `district`) and watershed (`basin`, `sub_basin`) boundary index and station-mapping loader, used internally by [`wris.locations()`](#wrislocations) and [`wris.stations()`](#wrisstations) (for `"discharge"`, `"groundwater"`, `"swq"`, and `"gwq"`), as well as [`wris.discharge()`](#wrisdischarge), [`wris.groundwater()`](#wrisgroundwater), [`wris.swq()`](#wrisswq), and [`wris.gwq()`](#wrisgwq).

```python
wris.BoundaryPlugin(
    version: str | None = None,
    base_url: str | Path | None = None,
    cache_dir: str | Path | None = None,
    ttl_days: float = 30.0,
    timeout: float | None = None,
)
```

**Attributes and Properties:** `version` (`str`), `ttl_days` (`float`), `base_url` (`str`), `stations_url` (`str`), `index_url` (`str`), `stations_path` (`Path`), `index_path` (`Path`).

| Method | Description |
| --- | --- |
| `info` | `info(*, cache=True, offline=False, refresh=False, proxy=None) -> dict[str, Any]`<br>Returns boundary metadata from the version's index JSON. |
| `locations_frame` | `locations_frame(level="state", *, state=None, basin=None, search=None, cache=True, offline=False, refresh=False, proxy=None) -> pd.DataFrame`<br>Lists states, districts (with `lgd_code`), basins, or sub-basins for this boundary version. |
| `query_stations` | `query_stations(*, state=None, district=None, basin=None, sub_basin=None, cache=True, offline=False, refresh=False, proxy=None) -> tuple[pd.DataFrame, list[str]]`<br>Returns matching station codes with resolved boundary columns and the list of attached column names. |
| `resolve_state` | `resolve_state(name, *, cache=True, offline=False, refresh=False, proxy=None) -> str`<br>Resolves a state name or alias to its standard boundary name. |
| `resolve_district` | `resolve_district(name, *, states=None, cache=True, offline=False, refresh=False, proxy=None) -> tuple[str, str]`<br>Resolves a district name or alias (optionally scoped to `states=`) to `(district, state)`. |
| `resolve_basin` | `resolve_basin(name, *, cache=True, offline=False, refresh=False, proxy=None) -> str`<br>Resolves a river basin name or alias to its standard boundary name. |
| `resolve_sub_basin` | `resolve_sub_basin(name, *, basins=None, cache=True, offline=False, refresh=False, proxy=None) -> tuple[str, str]`<br>Resolves a sub-basin name or alias (optionally scoped to `basins=`) to `(sub_basin, basin)`. |

### `NwdpClient`

Low-level HTTP client for the National Water Data Portal (`nwdp.nwic.gov.in`) with automatic retries, 24-hour resource list caching, paginated table queries, and CSV fallback. Supports use as a context manager (`with wris.NwdpClient() as client:`).

```python
wris.NwdpClient(
    *,
    base_url: str = "https://nwdp.nwic.gov.in",
    proxy: str | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    cache_dir: str | Path | None = None,
    ttl_hours: float = 24.0,
    session: requests.Session | None = None,
)
```

**Attributes and Properties:** `base_url` (`str`), `proxy` (<code>str &#124; None</code>), `timeout` (`float`), `max_retries` (`int`), `cache_dir` (`Path`), `ttl_hours` (`float`), `resource_cache_path` (`Path`).

| Method | Description |
| --- | --- |
| `clone` | `clone() -> NwdpClient`<br>Creates a worker client with its own `requests.Session` while sharing configuration and cache settings for thread-safe concurrent requests. |
| `get_package_resources` | `get_package_resources(package_id, *, cache=True, refresh=False, offline=False) -> list[dict[str, Any]]`<br>Downloads (or reads from cache) CSV and tabular resource listings for an NWDP package. |
| `select_resources` | `select_resources(package_id, *, start_year, end_year, state_hints=(), cache=True, refresh=False, offline=False) -> list[dict[str, Any]]`<br>Selects package resources matching the requested year span and optional state hints. |
| `fetch_station_records` | `fetch_station_records(resource, *, filter_field, filter_value, limit=32000) -> list[dict[str, Any]]`<br>Paginates NWDP tabular queries for a station filter (falling back to CSV download if the table resource is inactive). |
| `close` | `close() -> None`<br>Closes the underlying `requests.Session` if owned by the client. |

### `WrisClient`

Low-level rate-limited HTTP client for `indiawris.gov.in` with automatic retries (waiting `1.5 s`, `4.0 s`, then `10.0 s` between attempts), geo-block detection, and automatic extraction of India-WRIS JSON responses. Supports use as a context manager (`with wris.WrisClient() as client:`).

```python
wris.WrisClient(
    config: WrisConfig | None = None,
    proxy: str | dict[str, str] | None = None,
    session: requests.Session | None = None,
    sleep_fn: Callable[[float], None] | None = None,
)
```

| Method | Description |
| --- | --- |
| `clone` | `clone() -> WrisClient`<br>Creates a worker client with its own `requests.Session` while sharing configuration, proxy settings, and the rate limiter for thread-safe concurrent requests. |
| `post_raw_json` | `post_raw_json(path, *, params=None, json_body=None, empty_on_500_markers=()) -> Any`<br>POST request returning parsed JSON (`list` or `dict`). Returns `[]` on HTTP 500 when the response body matches any marker in `empty_on_500_markers`. |
| `post_json` | `post_json(path, *, params=None, json_body=None) -> dict[str, Any]`<br>POST request asserting a JSON object response. |
| `post_dataset` | `post_dataset(path, params) -> list[dict[str, Any]]`<br>Send a POST request to an India-WRIS dataset path and return the `data` list (treats HTTP 500 `"No data found"` responses as `[]`). |
| `post_master` | `post_master(path, json_body) -> list[dict[str, Any]]`<br>Send a JSON POST request to an India-WRIS reference-list path and return its `data` list. |
| `close` | `close() -> None`<br>Closes the underlying `requests.Session` if owned by the client. |

### `FfsClient`

Low-level rate-limited HTTP client for CWC's Flood Forecast System (`ffs.india-water.gov.in`) with automatic retries, pagination, and geo-block detection. Supports use as a context manager (`with wris.FfsClient() as client:`).

```python
wris.FfsClient(
    config: WrisConfig | None = None,
    proxy: str | dict[str, str] | None = None,
    session: requests.Session | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    base_url: str = "https://ffs.india-water.gov.in",
)
```

| Method | Description |
| --- | --- |
| `get_raw_json` | `get_raw_json(path, *, params=None) -> Any`<br>GET request returning parsed JSON with rate limiting and retry handling. |
| `fetch_station_entries` | `fetch_station_entries(station_code_raw, start_dt, end_dt_exclusive, *, page_size=500) -> list[dict[str, Any]]`<br>Download paged CWC FFS observations for a single station (keeping raw `station_code_raw` whitespace unchanged) over `[start_dt, end_dt_exclusive)`. |
| `close` | `close() -> None`<br>Closes the underlying `requests.Session` if owned by the client. |

## Exceptions

All `wrislib` exceptions inherit from `WrisError`:

```text
Exception
└── WrisError
    ├── GeoBlockError
    ├── ApiError
    ├── DataNotAvailableError
    └── LocationError              (also inherits from ValueError)
        ├── LocationNotFoundError
        └── AmbiguousLocationError
```

| Exception | Attributes | When Raised |
| --- | --- | --- |
| `WrisError` | None | Base class for all `wrislib` exceptions. |
| `GeoBlockError` | None | TCP connect timeout to `indiawris.gov.in` or `ffs.india-water.gov.in` with no proxy configured (these portals drop TCP packets from non-Indian IP addresses). |
| `ApiError` | <code>status_code: int &#124; None</code>, `message: str` | Portal HTTP 4xx or 5xx error, SSL handshake failure, malformed JSON response, or exhausted network retries. |
| `DataNotAvailableError` | None | Valid filters match zero monitoring sites or reservoirs, or the requested date range or area has no available data (such as an `offline=True` cache, catalog, or boundary miss; CWC `freq="daily"` after `2025-07-11` or inside the `2024-05-27` to `2025-05-26` blackout; a CWC dam without an FFS inflow station; a catalog, bulletin, or boundary download failure; or `wris.locations()`/`wris.agencies()`/`wris.stations()` for a registered dataset without metadata yet). |
| `LocationError` | None | Base class for location resolution errors (subclasses both `WrisError` and `ValueError`). |
| `LocationNotFoundError` | None | Unknown state, district, basin, sub-basin, river, reservoir name or ID, or FFS station code (error message includes close-match suggestions and split/parent-district notes when available). |
| `AmbiguousLocationError` | None | District, split historical district, sub-basin, reservoir, or FFS station name matches multiple entities; disambiguate with `state=...`, `basin=...`, `reservoir_id`, or `station_code`. |
