# User Guide

<p class="page-lead">
Conventions and workflows shared across all datasets in <code>wrislib</code>, covering output tables, date inputs, discovery, transforms, and configuration.
</p>

## Shared Conventions

### Output Tables

Every fetch function (`wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.gwq()`, `wris.reservoir()`, and `wris.reservoir_operations()`) returns a `pandas.DataFrame` where each row holds the observations for one station or reservoir at one timestamp.

- **Timestamps**: `datetime64[ns]` columns in India Standard Time (IST, without timezone offset): `datetime` for river discharge, groundwater, surface water quality, groundwater quality, and hourly reservoir operations, and `date` for daily or weekly reservoir storage.
- **Coordinates**: decimal degrees (`float64`) in WGS84 (`EPSG:4326`) under `latitude` and `longitude`.
- **Units**: physical units are encoded directly in column names for discharge, groundwater, and reservoir tables (for example, `discharge_cumecs`, `depth_m`, `level_m`, `storage_bcm`, `inflow_cumecs`, `rainfall_mm`), while surface water quality and groundwater quality preserve India-WRIS parameter names and report per-parameter units in `wris.parameters("swq")` and `wris.parameters("gwq")`.

### Date Inputs

All `start` and `end` parameters accept integer years, ISO strings, `datetime.date`, `datetime.datetime`, or `pd.Timestamp`. When `start` is given and `end` is omitted, `end` defaults to today; pass `end=` to set an upper date bound:

| Input | Resolved Start | Resolved End |
| --- | --- | --- |
| `start=2023` (or `start="2023"`) | `2023-01-01` | Today's date |
| `start="2023-06"` | `2023-06-01` | Today's date |
| `start="2023-06-15"` | `2023-06-15` | Today's date |
| `start=2023, end=2023` | `2023-01-01` | `2023-12-31` |
| `start="2023-06", end="2023-06"` | `2023-06-01` | `2023-06-30` |
| `start="2023-01-01", end="2024-06-30"` | `2023-01-01` | `2024-06-30` |

- Omitting both `start` and `end` returns the full available history on `wris.swq()` and `wris.gwq()`, the latest Central Water Commission (CWC) weekly snapshot on `wris.reservoir()`, and the trailing 7 calendar days on `wris.reservoir_operations()`. `wris.discharge()` and `wris.groundwater()` require `start=`.
- Passing `end=` without `start=` is supported on `wris.swq()` and `wris.gwq()` (open-ended lower bound) and raises `ValueError` on `wris.reservoir()` and `wris.reservoir_operations()`.

### Query Metadata

Every fetched DataFrame stores summary metadata in `df.attrs`, including the dataset name, source, and resolved date range.

```python
import wrislib as wris

df = wris.reservoir("Tehri", start=2020, end=2023)
print(df.attrs)
```

Because `pandas` operations such as filtering or concatenation can drop `df.attrs`, inspect or copy it right after fetching if you want to keep query details.

## Guide Sections

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Lookup and Spatial Filters</div>
<div class="compare-title" markdown="1">[Discovery](discovery.md)</div>

Browse states, districts, basins, reservoirs, and monitoring stations, or filter by radius, bounding box, and custom polygon.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Reshaping and Export</div>
<div class="compare-title" markdown="1">[Transforms](transforms-export.md)</div>

Pivot wide time-series matrices, compute Indian hydrological seasonal summaries, convert to GeoDataFrames, and write files to disk.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Settings and Cache</div>
<div class="compare-title" markdown="1">[Configuration](caching-config.md)</div>

Configure session defaults, manage the local cache, work offline, and reuse connections for batch queries.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Domain Guides</div>
<div class="compare-title" markdown="1">[Datasets](../datasets/index.md)</div>

Explore dataset-specific examples, output columns, and data handling notes.
</div>

</div>
