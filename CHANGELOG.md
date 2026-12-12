# Changelog

All notable changes to `wrislib` are documented in this file.

## [Unreleased]

### Changed
- Groundwater summaries count a year toward coverage when it has at least one recorded depth. They distinguish years with no rows from years with only missing depths.
- Groundwater station searches now warn when you pass dates. The catalogue lists wells regardless of when they reported.
- Groundwater queries with `agency="all"` now warn when India-WRIS lists no agencies for a district and wrislib falls back to CGWB. Explicitly named agencies are still requested.
- District groundwater downloads retry empty date ranges up to twice and warn if a range still has no records. After an hour, the next online query rechecks the affected cached period.
- India-WRIS and CWC FFS downloads now verify HTTPS certificates by default. If your network uses a private certificate authority, you can pass a CA bundle path to `wris.configure(verify_ssl=...)`.

### Fixed
- An unreadable or empty station catalogue download no longer replaces your saved copy. Offline searches also flag a saved catalogue known to come from a different URL.
- Groundwater Parquet files saved with `out=` now follow the row order of the returned table and omit the same duplicate observations. To update an older file, export the returned table again with `wris.export()`.
- Some missing groundwater readings could appear as depths near 1,000 m. Run the query again to correct affected readings, including cached results. Export a fresh copy to update an older CSV. The source value stays in `raw_value`.
- Groundwater readings exactly at the well-depth tolerance could trigger `EXCEEDS_WELL_DEPTH` when India-WRIS stored them at lower precision. Fresh and cached results now handle this boundary consistently. The measurements stay unchanged.

## [0.2.1] - 2026-12-11

### Fixed
- Large groundwater downloads could silently miss observations when India-WRIS returned overlapping pages. Full responses now trigger smaller date ranges. If the smaller requests lose previously seen observations, the download stops before saving that period.
- Older groundwater downloads for districts may be incomplete. Run your original query online to refresh those cached periods, then export a new copy if you saved a file. Offline queries still work and warn about older downloads. A failed refresh leaves the previous file available.
- Connection failures no longer trigger additional attempts with smaller page sizes.

### Changed
- Groundwater downloads by district now show the requested area, agency, waiting and retry messages, observed dates, years with readings, station count and flagged rows. Use `progress=False` to hide progress.
- Getting Started follows one Nagpur groundwater request from installation to a CSV you can open in a spreadsheet.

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
