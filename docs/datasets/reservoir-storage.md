# Reservoir Storage

<p class="page-lead">
Water surface elevation and live storage across 178 Central Water Commission (CWC) reservoirs and state agencies, combined into a continuous weekly series from 1991 to the present.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Metrics</span>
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
    <span class="glance-value">178 CWC dams</span>
    <span class="glance-sub">1991–present · plus state agencies</span>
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
    "normal_10yr_storage_bcm", "qc_flag",
]
krishna[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">31 rows × 21 columns · showing 5 × 9</span>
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
          <th>qc_flag</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>A00624</td>
          <td>Pulichintala</td>
          <td>2026-12-03</td>
          <td class="num">48.21</td>
          <td class="num">0.395</td>
          <td class="num">30.39</td>
          <td class="num">1.300</td>
          <td class="num">0.770</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>1</td>
          <td>D00557</td>
          <td>Srisailam</td>
          <td>2026-12-03</td>
          <td class="num">250.70</td>
          <td class="num">1.114</td>
          <td class="num">18.53</td>
          <td class="num">6.013</td>
          <td class="num">3.899</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>2</td>
          <td>D00611</td>
          <td>Priyadarshini Jurala</td>
          <td>2026-12-03</td>
          <td class="num">316.14</td>
          <td class="num">0.048</td>
          <td class="num">28.57</td>
          <td class="num">0.168</td>
          <td class="num">0.140</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>3</td>
          <td>D00690</td>
          <td>Nagarjuna Sagar</td>
          <td>2026-12-03</td>
          <td class="num">161.57</td>
          <td class="num">1.039</td>
          <td class="num">20.34</td>
          <td class="num">5.108</td>
          <td class="num">3.558</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>4</td>
          <td>D00978</td>
          <td>Veer Dam</td>
          <td>2026-12-03</td>
          <td class="num">573.69</td>
          <td class="num">0.113</td>
          <td class="num">42.52</td>
          <td class="num">0.266</td>
          <td class="num">0.218</td>
          <td><span class="na">None</span></td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

Pass a reservoir name with `start=` and `end=` to retrieve a multi-year weekly trajectory, or call `wris.reservoir()` with no arguments for a national snapshot across all 178 CWC reservoirs:

```python
import wrislib as wris

tehri = wris.reservoir("Tehri", start=2015, end=2025)
national = wris.reservoir()
```

## History and Bulletins

India's long-term reservoir record is split across two official systems. India-WRIS archives daily historical observations starting in 1991 for 150 CWC reservoirs, with an upstream blackout between `2024-05-27` and `2025-05-26` and a final CWC daily update on `2025-07-11`. CWC weekly bulletins publish Thursday snapshots across all 178 monitored reservoirs from `2024-05-24` onward.

Under the defaults (`source="auto"`, `freq="weekly"`), `wris.reservoir()` aligns historical India-WRIS daily observations to weekly Thursday dates and joins them with CWC weekly bulletins. The combined output provides a continuous weekly series from 1991 to the present, with official bulletins taking precedence wherever both sources overlap.

<figure class="diagram-figure">
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 284" role="img" aria-label="Reservoir storage multi-source timeline from 1991 to present">
  <text x="24" y="26" font-family="Inter, sans-serif" font-size="10" font-weight="700" letter-spacing="0.08em" fill="var(--ed-muted, #64748b)">MULTI-SOURCE ALIGNMENT · source="auto", freq="weekly"</text>

  <line x1="204" y1="46" x2="204" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>
  <line x1="454" y1="46" x2="454" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>
  <line x1="588" y1="46" x2="588" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>
  <line x1="646" y1="46" x2="646" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>
  <line x1="748" y1="46" x2="748" y2="246" stroke="var(--ed-border, #e2e8f0)" stroke-width="1" stroke-dasharray="3 3"/>

  <text x="24" y="76" font-family="Inter, sans-serif" font-size="12" font-weight="600" fill="var(--ed-text-strong, #0f172a)">India-WRIS History</text>
  <text x="24" y="92" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Daily · 150 CWC reservoirs</text>

  <rect x="204" y="64" width="250" height="32" rx="5" fill="var(--ed-accent-soft, #eef5fb)" stroke="var(--ed-accent-mid, #1d6fa5)" stroke-width="1.2"/>
  <text x="329" y="84" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10.5" font-weight="600" fill="var(--ed-accent, #0f4c81)">1991-01-01 — 2024-05-26</text>

  <text x="521" y="57" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="9" fill="var(--ed-warn-fg, #b45309)">2024-05-27 – 2025-05-26</text>
  <rect x="456" y="64" width="130" height="32" rx="5" fill="var(--ed-warn-bg, #fffbeb)" stroke="var(--ed-warn-fg, #b45309)" stroke-width="1.2" stroke-dasharray="5 3"/>
  <text x="521" y="84" text-anchor="middle" font-family="Inter, sans-serif" font-size="10.5" font-weight="600" fill="var(--ed-warn-fg, #b45309)">1-yr blackout</text>

  <rect x="590" y="64" width="56" height="32" rx="5" fill="var(--ed-accent-soft, #eef5fb)" stroke="var(--ed-accent-mid, #1d6fa5)" stroke-width="1.2"/>
  <text x="618" y="84" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10" font-weight="600" fill="var(--ed-accent, #0f4c81)">Tail</text>
  <text x="650" y="84" font-family="Inter, sans-serif" font-size="9.5" fill="var(--ed-muted, #64748b)">Ends Jul 11, 2025</text>

  <text x="24" y="138" font-family="Inter, sans-serif" font-size="12" font-weight="600" fill="var(--ed-text-strong, #0f172a)">CWC Weekly Bulletins</text>
  <text x="24" y="154" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ed-muted, #64748b)">Thursdays · 178 reservoirs</text>
  <text x="24" y="168" font-family="Inter, sans-serif" font-size="10" font-weight="500" fill="var(--ed-water, #0284c7)">Hosted weekly archive</text>

  <rect x="450" y="130" width="298" height="34" rx="5" fill="var(--ed-water, #0284c7)"/>
  <text x="599" y="151" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="10.5" font-weight="600" fill="#ffffff">2024-05-24 — Present</text>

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
<figcaption>Historical India-WRIS daily rows (1991–May 2024) are aligned to weekly Thursday dates and joined with CWC weekly bulletins (May 2024–present), bridging the 2024–2025 blackout and prioritizing official bulletins across the May–July 2025 overlap.</figcaption>
</figure>

## Discovery

`wris.reservoirs()` and `wris.locations()` run offline. Of the 178 CWC reservoirs, 150 have historical India-WRIS records (`has_wris_history=True`) and 28 are bulletin-only from May 2024 onward (`has_wris_history=False`).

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

=== "Near a Point"

    ```python
    import wrislib as wris

    nearby_dams = wris.reservoirs(near=(16.5, 76.0, 150.0))
    in_box = wris.reservoirs(bbox=(74.0, 15.0, 77.5, 18.0))
    ```

    To fetch storage directly without inspecting the catalog first, pass `near=` or `bbox=` straight to `wris.reservoir()`.

Preview of `wris.reservoirs(basin="Krishna")` showing NRLD identifiers, live capacity, historical WRIS coverage, and `ffs_station_code` links for dams that also report hourly operations:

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

See [Discovery](../user-guide/discovery.md) for full lookup options, or browse reservoirs visually in the [Explorer](../explorer.md).

## Querying Data

Pass a reservoir name, an NRLD `reservoir_id`, geographic filters (`basin=`, `sub_basin=`, `state=`, `district=`), or spatial filters (`near=`, `bbox=`). Every name and geographic selector accepts a single string, list, or pandas `Series`. Omit both `start=` and `end=` to fetch the latest CWC weekly snapshot, or pass `start=` for a historical time series (omitting `end=` fetches through today).

=== "Name / ID"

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

=== "Basin / State"

    ```python
    import wrislib as wris

    krishna = wris.reservoir(basin="Krishna", start=2023, end=2025)
    karnataka = wris.reservoir(state="Karnataka", start=2023, end=2023)
    ```

=== "Spatial"

    ```python
    import wrislib as wris

    nearby = wris.reservoir(near=(16.5, 76.0, 150.0))
    in_box = wris.reservoir(
        bbox=(74.0, 15.0, 77.5, 18.0),
        start=2024,
        end=2025,
    )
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

### Options

| Option | Default | Behavior |
| --- | --- | --- |
| `freq` | `"weekly"` | `"weekly"` returns weekly series stamped to Thursdays; `"daily"` returns native India-WRIS daily rows (incompatible with `source="bulletin"`). |
| `source` | `"auto"` | `"auto"` combines India-WRIS and CWC bulletins; `"wris"` restricts to India-WRIS history; `"bulletin"` restricts to CWC weekly bulletins (`2024-05-24`–present). |
| `agency` | `"CWC"` | Reporting agency. Any non-`"CWC"` value is passed directly as an India-WRIS agency name (such as `"APWRIMS"` or `"Gujarat"`) for state-managed reservoirs. |
| `out` | `None` | Exports the returned table directly to `.parquet`, `.csv`, `.json`, or `.geojson`. |

Passing `end=` without `start=`, or omitting `start=` with `freq="daily"`, `source="wris"`, or a non-CWC `agency=`, raises `ValueError`.

See [`wris.reservoir()`](../reference/api.md#wrisreservoir) for caching, offline, and client parameters.

!!! note "Name and Scope Resolution"
    `name=` matches standard reservoir names, aliases (`"Bhakra"`, `"KRS"`), and NRLD IDs (`"D00742"`), stripping `"Dam"` or `"Reservoir"` suffixes; basin aliases (`"Kaveri"` to `"Cauvery"`) resolve automatically. Unknown names raise `LocationNotFoundError`, ambiguous matches raise `AmbiguousLocationError` (narrow with `state=` or `basin=`), and valid filters matching zero dams raise `DataNotAvailableError`. Omit all filters to query all 178 CWC reservoirs.

!!! warning "CWC Daily History Cutoff and Blackout"
    India-WRIS CWC daily history covers 150 matched reservoirs across three intervals: continuous records from `1991-01-01` to `2024-05-26`, an upstream blackout from `2024-05-27` to `2025-05-26`, and a short tail from `2025-05-27` to `2025-07-11`. Requesting `freq="daily"` wholly inside the blackout, after `2025-07-11`, or for the 28 bulletin-only reservoirs raises `DataNotAvailableError`; spans overlapping `2024-05-27`–`2025-05-26` emit a `UserWarning`, and spans crossing `2025-07-11` warn and truncate there. Use default `freq="weekly"` for continuous coverage or [Reservoir Operations](reservoir-operations.md) for current hourly data.

!!! note "State Agencies"
    For non-CWC agencies, pass `freq="daily"` to keep native daily rows rather than weekly Thursday aggregates. Non-CWC state records on India-WRIS generally lack coordinates and basin labels, so combining a non-CWC `agency=` with `near=`, `bbox=`, `basin=`, or `sub_basin=` emits a `UserWarning` and may return an empty table. Bundled registry features (`wris.reservoirs()`, aliases, NRLD IDs), omitting dates, and `source="bulletin"` apply only to `agency="CWC"`.

## Working with Results

Filter on `qc_flag` first, then chart storage benchmarks, reshape into wide matrices, summarize by season, or export to disk.

### Storage Chart

Compare live storage against the 10-year seasonal normal across major river basins or inspect individual dams within a single basin using the latest weekly snapshot.

=== "By Basin"

    <div class="io-pair">

    ```python
    import matplotlib.pyplot as plt
    import wrislib as wris

    snapshot = wris.reservoir()
    unflagged = snapshot[snapshot["qc_flag"].isna()]
    cols = [
        "storage_bcm", "live_cap_bcm", "normal_10yr_storage_bcm",
    ]
    by_basin = (
        unflagged.groupby("basin", as_index=False)[cols]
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

### Reshaping and Export

Use built-in hydrological transforms to pivot reservoirs into a date-by-dam matrix, compute IMD seasonal summaries, build a `GeoDataFrame`, or write files directly to disk.

=== "Wide Matrix"

    ```python
    import wrislib as wris

    krishna = wris.reservoir(basin="Krishna", start=2020, end=2025)
    unflagged = krishna[krishna["qc_flag"].isna()]
    storage_pct = wris.to_wide(
        unflagged,
        value_col="storage_pct",
        columns_col="reservoir_name",
    )
    monthly_pct = wris.to_wide(
        unflagged,
        value_col="storage_pct",
        columns_col="reservoir_name",
        freq="ME",
    )
    ```

=== "Seasonal Summary"

    ```python
    import wrislib as wris

    krishna = wris.reservoir(basin="Krishna", start=2020, end=2025)
    unflagged = krishna[krishna["qc_flag"].isna()]
    seasonal = wris.seasonal_summary(
        unflagged,
        value_col="storage_bcm",
        pivot=True,
    )
    ```

=== "GeoDataFrame and Export"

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

`wris.reservoir()` returns a 21-column `pandas.DataFrame` sorted by `reservoir_id`, `reservoir_name`, and `date`. Volumes are reported in Billion Cubic Metres (<span class="unit-pill">BCM</span>; `1 BCM = 1,000 MCM ≈ 35.31 TMC`) and elevations in metres above Mean Sea Level (<span class="unit-pill">m MSL</span>).

| Column | Type | Unit | Description |
| --- | --- | --- | --- |
| `reservoir_id` | `str` | — | Official NRLD reservoir ID (e.g. `D00742`; `None` for state agencies) |
| `reservoir_name` | `str` | — | Standard reservoir name |
| `date` | `datetime64[ns]` | — | Weekly Thursday date or daily observation date |
| `level_m` | `float64` | <span class="unit-pill">m MSL</span> | Water surface elevation above Mean Sea Level |
| `storage_bcm` | `float64` | <span class="unit-pill">BCM</span> | Current live storage volume |
| `storage_pct` | `float64` | <span class="unit-pill">%</span> | Live storage as a percentage of `live_cap_bcm` |
| `live_cap_bcm` | `float64` | <span class="unit-pill">BCM</span> | Live storage capacity at Full Reservoir Level (FRL) |
| `frl_m` | `float64` | <span class="unit-pill">m MSL</span> | Full Reservoir Level elevation |
| `qc_flag` | <code>str &#124; None</code> | — | `None` (unflagged) or comma-separated [Quality Flags](#quality-flags) |

??? info "Full Output Schema (21 columns)"

    <p class="schema-group-title">Identifiers and Time</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `reservoir_id` | `str` | Official NRLD dam identifier (`D00742` for Tehri; `None` for non-CWC state agencies) |
    | `reservoir_name` | `str` | Standardized reservoir name |
    | `date` | `datetime64[ns]` | Observation date or weekly Thursday stamp |
    | `raw_name` | `str` | Original upstream reservoir label prior to standardization |

    <p class="schema-group-title">Water Level and Storage</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `level_m` | `float64` | Water surface elevation (<span class="unit-pill">m MSL</span>) |
    | `storage_bcm` | `float64` | Current live storage (<span class="unit-pill">BCM</span>; `1 BCM = 1,000 MCM ≈ 35.31 TMC`) |
    | `storage_pct` | `float64` | Percentage of live capacity (`100 × storage_bcm / live_cap_bcm`) |
    | `live_cap_bcm` | `float64` | Live storage capacity at Full Reservoir Level (<span class="unit-pill">BCM</span>) |
    | `frl_m` | `float64` | Full Reservoir Level elevation (<span class="unit-pill">m MSL</span>) |

    <p class="schema-group-title">Benchmark Comparisons</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `last_year_storage_bcm` | `float64` | Same-week live storage from the previous year (<span class="unit-pill">BCM</span>; populated on bulletin rows, `NaN` on WRIS rows) |
    | `normal_10yr_storage_bcm` | `float64` | 10-year normal live storage for that calendar week (<span class="unit-pill">BCM</span>; populated on bulletin rows, `NaN` on WRIS rows) |

    <p class="schema-group-title">Location, Source, and Quality</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `agency` | `str` | Reporting agency (`"CWC"`, `"APWRIMS"`, `"Gujarat"`, etc.) |
    | `state` | `str` | State or Union Territory name |
    | `district` | `str` | District name |
    | `basin` | `str` | River basin name |
    | `sub_basin` | `str` | River sub-basin name |
    | `latitude` | `float64` | Dam latitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `longitude` | `float64` | Dam longitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `source` | `str` | Data source: `"rsms_bulletin"`, `"cwc_bulletin"`, or `"wris"` |
    | `cadence` | `str` | Observation frequency: `"weekly"` or `"daily"` |
    | `qc_flag` | <code>str &#124; None</code> | `None` (unflagged) or comma-separated quality flags (see [Quality Flags](#quality-flags)) |
    | `distance_km` | `float64` | Great-circle distance in km (attached on `near=` queries) |

## Under the Hood

??? note "Weekly Alignment and Source Precedence"

    Under default `freq="weekly"`, historical daily observations from India-WRIS are grouped into Friday–Thursday seven-day windows. Within each window, `wrislib` selects the latest non-null observation and stamps it to that window's Thursday date so multi-decade series align cleanly with CWC's weekly bulletins. Legacy `cwc_bulletin` rows (`2024-06`–`2025-03`) are likewise aligned to their official bulletin week-ending date to match `rsms_bulletin` Thursdays.

    When sources overlap on the same reservoir and Thursday date, rows are deduplicated by strict precedence: `"rsms_bulletin"` > `"cwc_bulletin"` > `"wris"`. Benchmark columns (`last_year_storage_bcm` and `normal_10yr_storage_bcm`) are published exclusively in CWC bulletins, so historical `"wris"` rows carry `NaN` in those two columns rather than synthetic estimates.

??? note "Caching, Batching, and Bulletin Store"

    Historical India-WRIS queries adapt their local Parquet cache layout to query size: requests targeting 10 or fewer named reservoirs cache per-dam chunks (`wris_cwc/<reservoir_id>`), whereas larger lists, basin or state queries, and national calls fetch and cache shared yearly all-India chunks (`wris_cwc/all`) so subsequent basin slices reuse the same disk cache with zero network traffic.

    The hosted CWC weekly bulletin Parquet archive is cached locally with a 24-hour TTL; override its source with `bulletin_url=`, `wris.configure(bulletin_url=...)`, or the `WRIS_BULLETIN_URL` environment variable. Every returned `DataFrame` records query details in `df.attrs` (`dataset`, `agency`, `freq`, `sources`, `start`, `end`, `reservoir_count`, `chunks_cached`, `chunks_fetched`).

??? note "Registry and Name Matching"

    The bundled CWC registry covers 178 reservoirs across 24 states and 20 river basins, keyed by official National Register of Large Dams (NRLD) IDs so historical records remain linked even when upstream display names change. **93** carry `ffs_station_code` — **87** inflow-forecast dams in `wris.reservoir_operations()`, plus 6 base river-level stations.

    For historical India-WRIS retrieval, `wrislib` queries the level-and-storage timeseries download endpoint (`/resdnlddata`) rather than the summary dataset endpoint (`/Dataset/Reservoir`) because the latter pads non-reporting days with spurious `0.00` values, whereas `/resdnlddata` preserves true missing observations cleanly as `NaN`.

## Quality Flags

Original readings are kept and issues are marked in `qc_flag`: suspect or boundary readings are retained verbatim, while missing upstream values remain `NaN` rather than zero-filled. Rows triggering multiple checks receive a comma-separated list of flags.

| Flag | Condition | Handling |
| --- | --- | --- |
| <span class="na">None</span> | Unflagged — no structural rule triggered (not a guarantee of field accuracy) | Preserved |
| <span class="flag-pill flag-warn">MISSING_VALUE</span> | Both `level_m` and `storage_bcm` are `NaN` | Preserved as `NaN` |
| <span class="flag-pill flag-err">NEGATIVE_STORAGE</span> | `storage_bcm < 0` | Flagged, value retained |
| <span class="flag-pill flag-warn">EXCEEDS_CAPACITY</span> | `storage_bcm > 1.05 × live_cap_bcm` (where `live_cap_bcm > 0`) | Flagged, value retained |
| <span class="flag-pill flag-warn">EXCEEDS_FRL</span> | `level_m > frl_m + 0.5 m` (where `frl_m > 0`) | Flagged, value retained |
| <span class="flag-pill flag-warn">BELOW_DSL</span> | `level_m` more than `0.5 m` below dead storage level (DSL) in the CWC registry | Flagged, value retained |
| <span class="flag-pill flag-warn">IMPLAUSIBLE_LEVEL</span> | Water level `<= 0` m, or `< 0.5 × frl_m` (where `frl_m >= 50 m` and `dsl_m` is absent) | Flagged, value preserved |
| <span class="flag-pill flag-warn">STORAGE_CURVE_STEP</span> | From `2025-05-01` onward on `Bhadra`, `Chaskaman`, `Ghataprabha`, `Jirgo`, `Kaddam`, `Kangsabati`, `Malaprabha`, `Mayurakshi`, `Omkareshwar`, `Panchet Hill`, `Shetrunji`, `Singur`, `Somasila`, or `Tenughat` following official capacity-curve revisions | Flagged, valid reading |

!!! tip "Handling STORAGE_CURVE_STEP in Multi-Year Trends"
    From `2025-05-01`, CWC revised elevation–storage curves for 14 reservoirs: `Bhadra`, `Chaskaman`, `Ghataprabha`, `Jirgo`, `Kaddam`, `Kangsabati`, `Malaprabha`, `Mayurakshi`, `Omkareshwar`, `Panchet Hill`, `Shetrunji`, `Singur`, `Somasila`, and `Tenughat`. `STORAGE_CURVE_STEP` rows are valid official readings: keep them alongside unflagged (`None`) rows for snapshots and basin totals, and adjust for the step when comparing pre- and post-May 2025 trends.

Filter flags explicitly before computing climatologies, anomalies, or basin aggregates:

```python
import wrislib as wris

krishna = wris.reservoir(basin="Krishna", start=2015, end=2025)
unflagged = krishna[krishna["qc_flag"].isna()]
for_totals = krishna[
    krishna["qc_flag"].fillna("").isin(["", "STORAGE_CURVE_STEP"])
]
```

!!! tip "Monsoon Flood Cushion on DVC Dams"
    Damodar Valley Corporation (DVC) flood-control reservoirs — `Maithon`, `Panchet Hill`, `Konar`, and `Tilaiya` — allocate temporary monsoon flood cushion above FRL up to MWL. Monsoon `EXCEEDS_FRL` flags on these four dams can reflect planned flood storage rather than a reporting error.

## See Also

- [Reservoir Operations](reservoir-operations.md) — hourly and sub-daily inflow, outflow, rainfall, and operational storage from CWC's Flood Forecast System.
- [Discovery](../user-guide/discovery.md) — offline catalog lookup for basins, states, reservoirs, stations, and spatial filters.
- [Transforms](../user-guide/transforms-export.md) — reshape into wide matrices, compute IMD seasonal summaries, convert to GeoDataFrames, and export files.
- [Configuration](../user-guide/caching-config.md) — local cache management, offline mode, and session settings.
- [API Reference](../reference/api.md#wrisreservoir) — complete parameter signature, return types, and exceptions for `wris.reservoir()`.
- [Data Sources](../reference/data-sources.md) — upstream India-WRIS and CWC portal coverage, timelines, and known quirks.
