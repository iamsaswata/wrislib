# Getting Started

<p class="page-lead">
Install <code>wrislib</code> and walk through the core workflow: discovering locations, fetching observations, filtering by quality flags, and exporting results.
</p>

## Installation

Requires **Python 3.10+**.

=== "pip"

    ```bash
    pip install wrislib
    ```

=== "conda-forge"

    ```bash
    conda install -c conda-forge wrislib
    ```

Install optional `geopandas` if you want to convert tables to spatial point layers with `wris.to_geodataframe()`.

## Three-Step Workflow

Every dataset follows the same pattern: discover, fetch, then filter and export.

### 1. Discover

Look up valid states, districts, river basins, and monitored reservoirs offline:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

states = wris.locations("groundwater")
districts = wris.locations("groundwater", state="Maharashtra")
dams = wris.reservoirs(basin="Krishna")
states.head(5)
```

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

</div>

### 2. Fetch

Retrieve standardized observations for any dataset as a tidy DataFrame—pass a date range for historical records, or call reservoir functions without dates for recent snapshots:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

gw = wris.groundwater(
    district="Nagpur", start=2023, end=2023, mode="manual"
)
krishna = wris.reservoir(basin="Krishna")
almatti = wris.reservoir_operations("Almatti")

cols = [
    "reservoir_id", "reservoir_name", "date",
    "storage_bcm", "storage_pct", "qc_flag",
]
krishna[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">31 rows × 21 columns · showing 5 × 6</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>reservoir_id</th>
          <th>reservoir_name</th>
          <th>date</th>
          <th class="num">storage_bcm</th>
          <th class="num">storage_pct</th>
          <th>qc_flag</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>A00624</td>
          <td>Pulichintala</td>
          <td>2026-12-03</td>
          <td class="num">0.395</td>
          <td class="num">30.39</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>1</td>
          <td>D00557</td>
          <td>Srisailam</td>
          <td>2026-12-03</td>
          <td class="num">1.114</td>
          <td class="num">18.53</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>2</td>
          <td>D00611</td>
          <td>Priyadarshini Jurala</td>
          <td>2026-12-03</td>
          <td class="num">0.048</td>
          <td class="num">28.57</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>3</td>
          <td>D00690</td>
          <td>Nagarjuna Sagar</td>
          <td>2026-12-03</td>
          <td class="num">1.039</td>
          <td class="num">20.34</td>
          <td><span class="na">None</span></td>
        </tr>
        <tr>
          <td>4</td>
          <td>D00978</td>
          <td>Veer Dam</td>
          <td>2026-12-03</td>
          <td class="num">0.113</td>
          <td class="num">42.52</td>
          <td><span class="na">None</span></td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

For groundwater, `mode="manual"` selects seasonal manual well readings; pass `mode="telemetric"` for 6-hourly automatic readings (see [Groundwater](datasets/groundwater.md)). District `wris.groundwater()` queries default to `agency="CGWB"` (pass `agency="all"` to include state boards), whereas `wris.stations("groundwater", ...)` lists state agencies too.

### 3. Filter, Reshape, Export

Filter to unflagged rows (`qc_flag` is `None`) with `.isna()`, compute seasonal averages or a wide time-series matrix, and export directly to disk. An unflagged row means no structural rule triggered — not a guarantee of field accuracy — so inspect time series and apply domain-specific outlier checks before analysis:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

gw = wris.groundwater(
    district="Nagpur",
    start="2018-01-01",
    end="2018-09-30",
    mode="manual",
)
unflagged = gw[gw["qc_flag"].isna()]
seasonal = wris.seasonal_summary(unflagged, pivot=True)
monthly = wris.to_wide(unflagged, freq="ME")

wris.export(unflagged, "outputs/nagpur_gw.parquet")
wris.export(monthly, "outputs/nagpur_monthly.csv")

cols = [
    "station_code", "station_name", "district",
    "2018_winter", "2018_pre_monsoon", "2018_monsoon",
]
seasonal.reindex(columns=cols).head(5)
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

Using `.reindex(columns=cols)` keeps the preview working when a query returns no readings or covers only a subset of seasons, leaving absent seasonal columns as `NaN`. `wris.export()` writes CSV, Parquet, JSON, or GeoJSON and preserves dates on wide tables. Downloads are cached locally so repeat queries return without re-downloading.

## Proxy Access

Direct observation queries to `indiawris.gov.in` and `ffs.india-water.gov.in` require an Indian IP address; connections from outside India time out and raise `GeoBlockError`. Offline discovery (`wris.locations()`, `wris.agencies()`, `wris.reservoirs()`), groundwater station lookups (`wris.stations("groundwater", ...)`), and weekly reservoir snapshots (`wris.reservoir()` without dates) work globally without a proxy. Configure an Indian proxy via `WRIS_PROXY` or `wris.configure(proxy=...)` — see [Proxy Access](user-guide/caching-config.md#proxy-access).

## Next Steps

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Domain Guides</div>
<div class="compare-title" markdown="1">[Datasets](datasets/index.md)</div>

Detailed guides, schemas, and quality flags for Groundwater, Reservoir Storage, and Reservoir Operations.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Interactive Map</div>
<div class="compare-title" markdown="1">[Explorer](explorer.md)</div>

Browse stations visually across all three datasets, draw spatial selections, and copy ready-to-run `wrislib` queries.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Shared Workflows</div>
<div class="compare-title" markdown="1">[User Guide](user-guide/index.md)</div>

Discovery, spatial filtering, date conventions, transforms, local caching, and proxy configuration.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Full Signatures</div>
<div class="compare-title" markdown="1">[API Reference](reference/api.md)</div>

Complete parameter tables, return schemas, exceptions, and client options for every public function.
</div>

</div>
