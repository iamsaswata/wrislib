# User Guide

<p class="page-lead">
How tables and dates work across all datasets in <code>wrislib</code>, along with guides for finding stations, reshaping and export, and caching and settings.
</p>

## How Tables and Dates Work

### Output Tables

Every download function (`wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.gwq()`, `wris.reservoir()`, and `wris.reservoir_operations()`) returns a `pandas.DataFrame` where each row holds the observations for one station or reservoir at one timestamp.

- **Timestamps**: India Standard Time (IST, without timezone offset), stored as `datetime` columns in river discharge, groundwater, surface water quality, groundwater quality, and hourly reservoir operations, and as `date` columns in daily or weekly reservoir storage.
- **Coordinates**: decimal degrees in WGS84 (`EPSG:4326`) under `latitude` and `longitude`.
- **Units**: column names include the physical unit for discharge, groundwater, and reservoir tables (for example, `discharge_cumecs`, `depth_m`, `level_m`, `storage_bcm`, `inflow_cumecs`, `rainfall_mm`). Surface water quality and groundwater quality keep India-WRIS parameter names and list each parameter's reported unit in `wris.parameters("swq")` and `wris.parameters("gwq")`.

### Date Inputs

All `start` and `end` parameters accept integer years, date strings such as `"2023-06-15"` or `"2023-06"`, `datetime.date`, `datetime.datetime`, or `pd.Timestamp`. When `start` is given and `end` is omitted, `end` defaults to today; pass `end=` to stop at an earlier date:

| Input | Start Date | End Date |
| --- | --- | --- |
| `start=2023` (or `start="2023"`) | `2023-01-01` | Today's date |
| `start="2023-06"` | `2023-06-01` | Today's date |
| `start="2023-06-15"` | `2023-06-15` | Today's date |
| `start=2023, end=2023` | `2023-01-01` | `2023-12-31` |
| `start="2023-06", end="2023-06"` | `2023-06-01` | `2023-06-30` |
| `start="2023-01-01", end="2024-06-30"` | `2023-01-01` | `2024-06-30` |

- Omitting both `start` and `end` returns the full available history on `wris.swq()` and `wris.gwq()`, the latest Central Water Commission (CWC) weekly snapshot on `wris.reservoir()`, and the trailing 7 calendar days on `wris.reservoir_operations()`. `wris.discharge()` and `wris.groundwater()` require `start=`.
- Passing `end=` without `start=` is supported on `wris.swq()` and `wris.gwq()` (returning all records up to `end`) and raises `ValueError` on `wris.reservoir()` and `wris.reservoir_operations()`.

### Table Metadata

Every downloaded DataFrame stores summary metadata in `df.attrs`, including the dataset name, data source, and date range.

```python
import wrislib as wris

df = wris.reservoir("Tehri", start=2020, end=2023)
print(df.attrs)
```

Because `pandas` operations such as filtering or concatenation can drop `df.attrs`, inspect or copy it right after downloading if you want to keep these details.

## Guide Sections

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Stations and Areas</div>
<div class="compare-title" markdown="1">[Finding Stations](discovery.md)</div>

Browse states, districts, basins, reservoirs, and monitoring stations, or filter by radius, bounding box, and custom polygon.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Tables and Files</div>
<div class="compare-title" markdown="1">[Reshaping and Export](transforms-export.md)</div>

Pivot tables with dates as rows and stations as columns, compute Indian seasonal summaries, convert to GeoDataFrames, and export files.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Cache and Proxy</div>
<div class="compare-title" markdown="1">[Caching and Settings](caching-config.md)</div>

Adjust default settings, manage the local cache, work offline, and reuse sessions for batch queries.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Dataset Guides</div>
<div class="compare-title" markdown="1">[Datasets](../datasets/index.md)</div>

Explore dataset-specific examples, output columns, and data notes.
</div>

</div>
