# Configuration

<p class="page-lead">
Manage the local cache, work offline, adjust session defaults, and configure proxies, HTTPS certificates, or reusable sessions.
</p>

## Local Cache

Caching is enabled by default (`cache=True`), storing downloaded observations locally as Parquet files so repeated queries return without re-downloading. River discharge and groundwater observations are cached per station by calendar year, so overlapping river, district, basin, polygon, and station queries reuse already-downloaded stations automatically. Surface water quality (`wris.swq()`, `wris.parameters("swq")`, and `wris.stations("swq")`) caches curated snapshot Parquet files locally under `swq/` for 7 days and uses column projection so repeated parameter queries read straight from disk.

Completed calendar years or months stay cached locally, while the current period refreshes automatically (daily for river discharge, groundwater, and reservoir storage; hourly for reservoir operations).

| Setting | Behavior |
| --- | --- |
| `cache=True` (default) | Reuse local data when available and fresh |
| `refresh=True` | Download fresh data and update the local cache |
| `cache=False` | Download fresh data without reading or updating the cache |
| `offline=True` | Read strictly from the local cache with no network calls; raises `DataNotAvailableError` if any requested data is missing |

Combining `offline=True` with `refresh=True` or `cache=False`, or combining `refresh=True` with `cache=False`, raises `ValueError`.

These flags apply to `wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.reservoir()`, `wris.reservoir_operations()`, and catalog-backed discovery (`wris.parameters()`, `wris.stations()`, `wris.locations("discharge", ...)`, `wris.locations("groundwater", ...)`, `wris.locations("swq", ...)`). Once data is cached, subsequent runs can read it offline:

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

`wris.cache.info()` returns the cache path, file count, total size in bytes, and cached datasets. Pass a dataset name, alias (such as `"discharge"`, `"gw"`, or `"swq"` / `"surface_water_quality"`), or support store (`"catalog"`, `"boundaries"`, or `"bulletins"`) to `wris.cache.clear()` to remove only that store, or call it with no arguments to clear all cached data. `wris.cache.clear()` returns the number of deleted files and removes only files managed by `wrislib`, leaving any other files in the directory untouched.

Default cache locations:

- **Linux**: `$XDG_CACHE_HOME/wrislib` or `~/.cache/wrislib`
- **macOS**: `~/Library/Caches/wrislib`
- **Windows**: `%LOCALAPPDATA%\wrislib\Cache`

See [`wris.cache`](../reference/api.md#wriscache) in the API Reference for full details.

## Session Settings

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
| `WRIS_SWQ_DATA_URL` | `swq_data_url` | Custom URL or local path for `swq_data.parquet` |
| `WRIS_SWQ_CATALOG_URL` | `swq_catalog_url` | Custom URL or local path for `swq_catalog.parquet` |
| `WRIS_SWQ_PARAMETERS_URL` | `swq_parameters_url` | Custom URL or local path for `swq_parameters.parquet` |

See [`wris.configure()`](../reference/api.md#wrisconfigure) in the API Reference for all available options, defaults, and custom data-source environment variables.

## Proxy Access

`indiawris.gov.in` and the Central Water Commission (CWC) Flood Forecast System (FFS) at `ffs.india-water.gov.in` accept direct connections only from Indian IP addresses; `wrislib` raises `GeoBlockError` when a direct request times out from abroad. Discovery (`wris.locations()`, `wris.agencies()`, `wris.parameters()`, `wris.stations()`, `wris.reservoirs()`), National Water Data Portal (`nwdp.nwic.gov.in`) river discharge stations, hosted surface water quality snapshots (`wris.swq()`), and hosted CWC weekly bulletins (`wris.reservoir()` without dates or with `source="bulletin"`) work globally without a proxy.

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

Per-call `proxy=` is supported on `wris.discharge()`, `wris.groundwater()`, `wris.swq()`, `wris.reservoir()`, `wris.reservoir_operations()`, `wris.parameters()`, `wris.stations()`, and `wris.locations()`. Supported URL formats are `socks5h://host:port` (recommended for SOCKS5 because it resolves hostnames through the proxy), `socks5://host:port`, and `http://host:port` (or `http://user:pass@host:port`). SOCKS5 proxies work out of the box with no extra installation.

## TLS Verification

Transport Layer Security (TLS) certificate verification is enabled by default (`verify_ssl=True`), and `wrislib` includes a bundled intermediate certificate so `indiawris.gov.in` verifies automatically. On networks using a custom certificate authority (CA), configure a CA bundle path that includes all required certificates:

```python
import wrislib as wris

wris.configure(verify_ssl="/path/to/ca-bundle.pem")
```

The configured setting applies across India-WRIS, NWDP, CWC FFS, and hosted catalog, boundary, and bulletin downloads. Restore the default behavior with `wris.configure(verify_ssl=True)`.

## Reusable Sessions

When running multiple queries in a loop, reuse a client in a `with` block to share connections and rate limits: `NwdpClient` for NWDP stations in `wris.discharge()`; `WrisClient` for `wris.groundwater()`, `wris.reservoir()`, and India-WRIS stations in `wris.discharge()`; and `FfsClient` for `wris.reservoir_operations()`.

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

Clients capture active `wris.configure()` settings when created and are intended for sequential loops; `wris.discharge()` and `wris.groundwater()` still run parallel station downloads safely when given default `NwdpClient` or `WrisClient` instances.

See [`NwdpClient`](../reference/api.md#nwdpclient), [`WrisClient`](../reference/api.md#wrisclient), and [`FfsClient`](../reference/api.md#ffsclient) in the API Reference for client options.
