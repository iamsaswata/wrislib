# Changelog

All notable changes to `wrislib` are documented in this file.

## [Unreleased]

## [0.1.0] - 2026-12-11

### Added
- **Groundwater (`wris.groundwater()`):** Pan-India well water-level retrieval from India-WRIS across 32 states and UTs, 705 districts, CGWB, and state groundwater boards, with deterministic sign normalization (`normalize_sign=True`), sea-level elevation separation (`include_elevation=False`), deterministic coordinate repair, state-bbox `INVALID_COORDS` flagging, and rule-based `qc_flag` checks (`None` when unflagged).
- **Reservoir Storage (`wris.reservoir()`):** Continuous weekly (`1991`–present, harmonized across India-WRIS and hosted CWC/RSMS weekly bulletins) and historical daily (`1991`–`2025-07-11`) water levels and live storage across 178 CWC national reservoirs plus state agencies (`APWRIMS`, `Gujarat`). Omitting dates returns the latest weekly CWC bulletin snapshot.
- **Reservoir Operations (`wris.reservoir_operations()`):** Hourly and sub-daily water level, inflow, total reported and component outflows (`outflow_cumecs`, `outflow_fou_cumecs`, `outflow_fol_cumecs`), dam-site rainfall, and operational storage across 145 CWC Flood Forecast System reservoirs (`~2014`–present; trailing 7 days by default; `raw=True` for all upstream sensor codes).
- **Discovery and Catalogs:** Offline bundled registries (`wris.locations()`, `wris.agencies()`, `wris.reservoirs()`), 441 verified district aliases, 25 official WRIS basins and 99 sub-basins, and hosted pan-India `station_catalog.parquet` (55,738 stations) powering `wris.stations("groundwater", ...)`, `basin=`, `sub_basin=`, `near=`, and `bbox=` queries across datasets.
- **Transforms, Caching, and Export:** Auto-detecting `wris.to_wide()` and IMD-season `wris.seasonal_summary()`, `wris.to_geodataframe()`, index-preserving `wris.export()` (Parquet, CSV, JSON, GeoJSON), atomic local Parquet caching (`wris.cache`), `offline=True` replay, and proxy support (`WRIS_PROXY` / `wris.configure()`).
- **Documentation and Interactive Explorer:** Zensical documentation site with an interactive India Station Explorer covering all reservoirs, operational stations, and 54,858 pan-India groundwater wells.
