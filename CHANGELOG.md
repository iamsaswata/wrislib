# Changelog

All notable changes to `wrislib` are documented in this file.

## [0.6.0] - 2026-12-21

### Added
- **Groundwater Quality (`wris.gwq()`):** Nationwide field and laboratory groundwater quality observations from India-WRIS and NWDP (CGWB, CPCB, and state groundwater agencies, 1972 to present), with `parameters=` selection, `drop_empty=True`, and administrative, basin, and spatial filters.
- **GWQ Discovery and Configuration:** Added `wris.parameters("gwq")`, `wris.stations("gwq", parameter=...)` (with `well_type`, `aquifer_type`, and `well_depth_m`), `wris.locations("gwq")`, `wris.agencies("gwq")`, `GwqCatalog`, `wris.cache.clear("gwq")`, and `wris.configure(gwq_data_url=..., gwq_catalog_url=..., gwq_parameters_url=...)`.
- **GWQ Transforms, Explorer Tab, and Documentation:** Added `wris.to_wide()` and `wris.seasonal_summary()` support for GWQ tables, the Groundwater Quality view in the Interactive Station Explorer (clustered default with Dots toggle, parameter filter, and well metadata), and the Groundwater Quality dataset guide with a light- and dark-theme Rajasthan fluoride plot.

### Changed
- **Interactive Station Explorer Dataset Picker:** Replaced the 6-tab dataset bar with a compact floating dataset selector pill that stays on a single row across desktop and mobile viewports.
- **Curated Groundwater Station Catalog:** Removed duplicate-coordinate unrelated-village pileups, cross-state and far-district coordinate errors, and non-aquifer entries from the groundwater catalog, while restoring missing well depths and village names.
- **Documentation Polish:** Refined dataset guides, examples, and API reference wording across all six datasets.

## [0.5.0] - 2026-12-20

### Added
- **Surface Water Quality (`wris.swq()`):** Added nationwide field and laboratory surface water quality observations from India-WRIS (CWC, CPCB, and state agencies, 1963–present) across 97 water-quality parameters, with `parameters=` selection, `drop_empty=True` default, verbatim station codes, and administrative, basin, and spatial filters.
- **Parameter and SWQ Discovery:** Added `wris.parameters("swq")` (returning `wris_label`, `reported_unit`, `category`, observation counts, date spans, and reporting notes), `wris.stations("swq", parameter=...)`, `wris.locations("swq")`, `wris.agencies("swq")`, `SwqCatalog`, `wris.cache.clear("swq")`, and `wris.configure(swq_data_url=..., swq_catalog_url=..., swq_parameters_url=...)`.
- **SWQ Transforms, Explorer Tab, and Documentation:** Extended `wris.to_wide()` and `wris.seasonal_summary()` to take `value_col=` on SWQ tables, added the Surface Water Quality tab with a parameter filter to the Interactive Station Explorer, and added the Surface Water Quality dataset guide with a light- and dark-theme dissolved oxygen plot.

## [0.4.0] - 2026-12-18

### Added
- **River Discharge (`wris.discharge()`):** Added daily manual and sub-hourly telemetric river streamflow retrieval from the National Water Data Portal (NWDP, accessible globally without a proxy) and India-WRIS, supporting queries by `station=`, `river=`, `state=`, `district=`, `basin=`, `sub_basin=`, `near=`, `bbox=`, and `geometry=`, plus `agency=` and `mode=` (`"all"`, `"manual"`, `"telemetric"`). Standardizes `cusec` readings to `m³/s` in `discharge_cumecs` (preserving `raw_value` and `raw_unit`), converts portal sentinel values to `NaN`, removes exact duplicates while preserving conflicting readings on the same timestamp, and caches observations per station by calendar year.
- **Discharge Discovery and Clients:** Added `wris.stations("discharge", ...)` (supporting `river=` and all administrative, basin, and spatial filters), `wris.locations("discharge", level="river" | "state" | "district" | "basin" | "sub_basin")`, `wris.agencies("discharge")`, `DischargeCatalog`, `NwdpClient`, and `wris.configure(discharge_catalog_url=...)` (`WRIS_DISCHARGE_CATALOG_URL`).
- **River Discharge Documentation:** Added the River Discharge dataset guide with live-verified examples and light/dark monsoon and telemetric hydrographs, and updated the User Guide, Data Sources, and API Reference.

### Changed
- **Automatic Value-Column Detection in Transforms:** `wris.to_wide()` and `wris.seasonal_summary()` now default to `value_col=None`, auto-detecting `depth_m`, `discharge_cumecs`, `storage_bcm`, or `inflow_cumecs` in order, and `wris.seasonal_summary()` rejects mixed `raw_unit` values when summarizing `raw_value`.

## [0.3.0] - 2026-12-17

### Breaking Changes
- **Removed `wris.fetch()`:** Use the dataset-specific functions `wris.groundwater()`, `wris.reservoir()`, or `wris.reservoir_operations()` directly.
- **Removed Quality Flag Columns Across All Datasets:** Removed `qc_flag` and `n_flagged` uniformly from `wris.groundwater()` (14 base columns), `wris.reservoir()` (20 base columns), `wris.reservoir_operations()` (20 default / 17 raw base columns), and `wris.stations.from_dataframe()`, and removed `str_unreconciled` from `wris.reservoirs(operations=True)` (11 columns).
- **Station-First `wris.groundwater()` Redesign:** Replaced district-level administrative retrieval with per-station fetching (`getCommonDataSetByStationCode`), changed default `agency=None` to include all reporting agencies, dropped the `normalize_sign` parameter and omitted `distance_km` from groundwater output, and removed legacy administrative/provisional caching along with `WrisConfig.page_size`.
- **Versioned Official Groundwater Boundaries:** Replaced legacy groundwater location tables with versioned official boundaries (`boundary="2026"` from Survey of India, LGD, and CWC). `wris.locations("groundwater")` now returns `state`/`district_count`, `state`/`district`/`lgd_code`, `basin`/`sub_basin_count`, and `basin`/`sub_basin` without `state_code` or `district_ids`, and ambiguous district or sub-basin names raise `AmbiguousLocationError` uniformly.
- **Stricter `wris.stations()` and `station=` Input Validation:** `wris.stations("groundwater")` now rejects `start=` / `end=` with `ValueError`, reservoir station queries reject dataset-mismatched filters (`station`, `agency`, `mode`, `boundary`, `boundary_url`, and `sub_basin` for `reservoir_operations`) with `ValueError` (warning on ignored `start=` / `end=`), and groundwater `station=` DataFrame inputs require string `station_code` values (raising `TypeError` on numeric codes to protect leading zeros).

### Added
- **Custom Polygon Filtering (`geometry=`):** Added `geometry=` support accepting `.geojson`, `.shp`, `.gpkg`, `GeoDataFrame`, `GeoSeries`, or WGS84 Shapely geometries across `wris.groundwater()`, `wris.reservoir()`, `wris.reservoir_operations()`, `wris.stations()`, `wris.reservoirs()`, `wris.stations.from_dataframe()`, and `wris.filter_spatial()`.
- **Versioned Boundaries and Curated Groundwater Catalog:** Added `BoundaryPlugin`, `boundary=`, `boundary_url=`, `wris.configure(boundary_version=..., boundary_url=...)`, `WRIS_BOUNDARY_VERSION`, and `WRIS_BOUNDARY_URL`, alongside `GroundwaterCatalog`, `catalog_url=`, and `WRIS_CATALOG_URL`.
- **Concurrent Per-Station Groundwater Fetching:** Added configurable worker concurrency (`max_workers=4` default, range `1`–`32`) for station-first groundwater downloads and `WrisClient.clone()` for thread-safe per-worker HTTP sessions.
- **Explicit Cache Refresh (`refresh=True`) and Uniform `cache=True`:** Added `refresh=False` and `cache=True` controls across remote data and discovery functions (`wris.groundwater()`, `wris.reservoir()`, `wris.reservoir_operations()`, `wris.stations()`, and `wris.locations()`), rejecting conflicting flag combinations (`refresh=True` with `offline=True` or `cache=False`, and `cache=False` with `offline=True`) with `ValueError`.

### Changed
- **Core Spatial, Parquet, and Proxy Dependencies:** Promoted `geopandas`, `shapely`, `pyarrow`, and `PySocks` to core dependencies so spatial filtering, SOCKS proxies, and Parquet/GeoJSON export work out of the box.
- **Updated Configuration Defaults and Atomic Validation:** Updated `wris.configure()` defaults (`timeout=45.0`, `rate_limit=10.0`, `max_workers=4`, `boundary_version="2026"`) and validated all inputs atomically so failed updates leave active configuration unchanged.
- **Default Verified HTTPS TLS:** Enabled certificate verification by default (`verify_ssl=True`, accepting `bool | str | Path` for custom CA bundles), supplying the bundled Sectigo DV R36 intermediate certificate only for `indiawris.gov.in` while requiring a trusted root CA.
- **Documentation Refresh:** Refreshed user guides, dataset pages, data sources, and API reference to reflect station-first groundwater retrieval, versioned boundaries, polygon filtering, and simplified schemas.

### Fixed
- **Observation-Level Groundwater `mode=` Filtering:** Filtered groundwater `mode=` on retrieved observations (classified canonically from `datatype_code`) rather than static catalog `mode`, preserving historical manual readings on wells later upgraded to telemetric recorders.
- **Hardened Local Parquet Caching:** Replaced slug-based station cache keys with exact hashed keys (preventing collisions such as `MAHGW 510` vs. `MAHGW-510`), enforced strict completeness checks under `offline=True`, added batched manifest writes, thread-safe per-directory locking, corrupt-cache self-healing, managed-only `wris.cache.clear()`/`wris.cache.info()`, IST (`UTC+05:30`) completion-boundary freshness, annual/monthly chunk reconciliation, strict no-disk `cache=False` bypass, and retry-once observation-loss protection on refresh.
- **Data Integrity, Transforms, and Export Fixes:** Fixed `agency="all"` dropping uncataloged groundwater stations, mixed-precision ISO-8601 timestamp parsing with IST and inclusive end-of-day bounds (respecting explicit midnight timestamps), duplicate-index `to_wide()` safety, mixed-unit and categorical `seasonal_summary()` handling, `KeyboardInterrupt` temporary-file cleanup, active-geometry/CRS `GeoDataFrame` GeoJSON export, CWC `cache=False` Thursday roll-forward parity, and bundled reservoir metadata (`Vaigai` sub-basin, 6 stale `ffs_station_code` links, and 2026 state alignment).

## [0.2.1] - 2026-12-11

### Fixed
- **Adaptive Date Splitting for Groundwater Pagination:** Split full India-WRIS groundwater pages into smaller date windows instead of paginating across overlapping upstream pages, aborting before writing to cache if split windows drop previously observed rows.
- **Legacy District Cache Upgrade:** Refreshed pre-v0.2.1 administrative groundwater caches automatically on subsequent online queries while preserving prior cached files if a refresh fails, and emitted a `UserWarning` when reading legacy caches with `offline=True`.
- **Connection Error Retry Handling:** Stopped stepping down `page_size` after `requests.exceptions.ConnectionError` failures.

### Changed
- **Groundwater Progress Reporting:** Displayed target scope, agency, waiting and retry notices, observed date span, year coverage, station count, and flagged-row summary during administrative groundwater fetches (controlled via `progress=False`).
- **Getting Started Walkthrough:** Focused the Getting Started guide on a single end-to-end Nagpur groundwater workflow.

## [0.2.0] - 2026-12-11

### Changed
- **Honest `qc_flag` Semantics:** Unflagged rows across `groundwater()`, `reservoir()`, and `reservoir_operations()` now store `None` instead of `"OK"` (indicating no structural rule triggered rather than guaranteeing field accuracy).
- **Reservoir Operations Outflow Schema (`wris.reservoir_operations()`):** Replaced `outflow_river_cumecs` and `outflow_canal_cumecs` with `outflow_cumecs` (total reported outflow = `FOU + FOL`, or whichever channel is reported) alongside unmodified `outflow_fou_cumecs` (`FOU`) and `outflow_fol_cumecs` (`FOL`) (21 default columns).
- **Unified Groundwater Station Discovery (`wris.stations("groundwater", ...)`):** All groundwater station queries now read the hosted pan-India `station_catalog.parquet` (19-column schema with coordinates and well details, cached locally without requiring an Indian proxy).
- **Faster Default Groundwater Pagination:** Raised `WrisConfig.page_size` from `1000` to `50000` with automatic step-down fallback (`50000` -> `10000` -> `1000`) on server error.
- **Groundwater Sign and Mode Handling:** `normalize_sign=True` applies `abs()` to telemetric (`GG*`) depth rows only, preserving negative manual artesian (`HG*`) readings (`NEGATIVE_DEPTH`). Mode classification now recognizes all `GG*` / `HG*` codes (including West Bengal `GGD` deep and `GGS` shallow piezometers) with fallback to the `mode` column.

### Added
- **Station Completeness Summary:** `wris.stations.from_dataframe(df)` now appends `n_obs`, `first_date`, `last_date`, and `n_flagged` across all datasets.
- **Reservoir Level Structural Check:** Added `IMPLAUSIBLE_LEVEL` in `wris.reservoir()` for dams without `dsl_m` when `level_m <= 0` or (`frl_m >= 50 m` and `level_m < 0.5 * frl_m`).
- **Expanded District & Catalog Coverage:** Added 64 live-groundwater districts to `locations_gw.json` (641 -> 705 districts, including `Ahmadnagar`, `Akola`, `YADADRI`, 6 Tamil Nadu, and 6 Andhra Pradesh districts), 10 new district aliases (431 -> 441), 1,572 new stations in `station_catalog.parquet` (54,166 -> 55,738 stations), and 54,858 mapped groundwater wells in the India Station Explorer.
- **Helpful User Warnings:** Added `UserWarning` when `groundwater(..., mode="all")` mixes Manual and Telemetric rows, when `reservoir(..., freq="daily")` overlaps the `2024-05-27`–`2025-05-26` WRIS blackout, when non-CWC reservoir queries pass spatial or basin filters, and when `to_wide()` falls back from nullable `reservoir_id` to `reservoir_name` or aggregates colliding `datatype_code` / cross-state reservoir names.
- **Station Metadata Fill-In & Seasonal `mode`:** `wris.groundwater(station=...)` fills in station coordinates, agency, and well metadata from `StationCatalog` before running QC; `wris.seasonal_summary()` preserves the `mode` column.

### Fixed
- Fixed `wris.to_wide()` returning an empty `(0, 0)` DataFrame on non-CWC state reservoirs (`APWRIMS`, `Gujarat`) where `reservoir_id` is `None`.
- Fixed `wris.export(gdf, "*.json")` crashing on `GeoDataFrame` objects.
- Fixed `normalize_sign=False` dropping `EXCEEDS_WELL_DEPTH` flags on negative telemetric values, added `-99.99` and `-999.999` placeholders, and converted non-positive `well_depth_m <= 0` to `NaN`.
- Fixed `locations(..., level="district", search=...)` prefix matching on alias keys (`Bengaluru`) and state scoping (`Chhatrapati Sambhajinagar`).
- Fixed FFS catalog accuracy (`Koyana` & `Tehri` reconciled, `Sathanur` flagged unreconciled, `Majalgaon` FRL `431.8 m`, `Juddo Dam` in `Ganga`, unified `Subarnarekha`, normalized `North Koel` river), CWC catalog bogus `dsl_m` entries & 9 additional `storage_curve_step` dams, and legacy `cwc_bulletin` weekly date alignment (`73` fragmented dates -> `31` bulletin dates).

## [0.1.0] - 2026-12-11

### Added
- **Groundwater (`wris.groundwater()`):** Pan-India well water-level retrieval from India-WRIS across 32 states/UTs, 641 districts, CGWB, and state groundwater boards, with deterministic sign normalization (`normalize_sign=True`), sea-level elevation separation (`include_elevation=False`), deterministic coordinate repair, state-bbox `INVALID_COORDS` flagging, and 9 non-destructive `qc_flag` checks.
- **Reservoir Storage (`wris.reservoir()`):** Continuous weekly (`1991`–present, harmonized across India-WRIS and hosted CWC/RSMS weekly bulletins) and historical daily (`1991`–`2025-07-11`) water levels and live storage across 178 CWC national reservoirs plus state agencies (`APWRIMS`, `Gujarat`). Omitting dates returns the latest weekly CWC bulletin snapshot.
- **Reservoir Operations (`wris.reservoir_operations()`):** Hourly and sub-daily water level, inflow, river and canal outflows, dam-site rainfall, and operational storage across 145 CWC Flood Forecast System reservoirs (`~2014`–present; trailing 7 days by default; `raw=True` for all upstream sensor codes).
- **Discovery & Catalogs:** Offline bundled registries (`wris.locations()`, `wris.agencies()`, `wris.reservoirs()`), 431 verified district aliases, 25 official WRIS basins & 99 sub-basins, and hosted pan-India `station_catalog.parquet` (54,166 stations) powering `basin=`, `sub_basin=`, `near=`, and `bbox=` queries across datasets.
- **Transforms, Caching & Export:** Auto-detecting `wris.to_wide()` and IMD-season `wris.seasonal_summary()`, `wris.to_geodataframe()`, index-preserving `wris.export()` (Parquet, CSV, JSON, GeoJSON), atomic local Parquet caching (`wris.cache`), `offline=True` replay, and proxy support (`WRIS_PROXY` / `wris.configure()`).
- **Documentation & Interactive Explorer:** Zensical documentation site with an interactive India Station Explorer covering all reservoirs, operational stations, and 53,287 pan-India groundwater wells.
