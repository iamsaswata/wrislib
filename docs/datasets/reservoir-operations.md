# Reservoir Operations

<p class="page-lead">
Hourly and sub-daily operational observations from the Central Water Commission (CWC) Flood Forecast System (FFS) across 145 flood-forecast reservoirs in India.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Metrics</span>
    <span class="glance-value">7 operational columns</span>
    <span class="glance-sub">Level, inflow, outflows, rainfall, storage</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Frequency</span>
    <span class="glance-value">Hourly and sub&#8209;daily</span>
    <span class="glance-sub">Level and inflow hourly · storage daily</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Coverage</span>
    <span class="glance-value">145 CWC FFS dams</span>
    <span class="glance-sub">22 states, 19 basins · ~2014–present</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Source</span>
    <span class="glance-value">CWC FFS</span>
    <span class="glance-sub">Flood Forecast System · IST</span>
  </div>
</div>

## Quickstart

Fetch hourly operational observations for a dam with `wris.reservoir_operations()`. Each row holds the readings recorded at one time for one dam.

Water level and inflow often update several times a day, while storage is typically recorded once each morning and rainfall intervals vary by CWC division—leaving `NaN` in those columns at other hours, as seen below for Almatti.

<div class="io-pair" markdown="1">

```python
import wrislib as wris

almatti = wris.reservoir_operations(
    "Almatti",
    start="2026-12-05",
    end="2026-12-07",
)
cols = [
    "ffs_station_code", "reservoir_name", "datetime",
    "level_m", "inflow_cumecs", "outflow_cumecs",
    "storage_mcm", "qc_flag",
]
almatti[cols].head(4)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">9 rows × 21 columns · showing 4 × 8</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>ffs_station_code</th>
          <th>reservoir_name</th>
          <th>datetime</th>
          <th class="num">level_m</th>
          <th class="num">inflow_cumecs</th>
          <th class="num">outflow_cumecs</th>
          <th class="num">storage_mcm</th>
          <th>qc_flag</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>001-LKDHYD</td>
          <td>Almatti</td>
          <td>2026-12-05 08:00:00</td>
          <td class="num">513.57</td>
          <td class="num">0.0</td>
          <td class="num">36.0</td>
          <td class="num">958.92</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>1</td>
          <td>001-LKDHYD</td>
          <td>Almatti</td>
          <td>2026-12-05 13:00:00</td>
          <td class="num">513.57</td>
          <td class="num"><span class="na">NaN</span></td>
          <td class="num"><span class="na">NaN</span></td>
          <td class="num"><span class="na">NaN</span></td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>2</td>
          <td>001-LKDHYD</td>
          <td>Almatti</td>
          <td>2026-12-05 18:00:00</td>
          <td class="num">513.57</td>
          <td class="num"><span class="na">NaN</span></td>
          <td class="num"><span class="na">NaN</span></td>
          <td class="num"><span class="na">NaN</span></td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>3</td>
          <td>001-LKDHYD</td>
          <td>Almatti</td>
          <td>2026-12-06 08:00:00</td>
          <td class="num">513.56</td>
          <td class="num">0.0</td>
          <td class="num">24.0</td>
          <td class="num">956.85</td>
          <td><span class="na">None</span></td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

## Operational Variables

<figure class="diagram-figure">
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 324" role="img" aria-label="Reservoir operations schematic showing operational variables, total and upstream outflow columns, and reporting frequency">
  <defs>
    <marker id="ops-arrow-water" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
      <path d="M 1 1 L 9 5 L 1 9 Z" fill="var(--ed-water, #0284c7)"/>
    </marker>
    <marker id="ops-arrow-canal" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
      <path d="M 1 1 L 9 5 L 1 9 Z" fill="var(--ed-accent-mid, #1d6fa5)"/>
    </marker>
  </defs>

  <text x="24" y="24" font-family="Inter, sans-serif" font-size="10" font-weight="700" letter-spacing="0.08em" fill="var(--ed-muted, #64748b)">CORE OPERATIONAL VARIABLES · raw=False</text>

  <path d="M 244 70 C 244 62 251 56 259 57 C 262 50 270 46 278 48 C 285 50 289 56 289 62 C 295 63 299 68 298 73 C 297 78 292 81 286 81 L 254 81 C 248 81 244 76 244 70 Z" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-water, #0284c7)" stroke-width="1.5"/>
  <line x1="258" y1="87" x2="254" y2="96" stroke="var(--ed-water, #0284c7)" stroke-width="1.6" stroke-linecap="round"/>
  <line x1="271" y1="87" x2="267" y2="96" stroke="var(--ed-water, #0284c7)" stroke-width="1.6" stroke-linecap="round"/>
  <line x1="284" y1="87" x2="280" y2="96" stroke="var(--ed-water, #0284c7)" stroke-width="1.6" stroke-linecap="round"/>

  <text x="312" y="64" font-family="JetBrains Mono, monospace" font-size="11.5" font-weight="600" fill="var(--ed-text-strong, #0f172a)">rainfall_mm</text>
  <text x="312" y="81" font-family="JetBrains Mono, monospace" font-size="10" fill="var(--ed-muted, #64748b)">mm</text>
  <rect x="336" y="69" width="54" height="17" rx="8.5" fill="var(--ed-accent-soft, #eef5fb)"/>
  <text x="363" y="81" text-anchor="middle" font-family="Inter, sans-serif" font-size="9.5" font-weight="600" fill="var(--ed-accent, #0f4c81)">1–24 h</text>

  <polygon points="184,150 444,150 444,254 204,254" fill="var(--ed-water-soft, #e0f2fe)"/>
  <line x1="184" y1="150" x2="444" y2="150" stroke="var(--ed-water, #0284c7)" stroke-width="2"/>

  <line x1="196" y1="122" x2="444" y2="122" stroke="var(--ed-warn-fg, #b45309)" stroke-width="1.2" stroke-dasharray="4 3"/>
  <text x="200" y="118" font-family="JetBrains Mono, monospace" font-size="9.5" font-weight="600" fill="var(--ed-warn-fg, #b45309)">MWL</text>

  <line x1="196" y1="137" x2="444" y2="137" stroke="var(--ed-accent, #0f4c81)" stroke-width="1.2" stroke-dasharray="4 3"/>
  <text x="200" y="133" font-family="JetBrains Mono, monospace" font-size="9.5" font-weight="600" fill="var(--ed-accent, #0f4c81)">FRL</text>

  <line x1="234" y1="120" x2="234" y2="248" stroke="var(--ed-text-strong, #0f172a)" stroke-width="1.6"/>
  <line x1="230" y1="130" x2="238" y2="130" stroke="var(--ed-text-strong, #0f172a)" stroke-width="1.2"/>
  <line x1="230" y1="150" x2="238" y2="150" stroke="var(--ed-water, #0284c7)" stroke-width="1.8"/>
  <line x1="230" y1="170" x2="238" y2="170" stroke="var(--ed-text-strong, #0f172a)" stroke-width="1.2"/>
  <line x1="230" y1="190" x2="238" y2="190" stroke="var(--ed-text-strong, #0f172a)" stroke-width="1.2"/>
  <line x1="230" y1="210" x2="238" y2="210" stroke="var(--ed-text-strong, #0f172a)" stroke-width="1.2"/>
  <line x1="230" y1="230" x2="238" y2="230" stroke="var(--ed-text-strong, #0f172a)" stroke-width="1.2"/>

  <rect x="252" y="158" width="176" height="40" rx="6" fill="var(--ed-surface, #ffffff)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <text x="264" y="175" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-text-strong, #0f172a)">level_m</text>
  <text x="264" y="190" font-family="JetBrains Mono, monospace" font-size="9.5" fill="var(--ed-muted, #64748b)">m MSL</text>
  <rect x="358" y="169" width="58" height="18" rx="9" fill="var(--ed-water-soft, #e0f2fe)"/>
  <text x="387" y="181" text-anchor="middle" font-family="Inter, sans-serif" font-size="9.5" font-weight="600" fill="var(--ed-water, #0284c7)">Hourly</text>

  <rect x="252" y="206" width="176" height="40" rx="6" fill="var(--ed-surface, #ffffff)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <text x="264" y="223" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-text-strong, #0f172a)">storage_mcm</text>
  <text x="264" y="238" font-family="JetBrains Mono, monospace" font-size="9.5" fill="var(--ed-muted, #64748b)">MCM</text>
  <rect x="366" y="217" width="50" height="18" rx="9" fill="var(--ed-accent-soft, #eef5fb)"/>
  <text x="391" y="229" text-anchor="middle" font-family="Inter, sans-serif" font-size="9.5" font-weight="600" fill="var(--ed-accent, #0f4c81)">Daily</text>

  <rect x="24" y="112" width="154" height="52" rx="7" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <text x="34" y="131" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-text-strong, #0f172a)">inflow_cumecs</text>
  <text x="34" y="150" font-family="JetBrains Mono, monospace" font-size="9.8" fill="var(--ed-muted, #64748b)">m³/s</text>
  <rect x="64" y="138" width="106" height="17" rx="8.5" fill="var(--ed-water-soft, #e0f2fe)"/>
  <text x="117" y="150" text-anchor="middle" font-family="Inter, sans-serif" font-size="9" font-weight="600" fill="var(--ed-water, #0284c7)">Hourly / sub-daily</text>

  <line x1="28" y1="184" x2="176" y2="184" stroke="var(--ed-water, #0284c7)" stroke-width="2.6" marker-end="url(#ops-arrow-water)"/>

  <polygon points="444,114 470,114 510,254 444,254" fill="var(--ed-dam-fill, #e2e8f0)" stroke="var(--ed-dam-stroke, #64748b)" stroke-width="1.6"/>
  <rect x="444" y="136" width="32" height="14" fill="var(--ed-water, #0284c7)" fill-opacity="0.3"/>
  <rect x="444" y="212" width="54" height="12" fill="var(--ed-accent-mid, #1d6fa5)" fill-opacity="0.28"/>

  <path d="M 476 143 L 560 143" fill="none" stroke="var(--ed-water, #0284c7)" stroke-width="2.6" marker-end="url(#ops-arrow-water)"/>
  <path d="M 498 214 L 560 214" fill="none" stroke="var(--ed-accent-mid, #1d6fa5)" stroke-width="2.6" marker-end="url(#ops-arrow-canal)"/>

  <rect x="572" y="110" width="186" height="60" rx="7" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <text x="584" y="130" font-family="JetBrains Mono, monospace" font-size="11" font-weight="600" fill="var(--ed-text-strong, #0f172a)">outflow_cumecs</text>
  <text x="584" y="145" font-family="Inter, sans-serif" font-size="9.2" fill="var(--ed-muted, #64748b)">Total reported (FOU + FOL)</text>
  <text x="584" y="161" font-family="JetBrains Mono, monospace" font-size="9.5" fill="var(--ed-muted, #64748b)">m³/s</text>
  <rect x="618" y="149" width="108" height="16" rx="8" fill="var(--ed-water-soft, #e0f2fe)"/>
  <text x="672" y="160" text-anchor="middle" font-family="Inter, sans-serif" font-size="8.8" font-weight="600" fill="var(--ed-water, #0284c7)">Hourly / sub-daily</text>

  <rect x="572" y="180" width="186" height="64" rx="7" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <text x="584" y="198" font-family="JetBrains Mono, monospace" font-size="10.2" font-weight="600" fill="var(--ed-text-strong, #0f172a)">outflow_fou_cumecs</text>
  <text x="584" y="213" font-family="JetBrains Mono, monospace" font-size="10.2" font-weight="600" fill="var(--ed-text-strong, #0f172a)">outflow_fol_cumecs</text>
  <text x="584" y="232" font-family="Inter, sans-serif" font-size="9.2" fill="var(--ed-muted, #64748b)">Upstream FOU and FOL (m³/s)</text>

  <line x1="24" y1="254" x2="756" y2="254" stroke="var(--ed-border-strong, #cbd5e1)" stroke-width="1.5"/>

  <rect x="24" y="274" width="732" height="34" rx="7" fill="var(--ed-surface-alt, #f8fafc)" stroke="var(--ed-border, #e2e8f0)" stroke-width="1"/>
  <text x="38" y="295" font-family="Inter, sans-serif" font-size="10" font-weight="600" fill="var(--ed-text-strong, #0f172a)">Reporting frequency:</text>

  <rect x="152" y="282" width="106" height="18" rx="9" fill="var(--ed-water-soft, #e0f2fe)"/>
  <text x="205" y="294" text-anchor="middle" font-family="Inter, sans-serif" font-size="9.5" font-weight="600" fill="var(--ed-water, #0284c7)">Hourly / sub-daily</text>
  <text x="266" y="295" font-family="Inter, sans-serif" font-size="10" fill="var(--ed-muted, #64748b)">Every 1–3 h</text>

  <rect x="336" y="282" width="84" height="18" rx="9" fill="var(--ed-accent-soft, #eef5fb)"/>
  <text x="378" y="294" text-anchor="middle" font-family="Inter, sans-serif" font-size="9.5" font-weight="600" fill="var(--ed-accent, #0f4c81)">Daily / 1–24 h</text>
  <text x="428" y="295" font-family="Inter, sans-serif" font-size="10" fill="var(--ed-muted, #64748b)">Appears as NaN on non-reporting timestamps</text>
</svg>
<figcaption>Operational variables tracked at CWC Flood Forecast System dams, their physical units, reference elevations (FRL and MWL), and typical reporting frequencies. Total reported outflow (<code>outflow_cumecs</code>) is derived alongside unmodified upstream <code>FOU</code> and <code>FOL</code> readings, and rainfall intervals vary by CWC division (1–24 h).</figcaption>
</figure>

Each operational station returns seven value columns: water level (`level_m`), total inflow (`inflow_cumecs`), total reported outflow (`outflow_cumecs`), unmodified upstream outflow codes `outflow_fou_cumecs` (`FOU`) and `outflow_fol_cumecs` (`FOL`), dam-site rainfall (`rainfall_mm`), and operational storage (`storage_mcm`). Because CWC divisions use `FOU` and `FOL` inconsistently across dams and years, `outflow_cumecs` provides a continuous outflow series (computed as `FOU + FOL` when both are reported, or whichever is present) while both raw columns stay visible. Water level, inflow, and outflows generally update every 1–3 hours, storage typically reports once daily, and `rainfall_mm` (`MPS`) reporting intervals vary by CWC division (1h, 3h, 6h, 12h, or 24h incremental accumulations) rather than being strictly daily—leaving `NaN` at non-reporting hours rather than forward-filling.

Operational storage is reported in **Million Cubic Metres (`storage_mcm`)**, separate from CWC's official weekly live storage (`storage_bcm` in `wris.reservoir()`). On four dams (`Balimela`, `Sathanur`, `Tuirial`, `Tungabhadra`), the flood portal reports gross storage or older capacity tables rather than official live storage, so those rows are flagged as `UNRECONCILED_STORAGE`.

## Discovery

`wris.reservoirs(operations=True)` runs offline. Of these 145 CWC FFS stations, **87** link to an official National Register of Large Dams (NRLD) `reservoir_id`, while **58** are stations without an NRLD ID (`reservoir_id=None`).

=== "Stations"

    ```python
    import wrislib as wris

    all_ops = wris.reservoirs(operations=True)
    krishna_ops = wris.reservoirs(operations=True, basin="Krishna")
    tehri_match = wris.reservoirs(operations=True, search="tehri")
    ```

=== "Basins and Rivers"

    ```python
    import wrislib as wris

    ffs_states = wris.locations("reservoir_operations")
    ffs_basins = wris.locations("reservoir_operations", "basin")
    krishna_rivers = wris.locations(
        "reservoir_operations",
        basin="Krishna",
    )
    ```

=== "Near a Point"

    ```python
    import wrislib as wris

    nearby = wris.reservoirs(
        operations=True,
        near=(16.33, 75.89, 120.0),
    )
    in_box = wris.reservoirs(
        operations=True,
        bbox=(74.0, 15.0, 77.5, 18.0),
    )
    ```

    Pass `near=` or `bbox=` directly to `wris.reservoir_operations()` to fetch data without browsing the catalog first.

Preview of `wris.reservoirs(operations=True, basin="Krishna")` showing station codes, NRLD links, reference elevations, and whether operational storage matches CWC weekly curves (`str_unreconciled`):

<div class="io-pair" markdown="1">

```python
import wrislib as wris

krishna_ops = wris.reservoirs(operations=True, basin="Krishna")
cols = [
    "ffs_station_code", "reservoir_id", "reservoir_name",
    "river", "frl_m", "mwl_m", "str_unreconciled",
]
krishna_ops[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">20 rows × 12 columns · showing 5 × 7</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>ffs_station_code</th>
          <th>reservoir_id</th>
          <th>reservoir_name</th>
          <th>river</th>
          <th class="num">frl_m</th>
          <th class="num">mwl_m</th>
          <th>str_unreconciled</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>001-LKDHYD</td>
          <td>D04310</td>
          <td>Almatti</td>
          <td>Krishna</td>
          <td class="num">519.60</td>
          <td class="num">519.60</td>
          <td>False</td>
        </tr>
        <tr>
          <td>1</td>
          <td>0037-CDBNG</td>
          <td>D04426</td>
          <td>Bhadra</td>
          <td>Bhadra</td>
          <td class="num">657.75</td>
          <td class="num">657.75</td>
          <td>False</td>
        </tr>
        <tr>
          <td>2</td>
          <td>035-UKDPUNE</td>
          <td>D02963</td>
          <td>Bhima Ujjaini</td>
          <td>Bhima</td>
          <td class="num">496.83</td>
          <td class="num">497.58</td>
          <td>False</td>
        </tr>
        <tr>
          <td>3</td>
          <td>038-UKDPUNE</td>
          <td>D03140</td>
          <td>Ghataprabha</td>
          <td>Ghatprabha</td>
          <td class="num">662.94</td>
          <td class="num">662.94</td>
          <td>False</td>
        </tr>
        <tr>
          <td>4</td>
          <td>036-UKDPUNE</td>
          <td><span class="na">None</span></td>
          <td>Hipparagi Barrage</td>
          <td>Krishna</td>
          <td class="num">524.87</td>
          <td class="num">531.40</td>
          <td>False</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

See [Discovery](../user-guide/discovery.md) for catalog search, coordinate conventions, and bounding-box filtering, or browse operational stations visually in the [Explorer](../explorer.md).

## Querying Data

Select dams by reservoir name or NRLD ID, explicit `station_code=`, geographic filter (`river=`, `basin=`, `state=`, `district=`), or spatial filter (`near=`, `bbox=`). Every selector accepts a string, list, or pandas `Series`. Omitting `start` and `end` returns the trailing 7 calendar days with exact observation timestamps; pass `start=` (and optional `end=`) to fetch a historical time series.

=== "Name / ID"

    ```python
    import wrislib as wris

    almatti = wris.reservoir_operations(
        "Almatti", start="2026-12-05", end="2026-12-07",
    )
    pair = wris.reservoir_operations(
        ["Tehri", "Almatti"], start="2026-12-01", end="2026-12-07",
    )
    by_nrld_id = wris.reservoir_operations(
        "D04310", start="2026-12-05", end="2026-12-07",
    )
    by_ffs_code = wris.reservoir_operations(
        station_code="001-LKDHYD",
        start="2026-12-05",
        end="2026-12-07",
    )
    ```

=== "River / Basin"

    ```python
    import wrislib as wris

    krishna_basin = wris.reservoir_operations(
        basin="Krishna", start="2026-12-05", end="2026-12-07",
    )
    bhagirathi = wris.reservoir_operations(
        river="Bhagirathi", start="2026-12-01", end="2026-12-07",
    )
    karnataka = wris.reservoir_operations(
        state="Karnataka", start="2026-12-05", end="2026-12-07",
    )
    ```

=== "Spatial"

    ```python
    import wrislib as wris

    nearby = wris.reservoir_operations(
        near=(16.33, 75.89, 120.0),
    )
    in_box = wris.reservoir_operations(
        bbox=(74.0, 15.0, 77.5, 18.0),
        start="2026-12-05",
        end="2026-12-07",
    )
    ```

=== "Time Window"

    ```python
    import wrislib as wris

    trailing_week = wris.reservoir_operations("Almatti")
    date_window = wris.reservoir_operations(
        "Tehri", start="2026-12-01", end="2026-12-07",
    )
    subdaily = wris.reservoir_operations(
        "Almatti",
        start="2026-12-05 06:00:00",
        end="2026-12-05 18:00:00",
    )
    ```

=== "Raw Mode"

    ```python
    import wrislib as wris

    almatti_raw = wris.reservoir_operations(
        "Almatti",
        start="2026-12-05",
        end="2026-12-07",
        raw=True,
    )
    ```

By default (`raw=False`), `wrislib` returns the seven operational value columns derived from the six core upstream sensor codes. Pass `raw=True` to retrieve all raw portal readings in an 18-column long table.

**Time Window Defaults** — omitting `start` and `end` returns the trailing 7 calendar days (`wris.reservoir_operations("Almatti")`); pass `start=` for a historical window. All timestamps are in IST (local Indian time, no timezone offset; see [Date Inputs](../user-guide/index.md#date-inputs)):

| Arguments Passed | Resolved Window |
| --- | --- |
| Both `start` and `end` omitted | Trailing 7 calendar days (`today - 6 days` `00:00:00` through `today 23:59:59`) |
| `start` only (`end=None`) | `start` through `today 23:59:59` |
| `end` only (`start=None`) | Raises `ValueError` — pass `start=` alongside `end=` |
| Explicit timestamp (e.g. `"2026-12-05 08:00:00"`) | Uses the exact time you pass (without expanding `end` to `23:59:59`) |

!!! warning "Coverage and Seasonality"
    - **Monsoon seasonality:** Many FFS stations report actively during the **June–October monsoon** flood season; matched stations with no readings in the date window return an empty `DataFrame` rather than raising an error.
    - **Errors and non-FFS reservoirs:** Unknown names raise `LocationNotFoundError`, and ambiguous names raise `AmbiguousLocationError` (disambiguate with `state=`, `basin=`, an NRLD `reservoir_id`, or `station_code=`). Valid filters with zero matching stations—as well as non-FFS CWC dams such as `"Bhakra"`—raise `DataNotAvailableError` (use `wris.reservoir()` for weekly storage).
    - **National queries:** Omitting all location filters queries all 145 stations one station-month at a time; filter by `name`, `river`, `basin`, `state`, `near`, or `bbox` whenever possible.

## Working with Results

Filter on `qc_flag` first, then chart hourly operations, resample to daily wide matrices, build a `GeoDataFrame`, or write files directly to disk.

### Operations Plot

Stack hourly inflow and water surface elevation on a shared time axis to inspect flood routing and reservoir drawdown together. Tehri's 168 hourly observations from `2026-12-01` through `2026-12-07` show twice-daily inflow peaks alongside gradual drawdown. Because operational variables report on different schedules and leave `NaN` at non-reporting timestamps, dropping `NaN` values per variable avoids blank or broken lines in `matplotlib`.

<div class="io-pair" markdown="1">

```python
import matplotlib.pyplot as plt
import wrislib as wris

tehri = wris.reservoir_operations(
    "Tehri",
    start="2026-12-01",
    end="2026-12-07",
)
unflagged = tehri[tehri["qc_flag"].isna()]
inflow = unflagged.dropna(subset=["inflow_cumecs"])
level = unflagged.dropna(subset=["level_m"])

fig, (ax1, ax2) = plt.subplots(
    nrows=2, sharex=True, figsize=(7.6, 4.2),
)
ax1.plot(inflow["datetime"], inflow["inflow_cumecs"], lw=1.8)
ax1.fill_between(
    inflow["datetime"], inflow["inflow_cumecs"], alpha=0.12,
)
ax1.set_ylabel("Inflow (m³/s)")
ax2.plot(level["datetime"], level["level_m"], lw=2.0)
ax2.set_ylabel("Level (m MSL)")
fig.suptitle("Tehri · Hourly inflow and reservoir level")
```

<div class="io-output">

<div class="io-plot">

<img src="../assets/plots/ops-tehri-light.png#only-light" alt="Hourly inflow and water surface elevation at Tehri reservoir from December 1 to 7, 2026">
<img src="../assets/plots/ops-tehri-dark.png#only-dark" alt="Hourly inflow and water surface elevation at Tehri reservoir from December 1 to 7, 2026">

</div>

</div>

</div>

### Daily Resampling and Export

Aggregate hourly operational series into a daily wide time-series matrix with `wris.to_wide()`. Below, Tehri's 168 hourly inflow readings from `2026-12-01` through `2026-12-07` are averaged to daily mean inflow:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

tehri_hourly = wris.reservoir_operations(
    "Tehri",
    start="2026-12-01",
    end="2026-12-07",
)
daily_inflow = wris.to_wide(
    tehri_hourly,
    value_col="inflow_cumecs",
    columns_col="reservoir_name",
    freq="D",
)
daily_inflow.round(2).head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">7 rows × 1 column · showing 5 × 1</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th>datetime</th>
          <th class="num">Tehri</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>2026-12-01</td>
          <td class="num">104.12</td>
        </tr>
        <tr>
          <td>2026-12-02</td>
          <td class="num">102.30</td>
        </tr>
        <tr>
          <td>2026-12-03</td>
          <td class="num">102.29</td>
        </tr>
        <tr>
          <td>2026-12-04</td>
          <td class="num">102.25</td>
        </tr>
        <tr>
          <td>2026-12-05</td>
          <td class="num">101.79</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

Omitting `columns_col=` auto-detects `ffs_station_code` (such as `062-HGDDDN`). Convert results to a `GeoDataFrame` with `wris.to_geodataframe()`, export directly during fetch with `out=`, or write files afterward with `wris.export()`:

```python
import wrislib as wris

almatti_ops = wris.reservoir_operations(
    "Almatti",
    start="2026-12-05",
    end="2026-12-07",
    out="almatti_ops.parquet",
)
gdf = wris.to_geodataframe(almatti_ops)
wris.export(almatti_ops, "almatti_ops.csv")
```

## Output Columns

Default `raw=False` returns a 21-column `pandas.DataFrame` sorted by `ffs_station_code` and `datetime`. Below are the primary operational columns used in day-to-day workflows:

| Column | Type | Unit | Frequency | Description |
| --- | --- | --- | --- | --- |
| `ffs_station_code` | `str` | — | — | Clean CWC FFS station code (e.g. `001-LKDHYD`) |
| `reservoir_name` | `str` | — | — | Reservoir or station name |
| `datetime` | `datetime64[ns]` | <span class="unit-pill">IST</span> | — | Observation time (IST, no timezone offset) |
| `level_m` | `float64` | <span class="unit-pill">m MSL</span> | <span class="cadence-hourly">Hourly</span> | Water surface elevation above Mean Sea Level |
| `inflow_cumecs` | `float64` | <span class="unit-pill">m³/s</span> | <span class="cadence-hourly">Hourly</span> | Total reservoir inflow |
| `outflow_cumecs` | `float64` | <span class="unit-pill">m³/s</span> | <span class="cadence-hourly">Hourly</span> | Total reported outflow (`FOU + FOL` when both are reported, or whichever is present) |
| `outflow_fou_cumecs` | `float64` | <span class="unit-pill">m³/s</span> | <span class="cadence-hourly">Hourly</span> | Unmodified upstream `FOU` outflow reading |
| `outflow_fol_cumecs` | `float64` | <span class="unit-pill">m³/s</span> | <span class="cadence-daily">Daily / sub-daily</span> | Unmodified upstream `FOL` outflow reading |
| `rainfall_mm` | `float64` | <span class="unit-pill">mm</span> | <span class="cadence-daily">1–24 h</span> | Dam-site rain gauge incremental accumulation (1h, 3h, 6h, 12h, or 24h interval depending on CWC division) |
| `storage_mcm` | `float64` | <span class="unit-pill">MCM</span> | <span class="cadence-daily">Daily</span> | Operational storage in Million Cubic Metres |
| `qc_flag` | <code>str &#124; None</code> | — | — | `None` (unflagged) or comma-separated [quality flags](#quality-flags) |

??? info "Full Default Schema (raw=False, 21 columns)"

    <p class="schema-group-title">Identifiers and Time</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `reservoir_id` | `str` | Linked CWC NRLD reservoir ID (`None` for the 58 unlinked FFS stations) |
    | `ffs_station_code` | `str` | Clean CWC FFS station code (trailing upstream whitespace stripped) |
    | `reservoir_name` | `str` | Reservoir or station name |
    | `datetime` | `datetime64[ns]` | Observation time (IST, no timezone offset) |

    <p class="schema-group-title">Core Operational Variables</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `level_m` | `float64` | Water surface elevation in metres above Mean Sea Level (<span class="unit-pill">m MSL</span>) |
    | `inflow_cumecs` | `float64` | Total reservoir inflow (<span class="unit-pill">m³/s</span>) |
    | `outflow_cumecs` | `float64` | Total reported outflow (`FOU + FOL` when both are reported, or whichever is present; <span class="unit-pill">m³/s</span>) |
    | `outflow_fou_cumecs` | `float64` | Unmodified upstream `FOU` outflow reading (<span class="unit-pill">m³/s</span>) |
    | `outflow_fol_cumecs` | `float64` | Unmodified upstream `FOL` outflow reading (<span class="unit-pill">m³/s</span>) |
    | `rainfall_mm` | `float64` | Dam-site gauge incremental rainfall (<span class="unit-pill">mm</span>; 1h, 3h, 6h, 12h, or 24h interval depending on CWC division) |
    | `storage_mcm` | `float64` | Operational storage in Million Cubic Metres (<span class="unit-pill">MCM</span>) |

    <p class="schema-group-title">Reference Elevations and Location</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `frl_m` | `float64` | Full Reservoir Level in metres above MSL (<span class="unit-pill">m MSL</span>) |
    | `mwl_m` | `float64` | Maximum Water Level in metres above MSL (`NaN` where unpublished) |
    | `state` | `str` | State name |
    | `district` | `str` | District name |
    | `basin` | `str` | River basin name |
    | `river` | `str` | River name |
    | `latitude` | `float64` | Station latitude in decimal degrees (WGS84) |
    | `longitude` | `float64` | Station longitude in decimal degrees (WGS84) |

    <p class="schema-group-title">Source and Quality</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `source` | `str` | Always `"ffs"` |
    | `qc_flag` | <code>str &#124; None</code> | `None` (unflagged) or comma-separated diagnostic codes |
    | `distance_km` | `float64` | Great-circle distance in km (attached on `near=` queries) |

??? info "Raw Stream Schema (raw=True, 18 columns)"

    Sorted by `ffs_station_code`, `datetime`, and `datatype_code`, returning every upstream FFS sensor stream without filtering:

    | Column | Type | Description |
    | --- | --- | --- |
    | `reservoir_id` | `str` | Linked CWC NRLD reservoir ID (`None` for unlinked stations) |
    | `ffs_station_code` | `str` | Clean CWC FFS station code |
    | `reservoir_name` | `str` | Reservoir or station name |
    | `datetime` | `datetime64[ns]` | Observation time (IST, no timezone offset) |
    | `datatype_code` | `str` | Upstream CWC FFS sensor code (e.g. `HHS`, `FIN`, `FOU`, `FOL`, `MPS`, `STR`, `HZS`, `HHT`, `BAT`) |
    | `value` | `float64` | Preferred numeric reading (`validated_value` when finite, otherwise `raw_value`) |
    | `validated_value` | `float64` | CWC-validated reading (`NaN` when not validated upstream) |
    | `raw_value` | `float64` | Unmodified raw sensor or operator entry |
    | `frl_m` | `float64` | Full Reservoir Level (<span class="unit-pill">m MSL</span>) |
    | `mwl_m` | `float64` | Maximum Water Level (<span class="unit-pill">m MSL</span>; `NaN` where unpublished) |
    | `state` | `str` | State name |
    | `district` | `str` | District name |
    | `basin` | `str` | River basin name |
    | `river` | `str` | River name |
    | `latitude` | `float64` | Latitude in decimal degrees (WGS84) |
    | `longitude` | `float64` | Longitude in decimal degrees (WGS84) |
    | `source` | `str` | Always `"ffs"` |
    | `qc_flag` | <code>str &#124; None</code> | Single flag: `None` (unflagged), `"MISSING_VALUE"`, or `"UNRECONCILED_STORAGE"` |

## Under the Hood

??? note "Upstream Sensor Codes and Default Filtering"

    By default (`raw=False`), `wrislib` pivots six core upstream sensor codes into wide columns and derives total reported outflow (`outflow_cumecs`):

    | Upstream Code | Output Column | Unit |
    | --- | --- | --- |
    | `HHS` | `level_m` | <span class="unit-pill">m MSL</span> |
    | `FIN` | `inflow_cumecs` | <span class="unit-pill">m³/s</span> |
    | `FOU` | `outflow_fou_cumecs` | <span class="unit-pill">m³/s</span> |
    | `FOL` | `outflow_fol_cumecs` | <span class="unit-pill">m³/s</span> |
    | `FOU`, `FOL` (derived) | `outflow_cumecs` | <span class="unit-pill">m³/s</span> |
    | `MPS` | `rainfall_mm` | <span class="unit-pill">mm</span> |
    | `STR` | `storage_mcm` | <span class="unit-pill">MCM</span> |

    CWC divisions assign `FOU` and `FOL` inconsistently across dams and years, so `outflow_cumecs` sums both when present (or takes whichever is reported) while keeping `outflow_fou_cumecs` and `outflow_fol_cumecs` unmodified. Similarly, `MPS` (`rainfall_mm`) reports incremental accumulations over 1h, 3h, 6h, 12h, or 24h intervals depending on the CWC division rather than on a uniform daily schedule.

    Upstream FFS streams also emit INSAT satellite telemetry (`HHT`, `MPM`, `IPC`), station battery diagnostics (`BAT`), and non-MSL local datum gauges (such as `HZS`). Filtering these out by default keeps operational tables focused while preserving full access via `raw=True`. Whenever upstream records carry both a validated and an unvalidated number, `value` uses `validated_value` and falls back to `raw_value`.

??? note "Caching, Polling, and Station Codes"

    - **Shared raw monthly cache:** When `cache=True`, `wrislib` fetches and caches complete calendar-month raw records per station as local Parquet files under `reservoir_operations`. Toggling between `raw=False` and `raw=True` reuses the exact same cached chunks with zero additional network requests.
    - **Cache expiration:** Completed past months are cached permanently; the current calendar month refreshes after a **1-hour TTL**. Passing `cache=False` queries only the exact `[start, end]` window directly from FFS.
    - **Timestamp hygiene:** Unreadable timestamps and invalid dates before 1980 (`< 1980-01-01`) are dropped automatically during normalization.
    - **Trailing whitespace on seven station codes:** Seven CWC FFS stations carry literal trailing tabs or spaces in upstream API keys (such as `"005-DDASL\t"` and `"030-MAHGAND "`). `wrislib` exposes clean stripped codes in `ffs_station_code` and accepts either form in `station_code=`, while transparently transmitting the exact raw key to the API.
    - **Query metadata:** Every returned table populates `df.attrs` with `dataset`, `source`, `raw`, `start`, `end`, `station_count`, `chunks_cached`, and `chunks_fetched`.

??? note "Operational storage_mcm vs. Live storage_bcm"

    Operational storage (`storage_mcm`, in Million Cubic Metres) is kept separate from official CWC live storage (`storage_bcm`, in Billion Cubic Metres, where `1 BCM = 1,000 MCM`) returned by `wris.reservoir()`. While the two agree closely on most linked reservoirs, FFS `storage_mcm` is maintained for real-time flood operations and on four dams (`Balimela`, `Sathanur`, `Tuirial`, `Tungabhadra`) reflects gross or unrevised capacity tables rather than official weekly live-storage bulletins.

## Quality Flags

Original readings are never deleted; issues are marked in `qc_flag`. In default `raw=False` mode, multiple simultaneous conditions are joined with commas; in `raw=True` mode, each row receives `None` (unflagged), `MISSING_VALUE` when `value` is `NaN`, or `UNRECONCILED_STORAGE` on `STR` rows for flagged dams.

| Flag | Condition | Value Handling |
| --- | --- | --- |
| <span class="na">None</span> | Unflagged — no structural rule triggered (not a guarantee of field accuracy) | Preserved |
| <span class="flag-pill flag-warn">MISSING_VALUE</span> | All seven operational value columns are `NaN` (`value` is `NaN` in `raw=True`) | Preserved as `NaN` |
| <span class="flag-pill flag-err">NEGATIVE_FLOW</span> | Any of `inflow_cumecs`, `outflow_cumecs`, `outflow_fou_cumecs`, `outflow_fol_cumecs`, or `rainfall_mm` `< 0` | Flag only |
| <span class="flag-pill flag-err">NEGATIVE_STORAGE</span> | `storage_mcm < 0` | Flag only |
| <span class="flag-pill flag-err">ABOVE_MWL</span> | `level_m > mwl_m + 0.5 m` (where `mwl_m` is published) | Flag only |
| <span class="flag-pill flag-warn">ABOVE_FRL</span> | `level_m > frl_m + 0.5 m` (where `mwl_m` is absent and `frl_m` is published) | Flag only |
| <span class="flag-pill flag-warn">UNRECONCILED_STORAGE</span> | `storage_mcm` reported on `Balimela`, `Sathanur`, `Tuirial`, or `Tungabhadra` | Flag only |

!!! tip "Unreconciled Storage on Four Reservoirs"
    On four dams — **Balimela**, **Sathanur**, **Tuirial**, and **Tungabhadra** (`str_unreconciled=True` in the station catalog) — the flood portal reports gross storage or uses an older capacity table, so `storage_mcm` does not match CWC's official weekly live storage. This flag applies only to `storage_mcm`; water level, inflow, outflow, and rainfall on those same rows are unaffected by this flag.

Filter to unflagged (`None`) rows when computing storage balances, or keep `UNRECONCILED_STORAGE` rows alongside unflagged rows when analyzing water level, inflow, and outflow on those four dams:

```python
import wrislib as wris

almatti_ops = wris.reservoir_operations(
    "Almatti", start="2026-12-05", end="2026-12-07",
)
unflagged = almatti_ops[almatti_ops["qc_flag"].isna()]

tb_ops = wris.reservoir_operations(
    "Tungabhadra", start="2026-12-01", end="2026-12-07",
)
flows = tb_ops[
    tb_ops["qc_flag"].fillna("").isin(["", "UNRECONCILED_STORAGE"])
]
```

## See Also

- [Reservoir Storage](reservoir-storage.md) — Multi-decade weekly and historical daily live storage (`wris.reservoir()`)
- [Discovery](../user-guide/discovery.md) — Offline station catalog search, spatial radius, and bounding-box filtering
- [Transforms](../user-guide/transforms-export.md) — Pivoting wide matrices, resampling, seasonal summaries, and file export
- [Configuration](../user-guide/caching-config.md) — Local cache management, offline mode, and session settings
- [API Reference](../reference/api.md#wrisreservoir_operations) — Complete parameter signatures and exceptions for `wris.reservoir_operations()`
- [Data Sources](../reference/data-sources.md) — CWC FFS portal details, coverage timelines, and upstream quirks
