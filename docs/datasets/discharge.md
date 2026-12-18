# River Discharge

<p class="page-lead">
Daily and sub-hourly streamflow observations from river gauging stations across India via the National Water Data Portal (NWDP) and India-WRIS, combining Central Water Commission (CWC) and state water-resources networks.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Metrics</span>
    <span class="glance-value">Streamflow (Q)</span>
    <span class="glance-sub">Cubic metres per second (m³/s)</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Frequency</span>
    <span class="glance-value">Daily and sub&#8209;hourly</span>
    <span class="glance-sub">Manual gauges and automated telemetry</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Coverage</span>
    <span class="glance-value">Public river gauges</span>
    <span class="glance-sub">Peninsular, coastal, and open state networks</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Source</span>
    <span class="glance-value">NWDP and India-WRIS</span>
    <span class="glance-sub">CWC and state water-resources agencies</span>
  </div>
</div>

## Quickstart

Fetch river discharge observations along a river with `wris.discharge()`. Results include all reporting agencies and modes by default, sorted by station and timestamp:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

brahmani = wris.discharge(
    river="Brahmani",
    start="2023-07-01",
    end="2023-07-31",
)
cols = [
    "station_code", "station_name", "river",
    "datetime", "discharge_cumecs", "mode",
]
brahmani[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">155 rows × 12 columns · showing 5 × 6</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>river</th>
          <th>datetime</th>
          <th class="num">discharge_cumecs</th>
          <th>mode</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>018-ERDBWN</td>
          <td>Altuma</td>
          <td>Brahmani</td>
          <td>2023-07-01 08:00:00</td>
          <td class="num">7.00</td>
          <td>Manual</td>
        </tr>
        <tr>
          <td>1</td>
          <td>018-ERDBWN</td>
          <td>Altuma</td>
          <td>Brahmani</td>
          <td>2023-07-02 08:00:00</td>
          <td class="num">5.05</td>
          <td>Manual</td>
        </tr>
        <tr>
          <td>2</td>
          <td>018-ERDBWN</td>
          <td>Altuma</td>
          <td>Brahmani</td>
          <td>2023-07-03 08:00:00</td>
          <td class="num">5.05</td>
          <td>Manual</td>
        </tr>
        <tr>
          <td>3</td>
          <td>018-ERDBWN</td>
          <td>Altuma</td>
          <td>Brahmani</td>
          <td>2023-07-04 08:00:00</td>
          <td class="num">17.50</td>
          <td>Manual</td>
        </tr>
        <tr>
          <td>4</td>
          <td>018-ERDBWN</td>
          <td>Altuma</td>
          <td>Brahmani</td>
          <td>2023-07-05 08:00:00</td>
          <td class="num">8.00</td>
          <td>Manual</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

## Units and Observation Modes

`discharge_cumecs` reports volumetric river flow in cubic metres per second (<span class="unit-pill">m³/s</span>). Most stations report directly in `m3/sec`; where a state or historical series reports in cubic feet per second (`cusec`), `wrislib` converts it to `m³/s` while keeping the original figure and unit label in `raw_value` and `raw_unit`.

<figure class="diagram-figure">
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 300" role="img" aria-label="River gauging cross section, unit conversion from cusec to cubic metres per second, and manual versus telemetric observation modes">
  <defs>
    <marker id="dis-arrow-right" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
      <path d="M 1 1 L 9 5 L 1 9 Z" fill="var(--ed-muted, #64748b)"/>
    </marker>
    <marker id="dis-flow-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
      <path d="M 1 1 L 9 5 L 1 9 Z" fill="var(--ed-water, #0284c7)"/>
    </marker>
  </defs>

  <text x="24" y="34" font-family="Inter, sans-serif" font-size="10" font-weight="700" letter-spacing="0.08em" fill="var(--ed-muted, #64748b)">RIVER GAUGING CROSS SECTION</text>
  <rect x="24" y="46" width="380" height="232" rx="8" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>

  <path d="M 24 132 L 76 132 L 138 228 L 286 228 L 348 132 L 404 132 L 404 278 L 24 278 Z" fill="var(--ed-earth-bg, #f5f1ea)"/>
  <path d="M 98 166 L 326 166 L 286 228 L 138 228 Z" fill="var(--ed-water-soft, #e0f2fe)"/>
  <path d="M 24 132 L 76 132 L 138 228 L 286 228 L 348 132 L 404 132" fill="none" stroke="var(--ed-text-strong, #0f172a)" stroke-width="2"/>
  <line x1="98" y1="166" x2="326" y2="166" stroke="var(--ed-water, #0284c7)" stroke-width="2"/>

  <line x1="154" y1="190" x2="212" y2="190" stroke="var(--ed-water, #0284c7)" stroke-width="1.6" marker-end="url(#dis-flow-arrow)"/>
  <line x1="176" y1="208" x2="236" y2="208" stroke="var(--ed-water, #0284c7)" stroke-width="1.6" marker-end="url(#dis-flow-arrow)"/>

  <text x="214" y="154" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="11.5" font-weight="600" fill="var(--ed-water, #0284c7)">Q = A × v (m³/s)</text>
  <text x="214" y="252" text-anchor="middle" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">River bed and wetted cross-section area (A)</text>

  <rect x="64" y="96" width="8" height="70" rx="1" fill="var(--ed-surface, #ffffff)" stroke="var(--ed-accent, #0f4c81)" stroke-width="1.4"/>
  <line x1="64" y1="112" x2="72" y2="112" stroke="var(--ed-accent, #0f4c81)" stroke-width="1.1"/>
  <line x1="64" y1="126" x2="72" y2="126" stroke="var(--ed-accent, #0f4c81)" stroke-width="1.1"/>
  <line x1="64" y1="140" x2="72" y2="140" stroke="var(--ed-accent, #0f4c81)" stroke-width="1.1"/>
  <line x1="64" y1="154" x2="72" y2="154" stroke="var(--ed-accent, #0f4c81)" stroke-width="1.1"/>
  <text x="38" y="88" font-family="Inter, sans-serif" font-size="10.5" font-weight="600" fill="var(--ed-accent, #0f4c81)">Staff gauge</text>

  <line x1="354" y1="90" x2="354" y2="132" stroke="var(--ed-dam-stroke, #64748b)" stroke-width="2"/>
  <rect x="342" y="80" width="24" height="14" rx="3" fill="var(--ed-dam-fill, #e2e8f0)" stroke="var(--ed-dam-stroke, #64748b)" stroke-width="1.2"/>
  <line x1="342" y1="87" x2="314" y2="87" stroke="var(--ed-dam-stroke, #64748b)" stroke-width="1.6"/>
  <line x1="314" y1="91" x2="314" y2="162" stroke="var(--ed-water, #0284c7)" stroke-width="1.2" stroke-dasharray="3 3"/>
  <text x="292" y="76" font-family="Inter, sans-serif" font-size="10.5" font-weight="600" fill="var(--ed-water, #0284c7)">Telemetric sensor</text>

  <text x="428" y="34" font-family="Inter, sans-serif" font-size="10" font-weight="700" letter-spacing="0.08em" fill="var(--ed-muted, #64748b)">STANDARDIZATION (discharge_cumecs)</text>

  <rect x="428" y="46" width="328" height="94" rx="8" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <rect x="442" y="58" width="96" height="20" rx="10" fill="var(--ed-accent-soft, #eef5fb)"/>
  <text x="490" y="72" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" font-weight="600" fill="var(--ed-accent, #0f4c81)">Unit Conversion</text>
  <text x="548" y="72" font-family="JetBrains Mono, monospace" font-size="10" fill="var(--ed-muted, #64748b)">× 0.028317</text>

  <rect x="442" y="86" width="114" height="28" rx="5" fill="var(--ed-surface, #ffffff)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <text x="499" y="104" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10.8" fill="var(--ed-text, #1e293b)">1,000 cusec</text>
  <line x1="564" y1="100" x2="588" y2="100" stroke="var(--ed-muted, #64748b)" stroke-width="1.5" marker-end="url(#dis-arrow-right)"/>
  <rect x="596" y="86" width="146" height="28" rx="5" fill="var(--ed-accent-soft, #eef5fb)" stroke="var(--ed-accent-mid, #1d6fa5)" stroke-width="1"/>
  <text x="669" y="104" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10.8" font-weight="600" fill="var(--ed-accent, #0f4c81)">28.32 m³/s</text>
  <text x="444" y="130" font-family="JetBrains Mono, monospace" font-size="9.6" fill="var(--ed-muted, #64748b)">raw_value and raw_unit preserved alongside</text>

  <rect x="428" y="150" width="328" height="90" rx="8" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <rect x="442" y="162" width="58" height="20" rx="10" fill="var(--ed-accent-soft, #eef5fb)"/>
  <text x="471" y="176" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" font-weight="600" fill="var(--ed-accent, #0f4c81)">Manual</text>
  <text x="510" y="176" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-text, #1e293b)">Daily gauge readings (typically 08:00 IST)</text>

  <rect x="442" y="194" width="74" height="20" rx="10" fill="var(--ed-water-soft, #e0f2fe)"/>
  <text x="479" y="208" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" font-weight="600" fill="var(--ed-water, #0284c7)">Telemetric</text>
  <text x="526" y="208" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-text, #1e293b)">15-min to hourly automated sensors</text>
  <text x="444" y="230" font-family="JetBrains Mono, monospace" font-size="9.6" fill="var(--ed-muted, #64748b)">Exact IST timestamps kept for both modes</text>

  <rect x="428" y="250" width="328" height="28" rx="6" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="4 3"/>
  <text x="592" y="268" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" fill="var(--ed-muted, #64748b)">Portal sentinels (-999, -9999, etc.) become NaN</text>
</svg>
<figcaption><code>wris.discharge()</code> standardizes streamflow to cubic metres per second in <code>discharge_cumecs</code>, converting <code>cusec</code> readings while retaining <code>raw_value</code> and <code>raw_unit</code>, and preserves exact IST timestamps across both daily manual gauges and sub-hourly telemetric sensors.</figcaption>
</figure>

### Public Network Coverage

`wris.discharge()` serves openly published natural-river gauging stations—primarily from the National Water Data Portal (NWDP), which is accessible worldwide without a proxy, alongside standard India-WRIS endpoints (which respect `proxy=` or `WRIS_PROXY` when contacted).

Peninsular and coastal river basins have full public CWC coverage. In Himalayan and transboundary basins (Ganga, Brahmaputra, Indus, and Barak), `wris.discharge()` covers openly published state-agency and telemetric stations; classified CWC manual gauges in those transboundary basins are not publicly distributed.

## Discovery

Browse monitored rivers, states, districts, basins, reporting agencies, and gauging stations before downloading time series.

=== "Rivers"

    ```python
    import wrislib as wris

    all_rivers = wris.locations("discharge", level="river")
    mahanadi_rivers = wris.locations(
        "discharge", level="river", basin="Mahanadi",
    )
    brahmani_matches = wris.locations(
        "discharge", level="river", search="brahmani",
    )
    ```

=== "States and Basins"

    ```python
    import wrislib as wris

    all_states = wris.locations("discharge")
    od_districts = wris.locations("discharge", state="Odisha")
    all_basins = wris.locations("discharge", level="basin")
    god_subs = wris.locations(
        "discharge", level="sub_basin", basin="Godavari",
    )
    ```

=== "Stations"

    ```python
    import wrislib as wris

    brahmani_gauges = wris.stations("discharge", river="Brahmani")
    godavari_gauges = wris.stations("discharge", basin="Godavari")
    nearby_gauges = wris.stations(
        "discharge", near=(20.88, 86.01, 100.0),
    )
    tele_gauges = wris.stations("discharge", mode="telemetric")
    ```

=== "Agencies"

    ```python
    import wrislib as wris

    all_agencies = wris.agencies("discharge")
    mh_agencies = wris.agencies("discharge", state="Maharashtra")
    ```

Preview of `wris.locations("discharge", level="river").sort_values("station_count", ascending=False).head(5)`:

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">191 rows × 3 columns · showing 5 × 3</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>river</th>
          <th>basin</th>
          <th class="num">station_count</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>89</td>
          <td>Godavari</td>
          <td>Godavari</td>
          <td class="num">153</td>
        </tr>
        <tr>
          <td>98</td>
          <td>Krishna</td>
          <td>Krishna</td>
          <td class="num">89</td>
        </tr>
        <tr>
          <td>111</td>
          <td>Narmada</td>
          <td>Narmada</td>
          <td class="num">67</td>
        </tr>
        <tr>
          <td>8</td>
          <td>Cauvery</td>
          <td>Cauvery</td>
          <td class="num">62</td>
        </tr>
        <tr>
          <td>106</td>
          <td>Mahanadi</td>
          <td>Mahanadi</td>
          <td class="num">56</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

`wris.stations("discharge", ...)` returns station metadata (`station_code`, `station_name`, `agency`, `state`, `district`, `basin`, `sub_basin`, `river`, `latitude`, `longitude`, `mode`, `source`). See [Discovery](../user-guide/discovery.md) for lookup options, or browse stations in the [Explorer](../explorer.md).

## Querying Data

`wris.discharge()` accepts river names, basins, administrative boundaries, geographic coordinates, custom polygons, or station codes. Omit `end=` to fetch up to today (see [Date Inputs](../user-guide/index.md#date-inputs)).

=== "River"

    ```python
    import wrislib as wris

    brahmani = wris.discharge(
        river="Brahmani",
        start="2023-07-01",
        end="2023-07-15",
    )
    two_rivers = wris.discharge(
        river=["Brahmani", "Baitarani"],
        start="2023-07-01",
        end="2023-07-15",
    )
    ```

=== "Basin"

    ```python
    import wrislib as wris

    brahmani_sub = wris.discharge(
        sub_basin="Brahmani",
        start="2023-07-01",
        end="2023-07-15",
    )
    jharkhand_part = wris.discharge(
        basin="Brahmani and Baitarni",
        state="Jharkhand",
        start="2023-07-01",
        end="2023-07-15",
    )
    ```

=== "State and District"

    ```python
    import wrislib as wris

    jajpur = wris.discharge(
        district="Jajpur",
        start="2023-07-01",
        end="2023-07-15",
    )
    multi_district = wris.discharge(
        state="Odisha",
        district=["Jajpur", "Dhenkanal"],
        start="2023-07-01",
        end="2023-07-15",
    )
    ```

=== "Spatial"

    ```python
    import wrislib as wris

    within_100km = wris.discharge(
        near=(20.88, 86.01, 100.0),
        start="2023-07-01",
        end="2023-07-15",
    )
    within_box = wris.discharge(
        bbox=(84.5, 20.5, 86.2, 22.4),
        start="2023-07-01",
        end="2023-07-15",
    )
    ```

=== "Custom Polygon"

    ```python
    import wrislib as wris

    catchment_gauges = wris.stations(
        "discharge",
        geometry="watershed.geojson",
    )
    catchment_flow = wris.discharge(
        geometry="watershed.geojson",
        start="2023-07-01",
        end="2023-07-15",
    )
    ```

=== "Station Code"

    ```python
    import wrislib as wris

    jenapur = wris.discharge(
        station="023-ERDBWN",
        start="2023-07-01",
        end="2023-07-15",
    )
    gauges = wris.stations("discharge", river="Brahmani")
    from_table = wris.discharge(
        station=gauges.head(3),
        start="2023-07-01",
        end="2023-07-15",
    )
    ```

`river=`, `state=`, `district=`, `basin=`, `sub_basin=`, and `station=` accept a single value, a list, or a pandas `Series`, and `station=` also accepts a station `DataFrame` (reading its `station_code` column), such as output from `wris.stations("discharge", ...)`. Pass `near=(lat, lon, radius_km)` for a circular radius in kilometres, or `bbox=(min_lon, min_lat, max_lon, max_lat)` for a WGS84 bounding box. `geometry=` accepts a `.geojson`, `.shp`, or `.gpkg` file path, a `GeoDataFrame`, a `GeoSeries`, or a Shapely polygon, reprojecting to WGS84 as needed.

Common alternate spellings such as `"Orissa"` and `"Kaveri"` resolve to their current names. Ambiguous or split names such as `"Aurangabad"` or `"Bilaspur"` raise `AmbiguousLocationError`, requiring `state=`. Unknown river, state, district, or basin names raise `LocationNotFoundError`, and queries with no matching stations or observations raise `DataNotAvailableError`.

### Modes and Agencies

Public discharge records span two observation modes across CWC and state water-resources agencies: daily manual gauges (`mode="manual"`) and automated sub-hourly telemetric sensors (`mode="telemetric"`).

| Parameter | Default | Accepted Values | Behavior |
| --- | --- | --- | --- |
| `agency` | `None` | `None`, agency name, or list of names | Default returns all reporting agencies; pass `"CWC"` or a state agency name to filter (list names with `wris.agencies("discharge")`) |
| `mode` | `"all"` | `"all"`, `"manual"`, `"telemetric"` | Filters daily manual observations, sub-hourly telemetric observations, or both |

```python
import wrislib as wris

cwc_only = wris.discharge(
    river="Brahmani",
    start="2023-07-01",
    end="2023-07-15",
    agency="CWC",
)
manual_only = wris.discharge(
    river="Brahmani",
    start="2023-07-01",
    end="2023-07-15",
    mode="manual",
)
tele_only = wris.discharge(
    station="017-HGDDDN",
    start="2023-09-05",
    end="2023-09-15",
    mode="telemetric",
)
```

Under default `mode="all"`, 15-minute telemetric gauges generate up to ~35,000 rows per station per year compared to 365 daily manual observations. Filter to a single `mode=` or resample to daily means with `wris.to_wide(..., freq="D")` before computing basin averages across mixed networks.

## Working with Results

Summarize streamflow by season, check station continuity, plot hydrographs, or export gauge tables to GIS formats.

### Seasonal Summary

`wris.seasonal_summary()` defaults to `discharge_cumecs` and computes seasonal mean discharge (<span class="unit-pill">m³/s</span>) per gauge across the four India Meteorological Department (IMD) seasons: `winter` (Jan–Feb), `pre_monsoon` (Mar–May), `monsoon` (Jun–Sep), and `post_monsoon` (Oct–Dec). With `pivot=True`, each `<year>_<season>` mean becomes a chronological column:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

brahmani_2023 = wris.discharge(
    river="Brahmani",
    start=2023,
    end=2023,
)
seasonal = wris.seasonal_summary(brahmani_2023, pivot=True)
cols = [
    "station_name",
    "2023_winter", "2023_pre_monsoon",
    "2023_monsoon", "2023_post_monsoon",
]
seasonal[cols].round(1).head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">8 rows × 11 columns · showing 5 × 5</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_name</th>
          <th class="num">2023_winter</th>
          <th class="num">2023_pre_monsoon</th>
          <th class="num">2023_monsoon</th>
          <th class="num">2023_post_monsoon</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>Altuma</td>
          <td class="num">1.4</td>
          <td class="num">2.4</td>
          <td class="num">28.2</td>
          <td class="num">16.5</td>
        </tr>
        <tr>
          <td>1</td>
          <td>Panposh</td>
          <td class="num">63.9</td>
          <td class="num">45.6</td>
          <td class="num">490.9</td>
          <td class="num">314.2</td>
        </tr>
        <tr>
          <td>2</td>
          <td>Gomlai</td>
          <td class="num">26.0</td>
          <td class="num">15.9</td>
          <td class="num">709.3</td>
          <td class="num">381.4</td>
        </tr>
        <tr>
          <td>3</td>
          <td>Jenapur</td>
          <td class="num">124.8</td>
          <td class="num">138.8</td>
          <td class="num">783.3</td>
          <td class="num">482.2</td>
        </tr>
        <tr>
          <td>4</td>
          <td>Tilga</td>
          <td class="num">5.7</td>
          <td class="num">3.3</td>
          <td class="num">83.1</td>
          <td class="num">41.0</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

### Station Coverage

Gauging stations can have seasonal gaps or partial reporting years, so check per-station completeness before multi-year comparisons. Use `wris.to_wide(..., freq="YS", agg="count")` on a single mode to count valid readings per station and year:

```python
import wrislib as wris

brahmani = wris.discharge(
    river="Brahmani", start=2022, end=2023, mode="manual",
)
annual_counts = wris.to_wide(brahmani, freq="YS", agg="count")
annual_counts
```

### River Hydrograph

Plot daily manual hydrographs directly from `wris.discharge()`, or resample sub-hourly telemetric series to daily means with `wris.to_wide(..., freq="D")` (which defaults to `discharge_cumecs` and `agg="mean"`).

=== "Manual Daily"

    <div class="io-pair">

    ```python
    import matplotlib.pyplot as plt
    import wrislib as wris

    jenapur = wris.discharge(
        station="023-ERDBWN",
        start="2023-06-01",
        end="2023-11-30",
    )

    fig, ax = plt.subplots(figsize=(6.4, 3.85))
    ax.plot(
        jenapur["datetime"],
        jenapur["discharge_cumecs"],
        lw=2.0,
        label="Daily discharge",
    )
    ax.set_ylabel("Discharge (m³/s)")
    ax.legend(frameon=False)
    ```

    <div class="io-output">

    <div class="io-plot">

    <img src="../assets/plots/dis-manual-light.png#only-light" alt="Monsoon daily discharge hydrograph at Jenapur (023-ERDBWN) on the Brahmani River, June to November 2023">
    <img src="../assets/plots/dis-manual-dark.png#only-dark" alt="Monsoon daily discharge hydrograph at Jenapur (023-ERDBWN) on the Brahmani River, June to November 2023">

    </div>

    </div>

    </div>

=== "Telemetric Sub-Hourly"

    <div class="io-pair">

    ```python
    import matplotlib.pyplot as plt
    import wrislib as wris

    karna = wris.discharge(
        station="017-HGDDDN",
        start="2023-09-05",
        end="2023-09-30",
    )
    daily = wris.to_wide(karna, freq="D")

    fig, ax = plt.subplots(figsize=(6.4, 3.85))
    ax.plot(
        karna["datetime"],
        karna["discharge_cumecs"],
        alpha=0.45,
        lw=0.9,
        label="15-minute",
    )
    ax.plot(
        daily.index,
        daily["017-HGDDDN"],
        lw=2.1,
        label="Daily mean",
    )
    ax.set_ylabel("Discharge (m³/s)")
    ax.legend(frameon=False)
    ```

    <div class="io-output">

    <div class="io-plot">

    <img src="../assets/plots/dis-telemetric-light.png#only-light" alt="Sub-hourly and daily mean telemetric discharge hydrograph at Karnaprayag (017-HGDDDN) on the Alaknanda River, September 2023">
    <img src="../assets/plots/dis-telemetric-dark.png#only-dark" alt="Sub-hourly and daily mean telemetric discharge hydrograph at Karnaprayag (017-HGDDDN) on the Alaknanda River, September 2023">

    </div>

    </div>

    </div>

### GIS and Export

Summarize downloaded observations to one row per reporting gauge with `wris.stations.from_dataframe()` (keeping station metadata plus `n_obs`, `first_date`, and `last_date`), and attach WGS84 point `geometry` in `EPSG:4326`:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

brahmani_2023 = wris.discharge(
    river="Brahmani",
    start=2023,
    end=2023,
)
gauges = wris.stations.from_dataframe(brahmani_2023)
gdf = wris.to_geodataframe(gauges)
cols = [
    "station_code", "station_name", "river",
    "n_obs", "geometry",
]
gdf[cols].head(4)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">GeoDataFrame</span>
    <span class="io-output-shape">8 rows × 11 columns · showing 4 × 5 · EPSG:4326</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>river</th>
          <th class="num">n_obs</th>
          <th>geometry</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>018-ERDBWN</td>
          <td>Altuma</td>
          <td>Brahmani</td>
          <td class="num">365</td>
          <td>POINT (85.5192 20.9308)</td>
        </tr>
        <tr>
          <td>1</td>
          <td>019-ERDBWN</td>
          <td>Panposh</td>
          <td>Brahmani</td>
          <td class="num">365</td>
          <td>POINT (84.8022 22.2269)</td>
        </tr>
        <tr>
          <td>2</td>
          <td>020-ERDBWN</td>
          <td>Gomlai</td>
          <td>Brahmani</td>
          <td class="num">365</td>
          <td>POINT (84.9128 21.8344)</td>
        </tr>
        <tr>
          <td>3</td>
          <td>023-ERDBWN</td>
          <td>Jenapur</td>
          <td>Brahmani</td>
          <td class="num">365</td>
          <td>POINT (86.0108 20.8797)</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

Pass `out=` directly to `wris.discharge()` to save results to disk (`.parquet`, `.csv`, `.json`, or `.geojson`), or use `wris.export()` to write additional formats afterward:

```python
import wrislib as wris

brahmani = wris.discharge(
    river="Brahmani",
    start=2023,
    end=2023,
    out="outputs/brahmani_discharge.parquet",
)
wris.export(brahmani, "outputs/brahmani_discharge.geojson")
```

## Output Columns

`wris.discharge()` returns a 12-column `pandas.DataFrame` sorted by `station_code`, `datetime`, `mode`, and `source`. Queries by `state=` or `district=` insert `state` and `district` after `agency` (14 columns), and queries by `basin=` or `sub_basin=` insert `basin` and `sub_basin` (14 columns, or 16 when both administrative and basin filters are used). Most workflows use eight core columns:

| Column | Type | Unit | Description |
| --- | --- | --- | --- |
| `station_code` | `str` | — | Unique river gauging station identifier |
| `station_name` | <code>str &#124; None</code> | — | Gauging station name |
| `agency` | <code>str &#124; None</code> | — | Reporting agency (e.g., `CWC`, `Maharashtra SW`) |
| `river` | <code>str &#124; None</code> | — | River name |
| `datetime` | `datetime64[ns]` | <span class="unit-pill">IST</span> | Observation timestamp (India Standard Time) |
| `discharge_cumecs` | `float64` | <span class="unit-pill">m³/s</span> | River discharge in cubic metres per second |
| `mode` | <code>str &#124; None</code> | — | `"Manual"` (daily) or `"Telemetric"` (sub-hourly) |
| `source` | <code>str &#124; None</code> | — | Data portal (`"nwdp"` or `"wris"`) |

??? info "Full Output Schema (12 base columns + area extensions)"

    <p class="schema-group-title">Identifiers and River</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `station_code` | `str` | Unique river gauging station identifier |
    | `station_name` | <code>str &#124; None</code> | Gauging station name |
    | `agency` | <code>str &#124; None</code> | Reporting agency (e.g., `CWC`, `Maharashtra SW`) |
    | `river` | <code>str &#124; None</code> | River name |

    <p class="schema-group-title">Coordinates</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `latitude` | `float64` | Latitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `longitude` | `float64` | Longitude in decimal degrees (<span class="unit-pill">WGS84</span>) |

    <p class="schema-group-title">Measurements and Provenance</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `datetime` | `datetime64[ns]` | Observation timestamp (India Standard Time) |
    | `discharge_cumecs` | `float64` | Streamflow in <span class="unit-pill">m³/s</span> (`NaN` for portal missing placeholders) |
    | `raw_value` | `float64` | Original numeric value returned by the portal |
    | `raw_unit` | <code>str &#124; None</code> | Unit reported by the portal (e.g., `m3/sec`, `cusec`) |
    | `mode` | <code>str &#124; None</code> | Acquisition mode: `"Manual"` or `"Telemetric"` |
    | `source` | <code>str &#124; None</code> | Portal source (`"nwdp"` or `"wris"`) |

    <p class="schema-group-title">Area Extensions (attached when queried)</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `state` | <code>str &#124; None</code> | Attached on `state=` or `district=` queries |
    | `district` | <code>str &#124; None</code> | Attached on `state=` or `district=` queries |
    | `basin` | <code>str &#124; None</code> | Attached on `basin=` or `sub_basin=` queries |
    | `sub_basin` | <code>str &#124; None</code> | Attached on `basin=` or `sub_basin=` queries |

Query metadata (date bounds, sources, and station counts) is stored in `df.attrs`; see [Data Sources](../reference/data-sources.md) and [Configuration](../user-guide/caching-config.md) for portal and caching details.

## Data Handling

`wrislib` applies three mechanical adjustments when loading river discharge observations:

- **Unit conversion:** Readings reported in cubic feet per second (`cusec`, `cfs`, `ft3/s`) are converted to cubic metres per second in `discharge_cumecs` (`1 cusec = 0.028316846592 m³/s`), while `raw_value` and `raw_unit` retain the reported value and unit label.
- **Missing placeholders:** Portal sentinel values (`-99.9`, `-99.99`, `-999`, `-999.99`, `-999.999`, `-9999`, `-99999.99`, `-100000000`) are replaced with `NaN` in `discharge_cumecs` while `raw_value` retains the reported number.
- **Duplicate rows and extremes:** Exact duplicate rows (matching station, timestamp, values, unit, mode, and source) are removed; where conflicting readings share a timestamp, all distinct rows are kept, and extreme flood or low-flow values are left untouched.

## See Also

- [Discovery](../user-guide/discovery.md) — browse rivers, states, districts, basins, gauging stations, and apply spatial filters.
- [Transforms](../user-guide/transforms-export.md) — reshape into wide matrices, compute IMD seasonal summaries, convert to GeoDataFrames, and export files.
- [Configuration](../user-guide/caching-config.md) — local cache management, offline mode, proxy settings, and reusable sessions.
- [API Reference](../reference/api.md#wrisdischarge) — complete parameter signature, return types, and exceptions for `wris.discharge()`.
- [Data Sources](../reference/data-sources.md) — NWDP and India-WRIS portal coverage and known data notes.
