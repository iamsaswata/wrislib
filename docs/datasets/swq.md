# Surface Water Quality

<p class="page-lead">
Laboratory surface water quality measurements from river and lake monitoring stations across India via India-WRIS, combining Central Water Commission (CWC), Central Pollution Control Board (CPCB), and state water-resources agency networks.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Parameters</span>
    <span class="glance-value">97 WRIS fields</span>
    <span class="glance-sub">Raw lab values unchanged; units via <code>wris.parameters("swq")</code></span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Table Shape</span>
    <span class="glance-value">Wide per sample</span>
    <span class="glance-sub">12 metadata columns + requested parameters</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Geography</span>
    <span class="glance-value">2026 SOI / CWC</span>
    <span class="glance-sub">Curated station catalog with canonical boundaries</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Source</span>
    <span class="glance-value">India-WRIS</span>
    <span class="glance-sub">CWC, CPCB, and state agencies (cached Parquet)</span>
  </div>
</div>

## Quickstart

Inspect available parameters with `wris.parameters("swq")`, then fetch selected parameters with `wris.swq()`. Column projection loads only the requested columns from the hosted cached Parquet snapshot—works worldwide with **no regional access restrictions** (see [Data Sources](../reference/data-sources.md) and [Configuration](../user-guide/caching-config.md)):

```python
import wrislib as wris

params = wris.parameters("swq", search="oxygen")
params[["parameter", "wris_label", "reported_unit", "n_rows", "n_stations"]]

ganga_wq = wris.swq(
    basin="Ganga",
    parameters=["_do", "bod3_27", "ph_gen"],
    start=2023,
    end=2024,
)
cols = [
    "station_code", "station_name", "state",
    "datetime", "_do", "bod3_27", "ph_gen",
]
ganga_wq[cols].head(5)
```

## Parameter Discovery and Units

`wrislib` preserves all 97 India-WRIS numeric parameter columns using their **exact raw WRIS names** (case-sensitive) and returns **100% raw values unchanged**—no silent unit conversion, no clipping, and no coalescing of overlapping columns.

Because a single water sample can contain dozens of parameters with different units and reporting quirks, `wris.swq()` does **not** add a `unit` column to data rows or bake units into column names. Instead, inspect `wris.parameters("swq")`:

```python
import wrislib as wris

all_params = wris.parameters("swq")
metals = wris.parameters("swq", category="Trace Metals & Metalloids")
nitrogen = wris.parameters("swq", search="nitrate")
```

`wris.parameters("swq")` returns one row per parameter with nine columns:

| Column | Description |
| --- | --- |
| `parameter` | Exact case-sensitive raw WRIS column name to pass to `parameters=` |
| `wris_label` | Display label shown in India-WRIS |
| `reported_unit` | Unit label printed by India-WRIS (or `None` when WRIS omits a unit) |
| `category` | Thematic parameter group (e.g., `Oxygen & Organics`, `Major Ions`, `Trace Metals & Metalloids`) |
| `n_rows` | Count of non-null observations in the snapshot |
| `n_stations` | Count of stations with at least one non-null value |
| `date_min` | Earliest non-null observation date (`str | None`, ISO `YYYY-MM-DD`, e.g., `"1963-08-01"`, or `None` when `n_rows == 0`) |
| `date_max` | Latest non-null observation date (`str | None`, ISO `YYYY-MM-DD`, e.g., `"2026-12-15"`, or `None` when `n_rows == 0`) |
| `note` | Concise empirical notes on sibling columns, agency unit quirks, and outliers |

### Important Raw-Data Quirks

- **Raw WRIS identifiers:** Leading underscores and suffixes are preserved verbatim (`_do` for dissolved oxygen, `_as` for arsenic, `_24d` for 2,4-D, `na` for Sodium in mg/L vs `na_` for Percent Sodium).
- **Sibling columns kept separate:** Overlapping fields such as `ph_gen` vs `ph_fld`, `ec_gen` vs `ec_fld`, `bod3_27` vs `bod`, `nh3_n` vs `n_amonia`, `no3_n` vs `no3`, and `o_po4_p` vs `po4` are never merged automatically.
- **Upstream agency unit mixing:** `reported_unit` reflects the India-WRIS interface label, not lab certification. Several upstream agencies mix units within the same column—for example, CWC reports `fe` (Iron) and several trace metals in both `mg/L` and `µg/L` within the same year, and alkalinity/hardness reporting bases (`CaCO3` vs ion mass) differ across agencies. Always read the `note` column in `wris.parameters("swq")` and screen values before cross-agency aggregation.

## Discovery

Browse parameters, states, districts, basins, curated monitoring stations, and reporting agencies before querying observations—or explore stations interactively on the [Explorer](../explorer.md) map. Both `"swq"` and `"surface_water_quality"` are accepted as dataset names (see [Discovery](../user-guide/discovery.md)).

=== "Parameters"

    ```python
    import wrislib as wris

    params = wris.parameters("swq")
    ions = wris.parameters("swq", category="Major Ions")
    do_matches = wris.parameters("swq", search="dissolved oxygen")
    ```

=== "States and Basins"

    ```python
    import wrislib as wris

    states = wris.locations("swq")
    bihar_districts = wris.locations("swq", state="Bihar")
    basins = wris.locations("swq", level="basin")
    ganga_subs = wris.locations("swq", level="sub_basin", basin="Ganga")
    ```

=== "Stations"

    ```python
    import wrislib as wris

    ganga_sites = wris.stations("swq", basin="Ganga")
    do_sites = wris.stations("swq", state="Bihar", parameter="_do")
    cwc_sites = wris.stations("swq", agency="CWC")
    nearby_sites = wris.stations("swq", near=(25.59, 85.13, 50.0))
    ```

=== "Agencies"

    ```python
    import wrislib as wris

    all_agencies = wris.agencies("swq")
    mh_agencies = wris.agencies("swq", state="Maharashtra")
    ```

`wris.stations("swq", parameter="_do")` filters the curated station catalog to sites that actually measured `_do`, avoiding empty queries when targeting specialized parameters such as trace metals or pesticides.

## Querying Data

`parameters=` is **required** on `wris.swq()`. Pass a single parameter name (`"_do"`), a list of names (`["_do", "bod3_27", "ph_gen"]`), or `"all"` to retrieve all 97 parameter columns.

=== "Basin"

    ```python
    import wrislib as wris

    ganga_do = wris.swq(
        basin="Ganga",
        parameters="_do",
        start=2022,
        end=2024,
    )
    multi_param = wris.swq(
        sub_basin="Yamuna Lower",
        parameters=["_do", "bod3_27", "fcol_mpn"],
        start="2023-01-01",
        end="2023-12-31",
    )
    ```

=== "State and District"

    ```python
    import wrislib as wris

    bihar_wq = wris.swq(
        state="Bihar",
        parameters=["ph_gen", "ec_gen", "tds"],
        start=2023,
    )
    patna_wq = wris.swq(
        state="Bihar",
        district="Patna",
        parameters=["_do", "bod3_27"],
    )
    ```

=== "Spatial"

    ```python
    import wrislib as wris

    within_50km = wris.swq(
        near=(25.59, 85.13, 50.0),
        parameters=["_do", "ph_gen"],
        start=2023,
    )
    within_radius = wris.swq(
        near=(25.59, 85.13),
        radius_km=50.0,
        parameters="_do",
        start=2023,
    )
    within_box = wris.swq(
        bbox=(84.5, 25.0, 86.0, 26.0),
        parameters="_do",
    )
    ```

=== "Custom Polygon"

    ```python
    import wrislib as wris

    catchment_wq = wris.swq(
        geometry="watershed.geojson",
        parameters=["_do", "bod3_27", "no3_n"],
        start=2020,
        end=2024,
    )
    ```

=== "Station Code"

    ```python
    import wrislib as wris

    single = wris.swq(
        station="015-lgd3BEH",
        parameters=["_do", "ph_gen"],
    )
    sites = wris.stations("swq", basin="Ganga", parameter="_do")
    from_table = wris.swq(
        station=sites.head(5),
        parameters="_do",
        start=2023,
    )
    ```

=== "Full Panel"

    ```python
    import wrislib as wris

    full_panel = wris.swq(
        station="015-lgd3BEH",
        parameters="all",
        start=2023,
    )
    ```

### Date and Timestamp Bounds

`start=` and `end=` accept years (`2024`), `YYYY-MM` / `YYYY-MM-DD` strings, `datetime.date`, `datetime.datetime`, or `pd.Timestamp` (passing `pd.NaT` raises `ValueError`; see [Date Inputs](../user-guide/index.md#date-inputs)):

- **Date-only `end=` inputs** (`2024`, `"2025-01-01"`, `datetime.date(2025, 1, 1)`) are **full-day inclusive** through `23:59:59.999999999`, matching `wris.groundwater()` and `wris.discharge()`.
- **Timestamp `end=` inputs** (`datetime.datetime(2025, 1, 1)`, `pd.Timestamp("2025-01-01")`, `"2025-01-01 12:00:00"`) apply an **exact `<=` timestamp cutoff**. Because most WRIS SWQ samples carry collection times at `08:00:00` or later, pass a date string (`"2025-01-01"`) or `datetime.date(2025, 1, 1)` for whole-day queries rather than a midnight `pd.Timestamp`.

### Empty Results and Validation Errors

- **Zero-row matches:** Valid filters that match no rows return a **schema-preserving empty DataFrame** (with all 12 metadata columns plus the requested parameter columns).
- **Invalid inputs:** Unknown or wrong-case `parameters=` raises `ValueError` (with close-match suggestions), ambiguous unqualified districts (such as `"Aurangabad"`) raise `AmbiguousLocationError`, and unknown place names raise `LocationNotFoundError`.

### Empty-Row Handling (`drop_empty`)

| Call Pattern | `drop_empty` | Behavior |
| --- | --- | --- |
| `parameters="_do"` | `True` (default) | Drops rows where `_do` is `NaN` |
| `parameters=["_do", "bod3_27"]` | `True` (default) | Drops rows where **all** requested parameter columns are `NaN` |
| `parameters=["_do", "bod3_27"]` | `False` | Keeps all matching sample rows, including rows where selected parameters are `NaN` |
| `parameters="all"` | `True` or `False` | Preserves **all** matching sample rows, including empty-panel rows |

### Exact Opaque Station Codes

India-WRIS `station_code` values are preserved as **exact case-sensitive opaque strings** (never lowercased and never whitespace-trimmed). Case and trailing-space variants that identify distinct monitoring sites in WRIS—such as `049-cdbng` vs `049-CDBNG` or `028-MAHGAND` vs `028-MAHGAND `—remain strictly separate. When loading station codes from CSV, always pass `dtype={"station_code": str}`.

## Working with Results

Because an SWQ DataFrame can contain multiple parameter columns, both `wris.to_wide()` and `wris.seasonal_summary()` require an explicit single `value_col=` argument (omitting `value_col=` raises a `ValueError` rather than guessing a column). Both run pure numerical aggregation with zero warnings.

### Monthly Wide Matrix

```python
import wrislib as wris

df = wris.swq(
    basin="Ganga",
    parameters=["_do", "bod3_27"],
    start=2022,
    end=2024,
)
do_monthly = wris.to_wide(df, value_col="_do", freq="ME")
do_monthly.head()
```

### Seasonal Summary

Compute per-station IMD seasonal summaries (`winter`, `pre_monsoon`, `monsoon`, `post_monsoon`) for a chosen parameter:

```python
import wrislib as wris

df = wris.swq(
    basin="Ganga",
    parameters=["_do", "bod3_27"],
    start=2022,
    end=2024,
)
seasonal_do = wris.seasonal_summary(df, value_col="_do", pivot=True)
seasonal_do.head()
```

### GIS and Export

Summarize returned samples to one row per station with `wris.stations.from_dataframe()`, convert to a `GeoDataFrame`, or export directly via `out=` (with optional `format=` to override extension-based format detection, e.g. `"csv"`, `"parquet"`, `"json"`, `"geojson"`):

```python
import wrislib as wris

df = wris.swq(
    state="Bihar",
    parameters=["_do", "bod3_27"],
    start=2023,
    out="outputs/bihar_swq.parquet",
    format="parquet",
)
sites = wris.stations.from_dataframe(df)
gdf = wris.to_geodataframe(sites)
wris.export(sites, "outputs/bihar_swq_sites.geojson")
```

## Output Columns

`wris.swq()` returns 12 leading metadata columns followed by the exact requested raw parameter column(s), sorted deterministically by `station_code`, `datetime`, and `objectid`:

| Column | Type | Description |
| --- | --- | --- |
| `station_code` | `str` | Exact opaque case-sensitive WRIS station identifier |
| `station_name` | <code>str &#124; None</code> | Monitoring station name |
| `state` | <code>str &#124; None</code> | Canonical 2026 Survey of India state / UT name |
| `district` | <code>str &#124; None</code> | Canonical 2026 Survey of India district name |
| `basin` | <code>str &#124; None</code> | Canonical 2026 CWC river basin name |
| `sub_basin` | <code>str &#124; None</code> | Canonical 2026 CWC sub-basin name |
| `agency` | <code>str &#124; None</code> | Reporting agency (e.g., `CWC`, `CPCB`, state boards) |
| `latitude` | `float64` | Canonical station latitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
| `longitude` | `float64` | Canonical station longitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
| `datetime` | `datetime64[ns]` | Sample collection timestamp (India Standard Time) |
| `sample_collection_id` | `Int64` | WRIS sample identifier |
| `objectid` | `int64` | WRIS record identifier |
| `<parameter>...` | `float64` | Requested raw WRIS parameter column(s) in exact order |

Query summary metadata (`dataset`, `parameters`, `n_rows`, `n_stations`) is stored in `df.attrs`; see [Data Sources](../reference/data-sources.md) and [Configuration](../user-guide/caching-config.md) for snapshot caching and offline details.

## Data Handling

- **Curated 2026 catalog:** Every kept monitoring station receives one canonical WGS84 coordinate and canonical 2026 SOI/CWC `state`, `district`, `basin`, and `sub_basin` attributes. Non-ambient inland sites (sewage treatment plant outlets, urban/industrial drains, water works, borewells, springs, open-sea/beach coastal seawater stations, dummy IDs), proven coordinate errors (wrong-state, wrong-basin, within-state, DMS-as-decimal, duplicate, and reused multi-location coordinates), missing/offshore coordinates (> 5 km from Indian boundaries), and stations with zero measurements across all 97 parameters are excluded from the curated snapshot.
- **Exact duplicate removal only:** A row is deduplicated only when `(station_code, datetime, sample_collection_id, latitude, longitude, and all 97 parameter values)` are bit-for-bit identical. Conflicting or replicate lab rows at the same station and timestamp are preserved intact.
- **Unmodified raw values:** Numeric measurements are returned exactly as reported by India-WRIS without silent conversion, imputation, or clipping.

## See Also

- [Explorer](../explorer.md) — interactively browse SWQ stations, measured parameters, and copy ready-to-run `wris.swq()` code.
- [Discovery](../user-guide/discovery.md) — browse parameters, states, districts, basins, stations, agencies, and apply spatial filters.
- [Transforms](../user-guide/transforms-export.md) — reshape into wide matrices, compute IMD seasonal summaries, convert to GeoDataFrames, and export files.
- [Configuration](../user-guide/caching-config.md) — local cache management, offline mode, custom snapshot URLs, and reusable sessions.
- [Data Sources](../reference/data-sources.md) — India-WRIS coverage, hosted snapshot delivery, and known data notes.
