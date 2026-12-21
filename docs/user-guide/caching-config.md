# Caching and Settings

<p class="page-lead">
Manage the local cache, work offline, adjust default settings, and configure proxies, custom SSL certificates, or reusable sessions.
</p>

## Local Cache

Caching is enabled by default (`cache=True`), saving downloaded observations locally as Parquet files so repeated queries do not re-download data. River discharge and groundwater observations are cached per station by calendar year, so overlapping river, district, basin, polygon, and station queries reuse already-downloaded stations automatically. Surface water quality (`wris.swq()`, `wris.parameters("swq")`, and `wris.stations("swq")`) and groundwater quality (`wris.gwq()`, `wris.parameters("gwq")`, and `wris.stations("gwq")`) cache downloaded files locally for 7 days so repeated parameter queries reuse local copies.

Completed calendar years or months stay cached locally, while the current period refreshes automatically (daily for river discharge, groundwater, and reservoir storage; hourly for reservoir operations).

| Setting | Behavior |
| --- | --- |
| `cache=True` (default) | Reuse local data when available and fresh |
| `refresh=True` | Download fresh data and update the local cache |
| `cache=False` | Download fresh data without reading or updating the cache |
| `offline=True` | Read strictly from the local cache with no network calls; raises `DataNotAvailableError` if any requested data is missing |

Combining `offline=True` with `refresh=True` or `cache=False`, or combining `refresh=True` with `cache=False`, raises `ValueError`.

These flags apply to `wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.gwq()`, `wris.reservoir()`, `wris.reservoir_operations()`, and station or location lookups that read downloaded lists (`wris.parameters()`, `wris.stations()`, `wris.locations("discharge", ...)`, `wris.locations("groundwater", ...)`, `wris.locations("swq", ...)`, `wris.locations("gwq", ...)`). Once data is cached, subsequent runs can read it offline:

```python
import wrislib as wris

wris.groundwater(
    state="Goa",
    start=2023,
    end=2023,
    mode="manual",
)
gw = wris.groundwater(
    state="Goa",
    start=2023,
    end=2023,
    mode="manual",
    offline=True,
)
```

### Inspecting and Clearing

Use `wris.cache` helpers to locate, inspect, or clear cached files:

```python
import wrislib as wris

cache_dir = wris.cache.get_dir()
summary = wris.cache.info()
deleted = wris.cache.clear("groundwater")
```

`wris.cache.info()` returns the cache path, file count, total size in bytes, and cached datasets. Pass a dataset name, alias (such as `"discharge"`, `"gw"`, `"swq"` / `"surface_water_quality"`, or `"gwq"` / `"groundwater_quality"`), or cached reference group (`"catalog"`, `"boundaries"`, or `"bulletins"`) to `wris.cache.clear()` to remove only those files, or call it with no arguments to clear all cached data. `wris.cache.clear()` returns the number of deleted files and removes only files managed by `wrislib`, leaving any other files in the directory untouched.

Default cache locations:

- **Linux**: `$XDG_CACHE_HOME/wrislib` or `~/.cache/wrislib`
- **macOS**: `~/Library/Caches/wrislib`
- **Windows**: `%LOCALAPPDATA%\wrislib\Cache`

See [`wris.cache`](../reference/api.md#wriscache) in the API Reference for full details.

## Default Settings

Use `wris.configure()` to set defaults for the current Python session, `wris.get_config()` to inspect active values, and `wris.reset_config()` to restore defaults:

```python
import wrislib as wris

wris.configure(
    cache_dir="~/data/wris_cache",
    max_workers=6,
    timeout=60.0,
    progress=False,
)
cfg = wris.get_config()
wris.reset_config()
```

`max_workers` controls parallel station downloads in `wris.discharge()` and `wris.groundwater()` (default `4`, up to `32`) and can also be passed per call. `progress=False` suppresses progress bars while keeping warnings and errors visible. Per-call arguments override `wris.configure()`, which overrides environment variables.

Common environment variables:

| Environment Variable | Equivalent Option | Purpose |
| --- | --- | --- |
| `WRIS_CACHE_DIR` | `cache_dir` | Local directory for cached data |
| `WRIS_PROXY` | `proxy` | Proxy URL for requests from outside India |

See [`wris.configure()`](../reference/api.md#wrisconfigure) in the API Reference for all available options, defaults, and custom data-source environment variables.

## Proxy Access

`indiawris.gov.in` and the Central Water Commission (CWC) Flood Forecast System (FFS) at `ffs.india-water.gov.in` accept direct connections only from Indian IP addresses; `wrislib` raises `GeoBlockError` when a direct request times out from abroad. Station and location lookups (`wris.locations()`, `wris.agencies()`, `wris.parameters()`, `wris.stations()`, `wris.reservoirs()`), National Water Data Portal (NWDP, `nwdp.nwic.gov.in`) river discharge stations, surface and groundwater quality (`wris.swq()`, `wris.gwq()`), and CWC weekly bulletins (`wris.reservoir()` without dates or with `source="bulletin"`) work globally without a proxy.

Route requests through an Indian proxy at the session, environment, or per-call level:

=== "Session"

    ```python
    import wrislib as wris

    wris.configure(proxy="socks5h://host:port")
    gw = wris.groundwater(
        state="Goa",
        start=2023,
        end=2023,
        mode="manual",
    )
    ```

=== "Environment"

    ```bash
    export WRIS_PROXY="socks5h://host:port"
    ```

=== "Per-Call"

    ```python
    import wrislib as wris

    gw = wris.groundwater(
        state="Goa",
        start=2023,
        end=2023,
        mode="manual",
        proxy="socks5h://host:port",
    )
    ```

Per-call `proxy=` is supported on `wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.gwq()`, `wris.reservoir()`, `wris.reservoir_operations()`, `wris.parameters()`, `wris.stations()`, and `wris.locations()`. Supported URL formats are `socks5h://host:port` (recommended for SOCKS5 because it resolves hostnames through the proxy), `socks5://host:port`, and `http://host:port` (or `http://user:pass@host:port`). SOCKS5 proxies work out of the box with no extra installation.

## Custom SSL Certificates

SSL certificate verification is enabled by default (`verify_ssl=True`), and `wrislib` includes a bundled intermediate certificate so `indiawris.gov.in` verifies automatically. On networks using a custom certificate authority (CA), point `verify_ssl` to a CA bundle file that includes all required certificates:

```python
import wrislib as wris

wris.configure(verify_ssl="/path/to/ca-bundle.pem")
```

The configured setting applies across India-WRIS, NWDP, CWC FFS, water quality, station catalog, boundary, and bulletin downloads. Restore the default behavior with `wris.configure(verify_ssl=True)`.

## Reusable Sessions

When running many queries in a loop, reuse a client inside a `with` block so connections and rate limits are shared across calls: `NwdpClient` for NWDP stations in `wris.discharge()`; `WrisClient` for `wris.groundwater()`, `wris.reservoir()`, and India-WRIS stations in `wris.discharge()`; and `FfsClient` for `wris.reservoir_operations()`.

=== "NwdpClient"

    ```python
    import wrislib as wris

    with wris.NwdpClient() as client:
        brahmani = wris.discharge(
            river="Brahmani",
            start="2023-07-01",
            end="2023-07-31",
            nwdp_client=client,
        )
        jenapur = wris.discharge(
            station="023-ERDBWN",
            start=2023,
            end=2023,
            nwdp_client=client,
        )
    ```

=== "WrisClient"

    ```python
    import wrislib as wris

    with wris.WrisClient() as client:
        goa = wris.groundwater(
            state="Goa",
            start=2023,
            end=2023,
            mode="manual",
            client=client,
        )
        krishna = wris.reservoir(
            basin="Krishna",
            start=2023,
            end=2023,
            client=client,
        )
    ```

=== "FfsClient"

    ```python
    import wrislib as wris

    with wris.FfsClient() as client:
        almatti = wris.reservoir_operations(
            "Almatti",
            start="2025-08-01",
            end="2025-08-07",
            client=client,
        )
        srisailam = wris.reservoir_operations(
            "Srisailam",
            start="2025-08-01",
            end="2025-08-07",
            client=client,
        )
    ```

Clients use the active `wris.configure()` settings when created and are meant for sequential loops; `wris.discharge()` and `wris.groundwater()` still download multiple stations in parallel safely when given default `NwdpClient` or `WrisClient` instances.

See [`NwdpClient`](../reference/api.md#nwdpclient), [`WrisClient`](../reference/api.md#wrisclient), and [`FfsClient`](../reference/api.md#ffsclient) in the API Reference for client options.
