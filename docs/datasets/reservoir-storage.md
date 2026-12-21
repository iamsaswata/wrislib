# Reservoir Storage

<p class="page-lead">
Water surface elevation and live storage across India's Central Water Commission (CWC) and state-agency reservoirs, combining India-WRIS history and CWC weekly bulletins into a continuous weekly series from 1991 to present for the CWC network.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Variables</span>
    <span class="glance-value">Level and live storage</span>
    <span class="glance-sub">Elevation, volume, and 10-year normal</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Frequency</span>
    <span class="glance-value">Weekly and daily</span>
    <span class="glance-sub">Weekly default · historical daily</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Coverage</span>
    <span class="glance-value">Pan-India</span>
    <span class="glance-sub">1991 to present · CWC and state agencies</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Source</span>
    <span class="glance-value">India-WRIS and CWC</span>
    <span class="glance-sub">History and weekly bulletins</span>
  </div>
</div>

## Quickstart

Fetch the latest weekly storage snapshot for a river basin with `wris.reservoir()`. Each row pairs a reservoir's water level and live storage with its capacity and 10-year seasonal normal:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

krishna = wris.reservoir(basin="Krishna")
cols = [
    "reservoir_id", "reservoir_name", "date", "level_m",
    "storage_bcm", "storage_pct", "live_cap_bcm",
    "normal_10yr_storage_bcm",
]
krishna[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">31 rows × 20 columns · showing 5 × 8</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>reservoir_id</th>
          <th>reservoir_name</th>
          <th>date</th>
          <th class="num">level_m</th>
          <th class="num">storage_bcm</th>
          <th class="num">storage_pct</th>
          <th class="num">live_cap_bcm</th>
          <th class="num">normal_10yr_storage_bcm</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>A00624</td>
          <td>Pulichintala</td>
          <td>2026-12-10</td>
          <td class="num">47.51</td>
          <td class="num">0.326</td>
          <td class="num">25.08</td>
          <td class="num">1.300</td>
          <td class="num">0.749</td>
        </tr>
        <tr>
          <td>1</td>
          <td>D00557</td>
          <td>Srisailam</td>
          <td>2026-12-10</td>
          <td class="num">249.78</td>
          <td class="num">1.049</td>
          <td class="num">17.45</td>
          <td class="num">6.013</td>
          <td class="num">3.758</td>
        </tr>
        <tr>
          <td>2</td>
          <td>D00611</td>
          <td>Priyadarshini Jurala</td>
          <td>2026-12-10</td>
          <td class="num">316.08</td>
          <td class="num">0.045</td>
          <td class="num">26.79</td>
          <td class="num">0.168</td>
          <td class="num">0.134</td>
        </tr>
        <tr>
          <td>3</td>
          <td>D00690</td>
          <td>Nagarjuna Sagar</td>
          <td>2026-12-10</td>
          <td class="num">161.39</td>
          <td class="num">1.005</td>
          <td class="num">19.68</td>
          <td class="num">5.108</td>
          <td class="num">3.378</td>
        </tr>
        <tr>
          <td>4</td>
          <td>D00978</td>
          <td>Veer Dam</td>
          <td>2026-12-10</td>
          <td class="num">573.88</td>
          <td class="num">0.117</td>
          <td class="num">43.80</td>
          <td class="num">0.266</td>
          <td class="num">0.203</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

Pass a reservoir name with `start=` and `end=` to retrieve a multi-year weekly time series, or call `wris.reservoir()` with no arguments for a national snapshot across all monitored CWC reservoirs:

```python
import wrislib as wris

tehri = wris.reservoir("Tehri", start=2015, end=2025)
national = wris.reservoir()
```

## History and Bulletins

India's long-term reservoir record spans two official systems. India-WRIS archives daily historical observations starting in 1991 for CWC reservoirs, with a portal blackout between `2024-05-27` and `2025-05-26` and a final CWC daily update on `2025-07-11`. CWC weekly bulletins publish Thursday snapshots across the monitored CWC network from `2024-05-24` onward.

Under the defaults (`source="auto"`, `freq="weekly"`), `wris.reservoir()` aligns historical India-WRIS daily observations to weekly Thursday dates and joins them with CWC weekly bulletins. The combined output provides a continuous weekly series from 1991 to the present, with official bulletins taking precedence wherever both sources overlap.

<figure class="diagram-figure">
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 284" role="img" aria-label="Reservoir storage multi-source timeline from 1991 to present">
  <text x="24" y="26" font-family="Inter, sans-serif" font-size="10" font-weight="700" letter-spacing="0.08em" fill="var(--ed-muted, #64748b)">COMBINING INDIA-WRIS HISTORY AND CWC BULLETINS · source="auto", freq="weekly"</text>

  <line x1="204" y1="46" x2="204" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>
  <line x1="454" y1="46" x2="454" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>
  <line x1="588" y1="46" x2="588" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>
  <line x1="646" y1="46" x2="646" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>
  <line x1="748" y1="46" x2="748" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>

  <text x="24" y="76" font-family="Inter, sans-serif" font-size="12" font-weight="600" fill="var(--ed-text-strong, #0f172a)">India-WRIS History</text>
  <text x="24" y="92" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Daily · CWC reservoirs</text>

  <rect x="204" y="64" width="250" height="32" rx="5" fill="var(--ed-accent-soft, #eef5fb)" stroke="var(--ed-accent-mid, #1d6fa5)" stroke-width="1.2"/>
  <text x="329" y="84" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10.5" font-weight="600" fill="var(--ed-accent, #0f4c81)">1991-01-01 – 2024-05-26</text>

  <text x="521" y="57" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="9" fill="var(--ed-warn-fg, #b45309)">2024-05-27 – 2025-05-26</text>
  <rect x="456" y="64" width="130" height="32" rx="5" fill="var(--ed-warn-bg, #fffbeb)" stroke="var(--ed-warn-fg, #b45309)" stroke-width="1.2" stroke-dasharray="5 3"/>
  <text x="521" y="84" text-anchor="middle" font-family="Inter, sans-serif" font-size="10.5" font-weight="600" fill="var(--ed-warn-fg, #b45309)">1-yr blackout</text>

  <rect x="590" y="64" width="56" height="32" rx="5" fill="var(--ed-accent-soft, #eef5fb)" stroke="var(--ed-accent-mid, #1d6fa5)" stroke-width="1.2"/>
  <text x="618" y="84" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="9.5" font-weight="600" fill="var(--ed-accent, #0f4c81)">May–Jul</text>
  <text x="650" y="84" font-family="Inter, sans-serif" font-size="9.5" fill="var(--ed-muted, #64748b)">Ends Jul 11, 2025</text>

  <text x="24" y="142" font-family="Inter, sans-serif" font-size="12" font-weight="600" fill="var(--ed-text-strong, #0f172a)">CWC Weekly Bulletins</text>
  <text x="24" y="158" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Thursdays · CWC reservoirs</text>

  <rect x="450" y="130" width="298" height="34" rx="5" fill="var(--ed-water, #0284c7)"/>
  <text x="599" y="151" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10.5" font-weight="600" fill="#ffffff">2024-05-24 – Present</text>

  <path d="M 590 168 L 590 176 L 646 176 L 646 168" fill="none" stroke="var(--ed-accent, #0f4c81)" stroke-width="1.2"/>
  <line x1="618" y1="176" x2="618" y2="184" stroke="var(--ed-accent, #0f4c81)" stroke-width="1.2"/>
  <rect x="516" y="182" width="204" height="18" rx="9" fill="var(--ed-accent-soft, #eef5fb)"/>
  <text x="618" y="194" text-anchor="middle" font-family="Inter, sans-serif" font-size="10" font-weight="600" fill="var(--ed-accent, #0f4c81)">Bulletin takes priority in overlap</text>

  <text x="24" y="220" font-family="JetBrains Mono, monospace" font-size="11.5" font-weight="700" fill="var(--ed-accent, #0f4c81)">wris.reservoir()</text>
  <text x="24" y="236" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Continuous weekly output</text>

  <path d="M 210 208 L 450 208 L 450 242 L 210 242 Q 204 242 204 236 L 204 214 Q 204 208 210 208 Z" fill="var(--ed-accent, #0f4c81)"/>
  <path d="M 450 208 L 742 208 Q 748 208 748 214 L 748 236 Q 748 242 742 242 L 450 242 Z" fill="var(--ed-water, #0284c7)"/>
  <line x1="450" y1="208" x2="450" y2="242" stroke="var(--ed-surface, #ffffff)" stroke-width="1.5"/>

  <text x="327" y="229" text-anchor="middle" font-family="Inter, sans-serif" font-size="10.5" font-weight="600" fill="#ffffff">WRIS weekly (1991 – May 2024)</text>
  <text x="599" y="229" text-anchor="middle" font-family="Inter, sans-serif" font-size="10.5" font-weight="600" fill="#ffffff">CWC bulletins (May 2024 – Present)</text>

  <line x1="204" y1="250" x2="748" y2="250" stroke="var(--ed-border-strong, #cbd5e1)" stroke-width="1.2"/>
  <line x1="322" y1="245" x2="328" y2="255" stroke="var(--ed-border-strong, #cbd5e1)" stroke-width="1.2"/>
  <line x1="328" y1="245" x2="334" y2="255" stroke="var(--ed-border-strong, #cbd5e1)" stroke-width="1.2"/>

  <text x="204" y="268" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10" fill="var(--ed-muted, #64748b)">1991</text>
  <text x="454" y="268" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10" fill="var(--ed-muted, #64748b)">May 2024</text>
  <text x="588" y="268" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10" fill="var(--ed-muted, #64748b)">May 2025</text>
  <text x="646" y="268" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10" fill="var(--ed-muted, #64748b)">Jul 2025</text>
  <text x="748" y="268" text-anchor="end" font-family="JetBrains Mono, monospace" font-size="10" font-weight="600" fill="var(--ed-water, #0284c7)">Present</text>
</svg>
<figcaption>Historical India-WRIS daily rows (1991 to May 2024) are aligned to weekly Thursday dates and joined with CWC weekly bulletins (May 2024 to present), bridging the 2024 to 2025 portal blackout and prioritizing official bulletins across the May to July 2025 overlap.</figcaption>
</figure>

## Finding Reservoirs

Browse monitored CWC reservoirs with `wris.reservoirs()`, or list covered states, districts, basins, and sub-basins with `wris.locations()`. The `has_wris_history` column distinguishes reservoirs with historical India-WRIS records (`True`) from bulletin-only additions tracked from May 2024 onward (`False`).

=== "Reservoirs"

    ```python
    import wrislib as wris

    all_dams = wris.reservoirs()
    krishna_dams = wris.reservoirs(basin="Krishna")
    sagar_dams = wris.reservoirs(search="sagar")
    ```

=== "Basins and States"

    ```python
    import wrislib as wris

    covered_states = wris.locations("reservoir")
    covered_basins = wris.locations("reservoir", level="basin")
    krishna_subs = wris.locations("reservoir", basin="Krishna")
    ```

=== "By Area"

    ```python
    import wrislib as wris

    nearby_dams = wris.reservoirs(near=(16.5, 76.0, 150.0))
    in_box = wris.reservoirs(bbox=(74.0, 15.0, 77.5, 18.0))
    in_watershed = wris.reservoirs(geometry="watershed.geojson")
    ```

    To download storage directly without listing reservoirs first, pass `near=`, `bbox=`, or `geometry=` straight to `wris.reservoir()`.

Preview of `wris.reservoirs(basin="Krishna")` showing National Register of Large Dams (NRLD) identifiers, live capacity, historical India-WRIS coverage, and `ffs_station_code` links for dams that also report hourly operations:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

krishna_catalog = wris.reservoirs(basin="Krishna")
cols = [
    "reservoir_id", "reservoir_name", "state", "frl_m",
    "live_cap_bcm", "has_wris_history", "ffs_station_code",
]
krishna_catalog[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">31 rows × 13 columns · showing 5 × 7</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>reservoir_id</th>
          <th>reservoir_name</th>
          <th>state</th>
          <th class="num">frl_m</th>
          <th class="num">live_cap_bcm</th>
          <th>has_wris_history</th>
          <th>ffs_station_code</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>D04310</td>
          <td>Almatti</td>
          <td>Karnataka</td>
          <td class="num">519.60</td>
          <td class="num">3.105</td>
          <td>True</td>
          <td>001-LKDHYD</td>
        </tr>
        <tr>
          <td>1</td>
          <td>D06014</td>
          <td>Bennithora</td>
          <td>Karnataka</td>
          <td class="num">438.89</td>
          <td class="num">0.141</td>
          <td>False</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>2</td>
          <td>D04426</td>
          <td>Bhadra</td>
          <td>Karnataka</td>
          <td class="num">657.76</td>
          <td class="num">1.785</td>
          <td>True</td>
          <td>0037-CDBNG</td>
        </tr>
        <tr>
          <td>3</td>
          <td>D03019</td>
          <td>Bhama Askhed</td>
          <td>Maharashtra</td>
          <td class="num">671.50</td>
          <td class="num">0.217</td>
          <td>True</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>4</td>
          <td>D03192</td>
          <td>Bhatghar</td>
          <td>Maharashtra</td>
          <td class="num">623.28</td>
          <td class="num">0.673</td>
          <td>True</td>
          <td><span class="na">None</span></td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

See [Finding Stations](../user-guide/discovery.md) for full lookup options, or browse reservoirs visually in the [Explorer](../explorer.md).

## Downloading Data

Pass a reservoir name, an NRLD `reservoir_id`, geographic filters (`basin=`, `sub_basin=`, `state=`, `district=`), or area filters (`near=`, `bbox=`, `geometry=`). Every name and geographic filter accepts a single string, list, or pandas `Series`. Omit both `start=` and `end=` to download the latest CWC weekly snapshot, or pass `start=` for a historical time series (omitting `end=` fetches through today).

=== "Name and ID"

    ```python
    import wrislib as wris

    tehri = wris.reservoir("Tehri", start=2015, end=2025)
    tehri_id = wris.reservoir("D00742", start=2023, end=2023)
    pair = wris.reservoir(["Bhakra", "KRS"], start=2020, end=2025)
    ```

=== "Latest"

    ```python
    import wrislib as wris

    national = wris.reservoir()
    tehri = wris.reservoir("Tehri")
    krishna = wris.reservoir(basin="Krishna")
    ```

=== "Basin and State"

    ```python
    import wrislib as wris

    krishna = wris.reservoir(basin="Krishna", start=2023, end=2025)
    karnataka = wris.reservoir(state="Karnataka", start=2023, end=2023)
    ```

=== "By Area"

    ```python
    import wrislib as wris

    nearby = wris.reservoir(near=(16.5, 76.0, 150.0))
    in_box = wris.reservoir(
        bbox=(74.0, 15.0, 77.5, 18.0),
        start=2024,
        end=2025,
    )
    in_watershed = wris.reservoir(geometry="watershed.geojson")
    ```

=== "Daily"

    ```python
    import wrislib as wris

    almatti_daily = wris.reservoir(
        "Almatti",
        start="2020-01-01",
        end="2024-05-26",
        freq="daily",
    )
    ```

=== "Agencies"

    ```python
    import wrislib as wris

    andhra = wris.reservoir(
        state="Andhra Pradesh",
        agency="APWRIMS",
        start="2023-06-01",
        end="2023-10-31",
        freq="daily",
    )
    gujarat = wris.reservoir(
        state="Gujarat",
        agency="Gujarat",
        start=2022,
        end=2022,
        freq="daily",
    )
    ```

Pass `near=(lat, lon, radius_km)` for a search radius in kilometres or `bbox=(min_lon, min_lat, max_lon, max_lat)` for a latitude/longitude box. `geometry=` accepts a `.geojson`, `.shp`, or `.gpkg` file, a `GeoDataFrame`, a `GeoSeries`, or a Shapely polygon.

`name=` matches standard reservoir names, aliases (`"Bhakra"`, `"KRS"`), and NRLD IDs (`"D00742"`), stripping `"Dam"` or `"Reservoir"` suffixes; basin aliases (`"Kaveri"` to `"Cauvery"`) resolve automatically. Unknown names raise `LocationNotFoundError`, ambiguous matches raise `AmbiguousLocationError` (narrow with `state=` or `basin=`), and valid filters matching zero dams raise `DataNotAvailableError`. Omit all filters to download data for all monitored CWC reservoirs.

### Frequency, Source, and Agency

| Parameter | Default | What it does |
| --- | --- | --- |
| `freq` | `"weekly"` | `"weekly"` returns weekly series stamped to Thursdays; `"daily"` returns original India-WRIS daily records (incompatible with `source="bulletin"`). |
| `source` | `"auto"` | `"auto"` combines India-WRIS and CWC bulletins; `"wris"` restricts to India-WRIS history; `"bulletin"` restricts to CWC weekly bulletins (`2024-05-24` to present). |
| `agency` | `"CWC"` | Reporting agency. Any non-`"CWC"` value is passed directly as an India-WRIS agency name (such as `"APWRIMS"` or `"Gujarat"`) for state-managed reservoirs. |
| `out` | `None` | Saves the returned table directly to `.parquet`, `.csv`, `.json`, or `.geojson`. |

Passing `end=` without `start=`, or omitting `start=` with `freq="daily"`, `source="wris"`, or a non-CWC `agency=`, raises `ValueError`.

For non-CWC state agencies, pass `freq="daily"` to keep original daily records rather than weekly Thursday aggregates. Non-CWC records on India-WRIS generally lack coordinates and basin labels, so combining a non-CWC `agency=` with `near=`, `bbox=`, `geometry=`, `basin=`, or `sub_basin=` emits a `UserWarning` and may return an empty table. Built-in reservoir lookup (`wris.reservoirs()`, aliases, NRLD IDs), omitting dates, and `source="bulletin"` apply only to `agency="CWC"`.

See [`wris.reservoir()`](../reference/api.md#wrisreservoir) for caching, offline, and connection options.

!!! warning "CWC Daily History Cutoff and Blackout"
    Requesting `freq="daily"` wholly inside the `2024-05-27` to `2025-05-26` blackout, after `2025-07-11`, or for bulletin-only reservoirs (`has_wris_history=False`) raises `DataNotAvailableError`. Spans overlapping `2024-05-27` to `2025-05-26` emit a `UserWarning`, and spans crossing `2025-07-11` warn and truncate at `2025-07-11`. Use the default `freq="weekly"` for continuous coverage or [Reservoir Operations](reservoir-operations.md) for current hourly data.

## Working with Results

Compare live storage against 10-year normals, reshape into tables with dates as rows and reservoirs as columns, summarize by season, or export reservoir tables and files.

### Storage Chart

Compare live storage against the 10-year seasonal normal across major river basins or inspect individual dams within a single basin using the latest weekly snapshot.

=== "By Basin"

    <div class="io-pair">

    ```python
    import matplotlib.pyplot as plt
    import wrislib as wris

    snapshot = wris.reservoir()
    cols = [
        "storage_bcm", "live_cap_bcm", "normal_10yr_storage_bcm",
    ]
    by_basin = (
        snapshot.groupby("basin", as_index=False)[cols]
        .sum()
        .nlargest(8, "live_cap_bcm")
    )
    by_basin["pct"] = (
        100 * by_basin["storage_bcm"] / by_basin["live_cap_bcm"]
    )
    by_basin["norm_pct"] = (
        100
        * by_basin["normal_10yr_storage_bcm"]
        / by_basin["live_cap_bcm"]
    )
    by_basin = by_basin.sort_values("pct")

    fig, ax = plt.subplots(figsize=(7.6, 3.8))
    ax.barh(
        by_basin["basin"], by_basin["pct"],
        label="Storage (% capacity)",
    )
    ax.scatter(
        by_basin["norm_pct"], by_basin["basin"],
        marker="D", zorder=3, label="10-year normal",
    )
    ax.set_xlabel("Live storage (% capacity)")
    ax.legend(frameon=False)
    ```

    <div class="io-output">

    <div class="io-plot">

    <img src="../assets/plots/res-basin-light.png#only-light" alt="Live storage as a percentage of capacity across the eight largest Indian river basins compared against 10-year normals">
    <img src="../assets/plots/res-basin-dark.png#only-dark" alt="Live storage as a percentage of capacity across the eight largest Indian river basins compared against 10-year normals">

    </div>

    </div>

    </div>

=== "Within a Basin"

    <div class="io-pair">

    ```python
    import matplotlib.pyplot as plt
    import wrislib as wris

    krishna = wris.reservoir(basin="Krishna")
    top6 = (
        krishna.nlargest(6, "live_cap_bcm")
        .sort_values("live_cap_bcm")
    )

    fig, ax = plt.subplots(figsize=(7.6, 3.8))
    ax.barh(
        top6["reservoir_name"], top6["live_cap_bcm"],
        alpha=0.25, label="Live capacity",
    )
    ax.barh(
        top6["reservoir_name"], top6["storage_bcm"],
        label="Live storage",
    )
    ax.scatter(
        top6["normal_10yr_storage_bcm"], top6["reservoir_name"],
        marker="D", zorder=3, label="10-year normal",
    )
    ax.set_xlabel("Live storage (BCM)")
    ax.legend(frameon=False)
    ```

    <div class="io-output">

    <div class="io-plot">

    <img src="../assets/plots/res-krishna-light.png#only-light" alt="Live storage, total live capacity, and 10-year normal for the six largest reservoirs in the Krishna basin">
    <img src="../assets/plots/res-krishna-dark.png#only-dark" alt="Live storage, total live capacity, and 10-year normal for the six largest reservoirs in the Krishna basin">

    </div>

    </div>

    </div>

### Reshaping and Seasonal Summaries

Pivot storage series into a table with dates as rows and reservoirs as columns, or compute India Meteorological Department (IMD) seasonal summaries.

=== "Dates as Rows, Reservoirs as Columns"

    ```python
    import wrislib as wris

    krishna = wris.reservoir(basin="Krishna", start=2020, end=2025)
    storage_pct = wris.to_wide(
        krishna,
        value_col="storage_pct",
        columns_col="reservoir_name",
    )
    monthly_pct = wris.to_wide(
        krishna,
        value_col="storage_pct",
        columns_col="reservoir_name",
        freq="ME",
    )
    ```

=== "Seasonal Summary"

    ```python
    import wrislib as wris

    krishna = wris.reservoir(basin="Krishna", start=2020, end=2025)
    seasonal = wris.seasonal_summary(
        krishna,
        value_col="storage_bcm",
        pivot=True,
    )
    ```

### Exporting Data

Convert reservoir results to a `GeoDataFrame` for mapping with `wris.to_geodataframe()`, or save directly to a file with `out=` or `wris.export()` (`.parquet`, `.csv`, `.json`, or `.geojson`):

```python
import wrislib as wris

krishna = wris.reservoir(
    basin="Krishna",
    out="outputs/krishna_latest.parquet",
)
gdf = wris.to_geodataframe(krishna)
wris.export(krishna, "outputs/krishna_latest.geojson")
```

## Output Columns

`wris.reservoir()` returns a 20-column `pandas.DataFrame` (plus `distance_km` on `near=` queries) sorted by `reservoir_id`, `reservoir_name`, `state`, `district`, and `date`. Volumes are reported in Billion Cubic Metres (<span class="unit-pill">BCM</span>; `1 BCM = 1,000 MCM ≈ 35.31 TMC`) and elevations in metres above Mean Sea Level (<span class="unit-pill">m MSL</span>).

| Column | Type | Unit | Description |
| --- | --- | --- | --- |
| `reservoir_id` | <code>str &#124; None</code> | — | Official NRLD reservoir ID (e.g. `D00742`; `None` for state agencies) |
| `reservoir_name` | `str` | — | Standard reservoir name |
| `date` | `datetime64[ns]` | — | Weekly Thursday date or daily observation date |
| `level_m` | `float64` | <span class="unit-pill">m MSL</span> | Water surface elevation above Mean Sea Level |
| `storage_bcm` | `float64` | <span class="unit-pill">BCM</span> | Current live storage volume |
| `storage_pct` | `float64` | <span class="unit-pill">%</span> | Live storage as a percentage of `live_cap_bcm` |
| `live_cap_bcm` | `float64` | <span class="unit-pill">BCM</span> | Live storage capacity at Full Reservoir Level (FRL) |
| `frl_m` | `float64` | <span class="unit-pill">m MSL</span> | Full Reservoir Level elevation |

??? info "All Output Columns (20 base columns + distance_km)"

    <p class="schema-group-title">Identifiers and Time</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `reservoir_id` | <code>str &#124; None</code> | Official NRLD dam identifier (`D00742` for Tehri; `None` for non-CWC state agencies) |
    | `reservoir_name` | `str` | Standardized reservoir name |
    | `date` | `datetime64[ns]` | Observation date or weekly Thursday stamp |
    | `raw_name` | <code>str &#124; None</code> | Original reservoir name reported by the source |

    <p class="schema-group-title">Water Level and Storage</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `level_m` | `float64` | Water surface elevation (<span class="unit-pill">m MSL</span>) |
    | `storage_bcm` | `float64` | Current live storage (<span class="unit-pill">BCM</span>; `1 BCM = 1,000 MCM ≈ 35.31 TMC`) |
    | `storage_pct` | `float64` | Percentage of live capacity (CWC-reported on bulletin rows; computed as `100 × storage_bcm / live_cap_bcm` rounded to two decimals when missing and `live_cap_bcm > 0`) |
    | `live_cap_bcm` | `float64` | Live storage capacity at Full Reservoir Level (<span class="unit-pill">BCM</span>) |
    | `frl_m` | `float64` | Full Reservoir Level elevation (<span class="unit-pill">m MSL</span>) |

    <p class="schema-group-title">Benchmark Comparisons</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `last_year_storage_bcm` | `float64` | Same-week live storage from the previous year (<span class="unit-pill">BCM</span>; populated on bulletin rows, `NaN` on WRIS rows) |
    | `normal_10yr_storage_bcm` | `float64` | 10-year normal live storage for that calendar week (<span class="unit-pill">BCM</span>; populated on bulletin rows, `NaN` on WRIS rows) |

    <p class="schema-group-title">Location and Source</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `agency` | `str` | Reporting agency (`"CWC"`, `"APWRIMS"`, `"Gujarat"`, etc.) |
    | `state` | <code>str &#124; None</code> | State or Union Territory name |
    | `district` | <code>str &#124; None</code> | District name |
    | `basin` | <code>str &#124; None</code> | River basin name |
    | `sub_basin` | <code>str &#124; None</code> | River sub-basin name |
    | `latitude` | `float64` | Dam latitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `longitude` | `float64` | Dam longitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `source` | `str` | Data source: `"rsms_bulletin"`, `"cwc_bulletin"`, or `"wris"` |
    | `cadence` | `str` | Observation frequency: `"weekly"` or `"daily"` |
    | `distance_km` | `float64` | Great-circle distance in km (attached only on `near=` queries) |

See [Data Sources](../reference/data-sources.md) and [Caching and Settings](../user-guide/caching-config.md) for weekly alignment, portal details, caching, and download details (`df.attrs`).

## Data Notes

- **Missing values:** Missing reported values remain `NaN` and are never zero-filled.
- **Storage percentage:** Bulletin rows preserve CWC's reported `storage_pct` when present; when missing (including India-WRIS rows), `wrislib` calculates `100 × storage_bcm / live_cap_bcm` (rounded to two decimals) if `live_cap_bcm > 0`, and leaves `NaN` when `storage_bcm` is missing or `live_cap_bcm` is missing or `<= 0`.
- **Capacity-curve revisions:** From `2025-05-01`, CWC revised elevation-storage curves for 14 reservoirs (`Bhadra`, `Chaskaman`, `Ghataprabha`, `Jirgo`, `Kaddam`, `Kangsabati`, `Malaprabha`, `Mayurakshi`, `Omkareshwar`, `Panchet Hill`, `Shetrunji`, `Singur`, `Somasila`, and `Tenughat`); account for this step in multi-year trend comparisons.
- **Monsoon flood cushion:** Four Damodar Valley Corporation (DVC) flood-control reservoirs (`Maithon`, `Panchet Hill`, `Konar`, and `Tilaiya`) temporarily store floodwater above Full Reservoir Level (FRL) up to Maximum Water Level (MWL) during the monsoon, so `level_m > frl_m` and `storage_pct > 100` can occur during peak monsoon.

## See Also

- [Reservoir Operations](reservoir-operations.md): hourly and sub-daily inflow, outflow, rainfall, and operational storage from CWC's Flood Forecast System.
- [Explorer](../explorer.md): browse monitored reservoirs on a map and copy ready-to-run `wris.reservoir()` code.
- [Finding Stations](../user-guide/discovery.md): look up basins, states, reservoirs, stations, and area filters.
- [Reshaping and Export](../user-guide/transforms-export.md): pivot tables with dates as rows and reservoirs as columns, compute IMD seasonal summaries, convert to GeoDataFrames, and export files.
- [Caching and Settings](../user-guide/caching-config.md): manage local caching, offline mode, and session settings.
- [API Reference](../reference/api.md#wrisreservoir): all arguments, returned columns, and error types for `wris.reservoir()`.
- [Data Sources](../reference/data-sources.md): India-WRIS and CWC portal coverage, timelines, and known data notes.
