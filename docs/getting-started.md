# Getting Started

<p class="page-lead">
Install <code>wrislib</code> and walk through the basics: finding stations and regions, downloading observations, summarizing time series, and exporting files.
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

Spatial filtering, `GeoDataFrame` conversion, and Parquet export work out of the box with no extra packages to install (`pandas`, `geopandas`, `shapely`, and `pyarrow` are included).

## Basic Steps

Every dataset follows the same steps: find locations or stations, download observations, then summarize or export.

### 1. Find Locations and Stations

Look up valid states, districts, basins, and reservoirs before downloading data (see [Finding Stations](user-guide/discovery.md) for all station lists and spatial filters):

<div class="io-pair" markdown="1">

```python
import wrislib as wris

states = wris.locations("groundwater")
states.head(5)
```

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

</div>

### 2. Download Observations

Download observations for any dataset as a `pandas.DataFrame`. Omit dates on `wris.reservoir()` for the latest weekly Central Water Commission (CWC) snapshot, or pass `start=` and `end=` for multi-year records:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

krishna = wris.reservoir(basin="Krishna")
cols = [
    "reservoir_id", "reservoir_name", "date",
    "storage_bcm", "storage_pct",
]
krishna[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">31 rows × 20 columns · showing 5 × 5</span>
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
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>A00624</td>
          <td>Pulichintala</td>
          <td>2026-12-10</td>
          <td class="num">0.326</td>
          <td class="num">25.08</td>
        </tr>
        <tr>
          <td>1</td>
          <td>D00557</td>
          <td>Srisailam</td>
          <td>2026-12-10</td>
          <td class="num">1.049</td>
          <td class="num">17.45</td>
        </tr>
        <tr>
          <td>2</td>
          <td>D00611</td>
          <td>Priyadarshini Jurala</td>
          <td>2026-12-10</td>
          <td class="num">0.045</td>
          <td class="num">26.79</td>
        </tr>
        <tr>
          <td>3</td>
          <td>D00690</td>
          <td>Nagarjuna Sagar</td>
          <td>2026-12-10</td>
          <td class="num">1.005</td>
          <td class="num">19.68</td>
        </tr>
        <tr>
          <td>4</td>
          <td>D00978</td>
          <td>Veer Dam</td>
          <td>2026-12-10</td>
          <td class="num">0.117</td>
          <td class="num">43.80</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

Use `wris.discharge()` for [River Discharge](datasets/discharge.md), `wris.groundwater()` for [Groundwater](datasets/groundwater.md), `wris.swq()` for [Surface Water Quality](datasets/swq.md), `wris.gwq()` for [Groundwater Quality](datasets/gwq.md), `wris.reservoir()` for [Reservoir Storage](datasets/reservoir-storage.md), and `wris.reservoir_operations()` for [Reservoir Operations](datasets/reservoir-operations.md).

### 3. Reshape and Export

Compute seasonal averages across manual groundwater stations and export the summary table to CSV:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

gw = wris.groundwater(
    state="Goa",
    start=2023,
    end=2023,
    mode="manual",
)
seasonal = wris.seasonal_summary(gw, pivot=True)
wris.export(seasonal, "outputs/goa_seasonal.csv")

cols = [
    "station_code", "station_name", "district",
    "2023_winter", "2023_pre_monsoon", "2023_monsoon",
]
seasonal[cols].round(2).head(5)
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

`wris.groundwater()` returns data from all agencies and both manual and telemetric wells by default; narrow results with `mode="manual"`, `mode="telemetric"`, or `agency=`.

`wris.export()` writes CSV, Parquet, JSON, or GeoJSON, and `wris.to_geodataframe()` converts tables to GIS layers (see [Reshaping and Export](user-guide/transforms-export.md)). Downloaded data is cached locally so repeated queries reuse saved files (see [Caching and Settings](user-guide/caching-config.md)).

## Next Steps

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Dataset Guides</div>
<div class="compare-title" markdown="1">[Datasets](datasets/index.md)</div>

Explore guides, output columns, and data notes for River Discharge, Groundwater, Surface Water Quality, Groundwater Quality, Reservoir Storage, and Reservoir Operations.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Interactive Map</div>
<div class="compare-title" markdown="1">[Explorer](explorer.md)</div>

Browse river gauges, monitoring wells, water quality stations, and reservoirs visually, draw spatial selections, and copy `wrislib` queries.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Common Tasks</div>
<div class="compare-title" markdown="1">[User Guide](user-guide/index.md)</div>

Learn table and date conventions, finding stations, spatial filtering, reshaping and export, local caching, and proxy setup.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Function Reference</div>
<div class="compare-title" markdown="1">[API Reference](reference/api.md)</div>

Look up all functions, options, output columns, and exceptions.
</div>

</div>
