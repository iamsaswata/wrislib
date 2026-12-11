# wrislib

Programmatic access to Indian hydrological and water-resources observations as structured `pandas.DataFrame` tables.

`wrislib` retrieves data from official Government of India portals, standardizes schemas and physical units, attaches non-destructive quality flags, and caches downloads locally in Parquet for reproducible workflows.

- **Documentation:** [https://wrislib.github.io/](https://wrislib.github.io/)
- **Interactive Station Explorer:** [https://wrislib.github.io/explorer/](https://wrislib.github.io/explorer/)
- **Changelog:** [https://wrislib.github.io/reference/changelog/](https://wrislib.github.io/reference/changelog/)

## Installation

```bash
pip install wrislib
```

## Datasets

| Dataset | Function | Frequency | Coverage |
| --- | --- | --- | --- |
| **Groundwater** | `wris.groundwater()` | Seasonal / 6-hourly | 32 states/UTs, 641 districts (CGWB & state boards) |
| **Reservoir Storage** | `wris.reservoir()` | Weekly / historical daily | 178 major CWC reservoirs & state dams, 1991–present |
| **Reservoir Operations** | `wris.reservoir_operations()` | Hourly | 145 CWC flood-forecast reservoirs, ~2014–present |

## Quickstart

```python
import wrislib as wris

gw = wris.groundwater(district="Nagpur", start=2023, end=2023)
clean = gw[gw["qc_flag"] == "OK"]

tehri = wris.reservoir("Tehri", start=2020, end=2025)
latest_krishna = wris.reservoir(basin="Krishna")

ops = wris.reservoir_operations("Almatti", start="2025-08-01", end="2025-08-07")
```

## Key Capabilities

- **Discovery & spatial queries:** Look up states, districts, 25 river basins, 99 sub-basins, agencies, and stations offline or via the hosted station catalog (`wris.locations()`, `wris.agencies()`, `wris.reservoirs()`, `wris.stations()`), and filter by `basin=`, `sub_basin=`, `near=`, or `bbox=`.
- **Standardized units & non-destructive QC:** Deterministic sign normalization, coordinate hygiene, sentinel cleanup, and rule-based flags in `qc_flag` while preserving raw upstream values.
- **Transforms & export:** Auto-detecting `wris.to_wide()`, Indian hydrological `wris.seasonal_summary()`, `wris.to_geodataframe()`, and `wris.export()` to Parquet, CSV, JSON, and GeoJSON.
- **Local caching & offline replay:** Automatic Parquet chunk caching with `offline=True` replay and optional Indian proxy configuration (`WRIS_PROXY` / `wris.configure(proxy=...)`).

## License

MIT License — see [LICENSE](https://github.com/iamsaswata/wrislib/blob/main/LICENSE).
