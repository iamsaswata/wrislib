# API Reference

<p class="page-lead">
Complete reference for all top-level functions, configuration helpers, low-level HTTP clients, and exceptions exported by <code>wrislib</code>.
</p>

All public symbols are exported directly from the top-level package (`import wrislib as wris`), and the installed version is exposed via `wris.__version__`.

For dataset guides and applied workflows, see [Groundwater](../datasets/groundwater.md), [Reservoir Storage](../datasets/reservoir-storage.md), [Reservoir Operations](../datasets/reservoir-operations.md), [Discovery](../user-guide/discovery.md), [Transforms](../user-guide/transforms-export.md), and [Configuration](../user-guide/caching-config.md).

## Summary

<p class="schema-group-title">Data Retrieval</p>

| Name | Summary |
| --- | --- |
| [`wris.groundwater()`](#wrisgroundwater) | Standardized groundwater depth below ground from India-WRIS |
| [`wris.reservoir()`](#wrisreservoir) | Multi-decade weekly and historical daily reservoir live storage |
| [`wris.reservoir_operations()`](#wrisreservoir_operations) | Hourly and sub-daily level, inflows, outflows, rainfall, and operational storage |
| [`wris.fetch()`](#wrisfetch) | Generic entry point for adapter-driven India-WRIS datasets |

<p class="schema-group-title">Discovery and Spatial Filtering</p>

| Name | Summary |
| --- | --- |
| [`wris.locations()`](#wrislocations) | Offline lookup of states, districts, basins, sub-basins, and rivers |
| [`wris.agencies()`](#wrisagencies) | Offline lookup of reporting agencies by dataset and state |
| [`wris.reservoirs()`](#wrisreservoirs) | Offline search across the 178 CWC storage and 145 FFS operational catalogs |
| [`wris.stations()`](#wrisstations) | Discover monitoring stations for groundwater or reservoirs |
| [`wris.stations.from_dataframe()`](#wrisstationsfrom_dataframe) | Extract unique stations or reservoirs from a fetched DataFrame |
| [`wris.filter_spatial()`](#wrisfilter_spatial) | Filter any table with coordinates by radius (`near=`) or bounding box (`bbox=`) |
| [`wris.list_datasets()`](#wrislist_datasets) | List all registered dataset names |

<p class="schema-group-title">Transforms and Export</p>

| Name | Summary |
| --- | --- |
| [`wris.to_wide()`](#wristo_wide) | Pivot observations into a date-by-station wide matrix |
| [`wris.seasonal_summary()`](#wrisseasonal_summary) | Aggregate observations across the four IMD hydrological seasons |
| [`wris.to_geodataframe()`](#wristo_geodataframe) | Convert tables with coordinates to a GeoPandas GeoDataFrame |
| [`wris.export()`](#wrisexport) | Export tables to CSV, Parquet, JSON, or GeoJSON |

<p class="schema-group-title">Configuration and Cache</p>

| Name | Summary |
| --- | --- |
| [`wris.configure()`](#wrisconfigure) | Update global session settings (`proxy`, `cache_dir`, `timeout`, etc.) |
| [`wris.get_config()`](#wrisget_config-and-wrisreset_config) / [`wris.reset_config()`](#wrisget_config-and-wrisreset_config) | Inspect or reset active session configuration |
| [`wris.cache`](#wriscache) | Inspect (`info`, `get_dir`) or clear (`clear`) local cached files |

<p class="schema-group-title">Clients and Exceptions</p>

| Name | Summary |
| --- | --- |
| [`WrisClient`](#wrisclient) / [`FfsClient`](#ffsclient) | Reusable rate-limited HTTP clients for batch queries |
| [`Exceptions`](#exceptions) | `WrisError` hierarchy (`LocationNotFoundError`, `DataNotAvailableError`, `GeoBlockError`, etc.) |

## Data Retrieval

### `wris.groundwater`

Fetch standardized groundwater depth-below-ground observations from India-WRIS (CGWB and State Ground Water Boards). Iterable filter parameters (`state`, `district`, `basin`, `sub_basin`, `station`, `agency`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array.

```python
wris.groundwater(
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    station: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    agency: str | Iterable[str] | None = "CGWB",
    mode: str = "all",
    normalize_sign: bool = True,
    include_elevation: bool = False,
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
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | State or UT name(s) (supports aliases like `"Orissa"`, `"NCT of Delhi"`). Mutually exclusive with `station`. If given without `district`, `basin`, `sub_basin`, `near`, or `bbox`, fetches all districts in the selected state(s); may also narrow catalog-backed queries. |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | District name(s) (resolves aliases and spelling variants automatically). Mutually exclusive with `station`; may also narrow catalog-backed queries. |
| `basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River basin name(s), code(s), or alias(es) (25 WRIS basins). Routes through the unified station catalog, fetches only required districts, and clips strictly to matching wells. Mutually exclusive with `station`. |
| `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River sub-basin name(s) (99 WRIS sub-basins). Routes through the unified station catalog and clips strictly to matching wells. Mutually exclusive with `station`. |
| `station` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | One or more WRIS station codes (e.g. `"CGW0001"`). Fills in location, agency, and well details from `StationCatalog` when available and runs coordinate repair and quality checks on the filled metadata. Mutually exclusive with `state`, `district`, `basin`, `sub_basin`, `near`, and `bbox`. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)` routed through the unified station catalog. Appends `distance_km`. Mutually exclusive with `station`. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive bounding box `(min_lon, min_lat, max_lon, max_lat)` routed through the unified station catalog. Mutually exclusive with `station`. |
| `start` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp</code> | *(required)* | Start date (`"2023-01-01"`, `"2023-06"`, `"2023"`, `2023`, or date/timestamp). Required; passing `end` without `start` is not permitted, and `start` after `end` raises `ValueError`. |
| `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | End date (inclusive). If `None`, resolves to today's date (pass an explicit `end` such as `end=2023` or `end="2023-06"` to bound a single year or month). |
| `agency` | <code>str &#124; Iterable[str] &#124; None</code> | `"CGWB"` | Reporting agency name, iterable of agencies, or `"all"` to discover all agencies active in each district. |
| `mode` | `str` | `"all"` | Observation mode filter: `"all"`, `"manual"` (`HG*`/`MSL`, falling back to the `mode` column), or `"telemetric"` (`GG*`/`MS4`, including West Bengal `GGD` and `GGS`, falling back to the `mode` column). When `mode="all"` returns both Manual and Telemetric rows, emits `UserWarning`. |
| `normalize_sign` | `bool` | `True` | Apply `abs()` to telemetric depth rows (`GG*`) to produce positive depths below ground level (m bgl) in `depth_m`, preserving negative manual artesian readings (`HG*`) and keeping untouched server values in `raw_value`. |
| `include_elevation` | `bool` | `False` | Include Mean Sea Level elevation rows (`MSL`, `MS4`, `AMSL`). When `True`, they appear with `depth_m=NaN` and `qc_flag="NON_DEPTH_DATATYPE"`. |
| `cache` | `bool` | `True` | Read/write local Parquet chunks (monthly for spans `<= 62` days, yearly otherwise). Setting `cache=False` downloads fresh observations and station catalog metadata without reading or updating the local cache. |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory for this call. |
| `catalog_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the unified station catalog Parquet URL or local file path used for `basin`/`sub_basin`/`near`/`bbox` queries (overrides `wris.configure(catalog_url=...)` and `WRIS_CATALOG_URL`). |
| `offline` | `bool` | `False` | Serve strictly from local cache (and cached or local station catalog) without network calls. |
| `refresh` | `bool` | `False` | Download fresh observations (and station catalog metadata on catalog-backed queries) and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy` | <code>str &#124; None</code> | `None` | Per-call proxy URL (e.g. `"socks5h://host:port"`), applied to both India-WRIS API calls and station catalog downloads. |
| `progress` | <code>bool &#124; None</code> | `None` | Show/hide progress bar (`None` uses `wris.get_config().progress`). |
| `out` | <code>str &#124; Path &#124; None</code> | `None` | Export output path (`.parquet`, `.csv`, `.json`, `.geojson`). Writes deduplicated, sorted rows in batches for `.parquet`. |
| `client` | <code>WrisClient &#124; None</code> | `None` | Optional reusable [`WrisClient`](#wrisclient) instance. |

**Returns:** `pd.DataFrame` sorted by `["station_code", "datetime"]` with 22 columns:

`station_code`, `station_name`, `datetime`, `depth_m`, `raw_value`, `unit`, `mode`, `datatype_code`, `description`, `agency`, `state`, `district`, `tehsil`, `block`, `village`, `latitude`, `longitude`, `well_type`, `well_depth_m`, `aquifer_type`, `station_status`, `qc_flag`.

Catalog-backed queries (`basin`, `sub_basin`, `near`, or `bbox`) additionally attach `basin` and `sub_basin` columns, plus `distance_km` when `near` is specified.

See [Groundwater — Quality Flags](../datasets/groundwater.md#quality-flags) for standardization and `qc_flag` definitions.

**`df.attrs`:** `dataset` (`"groundwater"`), `source` (`"indiawris.gov.in"`), `start`, `end`, `chunks_total`, `chunks_cached`, `chunks_fetched` (plus `catalog_stations_matched` on catalog-backed queries and `unconfirmed_periods` when any administrative period remained empty after retries).

**Warnings and Raises:** Emits `UserWarning` when `mode="all"` returns a mix of Manual and Telemetric observations, when India-WRIS returns no agency list for a district under `agency="all"` (falling back to `CGWB` plus any explicitly named agencies), when an administrative period remains empty after retries (recorded in `df.attrs["unconfirmed_periods"]`), or when `offline=True` reads a pre-v0.2.1 district cache. Raises `ValueError`, `TypeError`, [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

### `wris.reservoir`

Fetch unified reservoir level and live storage time series. For `agency="CWC"` (default), automatically stitches historical India-WRIS `/resdnlddata` (`1991–2025-07-11`) with CWC weekly bulletins (`2024–present`, 178 NRLD-keyed reservoirs). Iterable filter parameters (`name`, `state`, `district`, `basin`, `sub_basin`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array.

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
| `name` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Reservoir name(s), aliases, or NRLD `reservoir_id`(s) (e.g. `"Tehri"`, `"D00742"`). If all location and spatial filters are `None`, fetches pan-India CWC reservoirs. |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by state name(s). |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by district name(s). |
| `basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by river basin name(s) (aliases like `"Kaveri"`, `"Tapti"` supported). |
| `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by sub-basin name(s). |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)`. Filters reservoirs within the radius and attaches a `distance_km` column. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive bounding box `(min_lon, min_lat, max_lon, max_lat)`. Can be combined with `near` and location filters. |
| `start` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | Start date. Omitting both `start` and `end` returns the latest CWC weekly bulletin snapshot (`agency="CWC"`, `freq="weekly"`, `source != "wris"`). Omitting `start` when `end` is supplied, or with `freq="daily"`, `source="wris"`, or a non-CWC `agency`, raises `ValueError`. |
| `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | End date (inclusive). If `start` is given and `end` is `None`, resolves to today's date (pass an explicit `end` to bound a single year or month). Passing `end` without `start` raises `ValueError`. |
| `freq` | `str` | `"weekly"` | `"weekly"` (uniform weekly Thursday series combining India-WRIS daily observations and CWC bulletins) or `"daily"` (strictly India-WRIS daily rows only). |
| `source` | `str` | `"auto"` | `"auto"` (stitches WRIS and bulletins with priority `rsms_bulletin > cwc_bulletin > wris`), `"wris"`, or `"bulletin"`. |
| `agency` | `str` | `"CWC"` | Reservoir reporting agency (`"CWC"`, `"APWRIMS"`, `"Gujarat"`, etc.). Non-CWC agencies query India-WRIS directly. |
| `cache` | `bool` | `True` | Enable local Parquet chunk caching for WRIS queries and local caching for the weekly bulletin archive. Setting `cache=False` downloads fresh WRIS and weekly bulletin data without reading or updating the local cache. |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory. |
| `offline` | `bool` | `False` | Use cached Parquet chunks and cached or local bulletin file only. |
| `refresh` | `bool` | `False` | Download fresh WRIS chunks and weekly bulletin data and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy` | <code>str &#124; None</code> | `None` | Per-call proxy URL applied to both India-WRIS API calls and weekly bulletin downloads. |
| `bulletin_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the weekly bulletin Parquet URL or local file path (overrides `wris.configure(bulletin_url=...)` and `WRIS_BULLETIN_URL`). |
| `progress` | <code>bool &#124; None</code> | `None` | Show/hide progress bar. |
| `out` | <code>str &#124; Path &#124; None</code> | `None` | Export output path (`.parquet`, `.csv`, `.json`, `.geojson`). |
| `client` | <code>WrisClient &#124; None</code> | `None` | Optional reusable [`WrisClient`](#wrisclient) instance. |

**Returns:** `pd.DataFrame` sorted by `["reservoir_id", "reservoir_name", "date"]` with 21 columns (plus `distance_km` when `near` is specified):

`reservoir_id`, `reservoir_name`, `date`, `level_m`, `storage_bcm`, `storage_pct`, `live_cap_bcm`, `frl_m`, `last_year_storage_bcm`, `normal_10yr_storage_bcm`, `agency`, `state`, `district`, `basin`, `sub_basin`, `latitude`, `longitude`, `source`, `cadence`, `raw_name`, `qc_flag`.

See [Reservoir Storage — Quality Flags](../datasets/reservoir-storage.md#quality-flags) for stitching rules and `qc_flag` definitions.

**`df.attrs`:** `dataset` (`"reservoir"`), `agency`, `freq`, `sources`, `start`, `end`, `reservoir_count`, `chunks_cached`, `chunks_fetched`.

**Warnings and Raises:** Emits `UserWarning` when a CWC `freq="daily"` query overlaps the `2024-05-27`–`2025-05-26` blackout or partially crosses `2025-07-11`, and when a non-CWC `agency=` is combined with `near`, `bbox`, `basin`, or `sub_basin` (non-CWC India-WRIS records typically lack coordinate and basin metadata). Raises `ValueError`, `TypeError`, [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

### `wris.reservoir_operations`

Fetch hourly and sub-daily operational reservoir hydrology (level, inflow, total reported and component outflows, rainfall, operational storage) from CWC's Flood Forecast System (`ffs.india-water.gov.in`, 145 inflow forecast dams). Iterable filter parameters (`name`, `state`, `district`, `basin`, `river`, `station_code`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array.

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
| `station_code` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Explicit FFS station code(s) (e.g. `"029-MGD1"`). Trailing whitespace is handled transparently. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)`. Filters matching FFS stations within the radius and attaches a `distance_km` column. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive bounding box `(min_lon, min_lat, max_lon, max_lat)`. Can be combined with `near` and location filters. |
| `start` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | Start date/timestamp. Omitting both `start` and `end` returns the trailing 7 calendar days (`today - 6 days` at `00:00:00` through `today 23:59:59`). Passing `end` without `start` raises `ValueError`. |
| `end` | <code>str &#124; int &#124; date &#124; datetime &#124; pd.Timestamp &#124; None</code> | `None` | End date/timestamp (inclusive; date-only inputs expand to `23:59:59`). If `start` is given and `end` is `None`, resolves to today at `23:59:59`. Passing `end` without `start` raises `ValueError`. |
| `raw` | `bool` | `False` | If `False`, returns wide pivoted operational observations across core operational variables (`level_m`, `inflow_cumecs`, `outflow_cumecs`, `outflow_fou_cumecs`, `outflow_fol_cumecs`, `rainfall_mm`, `storage_mcm`). If `True`, returns all upstream FFS sensor codes in long format (reuses the same monthly cache). |
| `cache` | `bool` | `True` | Enable monthly per-station Parquet caching (`1 h` TTL for the current month; cached once completed). Setting `cache=False` downloads fresh data without reading or updating the local cache. |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory. |
| `offline` | `bool` | `False` | Read strictly from cached monthly chunks. |
| `refresh` | `bool` | `False` | Download fresh monthly data and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy` | <code>str &#124; None</code> | `None` | Per-call proxy URL. |
| `progress` | <code>bool &#124; None</code> | `None` | Show/hide progress bar. |
| `out` | <code>str &#124; Path &#124; None</code> | `None` | Export output path (`.parquet`, `.csv`, `.json`, `.geojson`). |
| `client` | <code>FfsClient &#124; None</code> | `None` | Optional reusable [`FfsClient`](#ffsclient) instance. |

**Returns:** `pd.DataFrame` (plus `distance_km` when `near` is specified):

- **`raw=False` (21 columns):** `reservoir_id`, `ffs_station_code`, `reservoir_name`, `datetime`, `level_m`, `inflow_cumecs`, `outflow_cumecs`, `outflow_fou_cumecs`, `outflow_fol_cumecs`, `rainfall_mm`, `storage_mcm`, `frl_m`, `mwl_m`, `state`, `district`, `basin`, `river`, `latitude`, `longitude`, `source`, `qc_flag`.
- **`raw=True` (18 columns):** `reservoir_id`, `ffs_station_code`, `reservoir_name`, `datetime`, `datatype_code`, `value`, `validated_value`, `raw_value`, `frl_m`, `mwl_m`, `state`, `district`, `basin`, `river`, `latitude`, `longitude`, `source`, `qc_flag`.

See [Reservoir Operations — Quality Flags](../datasets/reservoir-operations.md#quality-flags) for datatype mappings and `qc_flag` rules.

**`df.attrs`:** `dataset` (`"reservoir_operations"`), `source` (`"ffs"`), `raw`, `start`, `end`, `station_count`, `chunks_cached`, `chunks_fetched`.

**Raises:** `ValueError`, `TypeError`, [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions) (including when a valid CWC reservoir has no FFS inflow station or valid filters match zero stations), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

### `wris.fetch`

Generic dataset fetch entry point backing `wris.groundwater()` and all India-WRIS adapter-driven datasets. Iterable filter parameters (`state`, `district`, `basin`, `sub_basin`, `station`, `agency`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array.

```python
wris.fetch(
    dataset: str,
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    station: str | Iterable[str] | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    start: str | int | date | datetime | pd.Timestamp,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    agency: str | Iterable[str] | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    progress: bool | None = None,
    out: str | Path | None = None,
    client: WrisClient | None = None,
    registry: LocationRegistry | None = None,
    **adapter_options: Any,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `dataset` | `str` | *(required)* | Registered dataset name or alias (see [`wris.list_datasets`](#wrislist_datasets)). Raises `ValueError` for `"reservoir"` and `"reservoir_operations"` (use `wris.reservoir()` or `wris.reservoir_operations()`). |
| `state` / `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Administrative query scope. Mutually exclusive with `station` (and with `basin`/`sub_basin` on non-groundwater datasets; for `"groundwater"`, may narrow catalog-backed queries). |
| `basin` / `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Watershed query scope. For `"groundwater"`, routes through the unified station catalog; for datasets exposing native WRIS basin endpoints, passes `basinName`/`tributaryName`. Mutually exclusive with `station`. |
| `station` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Station-code query scope. Mutually exclusive with `state`, `district`, `basin`, `sub_basin`, `near`, and `bbox`. |
| `near` / `bbox` | spatial tuples &#124; `None` | `None` | Spatial routing filters (`(lat, lon, radius_km)` / `(min_lon, min_lat, max_lon, max_lat)`). Supported for `"groundwater"` via the unified station catalog; raises `ValueError` on datasets without catalog routing. |
| `start`, `end` | date-like | `start` required | Query date range. `start` is required; if `end` is `None`, resolves to today's date (pass an explicit `end` to bound a single year or month). |
| `agency` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Reporting agency (`None` uses the dataset's default agency if defined; `"all"` discovers agencies per district). |
| `cache`, `cache_dir`, `offline`, `refresh` | `bool` / `Path` | `True` / `None` / `False` / `False` | Local Parquet chunk cache controls. `refresh=True` downloads fresh data (and station catalog metadata on catalog-backed groundwater queries) and updates the local cache; `cache=False` downloads fresh data without reading or updating the local cache. Cannot combine `refresh=True` with `offline=True` or `cache=False`. |
| `catalog_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the unified station catalog Parquet URL or local file path for catalog-routed queries. |
| `proxy`, `progress`, `out`, `client` | various | `None` | Network proxy (applied to WRIS requests and catalog downloads), progress display, output export (streams `.parquet`), and optional `WrisClient`. |
| `registry` | <code>LocationRegistry &#124; None</code> | `None` | Optional custom location registry override. |
| `**adapter_options` | `Any` | — | Dataset-specific adapter options (e.g. `mode`, `normalize_sign`, `include_elevation` for `"groundwater"`). |

**Returns:** Normalized `pd.DataFrame` from the dataset adapter with `df.attrs` containing `dataset`, `source`, `start`, `end`, `chunks_total`, `chunks_cached`, `chunks_fetched` (plus `catalog_stations_matched` on catalog-backed groundwater queries and `unconfirmed_periods` when any administrative groundwater period remained empty after retries).

**Raises:** `ValueError`, `TypeError`, [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

## Discovery and Spatial Filtering

### `wris.locations`

Browse and search bundled location catalogs offline for a specific dataset (zero network calls).

```python
wris.locations(
    dataset: str,
    level: str | None = None,
    *,
    state: str | None = None,
    basin: str | None = None,
    search: str | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `dataset` | `str` | *(required)* | Dataset name: `"groundwater"`, `"reservoir"`, or `"reservoir_operations"` (alias `"operations"`). Registered datasets without bundled locations yet (such as `"snowfall"`) raise [`DataNotAvailableError`](#exceptions). |
| `level` | <code>str &#124; None</code> | `None` | Geographic level to list; valid values depend on `dataset` (see below). When `None`, inferred as `"district"` if `state` is given, `"sub_basin"` (or `"river"` for `"reservoir_operations"`) if `basin` is given, and `"state"` otherwise. |
| `state` | <code>str &#124; None</code> | `None` | Restrict results to a single state (aliases supported). Infers `level="district"` when `level` is `None`. |
| `basin` | <code>str &#124; None</code> | `None` | Restrict results to a single river basin (aliases and WRIS basin codes supported; applies to `"groundwater"` `basin`/`sub_basin`, `"reservoir"`, and `"reservoir_operations"`). Infers `level="sub_basin"` (or `"river"` for `"reservoir_operations"`) when `level` is `None`. |
| `search` | <code>str &#124; None</code> | `None` | Case-insensitive substring/alias filter. |

**Supported Datasets, Levels, and Returned Columns (`pd.DataFrame`):**

| Dataset | `level` | Returned Columns | Coverage |
| --- | --- | --- | --- |
| `"groundwater"` | `"state"` *(default)* | `state`, `state_code`, `district_count` | 32 states / UTs |
| `"groundwater"` | `"district"` | `district`, `state`, `state_code`, `district_ids` | 705 districts |
| `"groundwater"` | `"basin"` | `basin`, `basin_code`, `basin_wris`, `sub_basin_count` | 25 WRIS river basins |
| `"groundwater"` | `"sub_basin"` | `basin`, `basin_code`, `sub_basin` | 99 WRIS sub-basins |
| `"reservoir"` | `"state"` *(default)* | `state`, `reservoir_count` | 24 states |
| `"reservoir"` | `"district"` | `state`, `district`, `reservoir_count` | Districts with CWC reservoirs |
| `"reservoir"` | `"basin"` | `basin`, `reservoir_count` | 20 river basins |
| `"reservoir"` | `"sub_basin"` | `basin`, `sub_basin`, `reservoir_count` | Sub-basins with CWC reservoirs |
| `"reservoir_operations"` | `"state"` *(default)* | `state`, `station_count` | States with CWC FFS stations |
| `"reservoir_operations"` | `"district"` | `state`, `district`, `station_count` | Districts with CWC FFS stations |
| `"reservoir_operations"` | `"basin"` | `basin`, `station_count` | 19 river basins |
| `"reservoir_operations"` | `"river"` | `river`, `station_count` | Rivers with CWC FFS stations |

**Raises:** `ValueError` (unknown `dataset`, unsupported `level`, or both `state=` and `basin=` passed with `level=None`), [`DataNotAvailableError`](#exceptions) (registered future dataset without bundled location metadata yet, e.g. `"snowfall"`), [`LocationNotFoundError`](#exceptions) (unknown `state` or `basin`).

### `wris.agencies`

Browse and search bundled reporting agencies offline for a specific dataset (zero network calls).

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
| `dataset` | `str` | *(required)* | Dataset name: `"groundwater"` (27 central and state agencies across 32 states and UTs), `"reservoir"` (`CWC`, `APWRIMS`, `Gujarat` across 24 states), or `"reservoir_operations"` (`CWC` across 22 states). Registered datasets without a bundled agency directory yet raise [`DataNotAvailableError`](#exceptions). |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Restrict results to one or more states (aliases supported). |
| `search` | <code>str &#124; None</code> | `None` | Case-insensitive substring filter across agency and state names. |

**Returns:** `pd.DataFrame` sorted by `["state", "agency"]` with 2 columns: `agency`, `state`.

**Raises:** `ValueError` (unknown `dataset`), `TypeError`, [`DataNotAvailableError`](#exceptions) (dataset without a bundled agency directory yet), [`LocationNotFoundError`](#exceptions) (unknown `state`).

### `wris.reservoirs`

Browse and spatially filter the bundled CWC reservoir catalog (`178` national reservoirs) or the CWC FFS operational inflow station catalog (`145` dams) offline (zero network calls). Iterable filter parameters (`state`, `district`, `basin`, `sub_basin`, `river`) accept a single string, list, tuple, set, pandas `Series` or `Index`, or NumPy array.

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
    operations: bool = False,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by state name(s) or alias(es). |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by district name(s) or alias(es). |
| `basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by river basin name(s) or alias(es). |
| `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by sub-basin name(s) (`operations=False` only). |
| `river` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Filter by river name(s) (`operations=True` only). |
| `search` | <code>str &#124; None</code> | `None` | Substring filter across names, aliases, IDs, states, districts, basins, and rivers. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Radius filter `(latitude, longitude, radius_km)`. Adds `distance_km` and sorts nearest-first. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Bounding box `(min_lon, min_lat, max_lon, max_lat)`. |
| `operations` | `bool` | `False` | If `False`, returns the 178-dam CWC registry. If `True`, returns the 145-dam CWC FFS operational inflow catalog. |

**Returns:** `pd.DataFrame` (plus `distance_km` when `near` is specified):

- `operations=False` (13 columns): `reservoir_id`, `reservoir_name`, `state`, `district`, `basin`, `sub_basin`, `frl_m`, `live_cap_bcm`, `latitude`, `longitude`, `wris_name`, `has_wris_history`, `ffs_station_code`.
- `operations=True` (12 columns): `ffs_station_code`, `reservoir_id`, `reservoir_name`, `state`, `district`, `basin`, `river`, `frl_m`, `mwl_m`, `latitude`, `longitude`, `str_unreconciled`.

**Raises:** [`LocationNotFoundError`](#exceptions), `ValueError` (invalid `near`/`bbox`), `TypeError`.

### `wris.stations`

Discover monitoring stations for a dataset. For `dataset="reservoir"`, delegates to `wris.reservoirs()` with full iterable filter support. For `dataset="reservoir_operations"`, delegates to `wris.reservoirs(operations=True)`. For `dataset="groundwater"` (default), all calls query the cached unified station catalog (`station_catalog.parquet`, `55,415` groundwater wells), returning a uniform 19-column table with coordinates, basin, sub-basin, mode, and well details without requiring an Indian proxy.

```python
wris.stations(
    dataset: str = "groundwater",
    *,
    state: str | Iterable[str] | None = None,
    district: str | Iterable[str] | None = None,
    basin: str | Iterable[str] | None = None,
    sub_basin: str | Iterable[str] | None = None,
    search: str | None = None,
    agency: str | Iterable[str] | None = None,
    mode: str = "all",
    start: str | int | date | datetime | pd.Timestamp | None = None,
    end: str | int | date | datetime | pd.Timestamp | None = None,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
    catalog_url: str | Path | None = None,
    offline: bool = False,
    refresh: bool = False,
    proxy: str | None = None,
    client: WrisClient | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `dataset` | `str` | `"groundwater"` | Registered dataset name or alias (including `"reservoir"` and `"reservoir_operations"`). |
| `state` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | State name(s). Optional for `"groundwater"`, `"reservoir"`, and `"reservoir_operations"` (omit all location filters to return the full pan-India catalog). |
| `district` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | District name(s). |
| `basin`, `sub_basin` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | River basin / sub-basin filter(s). Supported for `"groundwater"`, `"reservoir"` (`basin` and `sub_basin`), and `"reservoir_operations"` (`basin`). |
| `search` | <code>str &#124; None</code> | `None` | Case-insensitive substring filter across station codes, names, districts, basins, and sub-basins. |
| `agency` | <code>str &#124; Iterable[str] &#124; None</code> | `None` | Agency filter. For `"groundwater"`, `None` and `"all"` both return all agencies in the station catalog. |
| `mode` | `str` | `"all"` | `"all"`, `"manual"`, or `"telemetric"`. |
| `start`, `end` | <code>date-like &#124; None</code> | `None` | Ignored (emitting a `UserWarning`) across all three catalog-backed datasets (`"groundwater"`, `"reservoir"`, and `"reservoir_operations"`). On other adapter-backed India-WRIS datasets, passing `start` fetches observations and returns deduplicated stations via `stations.from_dataframe()`. |
| `near`, `bbox` | <code>spatial tuples &#124; None</code> | `None` | Spatial filters applied directly to the unified station catalog for `"groundwater"` and to bundled registries offline for `"reservoir"` and `"reservoir_operations"`. |
| `cache` | `bool` | `True` | Read/write the locally cached station catalog (and observation chunks when `start` is given on non-groundwater datasets). Setting `cache=False` downloads fresh metadata without reading or updating the local cache. |
| `cache_dir` | <code>str &#124; Path &#124; None</code> | `None` | Override the local cache directory for the cached station catalog. |
| `catalog_url` | <code>str &#124; Path &#124; None</code> | `None` | Override the unified station catalog Parquet URL or local file path for `"groundwater"`. |
| `offline` | `bool` | `False` | Serve strictly from local cache or cached station catalog without network calls. |
| `refresh` | `bool` | `False` | Download a fresh station catalog (or observation chunks) and update the local cache. Cannot be combined with `offline=True` or `cache=False`. |
| `proxy`, `client` | `str` / `WrisClient` | `None` | Optional proxy (applied to station catalog downloads) or reusable client for non-groundwater WRIS master-API lookups. |

**Returns:** `pd.DataFrame`:

- `dataset="reservoir"`: same columns as [`wris.reservoirs()`](#wrisreservoirs).
- `dataset="reservoir_operations"`: same columns as [`wris.reservoirs(operations=True)`](#wrisreservoirs).
- `dataset="groundwater"`: uniform 19-column catalog schema (`dataset`, `station_code`, `station_name`, `agency`, `state`, `district`, `basin`, `sub_basin`, `latitude`, `longitude`, `mode`, `well_type`, `well_depth_m`, `aquifer_type`, `station_status`, `reservoir_id`, `ffs_station_code`, `frl_m`, `live_cap_bcm`, plus `distance_km` when `near` is specified).
- Other India-WRIS datasets: master API schema (`station_code`, `station_name`, `agency`, `state`, `district`, `district_id`, `telemetric`) when `start=None`, or the output of `wris.stations.from_dataframe()` when `start` is provided.

**Warnings and Raises:** Emits `UserWarning` when `start` or `end` is supplied for `"groundwater"`, `"reservoir"`, or `"reservoir_operations"`. Raises `ValueError`, `TypeError`, [`LocationNotFoundError`](#exceptions), [`AmbiguousLocationError`](#exceptions), [`DataNotAvailableError`](#exceptions), [`GeoBlockError`](#exceptions), [`ApiError`](#exceptions).

#### `wris.stations.from_dataframe`

Extract a deduplicated station or reservoir metadata table from an already-fetched observation `DataFrame` (zero network calls). Automatically detects the identifier column across groundwater (`station_code`), reservoir operations (`ffs_station_code`), and reservoir storage (`reservoir_id`, falling back to `reservoir_name` when `reservoir_id` is absent or entirely null).

```python
wris.stations.from_dataframe(
    df: pd.DataFrame,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Observation frame containing at least one recognized identifier column (`station_code`, `ffs_station_code`, `reservoir_id`, or `reservoir_name`). |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | Optional radius filter `(latitude, longitude, radius_km)`. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Optional bounding box `(min_lon, min_lat, max_lon, max_lat)`. |

**Returns:** Deduplicated `pd.DataFrame` keyed by the detected identifier column (plus `agency` when present, and `reservoir_name` if `reservoir_id` has missing values), preferring rows with valid coordinates. Preserves whichever metadata columns exist in `df` from `("station_code", "station_name", "ffs_station_code", "reservoir_id", "reservoir_name", "agency", "state", "district", "basin", "sub_basin", "river", "tehsil", "block", "village", "latitude", "longitude", "frl_m", "mwl_m", "live_cap_bcm", "well_type", "well_depth_m", "aquifer_type", "station_status", "mode")`, appends per-station completeness columns `n_obs` (`int64`), `first_date` (`datetime64[ns]`), `last_date` (`datetime64[ns]`), and `n_flagged` (`int64`), and appends `distance_km` if `near` is specified.

**Raises:** `KeyError` (no recognized identifier column present), `ValueError` (invalid `near`/`bbox`).

### `wris.filter_spatial`

Filter any `DataFrame` with latitude/longitude columns by Haversine radius (`near`) and/or bounding box (`bbox`).

```python
wris.filter_spatial(
    df: pd.DataFrame,
    *,
    near: tuple[float, float, float] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Input table containing coordinate columns. |
| `near` | <code>tuple[float, float, float] &#124; None</code> | `None` | `(latitude, longitude, radius_km)` using mean Earth radius `6371.0088 km`. Adds `distance_km` and sorts nearest-first. |
| `bbox` | <code>tuple[float, float, float, float] &#124; None</code> | `None` | Inclusive `(min_lon, min_lat, max_lon, max_lat)` filter. Can be combined with `near`. |
| `lat_col` | `str` | `"latitude"` | Name of the latitude column. |
| `lon_col` | `str` | `"longitude"` | Name of the longitude column. |

**Returns:** Filtered `pd.DataFrame` copy with reset index (and `distance_km` column when `near` is used). Rows with missing/non-numeric coordinates are excluded when either filter is applied.

**Raises:** `ValueError` (invalid `near`/`bbox` bounds or tuple length), `KeyError` (missing coordinate columns).

### `wris.list_datasets`

List all official dataset names registered in `wrislib`.

```python
wris.list_datasets() -> list[str]
```

**Returns:** `list[str]` of the 15 registered dataset keys (`groundwater`, `reservoir`, `reservoir_operations`, plus 12 additional India-WRIS keys).

## Transforms and Export

### `wris.to_wide`

Pivot a tidy observation `DataFrame` into a wide time-series matrix (timestamps as index, stations/reservoirs as columns), optionally resampling to a regular frequency.

```python
wris.to_wide(
    df: pd.DataFrame,
    *,
    value_col: str = "depth_m",
    index_col: str | None = None,
    columns_col: str | None = None,
    freq: str | None = None,
    agg: str = "mean",
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Input observation table. |
| `value_col` | `str` | `"depth_m"` | Numeric value column to pivot (e.g. `"storage_bcm"`, `"level_m"`). |
| `index_col` | <code>str &#124; None</code> | `None` | Timestamp/date column. When `None`, auto-detects in order: `"datetime"` → `"date"`. |
| `columns_col` | <code>str &#124; None</code> | `None` | Identifier column becoming output columns. When `None`, auto-detects in order: `"station_code"` → `"ffs_station_code"` → `"reservoir_id"` → `"reservoir_name"`, automatically falling back from `"reservoir_id"` to `"reservoir_name"` (with `UserWarning`) when `"reservoir_id"` contains missing values. |
| `freq` | <code>str &#124; None</code> | `None` | Optional pandas resample rule (e.g. `"D"`, `"W"`, `"ME"`, `"QE"`). |
| `agg` | `str` | `"mean"` | Aggregation function name (`"mean"`, `"median"`, `"min"`, `"max"`, `"last"`, etc.). |

**Returns:** `pd.DataFrame` with a sorted `DatetimeIndex` named after the resolved `index_col` and columns named after the resolved `columns_col`.

**Warnings and Raises:** Emits `UserWarning` when falling back from nullable `reservoir_id` to `reservoir_name`, when multiple `datatype_code` values collide per station (such as West Bengal `GGD` and `GGS` series), or when duplicate `reservoir_name` values span multiple states. Raises `KeyError` (missing resolved `index_col`, `columns_col`, or `value_col`).

### `wris.seasonal_summary`

Aggregate observations into India's four hydrological seasons (`winter`: Jan–Feb, `pre_monsoon`: Mar–May, `monsoon`: Jun–Sep, `post_monsoon`: Oct–Dec).

```python
wris.seasonal_summary(
    df: pd.DataFrame,
    *,
    value_col: str = "depth_m",
    datetime_col: str | None = None,
    agg: str = "mean",
    pivot: bool = False,
) -> pd.DataFrame
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `df` | `pd.DataFrame` | *(required)* | Input observation table. |
| `value_col` | `str` | `"depth_m"` | Numeric value column to aggregate. |
| `datetime_col` | <code>str &#124; None</code> | `None` | Timestamp/date column. When `None`, auto-detects in order: `"datetime"` → `"date"`. |
| `agg` | `str` | `"mean"` | Aggregation applied within each `(station, year, season)` group. |
| `pivot` | `bool` | `False` | If `False`, returns tidy rows with `year`, `season`, `value`, `count`. If `True`, pivots seasons into chronologically ordered `{year}_{season}` columns. |

**Returns:** `pd.DataFrame` preserving any present metadata columns from `("station_code", "station_name", "reservoir_id", "reservoir_name", "ffs_station_code", "state", "district", "basin", "sub_basin", "river", "agency", "mode", "latitude", "longitude")`:

- `pivot=False`: `[*meta_cols, "year", "season", "value", "count"]`.
- `pivot=True`: `[*meta_cols, "<year>_<season>", ...]`.

**Raises:** `KeyError` (missing resolved `datetime_col` or `value_col`).

### `wris.to_geodataframe`

Convert a `DataFrame` with latitude/longitude columns into a `geopandas.GeoDataFrame` of `Point` geometries.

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
| `crs` | `str` | `"EPSG:4326"` | Coordinate reference system string. |
| `drop_missing` | `bool` | `False` | If `True`, drops rows with missing/invalid coordinates. If `False`, retains them with `None` geometry. |

**Returns:** `geopandas.GeoDataFrame` with `Point(lon, lat)` geometries.

**Raises:** `ImportError` (if optional `geopandas` is not installed; install with `pip install "wrislib[geo]"`), `KeyError` (missing coordinate columns).

### `wris.export`

Write any `DataFrame` or `GeoDataFrame` to CSV, Parquet, JSON, or RFC 7946 GeoJSON (pure Python — no `geopandas` required). Automatically preserves meaningful indices (`DatetimeIndex`, `MultiIndex`, or any named index) as regular columns so outputs from `wris.to_wide()` retain their timestamp index across all formats. When exporting a `geopandas.GeoDataFrame` to `"json"`, the shapely `geometry` column is dropped automatically so tabular attributes serialize cleanly; when exporting to `"geojson"`, shapely `geometry` columns are skipped in feature `properties` while `Point` coordinates are serialized from `lat_col` and `lon_col`.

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
| `lat_col` | `str` | `"latitude"` | Latitude column used for `"geojson"` point geometry. |
| `lon_col` | `str` | `"longitude"` | Longitude column used for `"geojson"` point geometry. |

**Returns:** `pathlib.Path` pointing to the written file.

**Raises:** `ValueError` (unsupported format, or missing `lat_col`/`lon_col` when exporting `"geojson"`).

## Configuration and Cache

### `wris.configure`

Update global runtime settings in-place and return the active `WrisConfig` dataclass. Unspecified parameters keep their current values.

```python
wris.configure(
    *,
    base_url: str = ...,
    proxy: str | None = ...,
    cache_dir: str | Path | None = ...,
    bulletin_url: str | None = ...,
    catalog_url: str | None = ...,
    timeout: float = ...,
    verify_ssl: bool | str | Path = ...,
    rate_limit: float = ...,
    max_retries: int = ...,
    page_size: int = ...,
    progress: bool = ...,
) -> WrisConfig
```

| Setting | Default | Env Var | Description |
| --- | --- | --- | --- |
| `base_url` | `"https://indiawris.gov.in"` | — | India-WRIS API base URL. |
| `proxy` | `None` | `WRIS_PROXY` | HTTP/SOCKS proxy URL (e.g. `"socks5h://127.0.0.1:1080"`), applied to India-WRIS, CWC FFS, weekly bulletin, and station catalog requests. |
| `cache_dir` | OS cache dir | `WRIS_CACHE_DIR` | Root directory for local Parquet chunks, bulletins, and station catalog (see [Local Cache](../user-guide/caching-config.md#local-cache)). |
| `bulletin_url` | `None` *(uses unified `data-latest` release archive)* | `WRIS_BULLETIN_URL` | Custom URL or local path for `cwc_weekly_bulletins.parquet`. |
| `catalog_url` | `None` *(uses unified `data-latest` release archive)* | `WRIS_CATALOG_URL` | Custom URL or local path for `station_catalog.parquet`. |
| `timeout` | `30.0` | — | HTTP request timeout in seconds (must be `> 0`). |
| `verify_ssl` | `True` | — | TLS certificate verification (<code>bool &#124; str &#124; Path</code>, default `True`), applied uniformly across India-WRIS (with bundled Sectigo intermediate certificate), CWC FFS, `StationCatalog`, and `BulletinStore`. Pass a CA bundle path or `False` to disable verification (see [TLS Verification](../user-guide/caching-config.md#tls-verification)). |
| `rate_limit` | `2.5` | — | Maximum HTTP requests per second (`>= 0`; `0` disables throttling). |
| `max_retries` | `3` | — | Retry attempts on network/5xx errors (`>= 0`). |
| `page_size` | `50000` | — | India-WRIS dataset pagination size (`>= 1`), with automatic step-down fallback (`50000` → `10000` → `1000`) on upstream API errors. |
| `progress` | `True` | — | Display progress bars during multi-chunk fetches. |

**Precedence:** Per-call keyword argument > `wris.configure(...)` > environment variable > built-in default.

**Raises:** `ValueError` for invalid numeric bounds (`timeout <= 0`, `rate_limit < 0`, `max_retries < 0`, `page_size < 1`).

### `wris.get_config` and `wris.reset_config`

```python
wris.get_config() -> WrisConfig
wris.reset_config() -> WrisConfig
```

- `get_config()` returns the current active `WrisConfig` instance.
- `reset_config()` replaces the active configuration with a fresh `WrisConfig()` with default values and returns it.

### `wris.cache`

Cache inspection and management helpers operating on the resolved cache directory.

```python
wris.cache.info() -> dict[str, Any]
wris.cache.clear(dataset: str | None = None) -> int
wris.cache.get_dir() -> Path
```

| Function | Parameters | Returns | Description |
| --- | --- | --- | --- |
| `wris.cache.info()` | — | `dict[str, Any]` | Summary dictionary with keys `"cache_dir"` (`str`), `"file_count"` (`int`), `"total_bytes"` (`int`), and `"datasets"` (`list[str]`). |
| `wris.cache.clear(dataset=None)` | <code>dataset: str &#124; None = None</code> | `int` | Deletes cached Parquet files for all datasets (or a single dataset slug such as `"groundwater"`, `"reservoir"`, `"reservoir_operations"`), prunes empty directories, updates `manifest.json`, and returns the number of deleted files. |
| `wris.cache.get_dir()` | — | `Path` | Returns the active resolved cache directory path. |

## Clients and Exceptions

### `WrisClient`

Low-level rate-limited HTTP client for `indiawris.gov.in` with automatic retries (`1.5 s`, `4.0 s`, `10.0 s` backoff), geo-block detection, and WRIS JSON envelope unwrapping. Supports use as a context manager (`with wris.WrisClient() as client:`).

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
| `post_raw_json` | `post_raw_json(path, *, params=None, json_body=None, empty_on_500_markers=()) -> Any`<br>POST request returning parsed JSON (`list` or `dict`). Returns `[]` on HTTP 500 when the response body matches any marker in `empty_on_500_markers`. |
| `post_json` | `post_json(path, *, params=None, json_body=None) -> dict[str, Any]`<br>POST request asserting a JSON object response. |
| `post_dataset` | `post_dataset(path, params) -> list[dict[str, Any]]`<br>POST to a WRIS `/Dataset/...` endpoint and unwrap the `{"statusCode", "message", "data"}` envelope (treats WRIS HTTP 500 `"No data found"` responses as `[]`). |
| `post_master` | `post_master(path, json_body) -> list[dict[str, Any]]`<br>POST JSON body to a WRIS master endpoint (e.g. `/masterAgency/...`, `/CommonDataSetMasterAPI/...`) and unwrap its envelope. |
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
| `fetch_station_entries` | `fetch_station_entries(station_code_raw, start_dt, end_dt_exclusive, *, page_size=500) -> list[dict[str, Any]]`<br>Paginates `/iam/api/new-entry-data/specification/sorted-page/` for a single station (preserving verbatim `station_code_raw` whitespace) over `[start_dt, end_dt_exclusive)`. |
| `close` | `close() -> None`<br>Closes the underlying `requests.Session` if owned by the client. |

### Exceptions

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
| `WrisError` | — | Base class for all `wrislib` exceptions. |
| `GeoBlockError` | — | TCP connect timeout to `indiawris.gov.in` or `ffs.india-water.gov.in` with no proxy configured (upstream portals drop TCP packets from non-Indian IP addresses). |
| `ApiError` | <code>status_code: int &#124; None</code>, `message: str` | Upstream HTTP 4xx/5xx error, malformed JSON payload, or exhausted network retries. |
| `DataNotAvailableError` | — | Valid filters match zero monitoring sites or reservoirs (e.g. a valid state, district, basin, or spatial filter matching no groundwater catalog wells, CWC reservoirs, or FFS stations), or the requested range/scope has no available data (e.g. `offline=True` cache or catalog miss, CWC `freq="daily"` after `2025-07-11` or inside the `2024-05-27..2025-05-26` blackout, CWC dam without an FFS inflow station, bulletin or station catalog download failure, or `wris.locations(dataset)` for a registered dataset without bundled locations yet). |
| `LocationError` | — | Base class for location resolution errors (subclasses both `WrisError` and `ValueError`). |
| `LocationNotFoundError` | — | Unknown state, district, basin, sub-basin, river, reservoir name/ID, or FFS station code (error message includes close-match suggestions when available). |
| `AmbiguousLocationError` | — | District, sub-basin, reservoir, or FFS station name matches multiple entities across states or basins; disambiguate with `state=...`, `basin=...`, `reservoir_id`, or `station_code`. |
