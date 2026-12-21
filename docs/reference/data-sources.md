# Data Sources

<p class="page-lead">
Official Government of India water-data portals integrated by <code>wrislib</code>, their coverage and archive delivery, hosted reference datasets, and known portal quirks.
</p>

| Portal | Datasets | Scope | Span | Function |
| --- | --- | --- | --- | --- |
| [**NWDP**](https://nwdp.nwic.gov.in) | River Discharge, Groundwater Quality | Public natural-river gauges (CWC and state agencies) and groundwater quality records (CGWB and state agencies) | Discharge: varies by gauge (daily and sub-hourly)<br>GWQ: varies by agency | [`wris.discharge()`](api.md#wrisdischarge)<br>[`wris.gwq()`](api.md#wrisgwq) |
| [**India-WRIS**](https://indiawris.gov.in) | River Discharge, Groundwater, Surface Water Quality, Groundwater Quality, Historical Reservoir | River gauges; pan-India wells; inland river, lake, and reservoir water quality stations; pan-India groundwater quality monitoring wells; Central Water Commission (CWC) and state dams | Discharge and groundwater: varies<br>SWQ: 1963 to present<br>GWQ: 1972 to present<br>CWC dams: 1991 to 2025 | [`wris.discharge()`](api.md#wrisdischarge)<br>[`wris.groundwater()`](api.md#wrisgroundwater)<br>[`wris.swq()`](api.md#wrisswq)<br>[`wris.gwq()`](api.md#wrisgwq)<br>[`wris.reservoir()`](api.md#wrisreservoir) |
| [**CWC RSMS**](https://rsms.cwc.gov.in) | Reservoir Storage | Pan-India CWC dams | 2024-05–present<br>(weekly) | [`wris.reservoir()`](api.md#wrisreservoir) |
| [**CWC FFS**](https://ffs.india-water.gov.in) | Reservoir Operations | CWC flood-forecast dams | ~2014–present<br>(hourly) | [`wris.reservoir_operations()`](api.md#wrisreservoir_operations) |

## National Water Data Portal (NWDP)

Operated by the National Water Informatics Centre (NWIC) under the Ministry of Jal Shakti (`nwdp.nwic.gov.in`). Unlike `indiawris.gov.in`, NWDP is publicly accessible worldwide without an Indian proxy.

- **Delivery:** Queries NWDP's open CKAN API (`/api/3/action/package_show` and `/api/3/action/datastore_search`, with CSV fallback where a resource datastore is inactive) and caches package resource listings locally for 24 hours.
- **Public Coverage:** Serves openly published natural-river gauging stations across India, covering peninsular and coastal CWC basins in full alongside openly published state-agency and telemetric gauges in Himalayan and transboundary basins (Ganga, Brahmaputra, Indus, and Barak). Classified CWC manual gauges in those transboundary basins are not publicly distributed.
- **Observation Modes:** Supports both daily manual gauges (`mode="manual"`) and automated 15-minute or hourly telemetric sensors (`mode="telemetric"`), preserving exact IST timestamps.
- **Groundwater Quality Contributions:** CGWB and state groundwater quality records published on NWDP complement India-WRIS monitoring well records in [Groundwater Quality](../datasets/gwq.md).
- **Documentation:** See [River Discharge](../datasets/discharge.md), [Groundwater Quality](../datasets/gwq.md), and their Data Handling sections.

## India-WRIS

Operated by the National Water Informatics Centre (NWIC) under the Ministry of Jal Shakti (`indiawris.gov.in`).

### River Discharge

- **Endpoint:** Queries `/CommonDataSetMasterAPI/getCommonDataSetByStationCode` with `dataset="DISCHARG"` for India-WRIS-only stations and, when a proxy or `WrisClient` is configured, as a fallback for requested years missing on NWDP.
- **Documentation:** See [River Discharge](../datasets/discharge.md) and [Data Handling](../datasets/discharge.md#data-handling).

### Groundwater

- **Endpoint:** Queries `/CommonDataSetMasterAPI/getCommonDataSetByStationCode` per monitoring well.
- **Agencies:** Returns all reporting networks by default (`agency=None`), covering the Central Ground Water Board (CGWB) and state groundwater boards (filterable via `agency=`).
- **Acquisition Modes:** Supports both **Telemetric** digital recorders (`GG*` depth and `MS4` elevation — typically 6-hourly) and **Manual** monitoring wells (`HG*` depth and `MSL` elevation — typically seasonal or quarterly).
- **Query Scopes:** Accepts explicit `station=` codes, administrative filters (`state=`, `district=`), watershed filters (`basin=`, `sub_basin=`), or spatial filters (`near=`, `bbox=`, `geometry=`).
- **Documentation:** See [Groundwater](../datasets/groundwater.md) and [Data Handling](../datasets/groundwater.md#data-handling).

### Surface Water Quality

- **Source and Agencies:** Field and laboratory surface water quality observations compiled from India-WRIS across the Central Water Commission (CWC), Central Pollution Control Board (CPCB), and state water-resources and pollution-control agencies.
- **Coverage:** Inland rivers, lakes, and reservoirs across India from 1963 to the present.
- **Parameters and Units:** Preserves all 97 India-WRIS parameter column names and reported numeric values as published; inspect `wris.parameters("swq")` for reported units, observation counts, date spans, and agency unit notes.
- **Documentation:** See [Surface Water Quality](../datasets/swq.md) and [Data Handling](../datasets/swq.md#data-handling).

### Groundwater Quality

- **Source and Agencies:** Field and laboratory groundwater quality observations compiled from India-WRIS and the National Water Data Portal (NWDP) across the Central Ground Water Board (CGWB), Central Pollution Control Board (CPCB), and state groundwater agencies.
- **Coverage:** Pan-India monitoring wells across 34 states and Union Territories from 1972 to the present.
- **Parameters and Units:** Preserves India-WRIS parameter column names and reported numeric values as published across 52 populated groundwater quality parameters (within the 97-column India-WRIS water-quality directory); inspect `wris.parameters("gwq")` for reported units, observation counts, date spans, and agency reporting notes.
- **Documentation:** See [Groundwater Quality](../datasets/gwq.md) and [Data Handling](../datasets/gwq.md#data-handling).

### Historical Daily Reservoir

- **Endpoint:** Queries `/resdnlddata` for both CWC and state-agency reservoirs, preserving non-reporting days as `NaN` rather than `/Dataset/Reservoir`'s `0.00` zero-fill.
- **CWC National Network:** Daily historical records from `1991-01-01` through `2025-07-11`, with a portal data gap from `2024-05-27` to `2025-05-26`, matched to National Register of Large Dams (NRLD) `reservoir_id`.
- **State Agencies:** Supports non-CWC state agencies available on India-WRIS, such as `APWRIMS` and `Gujarat`.

## CWC RSMS and Weekly Bulletins

The CWC Reservoir Storage Monitoring System (RSMS, `rsms.cwc.gov.in`) and weekly Thursday storage bulletins (`cwc.gov.in`) provide the live national reservoir storage series.

- **Identifiers:** Keyed by official NRLD `reservoir_id` (for example, `D00742` for Tehri and `D00557` for Srisailam).
- **Weekly Alignment:** Weekly Thursday snapshots from `2024-05-24` onward reporting water level, live storage in billion cubic metres (`BCM`), percentage of live capacity, last year's storage, and 10-year normal storage. With default `freq="weekly"`, `wris.reservoir()` aligns historical India-WRIS daily rows to Thursday-ending weeks and joins them with weekly bulletins using `"rsms_bulletin"` > `"cwc_bulletin"` > `"wris"` precedence on overlapping dates.
- **Hosted Archive Delivery:** Delivered as a compact pre-built Parquet file cached locally for 24 hours. Override the archive URL or point to a local file via `bulletin_url=`, `wris.configure(bulletin_url=...)`, or the `WRIS_BULLETIN_URL` environment variable.
- **Documentation:** See [Reservoir Storage](../datasets/reservoir-storage.md) and [Data Handling](../datasets/reservoir-storage.md#data-handling).

## CWC Flood Forecast System

CWC's operational Flood Forecast System (FFS, `ffs.india-water.gov.in`) provides near-real-time hourly and sub-daily observations at major flood-forecast reservoirs, with operational history from approximately `2014` onward.

- **Default Wide View (`raw=False`):** Pivots core operational variables into wide columns — `level_m` (`HHS`), `inflow_cumecs` (`FIN`), `outflow_cumecs` (`FOU + FOL`, or whichever component is reported), `outflow_fou_cumecs` (`FOU`), `outflow_fol_cumecs` (`FOL`), `rainfall_mm` (`MPS`, 1–24 h intervals by CWC division), and `storage_mcm` (`STR`) — while excluding telemetry diagnostics (`HHT`, `MPM`, `IPC`, `BAT`, and local-datum gauges).
- **Raw Access (`raw=True`):** Returns all portal `datatype_code` streams in long format (`value`, `validated_value`, `raw_value`), sharing the same monthly local cache.
- **Documentation:** See [Reservoir Operations](../datasets/reservoir-operations.md) and [Data Handling](../datasets/reservoir-operations.md#data-handling).

## Hosted Catalog and Boundaries

`wrislib` pairs live portal queries with curated, hosted reference files for station discovery and spatial assignment.

- **Discharge Station Catalog:** A curated river-gauging station catalog (`station_code`, `station_name`, `agency`, `state`, `district`, `basin`, `sub_basin`, `river`, WGS84 coordinates, `mode`, `source`) covering publicly available NWDP and India-WRIS river gauges. Cached locally for 7 days; override via `catalog_url=`, `wris.configure(discharge_catalog_url=...)`, or the `WRIS_DISCHARGE_CATALOG_URL` environment variable.
- **Groundwater Well Catalog:** A curated pan-India monitoring-well table (`station_code`, `station_name`, `agency`, verified WGS84 coordinates, `mode`, `well_type`, `well_depth_m`, `aquifer_type`) compiled from India-WRIS station records. During catalog curation, verified latitude/longitude swaps are repaired, non-positive `well_depth_m <= 0` entries are cleared to `NaN`, and stations without usable coordinates or outside India are excluded. Cached locally for 7 days; override via `catalog_url=`, `wris.configure(catalog_url=...)`, or the `WRIS_CATALOG_URL` environment variable.
- **Surface Water Quality Catalog:** Pan-India inland surface-water station catalog and parameter directory compiled from India-WRIS with verified WGS84 coordinates and consistent administrative and basin attributes. Cached locally for 7 days; override URLs or local paths via `wris.configure(swq_catalog_url=..., swq_parameters_url=...)` or the `WRIS_SWQ_CATALOG_URL` and `WRIS_SWQ_PARAMETERS_URL` environment variables.
- **Groundwater Quality Catalog:** Pan-India groundwater monitoring-well catalog (with `well_type`, `aquifer_type`, and `well_depth_m` where reported) and parameter directory compiled from India-WRIS and NWDP with verified WGS84 coordinates and consistent administrative and basin attributes. Cached locally for 7 days; override URLs or local paths via `wris.configure(gwq_catalog_url=..., gwq_parameters_url=...)` or the `WRIS_GWQ_CATALOG_URL` and `WRIS_GWQ_PARAMETERS_URL` environment variables.
- **Administrative and Watershed Boundaries:** Official boundaries used to assign river gauges, groundwater wells, surface water quality stations, and groundwater quality stations to states, districts, basins, and sub-basins and to resolve historical or alternate place names:
    - *States and districts:* Survey of India (SOI) official state and district boundaries (`STATE_BDY`, `DISTRICT_BDY`) aligned with the Local Government Directory (LGD). GeoNames India (CC-BY 4.0) was consulted only to locate parent districts for newly formed districts.
    - *River basins and sub-basins:* CWC and India-WRIS official basin and sub-basin boundaries (`BASIN_CWC`, `CWCSUBBASIN`).
    - *Versioning and caching:* Distributed as versioned boundary files cached locally for 30 days. Override the version or base URL/local directory via `boundary=`, `boundary_url=`, `wris.configure(boundary_version=..., boundary_url=...)`, or the `WRIS_BOUNDARY_VERSION` and `WRIS_BOUNDARY_URL` environment variables.

All hosted reference files (discharge, groundwater, surface water quality, and groundwater quality catalogs, official boundaries, and CWC weekly bulletins) validate downloads before updating the disk cache (retaining any prior copy on failure) and respect `proxy`, `verify_ssl`, `cache=False`, `refresh=True`, and `offline=True`.

## Portal Access and Known Quirks

!!! warning "Geo-blocking from non-Indian IP addresses"
    `indiawris.gov.in` and `ffs.india-water.gov.in` drop connections from non-Indian IP addresses without returning an HTTP response, causing `wrislib` to raise [`GeoBlockError`](api.md#exceptions). Outside India, configure an Indian proxy via `wris.configure(proxy=...)` or the `WRIS_PROXY` environment variable (see [Proxy Access](../user-guide/caching-config.md#proxy-access)). Discovery (`wris.locations()`, `wris.agencies()`, `wris.parameters()`, `wris.reservoirs()`, `wris.stations()`), NWDP river discharge queries (`wris.discharge()` for NWDP stations), and hosted CWC weekly bulletins (`wris.reservoir()` without dates or with `source="bulletin"`) do not require an Indian IP.

- **India-WRIS TLS certificate chain:** `indiawris.gov.in` omits an intermediate certificate during its Transport Layer Security (TLS) handshake. Under default `verify_ssl=True`, `wrislib` supplies the bundled Sectigo DV R36 intermediate certificate while verifying against trusted root certificate authorities (CAs) (see [TLS Verification](../user-guide/caching-config.md#tls-verification)).
- **River discharge units, missing placeholders, and duplicates:** Reported `cusec`/`cfs`/`ft3/s` values are converted to `m³/s` in `discharge_cumecs` (`× 0.028316846592`) while preserving `raw_value` and `raw_unit`; portal missing-value placeholders (`-99.9`, `-99.99`, `-999`, `-999.99`, `-999.999`, `-9999`, `-99999.99`, `-100000000`) become `NaN` in `discharge_cumecs`; identical repeat rows are removed while differing values sharing a timestamp are both kept (use `wris.to_wide(df, freq="D", agg=...)` to collapse to one daily value). See [River Discharge — Data Handling](../datasets/discharge.md#data-handling).
- **Groundwater signs, elevations, and sentinel values:** Telemetric `GG*` depths are converted to positive `depth_m` via `abs()` (keeping manual negative artesian heads and `raw_value`), `MSL`/`MS4` elevation rows are excluded unless `include_elevation=True` (which sets `depth_m` to `NaN` while retaining `raw_value`), and sentinel placeholders (`-99.9`, `-99.99`, `-999`, `-999.999`, `-9999`, `999`, `9999`) become `NaN` in `depth_m` while `raw_value` keeps the reported number. See [Groundwater — Data Handling](../datasets/groundwater.md#data-handling).
- **CWC capacity revisions and monsoon flood cushion:** On `2025-05-01`, CWC revised elevation–storage curves for 14 reservoirs, and four Damodar Valley Corporation (DVC) flood-control dams (`Maithon`, `Panchet Hill`, `Konar`, and `Tilaiya`) store temporary monsoon flood cushion above Full Reservoir Level (FRL). For the `2024-05-27`–`2025-05-26` daily data gap and `2025-07-11` daily cutoff, see [Reservoir Storage — Data Handling](../datasets/reservoir-storage.md#data-handling).
- **FFS operational storage and reference levels:** FFS `storage_mcm` is operational storage as reported by the flood portal and may differ from official weekly live storage (`storage_bcm`) — for example, `Balimela`, `Sathanur`, `Tuirial`, and `Tungabhadra` report gross storage or older capacity tables — and bundled station entries where Maximum Water Level (MWL) fell below FRL have `mwl_m` set to `NaN`. See [Reservoir Operations — Data Handling](../datasets/reservoir-operations.md#data-handling).
- **FFS station codes and timestamps:** Trailing whitespace in portal station codes is stripped in `ffs_station_code` while sent verbatim to the portal, and unreadable or pre-1980 timestamps are dropped during parsing.

## See Also

- [Documentation Home](../index.md) — package overview and quickstart.
- [Datasets](../datasets/index.md) — dataset guides, examples, and data handling notes.
- [Configuration](../user-guide/caching-config.md) — local cache management, offline mode, proxy setup, and TLS verification.
- [API Reference](api.md) — complete function signatures, parameters, and exceptions.
