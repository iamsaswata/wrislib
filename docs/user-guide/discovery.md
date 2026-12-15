# Discovery

<p class="page-lead">
Browse valid states, districts, river basins, reservoirs, and monitoring stations, or narrow results to a geographic area before fetching observations.
</p>

!!! tip "Station Explorer"
    Prefer to browse visually? Open the [Explorer](../explorer.md) map to filter wells and reservoirs by state, basin, or category, select by box, radius, or polygon, and copy generated `wrislib` code or export the selection as CSV or GeoJSON.

## Locations

Use `wris.locations()` to list valid geographic names for any supported dataset (`"groundwater"`, `"reservoir"`, or `"reservoir_operations"`):

| To list | Example |
| --- | --- |
| All states | `wris.locations("groundwater")` |
| Districts in a state | `wris.locations("groundwater", state="Goa")` |
| All basins | `wris.locations("groundwater", "basin")` |
| Sub-basins in a basin | `wris.locations("groundwater", basin="Cauvery")` |
| Rivers in a basin *(operations)* | `wris.locations("reservoir_operations", basin="Krishna")` |
| Matching districts nationwide | `wris.locations("groundwater", "district", search="nagpur")` |

### Searching and Alternate Spellings

`wris.locations()` runs offline. Pass `search=` for case-insensitive matching; common alternate or historical spellings (such as `"Orissa"`, `"Kaveri"`, `"Burdwan"`, or `"Prayagraj"`) resolve automatically:

```python
import wrislib as wris

matches = wris.locations("groundwater", "district", search="nagpur")
odisha_districts = wris.locations("groundwater", state="Orissa")
kaveri_sub = wris.locations("groundwater", basin="Kaveri")
```

See [`wris.locations()`](../reference/api.md#wrislocations) in the API Reference for all levels and return columns.

## Agencies

Use `wris.agencies()` to list reporting agencies offline for `"groundwater"` (27 central and state agencies across 32 states and UTs), `"reservoir"` (`CWC`, `APWRIMS`, `Gujarat`), or `"reservoir_operations"` (`CWC`). Filter by `state=` (single name or list, with aliases supported) or `search=`:

```python
import wrislib as wris

gw_agencies = wris.agencies("groundwater")
mh_agencies = wris.agencies("groundwater", state="Maharashtra")
res_agencies = wris.agencies("reservoir")
```

See [`wris.agencies()`](../reference/api.md#wrisagencies) in the API Reference for all parameters and columns.

## Reservoirs

Use `wris.reservoirs()` to browse monitored reservoirs offline by state, district, basin, sub-basin, river, name, or coordinates. Location filters accept single names, lists, or pandas `Series` (for example, `basin=["Ganga", "Krishna"]`) and combine freely with `near=` and `bbox=`.

- `operations=False` *(default)* — **178** major CWC reservoirs for long-term and weekly storage (`wris.reservoir()`).
- `operations=True` — **145** CWC flood-forecast reservoirs for hourly water level, flows, rainfall, and operational storage (`wris.reservoir_operations()`).

=== "Storage Reservoirs"

    ```python
    import wrislib as wris

    two_basins = wris.reservoirs(basin=["Ganga", "Krishna"])
    upper_krishna = wris.reservoirs(sub_basin="Upper Krishna")
    tehri = wris.reservoirs(search="Tehri")
    near_pune = wris.reservoirs(near=(18.5204, 73.8567, 150.0))
    ```

=== "Operational Stations"

    ```python
    import wrislib as wris

    krishna_ops = wris.reservoirs(operations=True, basin="Krishna")
    godavari_river = wris.reservoirs(operations=True, river="Godavari")
    almatti = wris.reservoirs(operations=True, search="Almatti")
    near_pune_ops = wris.reservoirs(
        operations=True, near=(18.5204, 73.8567, 150.0)
    )
    ```

See [`wris.reservoirs()`](../reference/api.md#wrisreservoirs) for all columns.

## Stations

Use `wris.stations()` to inspect monitoring stations across `"groundwater"` (default), `"reservoir"`, and `"reservoir_operations"`. For `"reservoir"` and `"reservoir_operations"`, it returns the same catalogs as `wris.reservoirs()`. Location filters accept single names, lists, or pandas `Series`, including multi-`state=` and multi-`district=` lookups, alongside `search=` for case-insensitive station-name matching.

=== "By Basin or State"

    ```python
    import wrislib as wris

    cauvery_wells = wris.stations("groundwater", basin="Cauvery")
    west_wells = wris.stations(
        "groundwater", state=["Goa", "Maharashtra"], mode="telemetric"
    )
    nagpur_wells = wris.stations("groundwater", district="Nagpur")
    krishna_dams = wris.stations("reservoir", basin="Krishna")
    krishna_ops = wris.stations("reservoir_operations", basin="Krishna")
    ```

=== "By Coordinates"

    ```python
    import wrislib as wris

    near_nagpur = wris.stations(
        "groundwater", near=(21.1458, 79.0882, 25.0)
    )
    in_box = wris.stations(
        "groundwater", bbox=(78.8, 20.9, 79.4, 21.4)
    )
    near_dams = wris.stations(
        "reservoir", near=(18.5204, 73.8567, 150.0)
    )
    ```

=== "From a DataFrame"

    ```python
    import wrislib as wris

    gw = wris.groundwater(
        district="Nagpur", start=2023, end=2023, mode="manual"
    )
    gw_stations = wris.stations.from_dataframe(
        gw, near=(21.1458, 79.0882, 20.0)
    )

    krishna = wris.reservoir(basin="Krishna")
    dam_table = wris.stations.from_dataframe(krishna)
    ```

`wris.stations("groundwater", ...)` reads the cached pan-India station catalog (`55,415` groundwater wells, 19 columns plus `distance_km` when `near=` is supplied) without requiring an Indian proxy. It returns stations from all reporting agencies by default, whereas `wris.groundwater()` defaults to `agency="CGWB"`. Passing `start=` or `end=` is ignored across all catalog-backed datasets and emits a `UserWarning` because station tables describe metadata rather than observation availability.

`wris.stations.from_dataframe(df)` extracts unique stations or reservoirs from any fetched observation table and appends per-station completeness columns (`n_obs`, `first_date`, `last_date`, and `n_flagged`).

See [`wris.stations()`](../reference/api.md#wrisstations) for all parameters and columns.

## Spatial Filtering

Two geographic filter arguments apply uniformly across discovery (`wris.stations()`, `wris.reservoirs()`), direct fetches (`wris.groundwater()`, `wris.reservoir()`, `wris.reservoir_operations()`), and post-fetch filtering (`wris.filter_spatial()`):

- **`near=(latitude, longitude, radius_km)`** — keeps rows within `radius_km` by great-circle distance, appends `distance_km`, and sorts nearest-first.
- **`bbox=(min_lon, min_lat, max_lon, max_lat)`** — keeps rows inside the inclusive geographic bounding box.

Both arguments can be combined in a single call, and rows with missing coordinates are dropped automatically.

=== "Direct Spatial Fetch"

    ```python
    import wrislib as wris

    area = (20.75, 79.08, 5.0)
    nearby_wells = wris.stations("groundwater", near=area)
    gw = wris.groundwater(
        near=area, agency="all", start=2023, end=2023, mode="manual"
    )
    single = wris.groundwater(
        station="204443079041101", start=2023, end=2023
    )
    ```

=== "Filter a DataFrame"

    ```python
    import wrislib as wris

    gw = wris.groundwater(
        district="Nagpur", start=2023, end=2023, mode="manual"
    )
    within_20km = wris.filter_spatial(gw, near=(21.1458, 79.0882, 20.0))
    in_bbox = wris.filter_spatial(gw, bbox=(78.8, 20.9, 79.4, 21.4))
    combined = wris.filter_spatial(
        gw,
        near=(21.1458, 79.0882, 30.0),
        bbox=(78.9, 21.0, 79.3, 21.3),
    )
    ```

Pass numeric station codes to `station=` as strings (for example, `"204443079041101"`); `station=` queries are cached separately from district or spatial-area queries, so filter an already fetched DataFrame by `station_code` to reuse its local cache offline.

See [`wris.filter_spatial()`](../reference/api.md#wrisfilter_spatial) for custom coordinate column names.
