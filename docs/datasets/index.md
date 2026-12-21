# Datasets

<p class="page-lead">
Hydrological time series and station catalogs from India's official water-resources agencies, delivered with consistent schemas, coordinates, and timestamps.
</p>

<div class="compare-grid" markdown="1">

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.discharge()</div>
<div class="dataset-card-title" markdown="1">[River Discharge](discharge.md)</div>
<p class="dataset-card-desc">Daily manual and sub-hourly telemetric streamflow observations at publicly available river gauging stations across India.</p>
<div class="dataset-card-meta">CWC and state agencies · Daily and sub&#8209;hourly</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.groundwater()</div>
<div class="dataset-card-title" markdown="1">[Groundwater](groundwater.md)</div>
<p class="dataset-card-desc">Depth-to-water observations from manual monitoring wells and automated telemetric recorders across India.</p>
<div class="dataset-card-meta">CGWB and state boards · Seasonal and 6&#8209;hourly</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.swq()</div>
<div class="dataset-card-title" markdown="1">[Surface Water Quality](swq.md)</div>
<p class="dataset-card-desc">Field and laboratory river, lake, and reservoir water quality across physico-chemical, biological, and trace-metal parameters.</p>
<div class="dataset-card-meta">CWC, CPCB, and state agencies · 1963 to present · Periodic sampling</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.gwq()</div>
<div class="dataset-card-title" markdown="1">[Groundwater Quality](gwq.md)</div>
<p class="dataset-card-desc">Field and laboratory groundwater quality across major ions, nutrients, trace metals, and irrigation indices from monitoring wells across India.</p>
<div class="dataset-card-meta">CGWB, CPCB, and state agencies · 1972 to present · Periodic sampling</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.reservoir()</div>
<div class="dataset-card-title" markdown="1">[Reservoir Storage](reservoir-storage.md)</div>
<p class="dataset-card-desc">Multi-decade water surface elevation, live storage, and 10-year normals across Central Water Commission (CWC) and state reservoirs.</p>
<div class="dataset-card-meta">CWC and state agencies · 1991 to present · Weekly and daily</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.reservoir_operations()</div>
<div class="dataset-card-title" markdown="1">[Reservoir Operations](reservoir-operations.md)</div>
<p class="dataset-card-desc">Hourly and sub-daily water level, inflow, outflow, rainfall, and operational storage at flood-forecast dams.</p>
<div class="dataset-card-meta">CWC Flood Forecast System · ~2014 to present · Hourly and sub&#8209;daily</div>
</div>

</div>

## Overview

| Dataset | Entry Point | Frequency | Coverage | Primary Units |
| --- | --- | --- | --- | --- |
| [**River Discharge**](discharge.md) | `wris.discharge()` | Daily and sub&#8209;hourly | Public river gauges (CWC and state agencies) | <span class="unit-pill">m³/s</span> |
| [**Groundwater**](groundwater.md) | `wris.groundwater()` | Seasonal and 6&#8209;hourly | Pan-India (Central Ground Water Board (CGWB) and state boards) | <span class="unit-pill">m bgl</span> |
| [**Surface Water Quality**](swq.md) | `wris.swq()` | Periodic sampling | Pan-India rivers, lakes, and reservoirs (CWC, CPCB, and state agencies), 1963 to present | Varies by parameter (`wris.parameters("swq")`) |
| [**Groundwater Quality**](gwq.md) | `wris.gwq()` | Periodic sampling | Pan-India monitoring wells (CGWB, CPCB, and state agencies), 1972 to present | Varies by parameter (`wris.parameters("gwq")`) |
| [**Reservoir Storage**](reservoir-storage.md) | `wris.reservoir()` | Weekly and historical daily | Pan-India (CWC and state agencies), 1991 to present | <span class="unit-pill">BCM</span> <span class="unit-pill">m MSL</span> |
| [**Reservoir Operations**](reservoir-operations.md) | `wris.reservoir_operations()` | Hourly and sub&#8209;daily | Pan-India (CWC Flood Forecast System), ~2014 to present | <span class="unit-pill">m³/s</span> <span class="unit-pill">m MSL</span> <span class="unit-pill">MCM</span> <span class="unit-pill">mm</span> |

To inspect river gauges, monitoring wells, water quality stations, and reservoir locations visually before querying, open the [Explorer](../explorer.md) map.

## Choosing a Reservoir Dataset

Two CWC datasets cover Indian reservoirs at different time scales:

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Long-Term Water Balance</div>
<div class="compare-title" markdown="1">[Reservoir Storage](reservoir-storage.md) · `wris.reservoir()`</div>

Weekly and historical daily water level, live storage, and 10-year seasonal normals from 1991 to the present. Use for multi-decade climatology, drought monitoring, and basin-wide storage assessments.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Flood and Gate Operations</div>
<div class="compare-title" markdown="1">[Reservoir Operations](reservoir-operations.md) · `wris.reservoir_operations()`</div>

Hourly and sub-daily water level, inflow, outflow, dam-site rainfall, and operational storage from ~2014 to the present. Use for monsoon flood routing, gate-operation analysis, and short-term water budgets.
</div>

</div>
