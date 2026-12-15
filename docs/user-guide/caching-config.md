# Configuration

<p class="page-lead">
Configure session defaults, manage the local cache, work offline, and set proxy or connection options.
</p>

## Session Settings

Use `wris.configure()` to set defaults for the current Python session, `wris.get_config()` to inspect active values, and `wris.reset_config()` to restore defaults:

```python
import wrislib as wris

wris.configure(
    cache_dir="~/data/wris_cache",
    timeout=45.0,
    progress=False,
)
cfg = wris.get_config()
wris.reset_config()
```

Set `progress=False` to suppress download progress updates and summary lines; warnings and errors still appear.

Passing an option directly to a fetch function overrides `wris.configure()` for that call only, and `wris.configure()` overrides environment variables.

| Environment Variable | Equivalent Option | Purpose |
| --- | --- | --- |
| `WRIS_CACHE_DIR` | `cache_dir` | Local directory for cached data |
| `WRIS_PROXY` | `proxy` | Proxy URL for requests from outside India |

See [`wris.configure()`](../reference/api.md#wrisconfigure) for all available options, defaults, and environment variables.

## Local Cache

Caching is enabled by default (`cache=True`). Downloaded data is stored locally in Parquet so repeated queries return without re-downloading. Data saved before a month or year has ended refreshes automatically once after that period finishes; completed periods then remain cached locally. Current-period data refreshes automatically (daily for groundwater and reservoir storage, hourly for reservoir operations). Pass `refresh=True` to check for late upstream uploads or agency revisions to a completed period.

When India-WRIS returns no groundwater readings for a district window, `wrislib` retries up to twice with backoff. If the window remains empty, `wrislib` warns, records the affected period keys in `df.attrs.get("unconfirmed_periods", ())`, and rechecks online with bounded backoff (after 1 hour, then 24 hours, before confirming completed historical periods; pass `refresh=True` to recheck and update immediately, or `cache=False` to check without writing). Pre-v0.2.1 district caches refresh automatically on the next online query, while `offline=True` warns and keeps the existing cached data.

Default cache locations:

- **Linux**: `$XDG_CACHE_HOME/wrislib` or `~/.cache/wrislib`
- **macOS**: `~/Library/Caches/wrislib`
- **Windows**: `%LOCALAPPDATA%\wrislib\Cache`

### Inspecting and Clearing

```python
import wrislib as wris

cache_dir = wris.cache.get_dir()
summary = wris.cache.info()
```

`wris.cache.info()` reports the cache location, file count, total size in bytes, and cached datasets. Pass a dataset name from `summary["datasets"]` to `wris.cache.clear()` to remove only that dataset, or call it with no arguments to clear the entire cache:

```python
import wrislib as wris

deleted = wris.cache.clear("groundwater")
```

### Offline and Fresh Queries

| Setting | Behavior |
| --- | --- |
| Default (`cache=True`) | Reuse saved data when available and fresh |
| `refresh=True` | Download fresh data and update the saved copy |
| `cache=False` | Download fresh data without reading or updating the cache |

These flags work uniformly across `wris.groundwater()`, `wris.reservoir()` (including weekly bulletins), `wris.reservoir_operations()`, `wris.stations()`, and `wris.fetch()`. Passing `refresh=True` refreshes the cached year or month chunks covering your requested dates.

- `offline=True` reads strictly from the local cache with no network call, raises `DataNotAvailableError` on a cache miss, and warns if a cached period was saved before that period ended.
- Combining `offline=True` with `refresh=True` or `cache=False`, or combining `refresh=True` with `cache=False`, raises `ValueError`.

```python
import wrislib as wris

gw = wris.groundwater(
    district="Nagpur",
    start=2023,
    end=2023,
    mode="manual",
    offline=True,
)
```

See [`wris.cache`](../reference/api.md#wriscache) for full cache helper details.

## Proxy Access

`indiawris.gov.in` and `ffs.india-water.gov.in` restrict direct connections to Indian IP addresses. From outside India, requests time out and raise `GeoBlockError`. Configured proxy settings apply across India-WRIS, CWC FFS, weekly bulletins, and the station catalog.

Offline discovery (`wris.locations()`, `wris.agencies()`, `wris.reservoirs()`), groundwater station lookups (`wris.stations("groundwater", ...)` via the hosted station catalog), and hosted CWC weekly bulletins (`wris.reservoir()` without dates, or `source="bulletin"`) do **not** require an Indian proxy.

Route requests through an Indian proxy in whichever way fits your workflow:

=== "Session"

    ```python
    import wrislib as wris

    wris.configure(proxy="socks5h://host:port")
    df = wris.groundwater(
        district="Nagpur", start=2023, end=2023, mode="manual"
    )
    ```

=== "Environment"

    ```bash
    export WRIS_PROXY="socks5h://host:port"
    ```

=== "Per-Call"

    ```python
    import wrislib as wris

    df = wris.groundwater(
        district="Nagpur",
        start=2023,
        end=2023,
        mode="manual",
        proxy="socks5h://host:port",
    )
    ```

Supported URL formats: `socks5h://host:port` (recommended for SOCKS5), `socks5://host:port`, and `http://host:port` (or `http://user:pass@host:port`). SOCKS5 requires `PySocks` (`pip install "requests[socks]"`).

## TLS Verification

HTTPS certificate verification is enabled by default (`verify_ssl=True`). Because `indiawris.gov.in` omits an intermediate certificate, `wrislib` bundles the missing Sectigo intermediate for that host while still requiring a trusted root CA.

On institutional or corporate networks using a custom certificate authority, configure a CA bundle before querying:

```python
import wrislib as wris

wris.configure(verify_ssl="/path/to/ca-bundle.pem")
```

The configured CA bundle applies uniformly across India-WRIS, CWC FFS, station catalog, and weekly bulletin downloads, and must include all certificates required by your network. Restore the default setting with `wris.configure(verify_ssl=True)`.

## Reusable Sessions

When looping over many districts or reservoirs, reuse a client in a `with` block: `WrisClient` for `groundwater()`, `reservoir()`, and non-groundwater India-WRIS queries, and `FfsClient` for `reservoir_operations()`.

=== "India-WRIS"

    ```python
    import wrislib as wris

    with wris.WrisClient() as client:
        nagpur = wris.groundwater(
            district="Nagpur",
            start=2023,
            end=2023,
            mode="manual",
            client=client,
        )
        pune = wris.groundwater(
            district="Pune",
            start=2023,
            end=2023,
            mode="manual",
            client=client,
        )
    ```

=== "Reservoir Operations"

    ```python
    import wrislib as wris

    with wris.FfsClient() as client:
        almatti = wris.reservoir_operations(
            "Almatti",
            start="2026-12-01",
            end="2026-12-07",
            client=client,
        )
        srisailam = wris.reservoir_operations(
            "Srisailam",
            start="2026-12-01",
            end="2026-12-07",
            client=client,
        )
    ```

See [`WrisClient`](../reference/api.md#wrisclient) and [`FfsClient`](../reference/api.md#ffsclient) for client options.
