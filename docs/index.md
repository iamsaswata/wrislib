# wrislib

<p class="page-lead">
A library for exploring monitoring stations and downloading India's hydrological and water-resources data.
</p>

## Datasets

<div class="compare-grid" markdown="1">

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.discharge()</div>
<div class="dataset-card-title" markdown="1">[River Discharge](datasets/discharge.md)</div>
<p class="dataset-card-desc">Daily manual and sub-hourly telemetric streamflow observations from Central Water Commission (CWC) and state river gauges across India.</p>
<div class="dataset-card-meta">CWC and state agencies · Daily and sub&#8209;hourly</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.groundwater()</div>
<div class="dataset-card-title" markdown="1">[Groundwater](datasets/groundwater.md)</div>
<p class="dataset-card-desc">Depth-to-water observations from Central Ground Water Board (CGWB) and state monitoring wells across India.</p>
<div class="dataset-card-meta">CGWB and state boards · Seasonal and 6&#8209;hourly</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.swq()</div>
<div class="dataset-card-title" markdown="1">[Surface Water Quality](datasets/swq.md)</div>
<p class="dataset-card-desc">Field and laboratory river, lake, and reservoir water quality across physico-chemical, biological, and trace-metal parameters.</p>
<div class="dataset-card-meta">CWC, Central Pollution Control Board (CPCB), and state agencies · 1963 to present · Periodic sampling</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.gwq()</div>
<div class="dataset-card-title" markdown="1">[Groundwater Quality](datasets/gwq.md)</div>
<p class="dataset-card-desc">Field and laboratory groundwater quality across major ions, nutrients, trace metals, and irrigation indices from monitoring wells across India.</p>
<div class="dataset-card-meta">CGWB, CPCB, and state agencies · 1972 to present · Periodic sampling</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.reservoir()</div>
<div class="dataset-card-title" markdown="1">[Reservoir Storage](datasets/reservoir-storage.md)</div>
<p class="dataset-card-desc">Multi-decade water surface elevation, live storage, and 10-year normals across CWC and state reservoirs.</p>
<div class="dataset-card-meta">CWC and state agencies · 1991 to present · Weekly and daily</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.reservoir_operations()</div>
<div class="dataset-card-title" markdown="1">[Reservoir Operations](datasets/reservoir-operations.md)</div>
<p class="dataset-card-desc">Hourly and sub-daily water level, inflow, outflow, rainfall, and operational storage at flood-forecast dams.</p>
<div class="dataset-card-meta">CWC Flood Forecast System · ~2014 to present · Hourly and sub&#8209;daily</div>
</div>

</div>

## Quickstart

=== "River Discharge"

    ```python
    import wrislib as wris

    brahmani = wris.discharge(
        river="Brahmani", start="2023-07-01", end="2023-07-31"
    )
    jenapur = wris.discharge(
        station="023-ERDBWN", start=2023, end=2023
    )
    ```

=== "Groundwater"

    ```python
    import wrislib as wris

    nagpur = wris.groundwater(
        district="Nagpur", start="2024-01-01", end="2024-01-15"
    )
    goa_manual = wris.groundwater(
        state="Goa", start=2023, end=2023, mode="manual"
    )
    ```

=== "Surface Water Quality"

    ```python
    import wrislib as wris

    params = wris.parameters("swq", search="oxygen")
    ganga_wq = wris.swq(
        basin="Ganga",
        parameters=["_do", "bod3_27", "ph_gen"],
        start=2023,
        end=2024,
    )
    ```

=== "Groundwater Quality"

    ```python
    import wrislib as wris

    params = wris.parameters("gwq", search="fluoride")
    rj_wq = wris.gwq(
        state="Rajasthan",
        parameters=["ec_gen", "f", "no3"],
        start=2020,
        end=2023,
    )
    ```

=== "Reservoir Storage"

    ```python
    import wrislib as wris

    krishna = wris.reservoir(basin="Krishna")
    tehri = wris.reservoir("Tehri", start=2015, end=2025)
    ```

=== "Reservoir Operations"

    ```python
    import wrislib as wris

    almatti = wris.reservoir_operations("Almatti")
    tehri = wris.reservoir_operations(
        "Tehri", start="2026-12-01", end="2026-12-07"
    )
    ```

## Highlights

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Units and Coordinates</div>
<div class="compare-title">Consistent measurements across agencies</div>

Consistent WGS84 coordinates across every dataset, with standardized discharge, groundwater depth, elevation, and reservoir storage units across agencies.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Location and Area Filters</div>
<div class="compare-title">Consistent regional and spatial filters</div>

Filter every dataset by state, district, river basin, radius, bounding box, or custom polygon (`geometry=`), plus station, river, or reservoir where applicable.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Summaries and Export</div>
<div class="compare-title">Reshaping, spatial layers, and export</div>

Built-in seasonal summaries, tables with dates as rows and stations as columns, `GeoDataFrame` conversion, and direct file export.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Local Caching</div>
<div class="compare-title">Fast repeat queries and offline use</div>

Automatic local caching keeps repeated queries fast and lets cached datasets run offline (`offline=True`).
</div>

</div>

## Next Steps

- [Getting Started](getting-started.md): install `wrislib` and walk through finding stations, downloading data, and exporting results.
- [User Guide](user-guide/index.md): table layout, date inputs, finding stations, reshaping and export, and caching and settings.
- [Explorer](explorer.md): interactive map to browse stations across all datasets, draw spatial selections, and copy `wrislib` queries.
- [API Reference](reference/api.md): all functions, options, and output columns.
