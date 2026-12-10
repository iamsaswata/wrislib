# Datasets

<p class="page-lead">
Hydrological time series and station catalogs from India's official water-resources agencies, delivered with consistent units, datums, and quality flags.
</p>

<div class="dataset-grid" markdown="1">

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.groundwater()</div>
<div class="dataset-card-title" markdown="1">[Groundwater](groundwater.md)</div>
<p class="dataset-card-desc">Well water-level observations across manual and telemetric monitoring networks nationwide.</p>
<div class="dataset-card-meta">32 states/UTs · 641 districts · Seasonal and 6‑hourly</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.reservoir()</div>
<div class="dataset-card-title" markdown="1">[Reservoir Storage](reservoir-storage.md)</div>
<p class="dataset-card-desc">Multi-decade water surface elevation and live storage across CWC and state reservoirs.</p>
<div class="dataset-card-meta">178 CWC dams and state agencies · 1991–present · Weekly / daily</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.reservoir_operations()</div>
<div class="dataset-card-title" markdown="1">[Reservoir Operations](reservoir-operations.md)</div>
<p class="dataset-card-desc">Hourly water level, inflow, outflows, rainfall, and operational storage across flood-forecast reservoirs.</p>
<div class="dataset-card-meta">145 CWC FFS stations · ~2014–present · Hourly and daily</div>
</div>

</div>

## Overview

| Dataset | Entry Point | Frequency | Coverage | Primary Units |
| --- | --- | --- | --- | --- |
| [**Groundwater**](groundwater.md) | `wris.groundwater()` | Seasonal / 6‑hourly | 32 states/UTs, 641 districts (CGWB and state agencies) | <span class="unit-pill">m bgl</span> |
| [**Reservoir Storage**](reservoir-storage.md) | `wris.reservoir()` | Weekly / historical daily | 178 major CWC reservoirs and state dams, 1991–present | <span class="unit-pill">BCM</span> <span class="unit-pill">m MSL</span> |
| [**Reservoir Operations**](reservoir-operations.md) | `wris.reservoir_operations()` | Hourly / daily | 145 CWC flood-forecast reservoirs, ~2014–present | <span class="unit-pill">m³/s</span> <span class="unit-pill">m MSL</span> <span class="unit-pill">MCM</span> |

To inspect station locations and coverage visually before querying, open the [Explorer](../explorer.md) map.

## Choosing a Reservoir Dataset

Two Central Water Commission datasets cover reservoirs at different time scales:

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Long-Term Water Balance</div>
<div class="compare-title" markdown="1">[Reservoir Storage](reservoir-storage.md) — `wris.reservoir()`</div>

Tracks weekly and historical daily water level, live storage, and 10-year normals from 1991 to the present. Use for multi-decade climatology, drought monitoring, and basin-wide storage assessments.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Flood and Gate Operations</div>
<div class="compare-title" markdown="1">[Reservoir Operations](reservoir-operations.md) — `wris.reservoir_operations()`</div>

Tracks hourly water level, inflow, river and canal outflows, rainfall, and operational storage from ~2014 to the present. Use for monsoon flood routing, gate-operation analysis, and short-term water budgets.
</div>

</div>
