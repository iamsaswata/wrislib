# wrislib

<p class="page-lead">
<code>wrislib</code> provides programmatic access to Indian hydrological and water-resources observations from official national portals, delivered as analysis-ready tables with consistent units, coordinates, and quality checks.
</p>

## Datasets

<div class="dataset-grid" markdown="1">

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.groundwater()</div>
<div class="dataset-card-title" markdown="1">[Groundwater](datasets/groundwater.md)</div>
<p class="dataset-card-desc">Well water-level observations across manual and telemetric monitoring networks nationwide.</p>
<div class="dataset-card-meta">32 states/UTs · 705 districts · Seasonal and 6‑hourly</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.reservoir()</div>
<div class="dataset-card-title" markdown="1">[Reservoir Storage](datasets/reservoir-storage.md)</div>
<p class="dataset-card-desc">Multi-decade water surface elevation and live storage across CWC and state reservoirs.</p>
<div class="dataset-card-meta">178 CWC dams and state agencies · 1991–present · Weekly / daily</div>
</div>

<div class="dataset-card" markdown="1">
<div class="dataset-card-fn">wris.reservoir_operations()</div>
<div class="dataset-card-title" markdown="1">[Reservoir Operations](datasets/reservoir-operations.md)</div>
<p class="dataset-card-desc">Hourly water level, inflow, outflows, rainfall, and operational storage across flood-forecast reservoirs.</p>
<div class="dataset-card-meta">145 CWC FFS stations · ~2014–present · Hourly and daily</div>
</div>

</div>

## Quickstart

=== "Groundwater"

    Nagpur has both manual and automatic readings in 2023. The mixed readings warning is expected. See [Getting Started](getting-started.md) for connection help and a CSV example.

    ```python
    import wrislib as wris

    gw = wris.groundwater(district="Nagpur", start=2023, end=2023)
    unflagged = gw[gw["qc_flag"].isna()]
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

## Core Design

<div class="compare-grid" markdown="1">

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Physical Consistency</div>
<div class="compare-title">Standardized units and datums</div>

Consistent physical units, coordinate systems, and depth or elevation datums across every state and agency.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Transparent QC</div>
<div class="compare-title">Quality flags without data loss</div>

Original readings are preserved while suspicious values and data anomalies are flagged for inspection.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Flexible Queries</div>
<div class="compare-title">Consistent queries across datasets</div>

Query any dataset by name, administrative boundary, river basin, radius, or bounding box using one shared interface.
</div>

<div class="compare-card" markdown="1">
<div class="compare-eyebrow">Ready for Analysis</div>
<div class="compare-title">Transforms, geospatial tools, and caching</div>

Built-in seasonal summaries, time-series matrices, geospatial conversion, and export—with automatic local caching.
</div>

</div>

## Next Steps

- [Getting Started](getting-started.md) — install `wrislib` and walk through a groundwater download and CSV export.
- [User Guide](user-guide/index.md) — date conventions, discovery, quality flags, transforms, and configuration.
- [Explorer](explorer.md) — interactive map to browse stations across all three datasets, draw spatial selections, and copy ready-to-run `wrislib` queries.
- [API Reference](reference/api.md) — full signatures, parameters, and return schemas for every public function.
