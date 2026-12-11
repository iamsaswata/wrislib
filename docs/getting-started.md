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

Look up valid states, districts, river basins, and monitored reservoirs:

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

Retrieve standardized observations for any dataset as a tidy DataFrame—pass a date range for history, or call reservoir functions without dates for recent data:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

gw = wris.groundwater(district="Nagpur", start=2023, end=2023)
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

### 3. Filter, Reshape, Export

Filter to unflagged rows (`qc_flag` is `None`) with `.isna()`, compute seasonal averages or a wide time-series matrix, and write results directly to disk. An unflagged row means no structural rule triggered — not a guarantee of field accuracy — so inspect time series and apply domain-specific outlier checks before analysis:

```python
import wrislib as wris

gw = wris.groundwater(district="Nagpur", start=2023, end=2023)
unflagged = gw[gw["qc_flag"].isna()]
seasonal = wris.seasonal_summary(unflagged, pivot=True)
monthly = wris.to_wide(unflagged, freq="ME")

wris.export(unflagged, "outputs/nagpur_gw.parquet")
wris.export(monthly, "outputs/nagpur_monthly.csv")
```

`wris.export()` writes CSV, Parquet, JSON, or GeoJSON and preserves dates on wide tables. Downloads are cached locally so repeat queries stay fast.

## Next Steps

- [Datasets](datasets/index.md) — detailed guides for Groundwater, Reservoir Storage, and Reservoir Operations.
- [Explorer](explorer.md) — browse stations visually on a map, select a region, and generate `wrislib` queries or export station lists.
- [User Guide](user-guide/index.md) — spatial filtering, date conventions, quality flags, and transforms.
- [Configuration](user-guide/caching-config.md) — local cache management, offline mode, and session settings.
- [API Reference](reference/api.md) — full signatures and parameter tables for every public function.
