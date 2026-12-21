# wrislib

Programmatic access to Indian hydrological and water-resources observations as structured `pandas.DataFrame` tables.

`wrislib` retrieves data from official Government of India portals, standardizes schemas, coordinates, and physical units, and caches downloads locally in Parquet for reproducible workflows.

- **Documentation:** [https://wrislib.github.io/](https://wrislib.github.io/)
- **Interactive Station Explorer:** [https://wrislib.github.io/explorer/](https://wrislib.github.io/explorer/)
- **Changelog:** [https://wrislib.github.io/reference/changelog/](https://wrislib.github.io/reference/changelog/)

## Installation

```bash
pip install wrislib
```

Or with conda:

```bash
conda install -c conda-forge wrislib
```

## Datasets

| Dataset | Function | Frequency | Coverage |
| --- | --- | --- | --- |
| **River Discharge** | `wris.discharge()` | Daily and sub-hourly | Public river gauges (Central Water Commission (CWC) and state agencies) |
| **Groundwater** | `wris.groundwater()` | Seasonal and 6-hourly | Pan-India (Central Ground Water Board (CGWB) and state boards) |
| **Surface Water Quality** | `wris.swq()` | Periodic sampling | Pan-India rivers, lakes, and reservoirs (CWC, CPCB, and state agencies), 1963 to present |
| **Groundwater Quality** | `wris.gwq()` | Periodic sampling | Pan-India monitoring wells (CGWB, CPCB, and state agencies), 1972 to present |
| **Reservoir Storage** | `wris.reservoir()` | Weekly and historical daily | Pan-India (CWC and state agencies), 1991 to present |
| **Reservoir Operations** | `wris.reservoir_operations()` | Hourly and sub-daily | Pan-India (CWC Flood Forecast System), ~2014 to present |

## Quickstart

```python
import wrislib as wris

brahmani = wris.discharge(
    river="Brahmani", start="2023-07-01", end="2023-07-31"
)

nagpur = wris.groundwater(
    district="Nagpur", start="2024-01-01", end="2024-01-15"
)
goa = wris.groundwater(state="Goa", start=2023, end=2023, mode="manual")

ganga_wq = wris.swq(
    basin="Ganga", parameters=["_do", "bod3_27", "ph_gen"], start=2022, end=2024
)

rj_gwq = wris.gwq(
    state="Rajasthan", parameters=["ec_gen", "f", "no3"], start=2020, end=2023
)

tehri = wris.reservoir("Tehri", start=2020, end=2025)
krishna = wris.reservoir(basin="Krishna")

almatti = wris.reservoir_operations(
    "Almatti", start="2025-08-01", end="2025-08-07"
)
```

## Key Capabilities

- **Discovery and spatial queries:** Look up rivers, states, districts, river basins, sub-basins, agencies, parameters, and stations (`wris.locations()`, `wris.agencies()`, `wris.parameters()`, `wris.reservoirs()`, `wris.stations()`), and filter by `river=`, `basin=`, `sub_basin=`, `parameter=`, `near=`, `bbox=`, or custom polygon (`geometry=`).
- **Consistent physical units and conventions:** Standardized depth, elevation, and streamflow (`m³/s`) conventions, WGS84 coordinates, placeholder cleanup, and unified column schemas across every state and agency.
- **Transforms and export:** Auto-detecting `wris.to_wide()`, Indian hydrological `wris.seasonal_summary()`, `wris.to_geodataframe()`, and `wris.export()` to Parquet, CSV, JSON, and GeoJSON.
- **Local caching and offline replay:** Automatic local Parquet caching with `offline=True` replay; global proxy-free access to NWDP discharge, surface and groundwater quality (`wris.swq()`, `wris.gwq()`), and CWC weekly reservoir bulletins; and optional Indian proxy configuration (`WRIS_PROXY` or `wris.configure(proxy=...)`).

## License

MIT License. See [LICENSE](https://github.com/iamsaswata/wrislib/blob/main/LICENSE).
