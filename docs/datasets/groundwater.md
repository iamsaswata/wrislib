# Groundwater

<p class="page-lead">
Well water-level observations from India-WRIS across 32 states and union territories and 705 districts, covering the Central Ground Water Board (CGWB) and more than 20 State Ground Water Boards.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Metrics</span>
    <span class="glance-value">Depth to water</span>
    <span class="glance-sub">Positive depths below ground level (m bgl)</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Frequency</span>
    <span class="glance-value">Seasonal and 6&#8209;hourly</span>
    <span class="glance-sub">Manual readings and automatic water level recorders</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Coverage</span>
    <span class="glance-value">32 states · 705 districts</span>
    <span class="glance-sub">25 river basins · 99 sub-basins</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Source</span>
    <span class="glance-value">India-WRIS</span>
    <span class="glance-sub">CGWB and 20+ state boards</span>
  </div>
</div>

## Quickstart

Fetch standardized groundwater observations for a district with `wris.groundwater()`. Each row records the depth to water below ground (`depth_m`), well metadata, and quality status for one station at one timestamp:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

nagpur_gw = wris.groundwater(
    district="Nagpur",
    start="2018-01-01",
    end="2018-09-30",
    mode="manual",
)
cols = [
    "station_code", "station_name", "datetime", "depth_m",
    "mode", "well_type", "well_depth_m", "qc_flag",
]
nagpur_gw[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">219 rows × 22 columns · showing 5 × 8</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>datetime</th>
          <th class="num">depth_m</th>
          <th>mode</th>
          <th>well_type</th>
          <th class="num">well_depth_m</th>
          <th>qc_flag</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>204443079041101</td>
          <td>Singori</td>
          <td>2018-01-10 06:00:00</td>
          <td class="num">4.30</td>
          <td>Manual</td>
          <td>Dug Well</td>
          <td class="num">9.5</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>1</td>
          <td>204443079041101</td>
          <td>Singori</td>
          <td>2018-05-20 06:00:00</td>
          <td class="num">6.50</td>
          <td>Manual</td>
          <td>Dug Well</td>
          <td class="num">9.5</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>2</td>
          <td>204443079041101</td>
          <td>Singori</td>
          <td>2018-08-25 00:00:00</td>
          <td class="num">1.05</td>
          <td>Manual</td>
          <td>Dug Well</td>
          <td class="num">9.5</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>3</td>
          <td>204559079305901</td>
          <td>Bhiwapur</td>
          <td>2018-01-10 06:00:00</td>
          <td class="num">5.50</td>
          <td>Manual</td>
          <td>Dug Well</td>
          <td class="num">16.8</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>4</td>
          <td>204559079305901</td>
          <td>Bhiwapur</td>
          <td>2018-05-20 06:00:00</td>
          <td class="num">9.90</td>
          <td>Manual</td>
          <td>Dug Well</td>
          <td class="num">16.8</td>
          <td><span class="na">None</span></td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

## Depth Conventions

Groundwater levels in `wrislib` follow the standard hydrogeological convention of **metres below ground level** (<span class="unit-pill">m bgl</span>), measured positive downward from the land surface. Larger values in `depth_m` represent a deeper water table, while smaller values indicate shallower water following recharge.

<figure class="diagram-figure">
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 300" role="img" aria-label="Groundwater depth below ground level datum and sign normalization">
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
  <text x="28" y="52" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="var(--ed-text-strong, #0f172a)">0.0 m — Ground level</text>

  <text x="36" y="105" font-family="Inter, sans-serif" font-size="11" fill="var(--ed-muted, #64748b)">Unsaturated zone</text>

  <line x1="24" y1="138" x2="404" y2="138" stroke="var(--ed-water, #0284c7)" stroke-width="2"/>
  <polygon points="48,128 60,128 54,137" fill="var(--ed-water, #0284c7)"/>
  <line x1="46" y1="143" x2="62" y2="143" stroke="var(--ed-water, #0284c7)" stroke-width="1.2"/>
  <line x1="49" y1="147" x2="59" y2="147" stroke="var(--ed-water, #0284c7)" stroke-width="1.2"/>

  <text x="36" y="166" font-family="Inter, sans-serif" font-size="11.5" font-weight="600" fill="var(--ed-water, #0284c7)">Water table</text>
  <text x="36" y="264" font-family="Inter, sans-serif" font-size="11" fill="var(--ed-muted, #64748b)">Screened aquifer</text>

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
  <text x="204" y="96" font-family="JetBrains Mono, monospace" font-size="11.5" font-weight="600" fill="var(--ed-water, #0284c7)">depth_m = +3.90 m bgl</text>
  <text x="204" y="114" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Positive downward from ground</text>

  <line x1="170" y1="248" x2="196" y2="248" stroke="var(--ed-muted, #64748b)" stroke-width="1.2" stroke-dasharray="3 2"/>
  <circle cx="196" cy="248" r="2.5" fill="var(--ed-muted, #64748b)"/>
  <text x="204" y="246" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-text-strong, #0f172a)">well_depth_m = 32.3 m</text>
  <text x="204" y="262" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Total borehole depth</text>

  <text x="428" y="34" font-family="Inter, sans-serif" font-size="10" font-weight="700" letter-spacing="0.08em" fill="var(--ed-muted, #64748b)">SIGN NORMALIZATION (DEFAULT)</text>

  <rect x="428" y="46" width="328" height="86" rx="8" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <rect x="442" y="58" width="58" height="20" rx="10" fill="var(--ed-accent-soft, #eef5fb)"/>
  <text x="471" y="72" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" font-weight="600" fill="var(--ed-accent, #0f4c81)">Manual</text>
  <text x="510" y="72" font-family="JetBrains Mono, monospace" font-size="10.5" fill="var(--ed-muted, #64748b)">HG* · quarterly</text>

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
<figcaption>India-WRIS encodes manual depth readings (<code>HG*</code>) as positive values and CGWB telemetric piezometer readings (<code>GG*</code>, including West Bengal <code>GGD</code> and <code>GGS</code>) as negative values. By default, <code>wrislib</code> converts telemetric readings to positive depths below ground level (m bgl) while preserving negative manual readings as true artesian heads above ground and keeping the upstream sign in <code>raw_value</code>.</figcaption>
</figure>

Two normalization safeguards run automatically on every query:

- **Positive-downward depth (`normalize_sign=True`):** Manual monitoring wells (`HG*`) and state boards report positive depths, whereas telemetric Digital Water Level Recorders (`GG*`, including West Bengal `GGD` and `GGS`, falling back to the `mode` column when codes are absent) report negative depths. `wrislib` converts telemetric readings to positive depths below ground level (m bgl) while preserving negative manual readings as true artesian heads above ground (`NEGATIVE_DEPTH`), keeping the unmodified upstream figure in `raw_value`.
- **Sea-level elevation exclusion (`include_elevation=False`):** Stations reporting hydraulic head above Mean Sea Level (`MSL` or `MS4`) are excluded by default so sea-level elevations never mix into depth-to-water statistics.

## Discovery

[Find a well near your village](../user-guide/discovery.md#find-a-well-near-your-village) by name or coordinates and check its readings.

Browse valid administrative names and river basins offline with `wris.locations()`, or list monitoring wells with `wris.stations()` before requesting time-series data.

=== "States and Districts"

    ```python
    import wrislib as wris

    all_states = wris.locations("groundwater")
    mh_districts = wris.locations("groundwater", state="Maharashtra")
    nagpur_matches = wris.locations("groundwater", "district", search="nagpur")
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
    nearby_wells = wris.stations("groundwater", near=(21.1458, 79.0882, 25.0))
    goa_wells = wris.stations("groundwater", state="Goa", mode="telemetric")
    ```

`wris.locations()` runs offline. Preview of `wris.locations("groundwater").head(5)`:

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">32 rows × 3 columns · showing 5 × 3</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>state</th>
          <th>state_code</th>
          <th class="num">district_count</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>Andaman &amp; Nicobar</td>
          <td>41</td>
          <td class="num">2</td>
        </tr>
        <tr>
          <td>1</td>
          <td>Andhra Pradesh</td>
          <td>01</td>
          <td class="num">20</td>
        </tr>
        <tr>
          <td>2</td>
          <td>Arunachal Pradesh</td>
          <td>02</td>
          <td class="num">8</td>
        </tr>
        <tr>
          <td>3</td>
          <td>Assam</td>
          <td>03</td>
          <td class="num">28</td>
        </tr>
        <tr>
          <td>4</td>
          <td>Bihar</td>
          <td>04</td>
          <td class="num">41</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

Use `wris.locations()` for states, districts, and river basins, and `wris.stations()` to list monitoring wells. If you already have an observations table, extract unique wells with `wris.stations.from_dataframe(df)`. See [Discovery](../user-guide/discovery.md) for full lookup options, or browse wells visually in the [Explorer](../explorer.md).

## Querying Data

`wris.groundwater()` accepts administrative boundaries, river basins, geographic coordinates, or explicit station codes. Pass an explicit `end=` to bound a fixed historical window; omitting `end=` fetches through today (see [Date Inputs](../user-guide/index.md#date-inputs)).

=== "State / District"

    ```python
    import wrislib as wris

    single_district = wris.groundwater(district="Nagpur", start=2023, end=2023)
    multi_district = wris.groundwater(
        state="Maharashtra",
        district=["Nagpur", "Amravati"],
        start="2022-01-01",
        end="2023-12-31",
    )
    whole_state = wris.groundwater(state="Goa", start=2023, end=2023)
    multi_state = wris.groundwater(
        state=["Goa", "Karnataka"],
        start=2023,
        end=2023,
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
    krishna_maharashtra = wris.groundwater(
        basin="Krishna",
        state="Maharashtra",
        start="2024-01-01",
        end="2024-01-15",
    )
    ```

=== "Spatial"

    ```python
    import wrislib as wris

    within_25km = wris.groundwater(
        near=(21.1458, 79.0882, 25.0),
        start="2024-01-01",
        end="2024-01-15",
    )
    within_box = wris.groundwater(
        bbox=(76.0, 11.5, 77.5, 13.0),
        start="2024-01-01",
        end="2024-01-15",
    )
    ```

=== "Station Code"

    ```python
    import wrislib as wris

    nagpur_wells = wris.stations("groundwater", district="Nagpur")
    station_series = wris.groundwater(
        station=nagpur_wells["station_code"].head(2),
        start=2023,
        end=2023,
    )
    ```

`state=`, `district=`, `basin=`, `sub_basin=`, and `station=` accept a single name, a list, or a pandas `Series`, and alternate spellings such as `"Orissa"`, `"Burdwan"`, `"Prayagraj"`, and `"Bengaluru Urban"` resolve automatically.

Watershed (`basin=`, `sub_basin=`) and spatial (`near=`, `bbox=`) filters can be combined with `state=` or `district=` and append `basin` and `sub_basin` (plus `distance_km` for `near=`).

!!! warning "Station-code query rules"
    `station=` cannot be combined with area or spatial filters and ignores `agency=`. Station-code queries fill in location, agency, and well details from the station catalog whenever the station is listed (leaving `tehsil`, `block`, and `village` blank, or all details blank if the station is absent from the catalog).

### How many years does each well cover?

To see how much of a district's record comes from the same wells, start with 20 years of CGWB data for Cuddapah, Andhra Pradesh.

```python
import wrislib as wris

water = wris.groundwater(district="Cuddapah", start=2006, end=2025)
wris.export(water, "cuddapah_2006_2025.csv")
```

Our download showed `Coverage | 19/20 years`. That means at least one well in the district had a recorded depth in 19 of the 20 years. The file contained no readings for 2024. No individual well had readings in more than 18 years.

The following code lists the five wells with readings in the most years.

```python
depths = water.dropna(subset=["depth_m"])
years = depths["datetime"].dt.year
coverage = years.groupby(depths["station_code"]).nunique()
print(coverage.nlargest(5))
```

For each well, a year counts once if it contains at least one recorded depth. Zero is a valid depth. The calculation skips missing depths but includes flagged readings, so [review the flags](#quality-flags) before analysing the data.

In 2023, the file contained readings from 93 wells. In 2025, it contained readings from 11. **No station code appeared in both years.** A difference between the two annual averages could simply reflect which wells were measured.

### What if a year has no readings?

If a year appears to be missing, count the readings for that year and the years on either side. Here's how to check 2024 in Cuddapah.

```python
import wrislib as wris

water = wris.groundwater(
    district="Cuddapah",
    agency="CGWB",
    start=2023,
    end=2025,
)
year = water["datetime"].dt.year
for y in range(2023, 2026):
    print(y, (year == y).sum())

wells = wris.stations.from_dataframe(
    water
)
columns = [
    "station_code", "first_date",
    "last_date", "n_obs",
]
print(wells[columns].head())
```

The code prints the number of rows for each year, then shows the first and last reading dates for five wells.

We found 199 rows for 2023, none for 2024 and 14,791 for 2025. The zero for 2024 tells us only that the download returned no records. The wells may still have been measured. The 2023 readings were manual. In 2025, automatic water level recorders reported much more frequently.

If you see **results may be incomplete**, India-WRIS returned no readings for at least part of your request. Repeat the request after an hour, or [download fresh data](../user-guide/caching-config.md#local-cache) now with `cache=False`.

If you see `LocationNotFoundError`, check the district spelling. If several districts share the name, add `state=` to resolve `AmbiguousLocationError`. For `DataNotAvailableError`, check the area, agency and measurement method in your request.

### Modes and Agencies

Manual measurements (`mode="manual"`) are usually taken four times a year. Digital water level recorders typically transmit readings every six hours (`mode="telemetric"`).

| Parameter | Default | Accepted Values | Behavior |
| --- | --- | --- | --- |
| `agency` | `"CGWB"` | Single name, list of names, or `"all"` | For district and state queries, `"all"` requests the agencies India-WRIS lists for each district |
| `mode` | `"all"` | `"all"`, `"manual"`, `"telemetric"` | Filters quarterly manual observations, 6-hourly DWLR telemetry, or both |
| `normalize_sign` | `True` | `True`, `False` | Converts telemetric (`GG*`) readings to positive depths below ground level (m bgl) while preserving negative manual (`HG*`) artesian heads; `False` retains raw upstream signs |
| `include_elevation` | `False` | `False`, `True` | Excludes Mean Sea Level (`MSL`/`MS4`) gauges by default; `True` retains them with `depth_m = NaN` |

If India-WRIS returns an empty agency list, wrislib warns you and checks CGWB. You can still request a state agency by name, as in the Nagpur example below. For offline district and state searches, specify the agencies you downloaded previously.

```python
import wrislib as wris

goa_all = wris.groundwater(state="Goa", start=2023, end=2023, agency="all")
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

!!! tip "Comparing wells"
    If you average all the readings together, wells with more frequent measurements carry more weight. To compare wells, use the same season and year for each one. [Seasonal summaries](#seasonal-summary) show the average and number of readings for each well.

## Working with Results

Filter on `qc_flag` first, then summarize, resample, or export observations using the built-in hydrological transforms.

### Seasonal Summary

`wris.seasonal_summary()` aggregates observations into the four India Meteorological Department (IMD) hydrological seasons (`winter`, `pre_monsoon`, `monsoon`, `post_monsoon`) per station. Setting `pivot=True` arranges observed seasons as chronologically ordered columns—ideal for measuring pre-monsoon depletion and monsoon recharge across a monitoring network.

<div class="io-pair" markdown="1">

```python
import wrislib as wris

nagpur_2018 = wris.groundwater(
    district="Nagpur",
    start="2018-01-01",
    end="2018-09-30",
    mode="manual",
)
unflagged = nagpur_2018[nagpur_2018["qc_flag"].isna()]
seasonal_table = wris.seasonal_summary(unflagged, pivot=True)
cols = [
    "station_code", "station_name", "district",
    "2018_winter", "2018_pre_monsoon", "2018_monsoon",
]
seasonal_table[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">74 rows × 11 columns · showing 5 × 6</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>district</th>
          <th class="num">2018_winter</th>
          <th class="num">2018_pre_monsoon</th>
          <th class="num">2018_monsoon</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>204443079041101</td>
          <td>Singori</td>
          <td>Nagpur</td>
          <td class="num">4.3</td>
          <td class="num">6.5</td>
          <td class="num">1.05</td>
        </tr>
        <tr>
          <td>1</td>
          <td>204559079305901</td>
          <td>Bhiwapur</td>
          <td>Nagpur</td>
          <td class="num">5.5</td>
          <td class="num">9.9</td>
          <td class="num">1.20</td>
        </tr>
        <tr>
          <td>2</td>
          <td>204630079004501</td>
          <td>Bela_Pz</td>
          <td>Nagpur</td>
          <td class="num">4.3</td>
          <td class="num">7.5</td>
          <td class="num">1.80</td>
        </tr>
        <tr>
          <td>3</td>
          <td>204810079254301</td>
          <td>Nawegaon (Deshmukh)</td>
          <td>Nagpur</td>
          <td class="num">7.8</td>
          <td class="num">11.1</td>
          <td class="num">2.15</td>
        </tr>
        <tr>
          <td>4</td>
          <td>204959079155601</td>
          <td>Pipaldol</td>
          <td>Nagpur</td>
          <td class="num">3.0</td>
          <td class="num">5.5</td>
          <td class="num">1.40</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

### Well Hydrograph

Because `depth_m` increases downward, groundwater hydrographs invert the y-axis (`ax.invert_yaxis()`) so the ground surface sits at the top and a falling water table drops downward. Telemetric stations suit continuous daily resampling with `wris.to_wide(..., freq="D")`, while quarterly manual wells are plotted as discrete seasonal points.

=== "Telemetric"

    <div class="io-pair">

    ```python
    import matplotlib.pyplot as plt
    import wrislib as wris

    wells = wris.stations(
        "groundwater", basin="Godavari", mode="telemetric",
    )
    well = wris.groundwater(
        station="CGWBNG0558",
        start="2024-01-01",
        end="2024-05-08",
    )
    unflagged = well[well["qc_flag"].isna()]
    daily = wris.to_wide(unflagged, freq="D")

    fig, ax = plt.subplots(figsize=(7.6, 3.4))
    ax.plot(
        unflagged["datetime"], unflagged["depth_m"],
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
    unflagged = nagpur[nagpur["qc_flag"].isna()]
    wells = ["Singori", "Bhiwapur", "Bela_Pz"]
    subset = unflagged[unflagged["station_name"].isin(wells)]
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

### GIS and Export

Subset downloaded observations spatially with `wris.filter_spatial()`, collapse to unique wells with `wris.stations.from_dataframe()`, and convert directly to a `GeoDataFrame` in `EPSG:4326`:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

nagpur_gw = wris.groundwater(
    district="Nagpur",
    start="2018-01-01",
    end="2018-09-30",
    mode="manual",
)
unflagged = nagpur_gw[nagpur_gw["qc_flag"].isna()]
nearby = wris.filter_spatial(
    unflagged,
    near=(21.1458, 79.0882, 25.0),
)
stations = wris.stations.from_dataframe(nearby)
gdf = wris.to_geodataframe(stations)
cols = [
    "station_code", "station_name", "well_type",
    "well_depth_m", "geometry",
]
gdf[cols].head(4)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">GeoDataFrame</span>
    <span class="io-output-shape">27 rows × 20 columns · showing 4 × 5 · EPSG:4326</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>well_type</th>
          <th class="num">well_depth_m</th>
          <th>geometry</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>205930079020001</td>
          <td>Gumgaon</td>
          <td>Dug Well</td>
          <td class="num">10.43</td>
          <td>POINT (79.0333 20.9917)</td>
        </tr>
        <tr>
          <td>1</td>
          <td>205940078553001</td>
          <td>Amgaon</td>
          <td>Dug Well</td>
          <td class="num">8.10</td>
          <td>POINT (78.925 20.9944)</td>
        </tr>
        <tr>
          <td>2</td>
          <td>210112079025501</td>
          <td>Rui_Gavsi Manapur</td>
          <td>Dug Well</td>
          <td class="num">20.00</td>
          <td>POINT (79.0486 21.02)</td>
        </tr>
        <tr>
          <td>3</td>
          <td>210200079100001</td>
          <td>Panchgaon</td>
          <td>Dug Well</td>
          <td class="num">9.00</td>
          <td>POINT (79.1667 21.0333)</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

When you save a Parquet file with `out=`, wrislib writes it in batches. You still need enough memory for the full table that Python returns. Use `wris.export()` to save a copy in another format.

```python
import wrislib as wris

nagpur_gw = wris.groundwater(
    district="Nagpur", start=2020, end=2024,
    out="outputs/nagpur_gw.parquet",
)
wris.export(nagpur_gw, "outputs/nagpur_gw.geojson")
```

## Output Columns

`wris.groundwater()` returns a 22-column `pandas.DataFrame` sorted by `station_code` and `datetime`. Most workflows rely on eight core columns:

| Column | Type | Unit | Description |
| --- | --- | --- | --- |
| `station_code` | `str` | — | Unique India-WRIS well identifier |
| `station_name` | `str` | — | Monitoring station or village name |
| `datetime` | `datetime64[ns]` | <span class="unit-pill">IST</span> | Observation time (IST, no timezone offset) |
| `depth_m` | `float64` | <span class="unit-pill">m bgl</span> | Standardized depth to water level below ground |
| `mode` | `str` | — | `"Manual"` (quarterly) or `"Telemetric"` (6-hourly DWLR) |
| `well_depth_m` | `float64` | <span class="unit-pill">m</span> | Total constructed well or borehole depth (values `<= 0` converted to `NaN`) |
| `aquifer_type` | `str` | — | Aquifer classification (e.g., `Unconfined`, `Semi-Confined`, `Confined`) |
| `qc_flag` | <code>str &#124; None</code> | — | `None` (unflagged) or comma-separated [Quality Flags](#quality-flags) |

??? info "Full Output Schema (22 columns + spatial extensions)"

    <p class="schema-group-title">Identifiers and Time</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `station_code` | `str` | Unique India-WRIS well identifier |
    | `station_name` | `str` | Monitoring station or village name |
    | `datetime` | `datetime64[ns]` | Observation timestamp in IST (no timezone offset) |

    <p class="schema-group-title">Measurements and Mode</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `depth_m` | `float64` | Depth to water level in <span class="unit-pill">m bgl</span> (`NaN` for missing-data placeholders and elevation gauges) |
    | `raw_value` | `float64` | Unmodified numeric value returned by India-WRIS |
    | `unit` | `str` | Unit string reported upstream (typically `m`) |
    | `mode` | `str` | Acquisition mode: `"Manual"` or `"Telemetric"` |
    | `datatype_code` | `str` | Upstream code (`GG*` such as `GGZ` and West Bengal `GGD`/`GGS`, `HG*` such as `HGZ`, `MSL`, `MS4`) |
    | `description` | `str` | Upstream datatype description |
    | `qc_flag` | <code>str &#124; None</code> | `None` (unflagged) or comma-separated diagnostic codes |

    <p class="schema-group-title">Location and Well Metadata</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `state` | `str` | State or union territory name |
    | `district` | `str` | District name |
    | `tehsil` | `str` | Tehsil or taluka (`None` when upstream placeholder is blank) |
    | `block` | `str` | Administrative block |
    | `village` | `str` | Village name |
    | `latitude` | `float64` | Latitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `longitude` | `float64` | Longitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `well_type` | `str` | Structure type (`Dug Well`, `Piezometer`, `Bore Well`, etc.) |
    | `well_depth_m` | `float64` | Total constructed well depth in <span class="unit-pill">m</span> (values `<= 0` converted to `NaN`) |
    | `aquifer_type` | `str` | Aquifer classification (`Unconfined`, `Semi-Confined`, `Confined`) |

    <p class="schema-group-title">Source and Spatial Extensions</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `agency` | `str` | Reporting agency (e.g., `CGWB`, `Maharashtra GW`) |
    | `station_status` | `str` | Operational status (`Active`, `Closed`, etc.) |
    | `basin` | `str` | Attached on `basin=`, `sub_basin=`, `near=`, or `bbox=` queries |
    | `sub_basin` | `str` | Attached on `basin=`, `sub_basin=`, `near=`, or `bbox=` queries |
    | `distance_km` | `float64` | Great-circle distance in <span class="unit-pill">km</span> attached on `near=` queries |

## Under the Hood

??? note "Upstream Datatype Codes and Elevation Records"

    India-WRIS mixes several groundwater datatype codes across manual and telemetric networks:

    - `HG*` (e.g. `HGZ`) — manual depth to water level (reported positive upstream; negative values indicate artesian head above ground).
    - `GG*` (e.g. `GGZ`, plus West Bengal `GGD` and `GGS`) — telemetric DWLR depth to water level (reported negative by CGWB, positive by some state agencies; when `datatype_code` is absent, `wrislib` falls back to the `mode` column).
    - `MSL` / `MS4` — manual and telemetric water-level elevation above Mean Sea Level (also identified when `description` contains `"AMSL"`).

    When `normalize_sign=True`, `wrislib` converts telemetric (`GG*`) depth rows to positive depths below ground level (m bgl) via `abs(raw_value)` while preserving negative manual (`HG*`) readings as true artesian heads above ground (`qc_flag="NEGATIVE_DEPTH"`), and sets `depth_m` to `NaN` for elevation rows (`MSL`, `MS4`). Pass `normalize_sign=False` to preserve raw upstream signs on telemetric rows as well, or `include_elevation=True` to keep `MSL`/`MS4` records (`depth_m = NaN`, original elevation in `raw_value`):

    ```python
    import wrislib as wris

    raw_signs = wris.groundwater(
        district="Nagpur", start=2023, end=2023, normalize_sign=False,
    )
    with_elevation = wris.groundwater(
        district="Nagpur", start=2023, end=2023, include_elevation=True,
    )
    ```

??? note "Station Catalog Routing and Spatial Queries"

    India-WRIS groundwater endpoints are organized by state and district rather than river basin or coordinates. All `wris.stations("groundwater", ...)` calls, `station=` metadata lookups, and `basin=`, `sub_basin=`, `near=`, or `bbox=` queries use the hosted unified station catalog (`station_catalog.parquet`, covering 55,415 groundwater wells). For spatial and watershed queries, `wrislib` fetches only the districts containing matched wells, clips observations strictly to the matched station codes, and attaches `basin`, `sub_basin`, and (for `near=`) `distance_km`.

    The station catalog is downloaded on demand to `<cache_dir>/catalog/station_catalog.parquet` with a 7-day (`168 h`) cache TTL and works with `offline=True` once cached. Point to a custom catalog URL or local Parquet file with `catalog_url=`, `wris.configure(catalog_url=...)`, or the `WRIS_CATALOG_URL` environment variable.

??? note "Caching, Chunking, and Query Metadata"

    The local cache keeps manual and automatic readings, water levels measured relative to sea level, and the original values in `raw_value`. While the cache is current, you can change `mode`, `include_elevation` or `normalize_sign` without downloading the data again.

    - wrislib divides the requested dates by calendar year. For dates up to 62 days apart within a year, it normally saves monthly files unless it already has the yearly file. For longer periods it saves yearly files. [Learn when wrislib checks for new data](../user-guide/caching-config.md#local-cache).
    - **Placeholder cleanup:** Blank text placeholders (`""`, `"-"`, `"NA"`, `"N/A"`, `"null"`, `"none"`, `"Not Available"`) in `tehsil`, `block`, `village`, `well_type`, and `aquifer_type` are normalized to `None` before caching, and non-positive `well_depth_m` values (`<= 0`) are converted to `NaN`.
    - **Query details (`df.attrs`):** Every returned DataFrame carries `dataset`, `source`, `start`, `end`, `chunks_total`, `chunks_cached`, and `chunks_fetched`, plus `catalog_stations_matched` on catalog-routed queries.

## Quality Flags

!!! note "Why is the depth blank when the raw value is a number?"
    India-WRIS sometimes uses a number such as `-999.999` to indicate a missing reading. The same code can appear as `-999.9990234375` because of how computers store decimals. In either case, wrislib leaves `depth_m` blank, sets `qc_flag` to `SENTINEL_VALUE` and keeps the original number in `raw_value`.

    If you see depths near 1,000 m in an earlier export, run the query again and check `qc_flag`. You can reuse your cache. Export the corrected result to update your saved data.

A reading can have several flags. For example, `EXCEEDS_WELL_DEPTH,FLATLINE` means two checks flagged the same reading. You can inspect the original value in `raw_value`.

Missing-data placeholders become `NaN` in `depth_m` (preserving `raw_value`), `(0.0, 0.0)` coordinates become `NaN` in `latitude`/`longitude`, and blank text placeholders are cleaned to `None`.

| Flag | Condition | Value Handling |
| --- | --- | --- |
| <span class="na">None</span> | Unflagged — no structural rule triggered (not a guarantee of field accuracy) | Preserved |
| <span class="flag-pill flag-warn">NON_DEPTH_DATATYPE</span> | Sea-level elevation (`MSL`, `MS4`, or `"AMSL"` in description), not depth below ground | `depth_m = NaN` (`raw_value` kept); excluded by default |
| <span class="flag-pill flag-err">SENTINEL_VALUE</span> | Missing-data placeholder (`-99.9`, `-99.99`, `-999`, `-999.999`, `-9999`, `999`, `9999`) | `depth_m = NaN` (`raw_value` kept) |
| <span class="flag-pill flag-warn">MISSING_VALUE</span> | Missing or unreadable reading | Preserved as `NaN` |
| <span class="flag-pill flag-warn">INVALID_COORDS</span> | Coordinates are `(0, 0)`, outside India (`6–38°N`, `68–98°E`), or outside the reported state's bounding box | `(0, 0)` set to `NaN`; `depth_m` preserved |
| <span class="flag-pill flag-warn">NEGATIVE_DEPTH</span> | `depth_m < 0` (manual artesian readings even with `normalize_sign=True`, or telemetric readings when `normalize_sign=False`) | Flag only |
| <span class="flag-pill flag-warn">EXCEEDS_WELL_DEPTH</span> | The absolute value of the depth to water exceeds the recorded well depth by more than 0.5 m. Rounding the limit to single precision does not by itself trigger the flag. | Flag only |
| <span class="flag-pill flag-err">EXTREME_DEPTH</span> | `abs(depth_m) > 500 m` | Flag only |
| <span class="flag-pill flag-warn">FLATLINE</span> | 28 or more consecutive identical telemetric readings (~7 days at 6-hourly) | Flag only |

!!! tip "Keep `INVALID_COORDS` rows for non-spatial statistics"
    Rows flagged solely with `INVALID_COORDS` still carry valid `depth_m` observations. Keep them when computing district-level time-series statistics, and exclude them only when mapping or running coordinate-based spatial filters.

Filter explicitly before computing statistics, or inspect flagged rows to audit well-depth anomalies and stuck sensors:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

nagpur_gw = wris.groundwater(
    district="Nagpur",
    start="2018-01-01",
    end="2018-09-30",
    mode="manual",
)
unflagged = nagpur_gw[nagpur_gw["qc_flag"].isna()]
flagged = nagpur_gw[nagpur_gw["qc_flag"].notna()]
cols = [
    "station_code", "station_name", "datetime", "depth_m",
    "well_depth_m", "well_type", "qc_flag",
]
flagged[cols]
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">2 rows × 22 columns · showing 2 × 7</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>datetime</th>
          <th class="num">depth_m</th>
          <th class="num">well_depth_m</th>
          <th>well_type</th>
          <th>qc_flag</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>60</td>
          <td>210142079181801</td>
          <td>Mangli1</td>
          <td>2018-05-20 06:00:00</td>
          <td class="num">13.1</td>
          <td class="num">11.95</td>
          <td>Dug Well</td>
          <td><span class="flag-pill flag-warn">EXCEEDS_WELL_DEPTH</span></td>
        </tr>
        <tr>
          <td>170</td>
          <td>211807078450502</td>
          <td>Ramgiri</td>
          <td>2018-05-20 06:00:00</td>
          <td class="num">11.9</td>
          <td class="num">11.00</td>
          <td>Dug Well</td>
          <td><span class="flag-pill flag-warn">EXCEEDS_WELL_DEPTH</span></td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

!!! note "Placeholder well depths on state piezometers"
    Several state groundwater boards store `well_depth_m = 1.0` m as a metadata placeholder on deeper piezometers, triggering `EXCEEDS_WELL_DEPTH` on otherwise valid readings. Inspect `well_depth_m` before discarding flagged rows.

## See Also

- [Discovery](../user-guide/discovery.md) — browse states, districts, basins, monitoring wells, and apply spatial filters.
- [Transforms](../user-guide/transforms-export.md) — reshape into wide matrices, compute IMD seasonal summaries, convert to GeoDataFrames, and export files.
- [Configuration](../user-guide/caching-config.md) — local cache management, offline mode, and session settings.
- [API Reference](../reference/api.md#wrisgroundwater) — complete parameter signature, return types, and exceptions for `wris.groundwater()`.
- [Data Sources](../reference/data-sources.md) — upstream India-WRIS portal coverage, station catalog architecture, and known quirks.
