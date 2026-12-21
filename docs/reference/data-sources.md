# Data Sources

<p class="page-lead">
Government of India water-data portals used by <code>wrislib</code>, their coverage and date ranges, station lists and boundaries, and known portal quirks.
</p>

| Portal | Datasets | Scope | Span | Function |
| --- | --- | --- | --- | --- |
| [**National Water Data Portal (NWDP)**](https://nwdp.nwic.gov.in) | River Discharge, Groundwater Quality | Public natural-river gauges (Central Water Commission, CWC, and state agencies) and groundwater quality records (Central Ground Water Board, CGWB, and state agencies) | Discharge: varies by gauge (daily and sub-hourly)<br>GWQ: varies by agency | [`wris.discharge()`](api.md#wrisdischarge)<br>[`wris.gwq()`](api.md#wrisgwq) |
| [**India-WRIS**](https://indiawris.gov.in) | River Discharge, Groundwater, Surface Water Quality, Groundwater Quality, Historical Reservoir | River gauges; pan-India wells; inland river, lake, and reservoir water quality stations; pan-India groundwater quality monitoring wells; CWC and state dams | Discharge and groundwater: varies<br>SWQ: 1963 to present<br>GWQ: 1972 to present<br>CWC dams: 1991 to 2025 | [`wris.discharge()`](api.md#wrisdischarge)<br>[`wris.groundwater()`](api.md#wrisgroundwater)<br>[`wris.swq()`](api.md#wrisswq)<br>[`wris.gwq()`](api.md#wrisgwq)<br>[`wris.reservoir()`](api.md#wrisreservoir) |
| [**CWC Reservoir Storage Monitoring System (RSMS)**](https://rsms.cwc.gov.in) | Reservoir Storage | Pan-India CWC dams | 2024-05 to present<br>(weekly) | [`wris.reservoir()`](api.md#wrisreservoir) |
| [**CWC Flood Forecast System (FFS)**](https://ffs.india-water.gov.in) | Reservoir Operations | CWC flood-forecast dams | ~2014 to present<br>(hourly) | [`wris.reservoir_operations()`](api.md#wrisreservoir_operations) |

## National Water Data Portal (NWDP)

Operated by the National Water Informatics Centre (NWIC) under the Ministry of Jal Shakti (`nwdp.nwic.gov.in`). Unlike `indiawris.gov.in`, NWDP is publicly accessible worldwide without an Indian proxy.

- **Data Access:** Downloads records from NWDP's open data portal (falling back to CSV downloads when a table resource is inactive) and caches resource listings locally for 24 hours.
- **Public Coverage:** Serves openly published natural-river gauging stations across India, covering peninsular and coastal CWC basins in full alongside openly published state-agency and telemetric gauges in Himalayan and transboundary basins (Ganga, Brahmaputra, Indus, and Barak). Classified CWC manual gauges in those transboundary basins are not publicly distributed.
- **Manual and Telemetric Gauges:** Supports both daily manual gauges (`mode="manual"`) and automated 15-minute or hourly telemetric sensors (`mode="telemetric"`), preserving exact India Standard Time (IST) timestamps.
- **Groundwater Quality Contributions:** CGWB and state groundwater quality records published on NWDP complement India-WRIS monitoring well records in [Groundwater Quality](../datasets/gwq.md).
- **Documentation:** See [River Discharge](../datasets/discharge.md), [Groundwater Quality](../datasets/gwq.md), and their Data Notes sections.

## India-WRIS

Operated by the National Water Informatics Centre (NWIC) under the Ministry of Jal Shakti (`indiawris.gov.in`).

### River Discharge

- **Data Access:** Used for India-WRIS-only stations and, when a proxy or `WrisClient` is configured, as a fallback for requested years missing on NWDP.
- **Documentation:** See [River Discharge](../datasets/discharge.md) and [Data Notes](../datasets/discharge.md#data-notes).

### Groundwater

- **Data Access:** Downloads per-well water-level records from India-WRIS.
- **Agencies:** Returns all reporting networks by default (`agency=None`), covering the Central Ground Water Board (CGWB) and state groundwater boards (filterable via `agency=`).
- **Manual and Telemetric Wells:** Supports both **Telemetric** digital recorders (`GG*` depth and `MS4` elevation, typically 6-hourly) and **Manual** monitoring wells (`HG*` depth and `MSL` elevation, typically seasonal or quarterly).
- **Filtering Options:** Accepts explicit `station=` codes, administrative filters (`state=`, `district=`), watershed filters (`basin=`, `sub_basin=`), or spatial filters (`near=`, `bbox=`, `geometry=`).
- **Documentation:** See [Groundwater](../datasets/groundwater.md) and [Data Notes](../datasets/groundwater.md#data-notes).

### Surface Water Quality

- **Source and Agencies:** Field and laboratory surface water quality observations compiled from India-WRIS across the Central Water Commission (CWC), Central Pollution Control Board (CPCB), and state water-resources and pollution-control agencies.
- **Coverage:** Inland rivers, lakes, and reservoirs across India from 1963 to the present.
- **Parameters and Units:** Uses India-WRIS parameter column names and returns reported numeric values as published; inspect `wris.parameters("swq")` for reported units, observation counts, date spans, and agency unit notes.
- **Documentation:** See [Surface Water Quality](../datasets/swq.md) and [Data Notes](../datasets/swq.md#data-notes).

### Groundwater Quality

- **Source and Agencies:** Field and laboratory groundwater quality observations compiled from India-WRIS and the National Water Data Portal (NWDP) across the Central Ground Water Board (CGWB), Central Pollution Control Board (CPCB), and state groundwater agencies.
- **Coverage:** Pan-India monitoring wells from 1972 to the present.
- **Parameters and Units:** Uses India-WRIS parameter column names and returns reported numeric values as published; inspect `wris.parameters("gwq")` for available parameters, reported units, observation counts, date spans, and agency reporting notes (pass `include_empty=True` to also view unpopulated India-WRIS columns).
- **Documentation:** See [Groundwater Quality](../datasets/gwq.md) and [Data Notes](../datasets/gwq.md#data-notes).

### Historical Daily Reservoir

- **Data Access:** Downloads historical daily records for both CWC and state-agency reservoirs from India-WRIS, keeping non-reporting days as `NaN` rather than filling missing values with `0.00`.
- **CWC National Network:** Daily historical records from `1991-01-01` through `2025-07-11`, with a portal data gap from `2024-05-27` to `2025-05-26`, matched to National Register of Large Dams (NRLD) `reservoir_id`.
- **State Agencies:** Supports non-CWC state agencies available on India-WRIS, such as `APWRIMS` and `Gujarat`.

## CWC RSMS and Weekly Bulletins

The CWC Reservoir Storage Monitoring System (RSMS, `rsms.cwc.gov.in`) and weekly Thursday storage bulletins (`cwc.gov.in`) provide the live national reservoir storage series.

- **Identifiers:** Keyed by official NRLD `reservoir_id` (for example, `D00742` for Tehri and `D00557` for Srisailam).
- **Weekly Alignment:** Weekly Thursday snapshots from `2024-05-24` onward reporting water level, live storage in billion cubic metres (`BCM`), percentage of live capacity, last year's storage, and 10-year normal storage. With default `freq="weekly"`, `wris.reservoir()` aligns historical India-WRIS daily rows to Thursday-ending weeks and joins them with weekly bulletins using `"rsms_bulletin"` > `"cwc_bulletin"` > `"wris"` precedence on overlapping dates.
- **Caching:** Weekly bulletins are cached locally for 24 hours.
- **Documentation:** See [Reservoir Storage](../datasets/reservoir-storage.md) and [Data Notes](../datasets/reservoir-storage.md#data-notes).

## CWC Flood Forecast System

CWC's operational Flood Forecast System (FFS, `ffs.india-water.gov.in`) provides near-real-time hourly and sub-daily observations at major flood-forecast reservoirs, with operational history from approximately `2014` onward.

- **Default Table (`raw=False`):** Returns one row per timestamp with separate columns for core operational variables: `level_m` (`HHS`), `inflow_cumecs` (`FIN`), `outflow_cumecs` (`FOU + FOL`, or whichever component is reported), `outflow_fou_cumecs` (`FOU`), `outflow_fol_cumecs` (`FOL`), `rainfall_mm` (`MPS`, 1 to 24 h intervals by CWC division), and `storage_mcm` (`STR`). Telemetry diagnostics (`HHT`, `MPM`, `IPC`, `BAT`, and local-datum gauges) are excluded.
- **Unprocessed Portal Records (`raw=True`):** Returns one row per timestamp and portal `datatype_code` (`value`, `validated_value`, `raw_value`), sharing the same monthly local cache.
- **Documentation:** See [Reservoir Operations](../datasets/reservoir-operations.md) and [Data Notes](../datasets/reservoir-operations.md#data-notes).

## Station Lists and Boundaries

`wrislib` pairs live portal queries with curated station lists and boundary files for station search and geographic assignment.

- **Discharge Station List:** Curated river-gauging station list (`station_code`, `station_name`, `agency`, `state`, `district`, `basin`, `sub_basin`, `river`, WGS84 coordinates, `mode`, `source`) covering publicly available NWDP and India-WRIS river gauges. Cached locally for 7 days.
- **Groundwater Well List:** Curated pan-India monitoring-well table (`station_code`, `station_name`, `agency`, verified WGS84 coordinates, `mode`, `well_type`, `well_depth_m`, `aquifer_type`) compiled from India-WRIS station records. Verified latitude/longitude swaps are repaired, non-positive `well_depth_m <= 0` entries are cleared to `NaN`, and stations without usable coordinates or outside India are excluded. Cached locally for 7 days.
- **Surface Water Quality List:** Pan-India inland surface-water station list and parameter directory compiled from India-WRIS with verified WGS84 coordinates and consistent administrative and basin attributes. Cached locally for 7 days.
- **Groundwater Quality List:** Pan-India groundwater monitoring-well list (with `well_type`, `aquifer_type`, and `well_depth_m` where reported) and parameter directory compiled from India-WRIS and NWDP with verified WGS84 coordinates and consistent administrative and basin attributes. Cached locally for 7 days.
- **Administrative and Watershed Boundaries:** Official boundaries used to assign river gauges, groundwater wells, surface water quality stations, and groundwater quality stations to states, districts, basins, and sub-basins and to match historical or alternate place names:
    - *States and districts:* Survey of India (SOI) state and district boundaries aligned with the Local Government Directory (LGD). GeoNames India (CC-BY 4.0) was consulted only to locate parent districts for newly formed districts.
    - *River basins and sub-basins:* CWC and India-WRIS basin and sub-basin boundaries.
    - *Versions and caching:* Distributed as versioned boundary files cached locally for 30 days.

All station lists, parameter directories, boundaries, and CWC weekly bulletins validate downloads before updating the local cache (retaining any prior copy on failure) and respect `proxy`, `verify_ssl`, `cache=False`, `refresh=True`, and `offline=True`. Any default source URL or boundary version can be pointed to a custom URL or local file via per-call arguments, `wris.configure()`, or the corresponding `WRIS_*` environment variables (see [`wris.configure()`](api.md#wrisconfigure)).

## Portal Access and Known Quirks

!!! warning "Geo-blocking from non-Indian IP addresses"
    `indiawris.gov.in` and `ffs.india-water.gov.in` drop connections from non-Indian IP addresses without returning an HTTP response, causing `wrislib` to raise [`GeoBlockError`](api.md#exceptions). Outside India, configure an Indian proxy via `wris.configure(proxy=...)` or the `WRIS_PROXY` environment variable (see [Proxy Access](../user-guide/caching-config.md#proxy-access)). Station and location lookups (`wris.locations()`, `wris.agencies()`, `wris.parameters()`, `wris.stations()`, `wris.reservoirs()`), NWDP river discharge queries (`wris.discharge()` for NWDP stations), surface and groundwater quality (`wris.swq()`, `wris.gwq()`), and CWC weekly bulletins (`wris.reservoir()` without dates or with `source="bulletin"`) do not require an Indian IP.

- **India-WRIS SSL certificate chain:** `indiawris.gov.in` omits an intermediate certificate during its HTTPS handshake. Under default `verify_ssl=True`, `wrislib` supplies the missing intermediate certificate while still verifying against trusted root certificate authorities (CAs) (see [Custom SSL Certificates](../user-guide/caching-config.md#custom-ssl-certificates)).
- **River discharge units, missing-value codes, and duplicates:** Reported `cusec`/`cfs`/`ft3/s` values are converted to `m³/s` in `discharge_cumecs` (`× 0.028316846592`) while preserving `raw_value` and `raw_unit`; portal missing-value codes (`-99.9`, `-99.99`, `-999`, `-999.99`, `-999.999`, `-9999`, `-99999.99`, `-100000000`) become `NaN` in `discharge_cumecs`; identical repeat rows are removed while differing values sharing a timestamp are both kept (use `wris.to_wide(df, freq="D", agg=...)` to collapse to one daily value). See [River Discharge: Data Notes](../datasets/discharge.md#data-notes).
- **Groundwater signs, elevations, and missing-value codes:** Telemetric `GG*` depths are converted to positive values in `depth_m` (keeping manual negative artesian heads and `raw_value`), `MSL`/`MS4` elevation rows are excluded unless `include_elevation=True` (which sets `depth_m` to `NaN` while retaining `raw_value`), and missing-value codes (`-99.9`, `-99.99`, `-999`, `-999.999`, `-9999`, `999`, `9999`) become `NaN` in `depth_m` while `raw_value` keeps the reported number. See [Groundwater: Data Notes](../datasets/groundwater.md#data-notes).
- **CWC capacity revisions and monsoon flood cushion:** On `2025-05-01`, CWC revised elevation-storage curves for 14 reservoirs, and four Damodar Valley Corporation (DVC) flood-control dams (`Maithon`, `Panchet Hill`, `Konar`, and `Tilaiya`) store temporary monsoon flood cushion above Full Reservoir Level (FRL). For the `2024-05-27` to `2025-05-26` daily data gap and `2025-07-11` daily cutoff, see [Reservoir Storage: Data Notes](../datasets/reservoir-storage.md#data-notes).
- **FFS operational storage and reference levels:** FFS `storage_mcm` is operational storage as reported by the flood portal and may differ from official weekly live storage (`storage_bcm`); for example, `Balimela`, `Sathanur`, `Tuirial`, and `Tungabhadra` report gross storage or older capacity tables. Bundled station entries where Maximum Water Level (MWL) fell below FRL have `mwl_m` set to `NaN`. See [Reservoir Operations: Data Notes](../datasets/reservoir-operations.md#data-notes).
- **FFS station codes and timestamps:** Extra spaces at the end of portal station codes are trimmed in `ffs_station_code` while sent unchanged to the portal, and unreadable or pre-1980 timestamps are ignored.

## See Also

- [Home](../index.md): datasets overview and quickstart.
- [Datasets](../datasets/index.md): dataset guides, examples, and data notes.
- [Caching and Settings](../user-guide/caching-config.md): local cache management, offline mode, proxy setup, and custom SSL certificates.
- [API Reference](api.md): all functions, options, and exceptions.
