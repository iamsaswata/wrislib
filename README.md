# wrislib

A library for exploring monitoring stations and downloading India's hydrological and water-resources data.

`wrislib` standardizes discharge, groundwater, and reservoir units, uses WGS84 coordinates across all datasets, and caches downloads locally for faster repeat queries.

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
| **River Discharge** | `wris.discharge()` | Daily and sub-hourly | Public river gauges; Central Water Commission (CWC) and state agencies |
| **Groundwater** | `wris.groundwater()` | Seasonal and 6-hourly | Pan-India; Central Ground Water Board (CGWB) and state boards |
| **Surface Water Quality** | `wris.swq()` | Periodic sampling | Pan-India rivers, lakes, and reservoirs; CWC, Central Pollution Control Board (CPCB), and state agencies, 1963 to present |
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
    basin="Ganga", parameters=["_do", "bod3_27", "ph_gen"], start=2023, end=2024
)

rj_gwq = wris.gwq(
    state="Rajasthan", parameters=["ec_gen", "f", "no3"], start=2020, end=2023
)

tehri = wris.reservoir("Tehri", start=2015, end=2025)
krishna = wris.reservoir(basin="Krishna")

almatti = wris.reservoir_operations("Almatti")
```

## Highlights

- **Finding stations and spatial filters:** Look up rivers, states, districts, river basins, sub-basins, agencies, parameters, and stations (`wris.locations()`, `wris.agencies()`, `wris.parameters()`, `wris.reservoirs()`, `wris.stations()`), and filter by `river=`, `basin=`, `sub_basin=`, `parameter=`, `near=`, `bbox=`, or a custom polygon (`geometry=`).
- **Consistent units and coordinates:** Consistent depth, elevation, and discharge (`m³/s`) units, WGS84 coordinates, and missing-value handling across states and agencies.
- **Reshaping and export:** Pivot observations into tables with dates as rows and stations as columns (`wris.to_wide()`), compute Indian seasonal summaries (`wris.seasonal_summary()`), convert to GIS layers (`wris.to_geodataframe()`), and export with `wris.export()` to CSV, Parquet, JSON, and GeoJSON.
- **Local caching and proxy support:** Automatic local caching with offline use (`offline=True`). National Water Data Portal (NWDP) discharge, surface and groundwater quality (`wris.swq()`, `wris.gwq()`), and CWC weekly reservoir bulletins work from anywhere; configure an Indian proxy (`WRIS_PROXY` or `wris.configure(proxy=...)`) when querying `indiawris.gov.in` or `ffs.india-water.gov.in` from outside India.

## License

MIT License. See [LICENSE](https://github.com/iamsaswata/wrislib/blob/main/LICENSE).
