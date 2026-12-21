# Finding Stations

<p class="page-lead">
Browse valid states, districts, river basins, reporting agencies, reservoirs, and monitoring stations, or narrow results to a geographic area before downloading observations.
</p>

!!! tip "Station Explorer"
    Prefer to browse visually? Open the [Explorer](../explorer.md) map to filter river gauges, wells, water quality stations, and reservoirs by state, basin, parameter, or category, select by radius, bounding box, or polygon, and copy generated `wrislib` code or export the selection as CSV or GeoJSON.

| Function | Purpose | Applies To |
| --- | --- | --- |
| `wris.locations()` | List valid states, districts, basins, sub-basins, and rivers | All datasets |
| `wris.agencies()` | List reporting agencies nationwide or by state | All datasets |
| `wris.parameters()` | Browse India-WRIS parameter names, units, categories, and coverage | Surface Water Quality (`"swq"`), Groundwater Quality (`"gwq"`) |
| `wris.stations()` | Browse river gauge, monitoring well, water quality station, and reservoir metadata | All datasets |
| `wris.reservoirs()` | Browse storage and operational reservoirs with dam attributes | Reservoir Storage, Reservoir Operations |
| `wris.stations.from_dataframe()` | Summarize an observation table to one row per station | Any downloaded DataFrame |
| `wris.filter_spatial()` | Filter a table by radius, bounding box, or polygon | Any DataFrame with coordinates |

## Locations

Use `wris.locations(dataset, ...)` to list valid geographic names for `"discharge"` (`"river_discharge"`), `"groundwater"`, `"swq"` (`"surface_water_quality"`), `"gwq"` (`"groundwater_quality"`), `"reservoir"`, or `"reservoir_operations"`. Passing `state=` implies districts; passing `basin=` implies sub-basins (or rivers for `"reservoir_operations"`):

| To list | Example |
| --- | --- |
| All states | `wris.locations("groundwater")` |
| Districts in a state | `wris.locations("groundwater", state="Goa")` |
| All basins | `wris.locations("groundwater", "basin")` |
| Sub-basins in a basin | `wris.locations("groundwater", basin="Cauvery")` |
| Monitored rivers *(discharge)* | `wris.locations("discharge", "river", basin="Mahanadi")` |
| Rivers in a basin *(operations)* | `wris.locations("reservoir_operations", basin="Krishna")` |
| Matching districts nationwide | `wris.locations("groundwater", "district", search="nagpur")` |

### Search and Alternate Place Names

Pass `search=` to find partial matches regardless of capitalization. Across location filters, common alternate or historical spellings (such as `"Orissa"` for `"Odisha"`, `"Kaveri"` for `"Cauvery"`, `"Poona"` for `"Pune"`, and `"Allahabad"` for `"Prayagraj"`) match current names. In river discharge, groundwater, surface water quality, and groundwater quality queries (`wris.stations()`, `wris.discharge()`, `wris.groundwater()`, `wris.swq()`, and `wris.gwq()`), ambiguous or split district names such as `"Aurangabad"`, `"Bilaspur"`, and `"Bengaluru"` raise `AmbiguousLocationError` and prompt for `state=` or the full district name (for example, `"Bengaluru Urban"`).

```python
import wrislib as wris

pune_matches = wris.locations(
    "groundwater", "district", search="pune"
)
odisha_districts = wris.locations("groundwater", state="Orissa")
kaveri_sub = wris.locations("groundwater", basin="Kaveri")
mahanadi_rivers = wris.locations(
    "discharge", "river", basin="Mahanadi"
)
mh_res_districts = wris.locations("reservoir", state="Maharashtra")
```

In river discharge queries, `level="river"` lists portal-reported river names from the station catalog (some telemetric gauges have no river name, so use `basin=` or `sub_basin=` for complete spatial coverage). See [`wris.locations()`](../reference/api.md#wrislocations) in the API Reference for all levels and return columns.

## Agencies

Use `wris.agencies(dataset, ...)` to inspect reporting agencies (such as the Central Water Commission, `"CWC"`, Central Ground Water Board, `"CGWB"`, or Central Pollution Control Board, `"CPCB"`) for `"discharge"`, `"groundwater"`, `"swq"` (`"surface_water_quality"`), `"gwq"` (`"groundwater_quality"`), `"reservoir"`, or `"reservoir_operations"` before passing `agency=` to `wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.gwq()`, or `wris.reservoir()`. Filter by `state=` (a single name or list, with alternate spellings supported) or `search=`:

```python
import wrislib as wris

dis_agencies = wris.agencies("discharge", state="Maharashtra")
gw_agencies = wris.agencies("groundwater")
swq_agencies = wris.agencies("swq", state="Maharashtra")
gwq_agencies = wris.agencies("gwq", state="Rajasthan")
cwc_states = wris.agencies("reservoir", search="CWC")
```

See [`wris.agencies()`](../reference/api.md#wrisagencies) in the API Reference for all parameters and columns.

## Parameters

For surface water quality (`"swq"` or `"surface_water_quality"`) and groundwater quality (`"gwq"` or `"groundwater_quality"`), use `wris.parameters()` to inspect India-WRIS parameter column names, reported units, categories, station counts, and reporting notes before calling `wris.swq()` or `wris.gwq()`. `wris.parameters("gwq")` returns only populated groundwater quality parameters by default; pass `include_empty=True` to include all India-WRIS water-quality columns:

```python
import wrislib as wris

swq_params = wris.parameters("swq")
oxygen = wris.parameters("swq", search="oxygen")
gwq_params = wris.parameters("gwq")
fluoride = wris.parameters("gwq", search="fluoride")
metals = wris.parameters("gwq", category="Trace Metals & Elements")
```

See [`wris.parameters()`](../reference/api.md#wrisparameters) in the API Reference for all columns and filters.

## Stations

Use `wris.stations()` to browse monitoring stations across `"discharge"`, `"groundwater"` (default), `"swq"` (`"surface_water_quality"`), `"gwq"` (`"groundwater_quality"`), `"reservoir"`, and `"reservoir_operations"`. For river discharge, groundwater, surface water quality, and groundwater quality, filter by `state=`, `district=`, `basin=`, `sub_basin=`, `station=`, `agency=`, `search=`, or spatial arguments (see [Spatial Filtering](#spatial-filtering)); `"discharge"` and `"groundwater"` also support `mode=`, `"discharge"` supports `river=`, and `"swq"` and `"gwq"` support `parameter=` to list only stations with data for a specific parameter. Location and station filters accept a single value, a list, or a pandas `Series`. Pass station codes to `station=` as strings (for example, `"023-ERDBWN"`, `"204045079094501"`, `"015-lgd3BEH"`, or `"231020074172501"`) so leading zeros, casing, and exact characters are preserved.

Returned columns depend on the dataset (see [`wris.stations()`](../reference/api.md#wrisstations) for the complete list):

- **River discharge:** station details, location (`state`, `district`, `basin`, `sub_basin`, `river`), `mode`, and `source`.
- **Groundwater:** well details (`well_type`, `well_depth_m`, `aquifer_type`, `mode`), plus `state` and `district` on administrative queries or `basin` and `sub_basin` on basin queries.
- **Surface water quality:** station details, location, `n_samples`, `date_min`, `date_max`, `n_parameters`, and `parameters`.
- **Groundwater quality:** surface water quality columns plus `well_type`, `aquifer_type`, and `well_depth_m`.

You can pass a filtered `wris.stations()` DataFrame directly into `wris.discharge(station=...)`, `wris.groundwater(station=...)`, `wris.swq(station=...)`, or `wris.gwq(station=...)` to download observations for those stations.

=== "By Area or Attributes"

    ```python
    import wrislib as wris

    brahmani_gauges = wris.stations("discharge", river="Brahmani")
    nagpur_wells = wris.stations("groundwater", district="Nagpur")
    bihar_do_sites = wris.stations("swq", state="Bihar", parameter="_do")
    rj_f_wells = wris.stations("gwq", state="Rajasthan", parameter="f")
    west_tele = wris.stations(
        "groundwater",
        state=["Goa", "Maharashtra"],
        mode="telemetric",
    )
    gw = wris.groundwater(
        station=nagpur_wells.head(3),
        start=2023,
        end=2023,
    )
    ```

=== "From Downloaded Data"

    ```python
    import wrislib as wris

    gw = wris.groundwater(
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-15",
    )
    gw_stations = wris.stations.from_dataframe(
        gw, near=(21.1458, 79.0882, 20.0)
    )

    krishna = wris.reservoir(basin="Krishna")
    dam_table = wris.stations.from_dataframe(krishna)
    ```

`wris.stations.from_dataframe(df)` summarizes any downloaded observation DataFrame to one row per station or reservoir and adds `n_obs`, `first_date`, and `last_date`. It also accepts optional `near=`, `bbox=`, and `geometry=` filters.

Station metadata does not vary by date, so `wris.stations("discharge", ...)`, `wris.stations("groundwater", ...)`, `wris.stations("swq", ...)`, and `wris.stations("gwq", ...)` do not accept `start=` or `end=`. See [`wris.stations()`](../reference/api.md#wrisstations) for all parameters and columns.

## Reservoirs

Use `wris.reservoirs()` to browse monitored reservoirs by `state=`, `district=`, `basin=`, `sub_basin=` (storage reservoirs) or `river=` (operational reservoirs), `search=`, `near=`, `bbox=`, and `geometry=`. Location filters combine with spatial filters.

- `operations=False` *(default)*: weekly and daily storage reservoirs downloaded by `wris.reservoir()`.
- `operations=True`: hourly operational reservoirs downloaded by `wris.reservoir_operations()`.

=== "Storage Reservoirs"

    ```python
    import wrislib as wris

    two_basins = wris.reservoirs(basin=["Ganga", "Krishna"])
    upper_krishna = wris.reservoirs(sub_basin="Krishna Upper")
    tehri = wris.reservoirs(search="Tehri")
    ```

=== "Operational Reservoirs"

    ```python
    import wrislib as wris

    krishna_ops = wris.reservoirs(operations=True, basin="Krishna")
    godavari_river = wris.reservoirs(
        operations=True, river="Godavari"
    )
    almatti = wris.reservoirs(operations=True, search="Almatti")
    ```

Calling `wris.stations("reservoir", ...)` or `wris.stations("reservoir_operations", ...)` returns the same tables for the same location, river, and spatial filters. See [`wris.reservoirs()`](../reference/api.md#wrisreservoirs) for all columns.

## Spatial Filtering

Three spatial filter arguments work when browsing stations (`wris.stations()`, `wris.reservoirs()`), downloading observations (`wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.gwq()`, `wris.reservoir()`, `wris.reservoir_operations()`), and filtering tables you have already downloaded (`wris.filter_spatial()`):

- **`near=(latitude, longitude, radius_km)`**: keeps points within `radius_km` by great-circle distance.
- **`bbox=(min_lon, min_lat, max_lon, max_lat)`**: keeps points inside the inclusive WGS84 (EPSG:4326) bounding box.
- **`geometry=`**: keeps points inside or on the boundary of a custom polygon. Accepts a `.geojson`, `.shp`, or `.gpkg` file path, a `GeoDataFrame`, a `GeoSeries` (each reprojected to WGS84 as needed), or a WGS84 Shapely polygon.

Spatial arguments can be combined in a single call, and rows with missing coordinates are dropped.

=== "Download by Area"

    ```python
    import wrislib as wris

    area = (21.1458, 79.0882, 15.0)
    nearby_wells = wris.stations("groundwater", near=area)
    gw = wris.groundwater(
        near=area,
        start="2024-01-01",
        end="2024-01-15",
    )
    near_dams = wris.reservoir(near=(18.5204, 73.8567, 150.0))
    ```

=== "Custom Polygon"

    ```python
    from shapely.geometry import box
    import wrislib as wris

    study_area = box(78.9, 21.0, 79.2, 21.25)
    wells = wris.stations("groundwater", geometry=study_area)
    gw = wris.groundwater(
        geometry=study_area,
        start="2024-01-01",
        end="2024-01-15",
    )
    dams = wris.reservoirs(geometry=box(73.0, 17.0, 76.0, 20.0))
    ```

=== "Filter Downloaded Data"

    ```python
    from shapely.geometry import box
    import wrislib as wris

    gw = wris.groundwater(
        district="Nagpur",
        start="2024-01-01",
        end="2024-01-15",
    )
    within_20km = wris.filter_spatial(
        gw, near=(21.1458, 79.0882, 20.0)
    )
    in_bbox = wris.filter_spatial(
        gw, bbox=(78.8, 20.9, 79.4, 21.4)
    )
    in_poly = wris.filter_spatial(
        gw, geometry=box(78.9, 21.0, 79.2, 21.25)
    )
    ```

On `near=` queries, reservoir functions, `wris.stations.from_dataframe()`, and `wris.filter_spatial()` add a `distance_km` column. River discharge, groundwater, surface water quality, and groundwater quality queries omit `distance_km`, though `wris.stations(..., near=...)` still sorts nearest-first.

See [`wris.filter_spatial()`](../reference/api.md#wrisfilter_spatial) for custom coordinate column names.
