# Groundwater Quality

<p class="page-lead">
Field and laboratory groundwater quality observations from monitoring wells across India via India-WRIS and the National Water Data Portal (NWDP), combining the Central Ground Water Board (CGWB), Central Pollution Control Board (CPCB), and state groundwater agencies.
</p>

<div class="glance-grid">
  <div class="glance-card">
    <span class="glance-label">Metrics</span>
    <span class="glance-value">52 measured parameters</span>
    <span class="glance-sub">Major ions, fluoride, nitrate, metals, irrigation indices</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Frequency</span>
    <span class="glance-value">Grab samples</span>
    <span class="glance-sub">Annual, pre/post-monsoon, and campaign sampling</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Coverage</span>
    <span class="glance-value">Pan-India monitoring wells</span>
    <span class="glance-sub">40,866 wells across 34 states and UTs, 1972 to present</span>
  </div>
  <div class="glance-card">
    <span class="glance-label">Source</span>
    <span class="glance-value">India-WRIS and NWDP</span>
    <span class="glance-sub">CGWB, CPCB, and state groundwater agencies</span>
  </div>
</div>

## Quickstart

Fetch groundwater quality observations for a state with `wris.gwq()`, passing the India-WRIS parameter names you want to analyze (here `ec_gen` for electrical conductivity, `f` for fluoride, and `no3` for nitrate). Results are sorted by station and sample timestamp:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

rj_wq = wris.gwq(
    state="Rajasthan",
    parameters=["ec_gen", "f", "no3"],
    start=2022,
    end=2023,
)
cols = [
    "station_code", "station_name", "district",
    "datetime", "ec_gen", "f", "no3",
]
rj_wq[cols].round(2).head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">11,741 rows × 15 columns · showing 5 × 7</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>district</th>
          <th>datetime</th>
          <th class="num">ec_gen</th>
          <th class="num">f</th>
          <th class="num">no3</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>231020074172501</td>
          <td>CHOTA DUNGRA</td>
          <td>Banswara</td>
          <td>2023-06-30 09:30:00</td>
          <td class="num">970.00</td>
          <td class="num">1.83</td>
          <td class="num">65.00</td>
        </tr>
        <tr>
          <td>1</td>
          <td>231846074224701</td>
          <td>Charakni</td>
          <td>Banswara</td>
          <td>2023-06-30 09:30:00</td>
          <td class="num">1680.00</td>
          <td class="num">3.00</td>
          <td class="num">70.00</td>
        </tr>
        <tr>
          <td>2</td>
          <td>232415074160001</td>
          <td>Bagidora</td>
          <td>Banswara</td>
          <td>2023-05-30 14:31:00</td>
          <td class="num">690.00</td>
          <td class="num">2.13</td>
          <td class="num">1.50</td>
        </tr>
        <tr>
          <td>3</td>
          <td>232415074160001</td>
          <td>Bagidora</td>
          <td>Banswara</td>
          <td>2023-06-30 09:30:00</td>
          <td class="num">690.00</td>
          <td class="num">2.13</td>
          <td class="num">1.50</td>
        </tr>
        <tr>
          <td>4</td>
          <td>232500074230001</td>
          <td>BARODIA</td>
          <td>Banswara</td>
          <td>2023-06-30 09:30:00</td>
          <td class="num">884.00</td>
          <td class="num">0.40</td>
          <td class="num">27.00</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

## Finding Parameters and Checking Units

Groundwater quality samples follow the 97-column India-WRIS water-quality directory, with 52 parameters populated in groundwater observations across major ions, fluoride, nitrate, trace elements, and irrigation indices. `wris.parameters("gwq")` lists the 52 populated parameters by default (pass `include_empty=True` to list all 97 India-WRIS water-quality columns, including parameters not reported in groundwater) along with reported units, observation counts, date spans, and agency reporting notes:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

params = wris.parameters("gwq")
fluoride = wris.parameters("gwq", search="fluoride")
metals = wris.parameters(
    "gwq", category="Trace Metals & Elements",
)
cols = [
    "parameter", "wris_label", "reported_unit",
    "n_stations", "note",
]
sample = ["ec_gen", "ph_gen", "f", "no3", "_as"]
params[params["parameter"].isin(sample)][cols]
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">52 rows × 9 columns · showing 5 × 5</span>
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
          <td>1</td>
          <td>_as</td>
          <td>Arsenic (mg/L)</td>
          <td>mg/L</td>
          <td class="num">8490</td>
          <td>Arsenic concentration returned verbatim; some regional agency records mix mg/L and ug/L...</td>
        </tr>
        <tr>
          <td>14</td>
          <td>ec_gen</td>
          <td>Electrical Conductivity (µS/cm at 25°C)</td>
          <td>µS/cm at 25°C</td>
          <td class="num">40785</td>
          <td>Laboratory electrical conductivity as reported in uS/cm at 25 C; keep distinct from ec_fld...</td>
        </tr>
        <tr>
          <td>15</td>
          <td>f</td>
          <td>Fluoride (mg/L)</td>
          <td>mg/L</td>
          <td class="num">34902</td>
          <td>Fluoride concentration as reported in mg/L; watch for occasional integer rounding, zero...</td>
        </tr>
        <tr>
          <td>35</td>
          <td>ph_gen</td>
          <td>pH</td>
          <td class="na">None</td>
          <td class="num">40097</td>
          <td>Laboratory pH returned verbatim without unit label; includes occasional integer-rounded...</td>
        </tr>
        <tr>
          <td>49</td>
          <td>no3</td>
          <td class="na">None</td>
          <td class="na">None</td>
          <td class="num">28649</td>
          <td>Nitrate concentration returned verbatim; chemical basis mixes NO3 and NO3-N (~4.43x ratio)...</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

`wris.parameters("gwq")` returns one row per parameter across nine columns:

| Column | Description |
| --- | --- |
| `parameter` | Parameter column name to pass to `parameters=` |
| `wris_label` | Display label shown in India-WRIS (`None` when omitted) |
| `reported_unit` | Unit label printed by India-WRIS (`None` when omitted) |
| `category` | Thematic group (for example, `Major Ions`, `Nutrients`, `Trace Metals & Elements`, `Irrigation Indices`) |
| `n_rows` | Number of non-null observations |
| `n_stations` | Number of monitoring wells with at least one measurement |
| `date_min` | Earliest observation date (<code>str &#124; None</code>, `YYYY-MM-DD`) |
| `date_max` | Latest observation date (<code>str &#124; None</code>, `YYYY-MM-DD`) |
| `note` | Practical notes on sibling columns, unit conventions, and screening checks |

Before selecting parameters, note two India-WRIS conventions:

- **Case-sensitive parameter names:** Parameter names match India-WRIS verbatim (lowercase with leading underscores or suffixes), including `_as` (arsenic), `f` (fluoride), `na` (sodium in mg/L) versus `na_` (percent sodium), and `uranium`.
- **Separate sibling columns:** Laboratory versus field measurements (`ph_gen` vs `ph_fld`, `ec_gen` vs `ec_fld`) and distinct chemical reporting bases (`no3` vs `no3_n`, `o_po4_p` vs `po4`) remain in separate columns so measurements with different methods or chemical bases are not combined automatically.

!!! warning "Check units and chemical bases before combining agencies"
    `reported_unit` reflects the label printed by India-WRIS rather than a harmonized unit across agencies. Trace metals (such as `_as`, `fe`, and `uranium`) can mix `mg/L` and `µg/L` across agencies or years, nitrate columns (`no3`, `no3_n`) mix `NO3` and `NO3-N` bases, and hardness or carbonate columns vary between `CaCO3` and ion-mass bases. Inspect `wris.parameters("gwq")` and verify units before pooling across agencies.

## Discovery

Browse states, districts, river basins, monitoring wells, and reporting agencies before downloading observations. `wris.stations("gwq")` also includes well construction metadata (`well_type`, `aquifer_type`, and `well_depth_m`) where reported by the monitoring agency:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

rj_f_wells = wris.stations("gwq", state="Rajasthan", parameter="f")
cols = [
    "station_code", "station_name", "district",
    "well_type", "well_depth_m", "n_samples",
]
rj_f_wells[cols].head(5)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">9,277 rows × 17 columns · showing 5 × 6</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th></th>
          <th>station_code</th>
          <th>station_name</th>
          <th>district</th>
          <th>well_type</th>
          <th class="num">well_depth_m</th>
          <th class="num">n_samples</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>0</td>
          <td>231020074172501</td>
          <td>CHOTA DUNGRA</td>
          <td>Banswara</td>
          <td>Dug Well</td>
          <td class="num">9.80</td>
          <td class="num">11</td>
        </tr>
        <tr>
          <td>1</td>
          <td>231200074270002</td>
          <td>KUSALGARH</td>
          <td>Banswara</td>
          <td>Dug Well</td>
          <td class="num">8.52</td>
          <td class="num">10</td>
        </tr>
        <tr>
          <td>2</td>
          <td>231200074280001</td>
          <td>Kusalgarh</td>
          <td>Banswara</td>
          <td>Bore Well</td>
          <td class="num">150.00</td>
          <td class="num">3</td>
        </tr>
        <tr>
          <td>3</td>
          <td>231234074285301</td>
          <td>Kalakhet_Pz</td>
          <td>Banswara</td>
          <td class="na">None</td>
          <td class="na">NaN</td>
          <td class="num">2</td>
        </tr>
        <tr>
          <td>4</td>
          <td>231330074180001</td>
          <td>Bhura Kua</td>
          <td>Banswara</td>
          <td>Dug Well</td>
          <td class="num">10.50</td>
          <td class="num">11</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

=== "States and Basins"

    ```python
    import wrislib as wris

    states = wris.locations("gwq")
    rj_districts = wris.locations("gwq", state="Rajasthan")
    basins = wris.locations("gwq", level="basin")
    ganga_subs = wris.locations(
        "gwq", level="sub_basin", basin="Ganga",
    )
    ```

=== "Stations"

    ```python
    import wrislib as wris

    ganga_wells = wris.stations("gwq", basin="Ganga")
    as_wells = wris.stations("gwq", state="West Bengal", parameter="_as")
    cgwb_wells = wris.stations("gwq", agency="CGWB")
    nearby_wells = wris.stations("gwq", near=(26.91, 75.79, 50.0))
    ```

=== "Agencies"

    ```python
    import wrislib as wris

    all_agencies = wris.agencies("gwq")
    rj_agencies = wris.agencies("gwq", state="Rajasthan")
    ```

Passing `parameter=` to `wris.stations("gwq", ...)` narrows the station list to wells that actually measured that constituent, which is useful when searching for arsenic, uranium, iron, or irrigation indices. Browse monitoring wells and measured parameters interactively in the [Explorer](../explorer.md), or see [Discovery](../user-guide/discovery.md) for all lookup options.

## Querying Data

Pass `parameters=` to `wris.gwq()` to select the constituents you want to analyze (a single name such as `"f"`, a list of names, or `"all"` for all 52 populated columns), and narrow results by state, district, river basin, sub-basin, agency, well name (`search=`), coordinates, custom polygon, or station code. Date bounds (`start=` and `end=`) are optional; see [Date Inputs](../user-guide/index.md#date-inputs) for supported formats.

=== "State and District"

    ```python
    import wrislib as wris

    rj_wq = wris.gwq(
        state="Rajasthan",
        parameters=["ec_gen", "f", "no3"],
        start=2020,
        end=2023,
    )
    nagaur_f = wris.gwq(
        state="Rajasthan",
        district="Nagaur",
        parameters=["f", "ec_gen", "tds"],
    )
    ```

=== "Basin"

    ```python
    import wrislib as wris

    ganga_as = wris.gwq(
        basin="Ganga",
        parameters=["_as", "fe", "ph_gen"],
        agency="CGWB",
        start=2018,
        end=2024,
    )
    cauvery_ions = wris.gwq(
        basin="Cauvery",
        parameters=["ca", "mg", "na", "k", "hco3", "cl", "so4"],
        start=2022,
    )
    ```

=== "Spatial"

    ```python
    import wrislib as wris

    within_50km = wris.gwq(
        near=(26.91, 75.79, 50.0),
        parameters=["ec_gen", "f"],
        start=2020,
    )
    within_box = wris.gwq(
        bbox=(73.0, 26.0, 75.0, 27.5),
        parameters="f",
    )
    ```

=== "Custom Polygon"

    ```python
    import wrislib as wris

    aquifer_wq = wris.gwq(
        geometry="aquifer_zone.geojson",
        parameters=["ec_gen", "f", "no3"],
        start=2018,
        end=2023,
    )
    ```

=== "Station Code"

    ```python
    import wrislib as wris

    well_all = wris.gwq(
        station="231020074172501",
        parameters="all",
    )
    wells = wris.stations(
        "gwq", state="Rajasthan", district="Nagaur", parameter="f",
    )
    dug_wells = wells[wells["well_type"] == "Dug Well"]
    dug_wq = wris.gwq(
        station=dug_wells,
        parameters=["ec_gen", "f"],
        start=2020,
    )
    ```

`state=`, `district=`, `basin=`, `sub_basin=`, `agency=`, and `station=` accept a single value, a list, or a pandas `Series`, and `station=` also accepts a station `DataFrame` from `wris.stations("gwq", ...)` (for example, after filtering wells by `well_type`, `aquifer_type`, or `well_depth_m`). All location and spatial filters are optional (`parameters=` alone queries all monitoring wells).

For spatial queries, pass `near=(lat, lon, radius_km)` for a circular radius in kilometres, `bbox=(min_lon, min_lat, max_lon, max_lat)` for a WGS84 bounding box, or `geometry=` with a `.geojson`, `.shp`, or `.gpkg` file path, a `GeoDataFrame`, a `GeoSeries`, or a Shapely polygon.

Common alternate spellings such as `"Orissa"`, `"Kaveri"`, and `"Allahabad"` resolve to their current names. Ambiguous district names such as `"Aurangabad"` or `"Bilaspur"` raise `AmbiguousLocationError` and require `state=`; unknown place names raise `LocationNotFoundError`, and unknown parameter names raise `ValueError` with close-match suggestions.

By default (`drop_empty=True`), `wris.gwq()` returns only sample rows where at least one requested parameter was measured. Pass `drop_empty=False` to keep every matching sample row even when all selected parameters are `NaN`.

## Working with Results

Reshape grab samples into annual or monthly well matrices, compute seasonal summaries, plot multi-year regional comparisons, or export monitoring well locations to GIS formats. Pass `value_col=` to `wris.to_wide()` and `wris.seasonal_summary()` to choose which parameter column to summarize. Manual monitoring wells are sampled on irregular dates, so pass `freq=` (such as `"YS"`, `"YE"`, or `"MS"`) to `wris.to_wide()` to align observations onto a regular time step and average repeat samples within each period.

### Multi-Year Comparison and Plotting

Resample well observations to annual station means with `wris.to_wide(sub, value_col="f", freq="YS")` and take the cross-well median to compare groundwater fluoride across arid, semi-arid, and humid districts of Rajasthan against the Bureau of Indian Standards (BIS IS 10500:2012) drinking-water limits:

<div class="io-pair" markdown="1">

```python
import matplotlib.pyplot as plt
import wrislib as wris

districts = {
    "Nagaur": "Nagaur (Arid West)",
    "Jaipur": "Jaipur (Semi-Arid Central)",
    "Bundi": "Bundi (Humid Southeast)",
}
df = wris.gwq(
    state="Rajasthan",
    district=list(districts),
    parameters="f",
    start=2016,
    end=2023,
)

fig, ax = plt.subplots(figsize=(7.6, 3.6))
for dist, label in districts.items():
    sub = df[df["district"] == dist]
    annual = wris.to_wide(sub, value_col="f", freq="YS")
    ax.plot(
        annual.index, annual.median(axis=1),
        marker="o", lw=2.1, label=label,
    )
ax.axhline(
    1.5, ls="--", lw=1.1, color="gray",
    label="BIS 1.5 mg/L permissible limit",
)
ax.axhline(
    1.0, ls=":", lw=1.0, color="gray",
    label="BIS 1.0 mg/L acceptable limit",
)
ax.set_ylabel("Median fluoride (mg/L)")
ax.legend(frameon=False)
```

<div class="io-output">

<div class="io-plot">

<img src="../assets/plots/gwq_fluoride_rajasthan_light.png#only-light" alt="Annual median groundwater fluoride in Nagaur, Jaipur, and Bundi districts of Rajasthan from 2016 to 2023 compared against BIS drinking-water limits">
<img src="../assets/plots/gwq_fluoride_rajasthan_dark.png#only-dark" alt="Annual median groundwater fluoride in Nagaur, Jaipur, and Bundi districts of Rajasthan from 2016 to 2023 compared against BIS drinking-water limits">

</div>

</div>

</div>

### Annual Station Matrix

Build a year-by-well matrix with `wris.to_wide(df, value_col="f", freq="YE")` for trend screening, gap inspection, or statistical modeling:

<div class="io-pair" markdown="1">

```python
import wrislib as wris

nagaur = wris.gwq(
    state="Rajasthan",
    district="Nagaur",
    parameters=["ec_gen", "f", "no3"],
    start=2020,
    end=2023,
)
wide_f = wris.to_wide(nagaur, value_col="f", freq="YE")
complete = wide_f.columns[wide_f.notna().all()][:5]
wide_f[complete].round(2)
```

<div class="io-output">
  <div class="io-output-bar">
    <span class="io-output-badge">DataFrame</span>
    <span class="io-output-shape">4 rows × 152 columns · showing 4 × 5</span>
  </div>
  <div class="df-wrap">
    <table class="df-table">
      <thead>
        <tr>
          <th>datetime</th>
          <th class="num">RJGW_6104</th>
          <th class="num">RJGW_6105</th>
          <th class="num">RJGW_6106</th>
          <th class="num">RJGW_6107</th>
          <th class="num">RJGW_6108</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>2020-12-31</td>
          <td class="num">1.90</td>
          <td class="num">2.80</td>
          <td class="num">1.40</td>
          <td class="num">0.80</td>
          <td class="num">3.10</td>
        </tr>
        <tr>
          <td>2021-12-31</td>
          <td class="num">2.00</td>
          <td class="num">3.01</td>
          <td class="num">1.50</td>
          <td class="num">0.91</td>
          <td class="num">3.00</td>
        </tr>
        <tr>
          <td>2022-12-31</td>
          <td class="num">0.28</td>
          <td class="num">2.16</td>
          <td class="num">4.88</td>
          <td class="num">1.88</td>
          <td class="num">0.72</td>
        </tr>
        <tr>
          <td>2023-12-31</td>
          <td class="num">1.00</td>
          <td class="num">1.70</td>
          <td class="num">1.80</td>
          <td class="num">2.70</td>
          <td class="num">0.31</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>

</div>

For networks with multi-season sampling (such as Kerala or Tamil Nadu), use `wris.seasonal_summary(df, value_col="ec_gen", pivot=True)` to aggregate across the four India Meteorological Department (IMD) seasons (`winter`, `pre_monsoon`, `monsoon`, and `post_monsoon`).

### GIS and Export

Summarize fetched samples to one row per monitoring well with `wris.stations.from_dataframe()`, attach WGS84 point geometries in `EPSG:4326` with `wris.to_geodataframe()`, or write directly to disk via `out=` or `wris.export()` (`.parquet`, `.csv`, `.json`, or `.geojson`):

```python
import wrislib as wris

nagaur = wris.gwq(
    state="Rajasthan",
    district="Nagaur",
    parameters=["ec_gen", "f", "no3"],
    start=2020,
    end=2023,
    out="outputs/nagaur_gwq.parquet",
)
wells = wris.stations.from_dataframe(nagaur)
gdf = wris.to_geodataframe(wells)
wris.export(gdf, "outputs/nagaur_gwq_wells.geojson")
```

## Output Columns

`wris.gwq()` returns 12 station and sample metadata columns followed by each requested parameter column in order, sorted by station and sample timestamp. Most workflows use these columns:

| Column | Type | Description |
| --- | --- | --- |
| `station_code` | `str` | Unique monitoring well identifier |
| `station_name` | <code>str &#124; None</code> | Monitoring well or village name |
| `state` | <code>str &#124; None</code> | State or Union Territory name |
| `district` | <code>str &#124; None</code> | District name |
| `basin` | <code>str &#124; None</code> | River basin name |
| `agency` | <code>str &#124; None</code> | Reporting agency (for example, `CGWB`, `CPCB`, state groundwater agencies) |
| `datetime` | `datetime64[ns]` | Sample collection timestamp (<span class="unit-pill">IST</span>) |
| `<parameter>...` | `float64` | Requested India-WRIS parameter column(s); units in `wris.parameters("gwq")` |

??? info "Full Output Schema (12 metadata columns + requested parameters)"

    <p class="schema-group-title">Identifiers and Geography</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `station_code` | `str` | Unique monitoring well identifier |
    | `station_name` | <code>str &#124; None</code> | Monitoring well or village name |
    | `state` | <code>str &#124; None</code> | State or Union Territory name |
    | `district` | <code>str &#124; None</code> | District name |
    | `basin` | <code>str &#124; None</code> | River basin name |
    | `sub_basin` | <code>str &#124; None</code> | Sub-basin name |
    | `agency` | <code>str &#124; None</code> | Reporting agency (for example, `CGWB`, `CPCB`, state groundwater agencies) |

    <p class="schema-group-title">Coordinates</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `latitude` | `float64` | Well latitude in decimal degrees (<span class="unit-pill">WGS84</span>) |
    | `longitude` | `float64` | Well longitude in decimal degrees (<span class="unit-pill">WGS84</span>) |

    <p class="schema-group-title">Sample Records and Measurements</p>

    | Column | Type | Description |
    | --- | --- | --- |
    | `datetime` | `datetime64[ns]` | Sample collection timestamp (<span class="unit-pill">IST</span>) |
    | `sample_collection_id` | `Int64` | India-WRIS sample identifier (`<NA>` when not assigned) |
    | `objectid` | `Int64` | India-WRIS record identifier (`<NA>` when not assigned) |
    | `<parameter>...` | `float64` | Requested India-WRIS parameter column(s) in exact order |

Query summary metadata (`dataset`, `parameters`, `n_rows`, and `n_stations`) is stored in `df.attrs`. Well attributes (`well_type`, `aquifer_type`, and `well_depth_m`) are returned by `wris.stations("gwq")` and can be joined on `station_code` when needed.

## Data Handling

- **Reported values:** Numeric measurements are returned as published without rescaling or unit conversion. Some parameters mix reporting units or chemical bases across agencies or years, so inspect `wris.parameters("gwq")` before combining subsets.
- **Missing values and replicates:** Unmeasured parameters appear as `NaN`. Identical repeat rows at the same station and timestamp are removed, while differing replicate measurements recorded at the same timestamp are kept for explicit inspection or averaging.
- **Screening before trend analysis:** Check ionic charge balance (cations versus anions), TDS-to-EC ratios, and multi-year well continuity before computing long-term trends or regional averages.

## See Also

- [Explorer](../explorer.md): browse groundwater quality monitoring wells, inspect measured parameters, and copy ready-to-run `wris.gwq()` code.
- [Discovery](../user-guide/discovery.md): look up parameters, states, districts, basins, monitoring wells, agencies, and spatial filters.
- [Transforms](../user-guide/transforms-export.md): build wide time-series matrices, compute IMD seasonal summaries, convert to GeoDataFrames, and export files.
- [Configuration](../user-guide/caching-config.md): manage local caching, offline mode, and session settings.
- [API Reference](../reference/api.md#wrisgwq): complete parameter signature, return columns, and exceptions for `wris.gwq()`.
- [Data Sources](../reference/data-sources.md): India-WRIS and NWDP agency coverage and parameter conventions.
