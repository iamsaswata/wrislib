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

Set `progress=False` to hide download updates and the final summary. Warnings and errors still appear.

Passing an option directly to a fetch function overrides `wris.configure()` for that call only, and `wris.configure()` overrides environment variables.

| Environment Variable | Equivalent Option | Purpose |
| --- | --- | --- |
| `WRIS_CACHE_DIR` | `cache_dir` | Local directory for cached data |
| `WRIS_PROXY` | `proxy` | Proxy URL for requests from outside India |

See [`wris.configure()`](../reference/api.md#wrisconfigure) for all available options, defaults, and environment variables.

## Certificate errors

The development version checks HTTPS certificates by default for India-WRIS and CWC FFS. Version 0.2.1 disabled these checks by default.

If you see a certificate error, check your computer's date and time. If you use a university or office network, ask your network administrator whether you need a CA bundle. This file lists the certificate authorities your network trusts.

If you receive a bundle, replace the example path with its location and run this before your download.

```python
import wrislib as wris

wris.configure(verify_ssl="/path/to/network-ca-bundle.pem")
```

Use a complete bundle that includes the certificates required by your network. To return to the default verification settings, run `wris.configure(verify_ssl=True)`.

## Local Cache

Caching is enabled by default (`cache=True`). Downloaded data is cached locally so repeated queries return without re-downloading. Past months and years normally stay cached. Current data refreshes hourly for reservoir operations and daily for groundwater and reservoir storage.

For district groundwater requests, wrislib retries an empty response up to twice. If a date range still returns no readings, the result may be incomplete. Check `df.attrs.get("unconfirmed_periods", ())` for the affected periods. After an hour, your next online request for that period checks again. Nothing runs in the background. Use `cache=False` to check immediately without changing the saved copy.

Some groundwater downloads from earlier versions may be missing readings. Starting with 0.2.1, online queries automatically refresh affected files as needed. With `offline=True`, wrislib uses the older files and warns you. Run the same query with `offline=False` when connected to refresh them. You can keep the rest of your cache.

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

- `offline=True` reads strictly from the local cache with no network call and raises `DataNotAvailableError` on a cache miss.
- `cache=False` fetches fresh data across observations, weekly bulletins, and the station catalog without writing to disk.

```python
import wrislib as wris

gw = wris.groundwater(
    district="Nagpur",
    start=2023,
    end=2023,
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
    df = wris.groundwater(district="Nagpur", start=2023, end=2023)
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
        proxy="socks5h://host:port",
    )
    ```

Supported URL formats: `socks5h://host:port` (recommended for SOCKS5), `socks5://host:port`, and `http://host:port` (or `http://user:pass@host:port`). SOCKS5 requires `PySocks` (`pip install "requests[socks]"`).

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
            client=client,
        )
        pune = wris.groundwater(
            district="Pune",
            start=2023,
            end=2023,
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
