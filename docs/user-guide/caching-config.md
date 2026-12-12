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

If you see a certificate error, first check your computer's date and time. On a university or office network, ask your network administrator if you need a file containing trusted certificates (a CA bundle).

If your administrator provides a CA bundle, replace the path below with the path to that file. Run this code before downloading data.

```python
import wrislib as wris

wris.configure(verify_ssl="/path/to/network-ca-bundle.pem")
```

The file must include all the certificates your network needs. To restore the default settings, run `wris.configure(verify_ssl=True)`.

## Local Cache

By default, wrislib saves a copy of your downloads on your computer. It reuses earlier months and years and normally checks current data daily for groundwater and reservoir storage, or hourly for reservoir operations.

If India-WRIS returns no groundwater readings for a district, wrislib tries up to two more times. If the warning **results may be incomplete** appears, you can check the affected dates with `df.attrs.get("unconfirmed_periods", ())`, where `df` is the table you downloaded.

To check again immediately, repeat the request with `cache=False`. This leaves your saved copy unchanged. Otherwise, wrislib checks again the next time you request those dates online after at least an hour has passed.

Some older groundwater downloads may be incomplete. Since version 0.2.1, wrislib updates affected files the next time you request them online. If you see a warning while working offline, repeat the request with `offline=False` when you reconnect. You can keep the rest of your saved data.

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
