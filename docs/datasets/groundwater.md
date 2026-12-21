# Groundwater

<p class="page-lead">
Groundwater-level observations from monitoring wells across India via India-WRIS, combining Central Ground Water Board (CGWB) and state groundwater board networks.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Variables</span>
    <span class="glance-value">Depth to water</span>
    <span class="glance-sub">Metres below ground level (m bgl)</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Frequency</span>
    <span class="glance-value">Seasonal and 6&#8209;hourly</span>
    <span class="glance-sub">Manual wells and automated recorders</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Coverage</span>
    <span class="glance-value">Pan-India</span>
    <span class="glance-sub">States, districts, and river basins</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Source</span>
    <span class="glance-value">India-WRIS</span>
    <span class="glance-sub">CGWB and state groundwater boards</span>
  </div>
</div>

## Quickstart

Download groundwater observations for a district with `wris.groundwater()`. Results include all agencies and both manual wells and automated Digital Water Level Recorders (DWLRs) by default, sorted by well and timestamp:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

nagpur_gw = wris.groundwater(
    district="Nagpur",
    start="2024-01-01",
    end="2024-01-15",
)
cols = [
    "station_code", "station_name", "agency", "district",
    "datetime", "depth_m", "mode",
]
nagpur_gw[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">5,464 rows × 16 columns · showing 5 × 7</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>agency</th>
          <th>district</th>
          <th>datetime</th>
          <th class="num">depth_m</th>
          <th>mode</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>204045079094501</td>
          <td>Sirsi</td>
          <td>Maharashtra GW</td>
          <td>Nagpur</td>
          <td>2024-01-01 00:00:00</td>
          <td class="num">4.713</td>
          <td>Telemetric</td>
        </tr>
        <tr>
          <td>1</td>
          <td>204045079094501</td>
          <td>Sirsi</td>
          <td>Maharashtra GW</td>
          <td>Nagpur</td>
          <td>2024-01-01 06:00:00</td>
          <td class="num">5.038</td>
          <td>Telemetric</td>
        </tr>
        <tr>
          <td>2</td>
          <td>204045079094501</td>
          <td>Sirsi</td>
          <td>Maharashtra GW</td>
          <td>Nagpur</td>
          <td>2024-01-01 12:00:00</td>
          <td class="num">4.975</td>
          <td>Telemetric</td>
        </tr>
        <tr>
          <td>3</td>
          <td>204045079094501</td>
          <td>Sirsi</td>
          <td>Maharashtra GW</td>
          <td>Nagpur</td>
          <td>2024-01-01 18:00:00</td>
          <td class="num">4.821</td>
          <td>Telemetric</td>
        </tr>
        <tr>
          <td>4</td>
          <td>204045079094501</td>
          <td>Sirsi</td>
          <td>Maharashtra GW</td>
          <td>Nagpur</td>
          <td>2024-01-02 00:00:00</td>
          <td class="num">5.202</td>
          <td>Telemetric</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

## Depth Conventions

`depth_m` is the depth from the ground surface to the water table in metres (<span class="unit-pill">m bgl</span>). Larger values indicate a deeper water table; smaller values indicate a shallower water table (for example, after monsoon recharge).

<figure class="diagram-figure">
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 300" role="img" aria-label="Groundwater depth below ground level datum and sign convention">
  <defs>
    <marker id="gw-arrow-down" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
      <path d="M 1 1 L 9 5 L 1 9 Z" fill="var(--ed-water, #0284c7)"/>
    </marker>
    <marker id="gw-arrow-right" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
      <path d="M 1 1 L 9 5 L 1 9 Z" fill="var(--ed-muted, #64748b)"/>
    </marker>
  </defs>

  <rect x="24" y="64" width="380" height="74" fill="var(--ed-earth-bg, #f5f1ea)"/>
  <rect x="24" y="138" width="380" height="140" fill="var(--ed-water-soft, #e0f2fe)"/>
  <rect x="24" y="64" width="380" height="214" fill="none" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>

  <line x1="24" y1="64" x2="404" y2="64" stroke="var(--ed-text-strong, #0f172a)" stroke-width="2"/>
  <text x="28" y="52" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="var(--ed-text-strong, #0f172a)">0.0 m (Ground level)</text>

  <text x="36" y="105" font-family="Inter, sans-serif" font-size="11" fill="var(--ed-muted, #64748b)">Unsaturated zone</text>

  <line x1="24" y1="138" x2="404" y2="138" stroke="var(--ed-water, #0284c7)" stroke-width="2"/>
  <polygon points="48,128 60,128 54,137" fill="var(--ed-water, #0284c7)"/>
  <line x1="46" y1="143" x2="62" y2="143" stroke="var(--ed-water, #0284c7)" stroke-width="1.2"/>
  <line x1="49" y1="147" x2="59" y2="147" stroke="var(--ed-water, #0284c7)" stroke-width="1.2"/>

  <text x="36" y="166" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="var(--ed-water, #0284c7)">Water table</text>
  <text x="36" y="264" font-family="Inter, sans-serif" font-size="11" fill="var(--ed-muted, #64748b)">Saturated zone</text>

  <rect x="144" y="54" width="32" height="10" rx="2" fill="var(--ed-dam-fill, #e2e8f0)" stroke="var(--ed-dam-stroke, #64748b)" stroke-width="1.4"/>
  <rect x="150" y="64" width="20" height="74" fill="var(--ed-surface, #ffffff)"/>
  <rect x="150" y="138" width="20" height="110" fill="var(--ed-water, #0284c7)" fill-opacity="0.28"/>
  <line x1="150" y1="64" x2="150" y2="206" stroke="var(--ed-text-strong, #0f172a)" stroke-width="2"/>
  <line x1="170" y1="64" x2="170" y2="206" stroke="var(--ed-text-strong, #0f172a)" stroke-width="2"/>
  <line x1="150" y1="206" x2="150" y2="248" stroke="var(--ed-text-strong, #0f172a)" stroke-width="2" stroke-dasharray="4 3"/>
  <line x1="170" y1="206" x2="170" y2="248" stroke="var(--ed-text-strong, #0f172a)" stroke-width="2" stroke-dasharray="4 3"/>
  <line x1="150" y1="248" x2="170" y2="248" stroke="var(--ed-text-strong, #0f172a)" stroke-width="2"/>

  <line x1="184" y1="64" x2="198" y2="64" stroke="var(--ed-water, #0284c7)" stroke-width="1.2"/>
  <line x1="184" y1="138" x2="198" y2="138" stroke="var(--ed-water, #0284c7)" stroke-width="1.2"/>
  <line x1="191" y1="66" x2="191" y2="134" stroke="var(--ed-water, #0284c7)" stroke-width="1.8" marker-end="url(#gw-arrow-down)"/>
  <text x="204" y="96" font-family="JetBrains Mono, monospace" font-size="11.5" font-weight="600" fill="var(--ed-water, #0284c7)">depth_m = 3.90 m bgl</text>
  <text x="204" y="114" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Positive downward from ground</text>

  <line x1="170" y1="248" x2="196" y2="248" stroke="var(--ed-muted, #64748b)" stroke-width="1.2" stroke-dasharray="3 2"/>
  <circle cx="196" cy="248" r="2.5" fill="var(--ed-muted, #64748b)"/>
  <text x="204" y="246" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-text-strong, #0f172a)">well_depth_m = 32.3 m</text>
  <text x="204" y="262" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Total borehole depth</text>

  <text x="428" y="34" font-family="Inter, sans-serif" font-size="10" font-weight="700" letter-spacing="0.08em" fill="var(--ed-muted, #64748b)">SIGN CONVENTION (depth_m)</text>

  <rect x="428" y="46" width="328" height="86" rx="8" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <rect x="442" y="58" width="58" height="20" rx="10" fill="var(--ed-accent-soft, #eef5fb)"/>
  <text x="471" y="72" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" font-weight="600" fill="var(--ed-accent, #0f4c81)">Manual</text>
  <text x="510" y="72" font-family="JetBrains Mono, monospace" font-size="10.5" fill="var(--ed-muted, #64748b)">HG* · seasonal</text>

  <rect x="442" y="88" width="114" height="30" rx="5" fill="var(--ed-surface, #ffffff)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <text x="499" y="107" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="11" fill="var(--ed-text, #1e293b)">raw +4.30</text>
  <line x1="564" y1="103" x2="588" y2="103" stroke="var(--ed-muted, #64748b)" stroke-width="1.5" marker-end="url(#gw-arrow-right)"/>
  <rect x="596" y="88" width="146" height="30" rx="5" fill="var(--ed-accent-soft, #eef5fb)" stroke="var(--ed-accent-mid, #1d6fa5)" stroke-width="1"/>
  <text x="669" y="107" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-accent, #0f4c81)">depth_m = 4.30</text>

  <rect x="428" y="144" width="328" height="96" rx="8" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <rect x="442" y="156" width="74" height="20" rx="10" fill="var(--ed-water-soft, #e0f2fe)"/>
  <text x="479" y="170" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" font-weight="600" fill="var(--ed-water, #0284c7)">Telemetric</text>
  <text x="526" y="170" font-family="JetBrains Mono, monospace" font-size="10.5" fill="var(--ed-muted, #64748b)">GG* · 6-hourly</text>

  <rect x="442" y="184" width="114" height="30" rx="5" fill="var(--ed-warn-bg, #fffbeb)" stroke="var(--ed-warn-fg, #b45309)" stroke-width="1"/>
  <text x="499" y="203" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-warn-fg, #b45309)">raw -3.90</text>
  <line x1="564" y1="199" x2="588" y2="199" stroke="var(--ed-muted, #64748b)" stroke-width="1.5" marker-end="url(#gw-arrow-right)"/>
  <rect x="596" y="184" width="146" height="30" rx="5" fill="var(--ed-accent-soft, #eef5fb)" stroke="var(--ed-accent-mid, #1d6fa5)" stroke-width="1"/>
  <text x="669" y="203" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-accent, #0f4c81)">depth_m = 3.90</text>
  <text x="444" y="231" font-family="JetBrains Mono, monospace" font-size="9.8" fill="var(--ed-muted, #64748b)">raw_value = -3.90 preserved alongside depth_m</text>

  <rect x="428" y="250" width="328" height="28" rx="6" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="4 3"/>
  <text x="592" y="268" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" fill="var(--ed-muted, #64748b)">MSL / MS4 (elevation above sea level) excluded by default</text>
</svg>
<figcaption>India-WRIS reports manual readings (<code>HG*</code>) as positive depths and telemetric readings (<code>GG*</code>) as negative values on most networks. <code>wrislib</code> converts telemetric depths to positive values in <code>depth_m</code>, preserves negative manual artesian heads, and keeps the reported number in <code>raw_value</code>.</figcaption>
</figure>

## Finding Wells

Browse states, districts, and river basins with `wris.locations()`, or list monitoring wells with `wris.stations()` before downloading observations.

=== "States and Districts"

    ```python
    import wrislib as wris

    all_states = wris.locations("groundwater")
    mh_districts = wris.locations("groundwater", state="Maharashtra")
    nagpur_matches = wris.locations(
        "groundwater",
        level="district",
        search="nagpur",
    )
    ```

=== "Basins and Sub-Basins"

    ```python
    import wrislib as wris

    all_basins = wris.locations("groundwater", level="basin")
    cauvery_subs = wris.locations(
        "groundwater",
        level="sub_basin",
        basin="Cauvery",
    )
    ```

=== "Stations"

    ```python
    import wrislib as wris

    nagpur_wells = wris.stations("groundwater", district="Nagpur")
    cauvery_wells = wris.stations("groundwater", basin="Cauvery")
    nearby_wells = wris.stations(
        "groundwater",
        near=(21.1458, 79.0882, 25.0),
    )
    goa_wells = wris.stations(
        "groundwater",
        state="Goa",
        mode="telemetric",
    )
    ```

Preview of `wris.locations("groundwater").head(5)`:

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">36 rows × 2 columns · showing 5 × 2</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>state</th>
          <th class="num">district_count</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>Andaman and Nicobar Islands</td>
          <td class="num">3</td>
        </tr>
        <tr>
          <td>1</td>
          <td>Andhra Pradesh</td>
          <td class="num">28</td>
        </tr>
        <tr>
          <td>2</td>
          <td>Arunachal Pradesh</td>
          <td class="num">27</td>
        </tr>
        <tr>
          <td>3</td>
          <td>Assam</td>
          <td class="num">35</td>
        </tr>
        <tr>
          <td>4</td>
          <td>Bihar</td>
          <td class="num">38</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

`wris.stations("groundwater", ...)` returns well metadata (coordinates, agency, mode, well depth, aquifer type, plus administrative or basin columns when filtering by state, district, or basin). See [Finding Stations](../user-guide/discovery.md) for lookup options, or browse wells in the [Explorer](../explorer.md).

## Downloading Data

`wris.groundwater()` accepts administrative boundaries, river basins, geographic coordinates, custom polygons, or station codes. Omit `end=` to fetch up to today (see [Date Inputs](../user-guide/index.md#date-inputs)).

=== "State and District"

    ```python
    import wrislib as wris

    single_district = wris.groundwater(
        district="Nagpur", start=2023, end=2023,
    )
    multi_district = wris.groundwater(
        state="Maharashtra",
        district=["Nagpur", "Wardha"],
        start="2023-01-01",
        end="2023-12-31",
        mode="manual",
    )
    whole_state = wris.groundwater(
        state="Goa", start=2023, end=2023, mode="manual",
    )
    multi_state = wris.groundwater(
        state=["Goa", "Puducherry"],
        start=2023,
        end=2023,
        mode="manual",
    )
    ```

=== "Basin"

    ```python
    import wrislib as wris

    upper_cauvery = wris.groundwater(
        sub_basin="Cauvery Upper",
        start="2024-01-01",
        end="2024-01-15",
    )
    cauvery_kerala = wris.groundwater(
        basin="Cauvery",
        state="Kerala",
        start="2024-01-01",
        end="2024-01-15",
    )
    ```

=== "Radius and Box"

    ```python
    import wrislib as wris

    within_25km = wris.groundwater(
        near=(21.1458, 79.0882, 25.0),
        start="2024-01-01",
        end="2024-01-15",
    )
    within_box = wris.groundwater(
        bbox=(78.9, 21.0, 79.2, 21.25),
        start="2024-01-01",
        end="2024-01-15",
    )
    ```

=== "Custom Polygon"

    ```python
    import wrislib as wris

    watershed_wells = wris.stations(
        "groundwater",
        geometry="watershed.geojson",
    )
    watershed_gw = wris.groundwater(
        geometry="watershed.geojson",
        start="2024-01-01",
        end="2024-01-15",
        mode="telemetric",
    )
    ```

=== "Station Code"

    ```python
    import wrislib as wris

    single_well = wris.groundwater(
        station="CGWBNG0558",
        start="2024-01-01",
        end="2024-01-15",
    )
    nagpur_wells = wris.stations("groundwater", district="Nagpur")
    from_table = wris.groundwater(
        station=nagpur_wells.head(3),
        start=2023,
        end=2023,
    )
    ```

Each location or well filter (`state=`, `district=`, `basin=`, `sub_basin=`, `station=`) takes a single value, a list, or a pandas `Series`; `station=` also takes a table returned by `wris.stations()`. Pass `near=(lat, lon, radius_km)` for a search radius in kilometres, `bbox=(min_lon, min_lat, max_lon, max_lat)` for a latitude/longitude box, or `geometry=` with a `.geojson`, `.shp`, or `.gpkg` file, a `GeoDataFrame`, or a Shapely polygon.

Common alternate spellings such as `"Poona"`, `"Allahabad"`, and `"Kaveri"` resolve to their current names. Ambiguous or split names such as `"Aurangabad"`, `"Bilaspur"`, or `"Bengaluru"` raise `AmbiguousLocationError`, requiring `state=` or the full district name (such as `"Bengaluru Urban"`). Unknown names raise `LocationNotFoundError`, and requests with no matching wells or observations raise `DataNotAvailableError`.

### Agencies and Manual vs. Telemetric Wells

India-WRIS combines two groundwater monitoring networks from CGWB and state boards: manual dug wells and piezometers measured seasonally (`mode="manual"`), and telemetric DWLRs reporting every six hours (`mode="telemetric"`).

| Parameter | Default | Accepted Values | What it does |
| --- | --- | --- | --- |
| `agency` | `None` | `None`, agency name, or list of names | Default returns all reporting agencies; pass `"CGWB"` or `["CGWB", "Maharashtra GW"]` to filter (list names with `wris.agencies("groundwater")`) |
| `mode` | `"all"` | `"all"`, `"manual"`, `"telemetric"` | Filters seasonal manual observations, 6-hourly DWLR telemetry, or both |
| `include_elevation` | `False` | `False`, `True` | Excludes Mean Sea Level (`MSL`/`MS4`) gauges by default; `True` retains them with `depth_m = NaN` and elevation in `raw_value` |

```python
import wrislib as wris

nagpur_cgwb = wris.groundwater(
    district="Nagpur", start=2023, end=2023, agency="CGWB",
)
nagpur_multi = wris.groundwater(
    district="Nagpur",
    start=2023,
    end=2023,
    agency=["CGWB", "Maharashtra GW"],
)
nagpur_manual = wris.groundwater(
    district="Nagpur", start=2023, end=2023, mode="manual",
)
nagpur_tele = wris.groundwater(
    district="Nagpur", start=2023, end=2023, mode="telemetric",
)
```

Under default `mode="all"`, 6-hourly DWLRs generate up to ~1,460 rows per well per year compared to roughly four seasonal manual readings, so telemetric wells make up most of the rows in a combined table. Filter to a single `mode=` or aggregate to per-well seasonal means with `wris.seasonal_summary()` before computing district or basin averages.

Each row's `mode` comes from `datatype_code` (`HG*` as `"Manual"`, `GG*` as `"Telemetric"`). Where a well has both manual and telemetric observations at the same timestamp, both rows are kept; filter to one `mode` before calling `wris.to_wide()` so they are not averaged together.

## Working with Results

Summarize observations by season, check station continuity, plot hydrographs, or export well tables and files.

### Seasonal Summary

`wris.seasonal_summary()` computes seasonal mean depth (`m bgl`) per station across the four India Meteorological Department (IMD) seasons: `winter` (Jan-Feb), `pre_monsoon` (Mar-May), `monsoon` (Jun-Sep), and `post_monsoon` (Oct-Dec). With `pivot=True`, each `<year>_<season>` mean becomes a chronological column, as shown below for manual wells in Goa during 2023:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

goa_2023 = wris.groundwater(
    state="Goa",
    start=2023,
    end=2023,
    mode="manual",
)
seasonal_table = wris.seasonal_summary(goa_2023, pivot=True)
cols = [
    "station_code", "station_name", "district",
    "2023_winter", "2023_pre_monsoon", "2023_monsoon",
]
seasonal_table[cols].round(2).head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">148 rows × 12 columns · showing 5 × 6</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>district</th>
          <th class="num">2023_winter</th>
          <th class="num">2023_pre_monsoon</th>
          <th class="num">2023_monsoon</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>145439074051101</td>
          <td>Polem(polen)</td>
          <td>Kushavati</td>
          <td class="num">2.47</td>
          <td class="num">5.53</td>
          <td class="num">1.80</td>
        </tr>
        <tr>
          <td>1</td>
          <td>145656074032201</td>
          <td>Daptamol Lolien</td>
          <td>Kushavati</td>
          <td class="num">15.74</td>
          <td class="num">15.92</td>
          <td class="num">15.81</td>
        </tr>
        <tr>
          <td>2</td>
          <td>145831074054301</td>
          <td>Ponquini</td>
          <td>Kushavati</td>
          <td class="num">9.30</td>
          <td class="num">9.54</td>
          <td class="num">9.01</td>
        </tr>
        <tr>
          <td>3</td>
          <td>145900074063301</td>
          <td>Hattipal Poinguinem</td>
          <td>Kushavati</td>
          <td class="num">16.31</td>
          <td class="num">8.79</td>
          <td class="num">6.80</td>
        </tr>
        <tr>
          <td>4</td>
          <td>145924074090001</td>
          <td>Dabel_1</td>
          <td>Kushavati</td>
          <td class="num">10.81</td>
          <td class="num">12.49</td>
          <td class="num">9.05</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

### Station Coverage

Individual wells enter and leave the monitoring network over multi-year periods, so check per-station continuity before comparing trends across years. Use `wris.to_wide(..., freq="YS", agg="count")` on a single mode to count valid readings per well and year, then tally how many years each well reported:

```python
import wrislib as wris

nagpur = wris.groundwater(
    district="Nagpur", start=2020, end=2023, mode="manual",
)
annual_counts = wris.to_wide(nagpur, freq="YS", agg="count")
years_per_well = annual_counts.gt(0).sum()
years_per_well.nlargest(5)
```

### Well Hydrograph

Use `wris.to_wide(..., freq="D")` to resample 6-hourly telemetric series to daily means, or plot seasonal manual readings as discrete points.

=== "Telemetric"

    <div class="io-pair">

    ```python
    import matplotlib.pyplot as plt
    import wrislib as wris

    well = wris.groundwater(
        station="CGWBNG0558",
        start="2024-01-01",
        end="2024-05-08",
    )
    daily = wris.to_wide(well, freq="D")

    fig, ax = plt.subplots(figsize=(7.6, 3.4))
    ax.plot(
        well["datetime"], well["depth_m"],
        alpha=0.35, lw=0.9, label="6-hourly",
    )
    ax.plot(
        daily.index, daily["CGWBNG0558"], lw=2.0, label="Daily mean",
    )
    ax.invert_yaxis()
    ax.set_ylabel("Depth to water level (m bgl)")
    ax.legend(frameon=False)
    ```

    <div class="io-output">

    <div class="io-plot">

    <img src="../assets/plots/gw-telemetric-light.png#only-light" alt="Telemetric hydrograph for Kanholibara_2 (CGWBNG0558), Jan to May 2024">
    <img src="../assets/plots/gw-telemetric-dark.png#only-dark" alt="Telemetric hydrograph for Kanholibara_2 (CGWBNG0558), Jan to May 2024">

    </div>

    </div>

    </div>

=== "Manual"

    <div class="io-pair">

    ```python
    import matplotlib.pyplot as plt
    import wrislib as wris

    nagpur = wris.groundwater(
        district="Nagpur",
        start="2018-01-01",
        end="2018-09-30",
        mode="manual",
    )
    wells = ["Singori", "Bhiwapur", "Bela_Pz"]
    subset = nagpur[nagpur["station_name"].isin(wells)]
    wide = wris.to_wide(subset, columns_col="station_name")

    fig, ax = plt.subplots(figsize=(7.6, 3.4))
    for name in wells:
        series = wide[name].dropna()
        ax.plot(series.index, series, marker="o", lw=2.0, label=name)
    ax.invert_yaxis()
    ax.set_ylabel("Depth to water level (m bgl)")
    ax.legend(frameon=False)
    ```

    <div class="io-output">

    <div class="io-plot">

    <img src="../assets/plots/gw-manual-light.png#only-light" alt="Seasonal hydrograph for three Nagpur manual wells in 2018">
    <img src="../assets/plots/gw-manual-dark.png#only-dark" alt="Seasonal hydrograph for three Nagpur manual wells in 2018">

    </div>

    </div>

    </div>

### Exporting Data

Download observations within 25 km of a point, summarize to one row per reporting well with `wris.stations.from_dataframe()` (keeping 9 well-metadata columns plus `n_obs`, `first_date`, and `last_date`), and convert to a `GeoDataFrame` for mapping with `wris.to_geodataframe()`:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

nearby = wris.groundwater(
    near=(21.1458, 79.0882, 25.0),
    start="2024-01-01",
    end="2024-01-15",
)
stations = wris.stations.from_dataframe(nearby)
gdf = wris.to_geodataframe(stations)
cols = [
    "station_code", "station_name", "agency",
    "mode", "geometry",
]
gdf[cols].head(4)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">GeoDataFrame</span>
    <span class="io-output-shape">16 rows × 13 columns · showing 4 × 5 · EPSG:4326</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>agency</th>
          <th>mode</th>
          <th>geometry</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>210510079100301</td>
          <td>Bahadura</td>
          <td>Maharashtra GW</td>
          <td>Telemetric</td>
          <td>POINT (79.1675 21.08611)</td>
        </tr>
        <tr>
          <td>1</td>
          <td>210840079150501</td>
          <td>Kadholi</td>
          <td>Maharashtra GW</td>
          <td>Telemetric</td>
          <td>POINT (79.25139 21.14444)</td>
        </tr>
        <tr>
          <td>2</td>
          <td>211547079073401</td>
          <td>Bhanegaon_1</td>
          <td>Maharashtra GW</td>
          <td>Telemetric</td>
          <td>POINT (79.12609 21.2631)</td>
        </tr>
        <tr>
          <td>3</td>
          <td>211550079094901</td>
          <td>Bina_1</td>
          <td>Maharashtra GW</td>
          <td>Telemetric</td>
          <td>POINT (79.16361 21.2638)</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

Pass `out=` directly to `wris.groundwater()` to save directly to a file (`.parquet`, `.csv`, `.json`, or `.geojson`), or use `wris.export()` to write additional formats afterward:

```python
import wrislib as wris

nagpur_gw = wris.groundwater(
    district="Nagpur",
    start="2024-01-01",
    end="2024-01-15",
    out="outputs/nagpur_gw.parquet",
)
wris.export(nagpur_gw, "outputs/nagpur_gw.geojson")
```

## Output Columns

`wris.groundwater()` returns a 14-column `pandas.DataFrame` sorted by `station_code`, `datetime`, and `datatype_code`. Filtering by `state=` or `district=` adds `state` and `district` (16 columns, as in the Quickstart), and filtering by `basin=` or `sub_basin=` adds `basin` and `sub_basin`. Most workflows use eight core columns:

| Column | Type | Unit | Description |
| --- | --- | --- | --- |
| `station_code` | `str` | — | Unique India-WRIS well identifier |
| `station_name` | <code>str &#124; None</code> | — | Monitoring station or village name |
| `agency` | <code>str &#124; None</code> | — | Reporting agency (e.g., `CGWB`, `Maharashtra GW`) |
| `datetime` | `datetime64[ns]` | <span class="unit-pill">IST</span> | Observation timestamp (India Standard Time) |
| `depth_m` | `float64` | <span class="unit-pill">m bgl</span> | Depth to water level below ground |
| `mode` | <code>str &#124; None</code> | — | `"Manual"` (seasonal) or `"Telemetric"` (6-hourly DWLR) |
| `well_depth_m` | `float64` | <span class="unit-pill">m</span> | Total constructed well or borehole depth |
| `aquifer_type` | <code>str &#124; None</code> | — | Aquifer classification (e.g., `Unconfined`, `Semi-Confined`, `Confined`) |

??? info "All Output Columns (14 base columns + location columns)"

    <p class="schema-group-title">Identifiers and Agency</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `station_code` | `str` | Unique India-WRIS well identifier |
    | `station_name` | <code>str &#124; None</code> | Monitoring station or village name |
    | `agency` | <code>str &#124; None</code> | Reporting agency (e.g., `CGWB`, `Maharashtra GW`) |
    | `datetime` | `datetime64[ns]` | Observation timestamp (India Standard Time) |

    <p class="schema-group-title">Water Level and Measurement Type</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `depth_m` | `float64` | Depth to water level in <span class="unit-pill">m bgl</span> (`NaN` for missing-value codes and elevation gauges) |
    | `raw_value` | `float64` | Original numeric value returned by India-WRIS |
    | `unit` | <code>str &#124; None</code> | Unit reported by India-WRIS (typically `m`) |
    | `datatype_code` | <code>str &#124; None</code> | India-WRIS data-type code (`GG*` for telemetric depth, `HG*` for manual depth, `MSL`/`MS4` for elevation) |
    | `mode` | <code>str &#124; None</code> | Measurement type: `"Manual"` or `"Telemetric"` |

    <p class="schema-group-title">Coordinates and Well Metadata</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `latitude` | `float64` | Latitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `longitude` | `float64` | Longitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `well_type` | <code>str &#124; None</code> | Structure type (`Dug Well`, `Piezometer`, `Bore Well`, etc.) |
    | `well_depth_m` | `float64` | Total constructed well depth in <span class="unit-pill">m</span> |
    | `aquifer_type` | <code>str &#124; None</code> | Aquifer classification (`Unconfined`, `Semi-Confined`, `Confined`) |

    <p class="schema-group-title">Added Location Columns (when filtering by state, district, or basin)</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `state` | <code>str &#124; None</code> | Added when filtering by `state=` or `district=` |
    | `district` | <code>str &#124; None</code> | Added when filtering by `state=` or `district=` |
    | `basin` | <code>str &#124; None</code> | Added when filtering by `basin=` or `sub_basin=` |
    | `sub_basin` | <code>str &#124; None</code> | Added when filtering by `basin=` or `sub_basin=` |

Download details (date range and well counts) are stored in `df.attrs`; see [Data Sources](../reference/data-sources.md) and [Caching and Settings](../user-guide/caching-config.md) for portal and caching details.

## Data Notes

`wrislib` cleans India-WRIS groundwater records in three ways:

- **Depth sign:** Telemetric readings (`GG*`) are converted to positive metres below ground in `depth_m`; manual readings (`HG*`) preserve negative values for artesian heads, and `raw_value` keeps the reported number.
- **Missing-value codes:** Portal missing-value codes (`-99.9`, `-99.99`, `-999`, `-999.999`, `-9999`, `999`, `9999`) are replaced with `NaN` in `depth_m` while `raw_value` retains the reported value.
- **Elevation gauges:** Mean Sea Level readings (`MSL`, `MS4`) are excluded by default; pass `include_elevation=True` to include them with `depth_m = NaN` and elevation in `raw_value`.

## See Also

- [Explorer](../explorer.md): browse monitoring wells on a map and copy ready-to-run `wris.groundwater()` code.
- [Finding Stations](../user-guide/discovery.md): browse states, districts, basins, and monitoring wells, or search by area.
- [Reshaping and Export](../user-guide/transforms-export.md): pivot tables with dates as rows and wells as columns, compute IMD seasonal summaries, convert to GeoDataFrames, and export files.
- [Caching and Settings](../user-guide/caching-config.md): manage local caching, offline mode, and session settings.
- [API Reference](../reference/api.md#wrisgroundwater): all arguments, returned columns, and error types for `wris.groundwater()`.
- [Data Sources](../reference/data-sources.md): India-WRIS portal coverage and known data notes.
