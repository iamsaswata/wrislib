# Changelog

All notable changes to `wrislib` are documented in this file.

## [Unreleased]

### Added
- **Explicit Cache Refresh (`refresh=True`) & Uniform `cache=True`:** Added `refresh=False` across all five remote data functions (`wris.groundwater()`, `wris.reservoir()`, `wris.reservoir_operations()`, `wris.stations()`, and `wris.fetch()`) and `cache=True` on `wris.stations()`, rejecting conflicting flag combinations (`refresh=True` with `offline=True` or `cache=False`, and `cache=False` with `offline=True`) with `ValueError`.

### Changed
- **Default Verified TLS and Uniform `verify_ssl`:** Enabled HTTPS certificate verification by default (`verify_ssl=True`, accepting `bool | str | Path` for custom CA bundles) across India-WRIS (supplying the bundled Sectigo DV R36 intermediate certificate while enforcing root CA trust), `FfsClient`, `StationCatalog`, and `BulletinStore`.
- **Empty-Window Retries and Bounded Provisional Cache Confirmation:** Retried empty administrative groundwater windows up to twice with backoff, recording unresolved periods in `df.attrs["unconfirmed_periods"]` with a `UserWarning` and rechecking provisional caches online on a bounded `1h -> 24h` schedule before confirming completed historical periods.
- **Missing Agency Fallback Warning (`agency="all"`):** Emitted a `UserWarning` when India-WRIS returns no agency list for a district under `agency="all"`, falling back to `CGWB` alongside any explicitly named agencies.
- **Ignored-Dates Warning in `wris.stations()`:** Emitted a `UserWarning` when `start` or `end` is passed to `wris.stations()` across all three catalog-backed datasets (`groundwater`, `reservoir`, and `reservoir_operations`).
- **Groundwater Coverage Summaries:** Counted a year as covered when it contains at least one recorded reading (including finite elevation readings when `include_elevation=True`), distinguishing years with no rows from years with only missing depths.
- **Documentation Refresh:** Streamlined groundwater, reference, configuration, and discovery documentation to foreground core workflows, remove FAQ-style sections, and document TLS verification, provisional cache rechecks, and station coverage analysis.

### Fixed
- **Mixed-Precision ISO Timestamps, IST Bounds, and Same-Day End Dates:** Added shared ISO-8601 timestamp parsing (`parse_timestamps`) across adapters, cache reconciliation, and transforms to preserve mixed fractional-second and date/datetime records without guessing ambiguous numeric formats, converted timezone-aware query bounds and timestamps to IST (`UTC+05:30`), and applied inclusive end-of-day bounds for date-only `end` inputs before range validation.
- **Categorical `seasonal_summary()` Groups & `KeyboardInterrupt` Cleanup:** Set `observed=True` in `seasonal_summary()` grouping to prevent empty Cartesian groups on categorical columns, and caught `BaseException` during Parquet and atomic file writes so `KeyboardInterrupt` removes the active `.tmp` file without disturbing existing exports.
- **Duplicate-Index Safety in `to_wide()`:** Made `to_wide()` collision checks independent of incoming row index labels (resetting the working index cleanly), preventing `ValueError` when reshaping concatenated groundwater or reservoir DataFrames with duplicate or non-sequential indices.
- **Time-Aware Requested-Period `FLATLINE` Flagging:** Recomputed groundwater `FLATLINE` flags across the combined, deduplicated requested period (bridging annual and monthly cache boundaries while clearing stale flags on narrower slices), grouped by agency, station, and datatype, and breaking runs on timestamp gaps exceeding 48 hours.
- **Consistent Groundwater `mode` Classification:** Classified groundwater `mode` canonically from `datatype_code` (`HG*`/`MSL` as `"Manual"`, `GG*`/`MS4` as `"Telemetric"`, falling back to the source acquisition label only when the code is unrecognized) across district queries, station queries, and cached Parquet reads, eliminating conflicting upstream `mode` labels and spurious mixed-mode warnings.
- **Spatial and Basin Groundwater `mode` Filtering:** Selected candidate wells across all catalog modes for `basin`, `sub_basin`, `near`, and `bbox` groundwater queries before applying canonical observation-level `mode` filtering, preventing upgraded wells from losing historical manual readings.
- **Float32 Sentinel and Well-Depth Boundary QC:** Matched single-precision rounded missing-data placeholders (such as `-999.9990234375`) as `SENTINEL_VALUE` (`depth_m = NaN`, preserving `raw_value`) and tolerated float32 rounding at the `well_depth_m + 0.5 m` boundary for `EXCEEDS_WELL_DEPTH`, applying on both live fetches and cached reads.
- **Recursive Split `page_size` Reset:** Reset the `page_size` fallback sequence on recursive groundwater date splits so narrowed sub-ranges resume at full page size rather than remaining pinned to a smaller size.
- **Post-Deduplication Groundwater Parquet Alignment:** Aligned `out="*.parquet"` groundwater exports with the deduplicated, sorted `DataFrame` returned in Python, writing in batches.
- **Catalog and Bulletin Corrupt-Download Guards:** Validated downloaded `StationCatalog` and `BulletinStore` Parquet payloads (non-empty and required schema columns) before overwriting cached files, retaining the prior copy on failure and rejecting source-URL mismatches under `offline=True`.
- **GeoDataFrame Active Geometry & CRS in GeoJSON Export:** Updated `wris.export(..., ".geojson")` to serialize a `GeoDataFrame`'s active geometry column (including edited, custom-named, and non-Point geometries) transformed to `EPSG:4326`, rejecting missing CRS, excluding all geometry-dtype columns from properties, and syncing `latitude`/`longitude` properties with exported WGS84 points without mutating the input.
- **Completion-Boundary Cache Freshness & IST Clock:** Recorded UTC `wrislib_written_at` metadata in every cached Parquet footer (taking precedence over `manifest.json` and file `mtime`) and evaluated period boundaries in IST (`UTC+05:30`), automatically refreshing mid-period caches once after their month or year ends while warning on `offline=True` reads of incomplete periods.
- **Annual and Monthly Cache Reconciliation:** Reconciled overlapping annual and monthly Parquet chunks by write timestamp across both online and offline reads (including CWC per-dam vs. pan-India `wris_cwc` scopes) and pruned superseded monthly files after confirmed annual writes.
- **Strict No-Disk `cache=False` Bypass:** Ensured `cache=False` never reads or writes local cache files across chunked datasets, `StationCatalog`, and `BulletinStore`.
- **Retry-Once Observation-Loss Protection on Cache Refresh:** Refused empty (0-row) overwrites of non-empty caches across all three datasets (even under `refresh=True`), checked key loss against reconciled overlapping chunks before pruning, retried once on key loss to self-heal transient truncations, preserved existing cache with a `UserWarning` on persistent automatic loss, and replaced with a `UserWarning` under explicit `refresh=True`.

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
