# Data Sources

<p class="page-lead">
Official Government of India water-data portals integrated by <code>wrislib</code>, their spatial and temporal coverage, archive delivery, and known upstream quirks.
</p>

| Portal | Datasets | Scope | Span | Function |
| --- | --- | --- | --- | --- |
| [**India-WRIS**](https://indiawris.gov.in) | Groundwater, Historical Reservoir | Pan-India; 150 CWC and state dams | GW: varies<br>CWC: 1991–2025 | [`wris.groundwater()`](api.md#wrisgroundwater)<br>[`wris.reservoir()`](api.md#wrisreservoir) |
| [**CWC RSMS**](https://rsms.cwc.gov.in) | Reservoir Storage | 178 CWC dams (24 states, 20 basins) | 2024-05–present<br>(weekly) | [`wris.reservoir()`](api.md#wrisreservoir) |
| [**CWC FFS**](https://ffs.india-water.gov.in) | Reservoir Operations | 145 forecast dams (87 NRLD-linked) | ~2014–present<br>(hourly) | [`wris.reservoir_operations()`](api.md#wrisreservoir_operations) |

## India-WRIS

Operated by the National Water Informatics Centre (NWIC) under the Ministry of Jal Shakti (`indiawris.gov.in`).

### Groundwater

- **Endpoints:** Queries `/Dataset/Ground Water Level` and India-WRIS station APIs.
- **Agencies:** Central Ground Water Board (`CGWB`, default) plus more than 20 State Ground Water Boards (discoverable per district with `agency="all"`).
- **Acquisition Modes:** Both **Telemetric** DWLR sensors (`GGZ` depth, `MS4` elevation — typically 6-hourly) and **Manual** monitoring wells (`HGZ` depth, `MSL` elevation — typically seasonal or quarterly).
- **Query Scopes:** Administrative (`state`, `district`), explicit station codes (`station`), or watershed and spatial scopes (`basin`, `sub_basin`, `near`, `bbox`) routed through the unified station catalog.
- **Documentation:** See [Groundwater](../datasets/groundwater.md) and [Groundwater — Quality Flags](../datasets/groundwater.md#quality-flags).

### Historical Daily Reservoir

- **CWC National Network:** `150` CWC reservoirs matched 1-to-1 to NRLD `reservoir_id`, with daily observations from `1991-01-01` through `2025-07-11` and an upstream data blackout from `2024-05-27` to `2025-05-26`.
- **State Agencies:** Supports non-CWC agencies available on India-WRIS `/resdnlddata`, including `APWRIMS` (live daily) and `Gujarat` (`2009–2023`).
- **Endpoint Choice:** `wrislib` queries `/resdnlddata`, which preserves non-reporting days as clean `NaN` rather than `/Dataset/Reservoir`'s spurious `0.00` zero-fill padding.

## CWC RSMS and Weekly Bulletins

The Central Water Commission's Reservoir Storage Monitoring System (`rsms.cwc.gov.in`) and weekly Thursday storage bulletins (`cwc.gov.in`) are the authoritative live source for India's national reservoir storage.

- **Coverage:** `178` national CWC reservoirs across `24` states and `20` river basins, keyed by official **National Register of Large Dams (NRLD)** `reservoir_id` (e.g., `D00742` Tehri, `D00557` Srisailam).
- **Frequency and Stitching:** Weekly Thursday snapshots from `2024-05-24` to present, reporting water level, live storage (`BCM`), percentage of live capacity, last year's storage, and 10-year normal storage. With default `freq="weekly"`, `wris.reservoir()` harmonizes historical WRIS daily records to Thursday-ending weeks and stitches them seamlessly with weekly bulletins.
- **Hosted Parquet Archive Delivery:** Rather than downloading and parsing multi-GB weekly PDFs locally, `wrislib` fetches a compact pre-built Parquet archive from the hosted release channel and caches it locally with a 24-hour TTL. Downloads respect configured `proxy` settings, and passing `cache=False` forces a fresh fetch. Override the URL or point to a local Parquet file via `bulletin_url=...`, `wris.configure(bulletin_url=...)`, or the `WRIS_BULLETIN_URL` environment variable.
- **Documentation:** See [Reservoir Storage](../datasets/reservoir-storage.md) and [Reservoir Storage — Quality Flags](../datasets/reservoir-storage.md#quality-flags).

## CWC Flood Forecast System

CWC's operational Flood Forecast System (`ffs.india-water.gov.in`) provides near-real-time hourly and sub-daily observations at major flood-forecast reservoirs.

- **Coverage:** `145` flood-forecast reservoirs (`87` cross-linked to the 178-reservoir CWC registry via NRLD `reservoir_id`), with operational history from approximately `2014` to present.
- **Default Operational Variables (`raw=False`):** Pivots the six core operational variables into wide columns — `level_m` (`HHS`), `inflow_cumecs` (`FIN`), `outflow_river_cumecs` (`FOU`), `outflow_canal_cumecs` (`FOL`), `rainfall_mm` (`MPS`), and `storage_mcm` (`STR`) — filtering out noisy INSAT telemetry (`HHT`, `MPM`, `IPC`), battery diagnostics (`BAT`), and local-datum gauges.
- **Full Raw Access (`raw=True`):** Returns every raw upstream `datatype_code` in long format (`value`, `validated_value`, `raw_value`), reusing the same monthly local Parquet cache.
- **Documentation:** See [Reservoir Operations](../datasets/reservoir-operations.md) and [Reservoir Operations — Quality Flags](../datasets/reservoir-operations.md#quality-flags).

## Known Upstream Quirks

!!! warning "Geo-blocking from non-Indian IP addresses"
    Both `indiawris.gov.in` and `ffs.india-water.gov.in` drop TCP packets from non-Indian IP addresses without returning an HTTP response. `wrislib` detects TCP connect timeouts without a proxy and raises [`GeoBlockError`](api.md#exceptions). Outside India, configure an Indian proxy via `wris.configure(proxy="socks5h://host:port")` or the `WRIS_PROXY` environment variable. See [Configuration](../user-guide/caching-config.md) and [`wris.configure()`](api.md#wrisconfigure) for proxy options. Offline discovery (`wris.locations("groundwater")`, `wris.reservoirs()`) and hosted CWC weekly bulletins (`wris.reservoir()` omitting dates, or `source="bulletin"`) do not require an Indian IP.

- **India-WRIS TLS and Empty Responses:** `indiawris.gov.in` serves an incomplete TLS certificate chain (`verify_ssl=False` by default in `WrisConfig`) and returns HTTP `500` envelopes with `"No data found"` on valid empty queries; `WrisClient` handles both transparently.
- **Groundwater Sign, Elevation, Sentinel, and Null-Island Quirks:** Upstream agencies mix negative (`CGWB` `GGZ`) and positive (`HGZ`, `Bihar GW`) depth signs, mix Mean Sea Level (`MSL`/`MS4`) elevations with depth below ground, emit numeric missing-data sentinels (`-99.9`, `-999`, `9999`), and report `(0.0, 0.0)` coordinates. `wrislib` standardizes these deterministically and flags anomalies in `qc_flag` — see [Groundwater — Quality Flags](../datasets/groundwater.md#quality-flags).
- **CWC Daily Cutoff and Blackout:** India-WRIS CWC daily reservoir history ends on `2025-07-11` and contains an upstream blackout from `2024-05-27` to `2025-05-26`. Use default `freq="weekly"` for continuous multi-decade CWC storage, or `wris.reservoir_operations()` for live operational series — see [Reservoir Storage — Quality Flags](../datasets/reservoir-storage.md#quality-flags).
- **FFS `STR` Unreconciled Storage:** Five FFS reservoirs (`Balimela`, `Koyana`, `Tehri`, `Tuirial`, `Tungabhadra`) report FFS `STR` operational storage on gross-storage or unrevised capacity tables that diverge from official RSMS live storage; `wrislib` keeps FFS `storage_mcm` separate from canonical `storage_bcm` and tags those rows `UNRECONCILED_STORAGE` — see [Reservoir Operations — Quality Flags](../datasets/reservoir-operations.md#quality-flags).
- **Invalid Upstream FFS `mwl_m` Values:** Seven upstream entries in the bundled FFS catalog list a maximum water level lower than full reservoir level (`mwl_m < frl_m`); `wrislib` clears those invalid `mwl_m` values to `NaN` so normal FRL readings do not falsely trigger `ABOVE_MWL`.
- **Trailing Whitespace in FFS Station Codes:** Seven CWC FFS stations carry literal trailing tabs or spaces in upstream API keys (e.g., `"005-DDASL\t"`, `"030-MAHGAND "`). `wrislib` exposes clean stripped codes in `ffs_station_code` while transparently sending the exact raw upstream code during API queries.

## Unified Station Catalog

A compact hosted Parquet station catalog maps monitoring stations across India to coordinates, administrative units, and official India-WRIS watersheds (`25` river basins and `99` sub-basins), enabling `basin=`, `sub_basin=`, `near=`, and `bbox=` groundwater queries and discovery without scanning every district on the live API.

- **Watershed Registry:** Official basin and sub-basin hierarchies (including common aliases and WRIS basin codes) are bundled offline and accessible via `wris.locations("groundwater", "basin")` and `wris.locations("groundwater", basin=...)`.
- **Caching and Overrides:** The station catalog is fetched on demand and cached locally with a 7-day TTL. Catalog-backed queries respect `offline=True` (strict local replay), `cache=False` (force refresh), and configured `proxy` settings. Override the catalog URL or point to a local Parquet file via `catalog_url=...`, `wris.configure(catalog_url=...)`, or the `WRIS_CATALOG_URL` environment variable.

## See Also

- [Documentation Home](../index.md) for package overview and quickstart.
- [Datasets](../datasets/index.md) for dataset guides, examples, and quality flags.
- [API Reference](api.md) for complete function signatures, parameters, and exceptions.
