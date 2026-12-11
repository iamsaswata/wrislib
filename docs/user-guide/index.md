# User Guide

<p class="page-lead">
Conventions and workflows shared across all datasets in <code>wrislib</code>, covering output tables, date inputs, quality flags, discovery, transforms, and configuration.
</p>

## Shared Conventions

### Output Tables

Every fetch function (`wris.groundwater()`, `wris.reservoir()`, and `wris.reservoir_operations()`) returns a `pandas.DataFrame` where each row holds the observations recorded at one time for one station or reservoir.

- **Timestamps**: `datetime64[ns]` columns in IST (local Indian time, no timezone offset) — named `datetime` for groundwater and hourly reservoir operations, and `date` for daily or weekly reservoir storage.
- **Coordinates**: decimal degrees (`float64`) in WGS84 (`EPSG:4326`) under `latitude` and `longitude`.
- **Units**: physical units are encoded directly in column names (for example, `depth_m`, `level_m`, `storage_bcm`, `inflow_cumecs`, `rainfall_mm`).

### Date Inputs

All `start` and `end` parameters accept integer years, ISO strings, `datetime.date`, `datetime.datetime`, or `pd.Timestamp`. When `start` is given and `end` is omitted (`end=None`), `end` resolves to today's date; pass an explicit `end` to bound a single year or month:

| Input | Resolved Start | Resolved End |
| --- | --- | --- |
| `start=2023` (or `start="2023"`) | `2023-01-01` | Today's date |
| `start="2023-06"` | `2023-06-01` | Today's date |
| `start="2023-06-15"` | `2023-06-15` | Today's date |
| `start=2023, end=2023` | `2023-01-01` | `2023-12-31` |
| `start="2023-06", end="2023-06"` | `2023-06-01` | `2023-06-30` |
| `start="2023-01-01", end="2024-06-30"` | `2023-01-01` | `2024-06-30` |

Two boundary rules apply consistently across fetch functions:

- Omitting both `start` and `end` returns the latest CWC weekly snapshot on `wris.reservoir()` and the trailing 7 calendar days on `wris.reservoir_operations()` (`wris.groundwater()` requires `start=`).
- Passing `end=` without `start=` raises `ValueError` everywhere.

### Quality Flags

Original readings are kept intact and structural anomalies are marked in `qc_flag`. Every observation DataFrame includes a `qc_flag` column:

- `None` means the row is unflagged — no structural rule triggered (not a guarantee of field accuracy).
- Flagged rows carry one or more comma-separated diagnostic codes describing the detected condition — for example, `"EXCEEDS_WELL_DEPTH"`, `"FLATLINE"`, `"STORAGE_CURVE_STEP"`, or `"UNRECONCILED_STORAGE"`.

Standard filtering patterns apply uniformly across datasets:

```python
import wrislib as wris

df = wris.groundwater(district="Nagpur", start=2023, end=2023)

unflagged = df[df["qc_flag"].isna()]
flagged = df[df["qc_flag"].notna()]
flatlines = df[df["qc_flag"].str.contains("FLATLINE", na=False)]
```

Because structural rules catch gross defects rather than subtle sensor drift or local reporting errors, inspect time series and apply domain-specific outlier filtering before analysis. Quality rules and thresholds are dataset-specific. Refer to each dataset page for complete flag definitions:

- [Groundwater quality flags](../datasets/groundwater.md#quality-flags)
- [Reservoir Storage quality flags](../datasets/reservoir-storage.md#quality-flags)
- [Reservoir Operations quality flags](../datasets/reservoir-operations.md#quality-flags)

### Query Metadata

Every fetched DataFrame stores summary metadata in `df.attrs`, including the dataset name, source, and resolved date range.

```python
import wrislib as wris

df = wris.reservoir("Tehri", start=2020, end=2023)
print(df.attrs)
```

Because `pandas` operations such as filtering or concatenation can drop `df.attrs`, inspect or copy it right after fetching if you want to record query details.

## Guide Sections

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Lookup and Spatial Filters</div>
<div class="compare-title" markdown="1">[Discovery](discovery.md)</div>

Browse states, districts, basins, reservoirs, and monitoring stations, or narrow tables by radius and geographic bounding box.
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

Explore dataset-specific examples, output columns, coverage, and quality flags.
</div>

</div>
