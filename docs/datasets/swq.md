# Surface Water Quality

<p class="page-lead">
Field and laboratory surface water quality measurements from Indian rivers, lakes, and reservoirs via India-WRIS, combining Central Water Commission (CWC), Central Pollution Control Board (CPCB), and state water-resources and pollution-control agencies.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Metrics</span>
    <span class="glance-value">97 water-quality parameters</span>
    <span class="glance-sub">Physico-chemical, nutrients, biology, metals</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Frequency</span>
    <span class="glance-value">Grab samples</span>
    <span class="glance-sub">Monthly, quarterly, and campaign sampling</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Coverage</span>
    <span class="glance-value">Pan-India inland waters</span>
    <span class="glance-sub">Rivers, lakes, and reservoirs, 1963–present</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Source</span>
    <span class="glance-value">India-WRIS</span>
    <span class="glance-sub">CWC, CPCB, and state agencies</span>
  </div>
</div>

## Quickstart

Fetch surface water quality observations for a river basin with `wris.swq()`, passing the India-WRIS parameter names you want to analyze (here `_do` for dissolved oxygen, `ph_gen` for pH, and `ec_gen` for electrical conductivity). Results are sorted by station and sample timestamp:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

ganga_wq = wris.swq(
    basin="Ganga",
    parameters=["_do", "ph_gen", "ec_gen"],
    start=2023,
    end=2024,
)
cols = [
    "station_code", "station_name", "state",
    "datetime", "_do", "ph_gen", "ec_gen",
]
ganga_wq[cols].round(2).head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">14,018 rows × 15 columns · showing 5 × 7</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>state</th>
          <th>datetime</th>
          <th class="num">_do</th>
          <th class="num">ph_gen</th>
          <th class="num">ec_gen</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>001-CDJPR</td>
          <td>Dhareri</td>
          <td>Madhya Pradesh</td>
          <td>2023-07-21 10:55:00</td>
          <td class="num">5.65</td>
          <td class="num">7.90</td>
          <td class="num">345.90</td>
        </tr>
        <tr>
          <td>1</td>
          <td>001-CDJPR</td>
          <td>Dhareri</td>
          <td>Madhya Pradesh</td>
          <td>2023-08-01 15:40:00</td>
          <td class="num">3.94</td>
          <td class="num">7.52</td>
          <td class="num">370.00</td>
        </tr>
        <tr>
          <td>2</td>
          <td>001-CDJPR</td>
          <td>Dhareri</td>
          <td>Madhya Pradesh</td>
          <td>2023-08-21 14:11:00</td>
          <td class="num">5.94</td>
          <td class="num">8.19</td>
          <td class="num">543.00</td>
        </tr>
        <tr>
          <td>3</td>
          <td>001-CDJPR</td>
          <td>Dhareri</td>
          <td>Madhya Pradesh</td>
          <td>2023-09-11 14:42:00</td>
          <td class="num">3.14</td>
          <td class="num">8.12</td>
          <td class="num">550.90</td>
        </tr>
        <tr>
          <td>4</td>
          <td>001-CDJPR</td>
          <td>Dhareri</td>
          <td>Madhya Pradesh</td>
          <td>2023-09-21 14:46:00</td>
          <td class="num">6.92</td>
          <td class="num">8.10</td>
          <td class="num">449.10</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

## Finding Parameters and Checking Units

Each grab sample in India-WRIS can report dozens of field and laboratory measurements with different units and reporting conventions. Start with `wris.parameters("swq")` to look up exact parameter names, units, observation counts, date spans, and agency reporting notes before querying:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

params = wris.parameters("swq")
oxygen = wris.parameters("swq", search="oxygen")
metals = wris.parameters(
    "swq", category="Trace Metals & Metalloids",
)
cols = [
    "parameter", "wris_label", "reported_unit",
    "n_stations", "note",
]
sample = ["_do", "bod3_27", "ph_gen", "no3_n", "fe"]
params[params["parameter"].isin(sample)][cols]
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">97 rows × 9 columns · showing 5 × 5</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>parameter</th>
          <th>wris_label</th>
          <th>reported_unit</th>
          <th class="num">n_stations</th>
          <th>note</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>11</td>
          <td>bod3_27</td>
          <td>Biochemical Oxygen Demand (mg/L)</td>
          <td>mg/L</td>
          <td class="num">3615</td>
          <td>BOD (3-day, 27°C column; rare upstream negatives)...</td>
        </tr>
        <tr>
          <td>26</td>
          <td>_do</td>
          <td>Dissolved Oxygen (mg/L)</td>
          <td>mg/L</td>
          <td class="num">4136</td>
          <td>Separate from saturation (do_sat_); frequent exact...</td>
        </tr>
        <tr>
          <td>35</td>
          <td>fe</td>
          <td>Iron (mg/L)</td>
          <td>mg/L</td>
          <td class="num">2236</td>
          <td>WRIS labels mg/L, but CWC mixes mg/L and µg/L in...</td>
        </tr>
        <tr>
          <td>49</td>
          <td>no3_n</td>
          <td>Nitrate (mg/L)</td>
          <td>mg/L</td>
          <td class="num">3407</td>
          <td>Nitrate column ('no3_n'); WRIS UI prints 'Nitrate...</td>
        </tr>
        <tr>
          <td>60</td>
          <td>ph_gen</td>
          <td>pH</td>
          <td class="na">None</td>
          <td class="num">4151</td>
          <td>Distinct from sibling ph_fld (most paired rows...</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

`wris.parameters("swq")` returns one row per parameter across nine columns:

| Column | Description |
| --- | --- |
| `parameter` | India-WRIS column name to pass to `parameters=` |
| `wris_label` | Display label shown in India-WRIS |
| `reported_unit` | Unit label printed by India-WRIS (`None` when omitted) |
| `category` | Thematic group (for example, `Oxygen & Organics`, `Major Ions`, `Trace Metals & Metalloids`) |
| `n_rows` | Number of non-null observations |
| `n_stations` | Number of stations with at least one measurement |
| `date_min` | Earliest observation date (<code>str &#124; None</code>, `YYYY-MM-DD`) |
| `date_max` | Latest observation date (<code>str &#124; None</code>, `YYYY-MM-DD`) |
| `note` | Practical notes on sibling fields, agency unit conventions, and outliers |

Before selecting parameters, note two India-WRIS conventions:

- **Exact, case-sensitive names:** Parameter names follow India-WRIS verbatim (mostly lowercase with leading underscores or suffixes), including `_do` (dissolved oxygen), `_as` (arsenic), `bod3_27` (3-day BOD at 27 °C), and `na` (sodium in mg/L) versus `na_` (percent sodium).
- **Separate sibling columns:** Field versus laboratory readings (`ph_gen` vs `ph_fld`, `ec_gen` vs `ec_fld`), incubation tests (`bod3_27` vs `bod`), and distinct chemical reporting bases (`nh3_n` vs `n_amonia`, `no3_n` vs `no3`, `o_po4_p` vs `po4`) stay in separate columns so measurements with different methods or chemical bases are not pooled together.

!!! warning "Check units before combining agencies"
    `reported_unit` reflects the label printed by India-WRIS rather than a harmonized unit across agencies. Several agencies mix units within the same column: for example, CWC reports iron (`fe`) and several trace metals in both `mg/L` and `µg/L` within the same year, and alkalinity or hardness bases (`CaCO3` vs ion mass) vary by agency. Check the `note` column in `wris.parameters("swq")` and screen values before aggregating across agencies.

## Discovery

Browse states, districts, basins, monitoring stations, and reporting agencies before downloading observations.

=== "States and Basins"

    ```python
    import wrislib as wris

    states = wris.locations("swq")
    bihar_districts = wris.locations("swq", state="Bihar")
    basins = wris.locations("swq", level="basin")
    ganga_subs = wris.locations(
        "swq", level="sub_basin", basin="Ganga",
    )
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

Passing `parameter=` to `wris.stations("swq", ...)` restricts the station list to sites that actually measured that constituent, which is especially helpful when looking for trace metals, nutrients, or pesticides. Browse stations and measured parameters interactively in the [Explorer](../explorer.md), or see [Discovery](../user-guide/discovery.md) for all lookup options.

## Querying Data

`wris.swq()` requires `parameters=` (a single name such as `"_do"`, a list of names, or `"all"` for all 97 columns) and filters by river basin, administrative boundary, coordinates, custom polygon, agency, or station code. Date bounds (`start=` and `end=`) are optional; see [Date Inputs](../user-guide/index.md#date-inputs) for supported formats.

=== "Basin"

    ```python
    import wrislib as wris

    ganga_cwc = wris.swq(
        basin="Ganga",
        parameters="_do",
        agency="CWC",
        start=2022,
        end=2024,
    )
    yamuna_wq = wris.swq(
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
        parameters=["_do", "ph_gen"],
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

    haridwar_all = wris.swq(
        station="015-HGDDDN",
        parameters="all",
        start=2023,
        end=2024,
    )
    sites = wris.stations(
        "swq", basin="Ganga", parameter="_do",
    )
    from_table = wris.swq(
        station=sites.head(5),
        parameters="_do",
        start=2023,
    )
    ```

`state=`, `district=`, `basin=`, `sub_basin=`, `agency=`, and `station=` accept a single value, a list, or a pandas `Series`, and `station=` also accepts a station `DataFrame` (such as output from `wris.stations("swq", ...)`). All location and spatial filters are optional (`parameters=` alone queries all stations).

For spatial queries, pass `near=(lat, lon, radius_km)` for a circular radius in kilometres, `bbox=(min_lon, min_lat, max_lon, max_lat)` for a WGS84 bounding box, or `geometry=` with a `.geojson`, `.shp`, or `.gpkg` file path, a `GeoDataFrame`, a `GeoSeries`, or a Shapely polygon.

Common alternate spellings such as `"Orissa"`, `"Kaveri"`, and `"Allahabad"` resolve to their current names. Ambiguous district names such as `"Aurangabad"` or `"Bilaspur"` raise `AmbiguousLocationError` and require `state=`; unknown place names raise `LocationNotFoundError`, and unknown parameter names raise `ValueError` with close-match suggestions.

By default (`drop_empty=True`), `wris.swq()` returns only sample rows where at least one requested parameter was measured. Pass `drop_empty=False` to keep every matching sample row even when all selected parameters are `NaN`.

## Working with Results

Reshape grab samples into monthly station matrices, compute seasonal summaries, plot multi-station time series, or export station locations to GIS formats. Since a surface water quality table holds one column per parameter, pass `value_col=` to `wris.to_wide()` and `wris.seasonal_summary()` to choose which parameter to summarize.

### Monthly Comparison and Plotting

Resample grab samples to monthly means with `wris.to_wide(df, value_col="_do", freq="MS")` to compare dissolved oxygen across stations along the Ganga and Yamuna against the CPCB 5 mg/L outdoor bathing guideline:

<div class="io-pair" markdown="1">

```python
import matplotlib.pyplot as plt
import wrislib as wris

stations = {
    "015-HGDDDN": "Haridwar (Upper Ganga)",
    "006-MGD3VNS": "Varanasi (Middle Ganga)",
    "015-UYDDEL": "Delhi (Yamuna)",
}
df = wris.swq(
    station=list(stations),
    parameters="_do",
    start=2023,
    end=2024,
)
monthly = wris.to_wide(df, value_col="_do", freq="MS")

fig, ax = plt.subplots(figsize=(6.4, 3.85))
for code, label in stations.items():
    ax.plot(
        monthly.index, monthly[code],
        marker="o", lw=2.0, label=label,
    )
ax.axhline(
    5.0, ls="--", lw=1.0, color="gray",
    label="CPCB 5 mg/L bathing guideline",
)
ax.set_ylabel("Dissolved oxygen (mg/L)")
ax.legend(frameon=False)
```

<div class="io-output">

<div class="io-plot">

<img src="../assets/plots/swq-ganga-do-light.png#only-light" alt="Monthly mean dissolved oxygen at Haridwar (Upper Ganga), Varanasi (Middle Ganga), and Delhi (Yamuna), 2023 to 2024">
<img src="../assets/plots/swq-ganga-do-dark.png#only-dark" alt="Monthly mean dissolved oxygen at Haridwar (Upper Ganga), Varanasi (Middle Ganga), and Delhi (Yamuna), 2023 to 2024">

</div>

</div>

</div>

### Seasonal Summary

`wris.seasonal_summary()` aggregates a chosen parameter across the four India Meteorological Department (IMD) seasons: `winter` (Jan–Feb), `pre_monsoon` (Mar–May), `monsoon` (Jun–Sep), and `post_monsoon` (Oct–Dec). Pass `pivot=True` for chronological `<year>_<season>` columns:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

bihar_2023 = wris.swq(
    state="Bihar",
    parameters=["_do", "ph_gen"],
    start=2023,
    end=2023,
)
seasonal = wris.seasonal_summary(
    bihar_2023, value_col="_do", pivot=True,
)
cols = [
    "station_name", "district",
    "2023_winter", "2023_pre_monsoon",
    "2023_monsoon", "2023_post_monsoon",
]
seasonal[cols].round(2).head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">27 rows × 13 columns · showing 5 × 6</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_name</th>
          <th>district</th>
          <th class="num">2023_winter</th>
          <th class="num">2023_pre_monsoon</th>
          <th class="num">2023_monsoon</th>
          <th class="num">2023_post_monsoon</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>Buxar</td>
          <td>Buxar</td>
          <td class="num">6.56</td>
          <td class="num">6.56</td>
          <td class="num">6.68</td>
          <td class="num">6.93</td>
        </tr>
        <tr>
          <td>1</td>
          <td>Gandhighat</td>
          <td>Patna</td>
          <td class="num">9.78</td>
          <td class="num">8.62</td>
          <td class="num">7.56</td>
          <td class="num">7.62</td>
        </tr>
        <tr>
          <td>2</td>
          <td>Sikandarpur (Muzzafarpur)</td>
          <td>Muzaffarpur</td>
          <td class="num">5.40</td>
          <td class="num">5.17</td>
          <td class="num">5.47</td>
          <td class="num">5.80</td>
        </tr>
        <tr>
          <td>3</td>
          <td>Hathidah</td>
          <td>Patna</td>
          <td class="num">6.41</td>
          <td class="num">6.32</td>
          <td class="num">6.90</td>
          <td class="num">7.05</td>
        </tr>
        <tr>
          <td>4</td>
          <td>LABHA</td>
          <td>Katihar</td>
          <td class="num">8.01</td>
          <td class="num">6.61</td>
          <td class="num">4.96</td>
          <td class="num">5.48</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

### GIS and Export

Summarize fetched samples to one row per reporting station with `wris.stations.from_dataframe()`, attach WGS84 point geometries in `EPSG:4326` with `wris.to_geodataframe()`, or write directly to disk via `out=` or `wris.export()` (`.parquet`, `.csv`, `.json`, or `.geojson`):

```python
import wrislib as wris

bihar = wris.swq(
    state="Bihar",
    parameters=["_do", "ph_gen"],
    start=2023,
    end=2023,
    out="outputs/bihar_swq.parquet",
)
sites = wris.stations.from_dataframe(bihar)
gdf = wris.to_geodataframe(sites)
wris.export(gdf, "outputs/bihar_swq_sites.geojson")
```

## Output Columns

`wris.swq()` returns 12 station and sample metadata columns followed by each requested parameter column in order, sorted by station and sample timestamp. Most workflows use these columns:

| Column | Type | Description |
| --- | --- | --- |
| `station_code` | `str` | Unique India-WRIS station identifier |
| `station_name` | <code>str &#124; None</code> | Monitoring station name |
| `state` | <code>str &#124; None</code> | State or Union Territory name |
| `district` | <code>str &#124; None</code> | District name |
| `basin` | <code>str &#124; None</code> | River basin name |
| `agency` | <code>str &#124; None</code> | Reporting agency (for example, `CWC`, `CPCB`, state boards) |
| `datetime` | `datetime64[ns]` | Sample collection timestamp (<span class="unit-pill">IST</span>) |
| `<parameter>...` | `float64` | Requested India-WRIS parameter column(s); units in `wris.parameters("swq")` |

??? info "Full Output Schema (12 metadata columns + requested parameters)"

    <p class="schema-group-title">Identifiers and Geography</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `station_code` | `str` | Unique India-WRIS station identifier |
    | `station_name` | <code>str &#124; None</code> | Monitoring station name |
    | `state` | <code>str &#124; None</code> | State or Union Territory name |
    | `district` | <code>str &#124; None</code> | District name |
    | `basin` | <code>str &#124; None</code> | River basin name |
    | `sub_basin` | <code>str &#124; None</code> | Sub-basin name |
    | `agency` | <code>str &#124; None</code> | Reporting agency (for example, `CWC`, `CPCB`, state boards) |

    <p class="schema-group-title">Coordinates</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `latitude` | `float64` | Station latitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `longitude` | `float64` | Station longitude in decimal degrees (<span class="unit-pill">WGS84</span>) |

    <p class="schema-group-title">Sample Records and Measurements</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `datetime` | `datetime64[ns]` | Sample collection timestamp (<span class="unit-pill">IST</span>) |
    | `sample_collection_id` | `Int64` | India-WRIS sample identifier |
    | `objectid` | `int64` | India-WRIS record identifier |
    | `<parameter>...` | `float64` | Requested India-WRIS parameter column(s) in exact order |

Query summary metadata (`dataset`, `parameters`, `n_rows`, and `n_stations`) is stored in `df.attrs`.

## Data Handling

- **Inland monitoring sites:** Covers ambient inland surface-water stations (rivers, lakes, and reservoirs) across India. Station codes are case-sensitive and preserved verbatim from India-WRIS, including leading zeros.
- **Missing values:** Unmeasured parameters in a grab sample appear as `NaN`.
- **Duplicate rows:** Exact repeat records are removed, while differing replicate measurements recorded at the same station and timestamp are kept so you can inspect or average them explicitly.
- **Reported values:** Numeric measurements are returned as published by India-WRIS without rescaling or unit conversion; review `reported_unit` and `note` in `wris.parameters("swq")` before pooling across agencies or sibling columns.

## See Also

- [Explorer](../explorer.md): browse water quality stations, inspect measured parameters, and copy ready-to-run `wris.swq()` code.
- [Discovery](../user-guide/discovery.md): look up parameters, states, districts, basins, stations, agencies, and spatial filters.
- [Transforms](../user-guide/transforms-export.md): build wide time-series matrices, compute IMD seasonal summaries, convert to GeoDataFrames, and export files.
- [Configuration](../user-guide/caching-config.md): manage local caching, offline mode, and session settings.
- [API Reference](../reference/api.md#wrisswq): complete parameter signature, return columns, and exceptions for `wris.swq()`.
- [Data Sources](../reference/data-sources.md): India-WRIS agency coverage and parameter conventions.
