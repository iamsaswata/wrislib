from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from types import TracebackType
from typing import Any, Generic, TypeVar

import requests

from ..config import WrisConfig, get_config, resolve_proxy
from ..exceptions import ApiError, GeoBlockError
from .tls import mount_wris_tls, resolve_verify_ssl

RETRY_DELAYS: tuple[float, ...] = (1.5, 4.0, 10.0)

DEFAULT_USER_AGENT: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

_EMPTY_DATA_MARKERS: tuple[str, ...] = (
    "no data found",
    "data not fetch",
    "required data not found",
)

_RETRYABLE_REQUEST_ERRORS: tuple[type[requests.RequestException], ...] = (
    requests.exceptions.Timeout,
    requests.exceptions.ConnectionError,
    requests.exceptions.ChunkedEncodingError,
    requests.exceptions.ContentDecodingError,
)

_SelfT = TypeVar("_SelfT", bound="BaseHttpClient")
_ClientT = TypeVar("_ClientT", bound="BaseHttpClient")


class TokenBucket:
    def __init__(
        self,
        rate_per_sec: float,
        clock: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self._rate: float = float(rate_per_sec)
        self._interval: float = 1.0 / self._rate if self._rate > 0 else 0.0
        self._clock: Callable[[], float] = clock if clock is not None else time.monotonic
        self._sleep: Callable[[float], None] = sleep_fn if sleep_fn is not None else time.sleep
        self._lock: threading.Lock = threading.Lock()
        self._next_slot: float = 0.0

    def acquire(self) -> None:
        if self._interval <= 0.0:
            return
        with self._lock:
            now = self._clock()
            scheduled = now if now >= self._next_slot else self._next_slot
            self._next_slot = scheduled + self._interval
            wait_time = scheduled - now
        if wait_time > 0.0:
            self._sleep(wait_time)


def _has_env_proxy() -> bool:
    for key in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy"):
        value = os.environ.get(key)
        if value and value.strip():
            return True
    return False


def build_proxy_dict(
    proxy: str | dict[str, str] | None = None,
    *,
    config: WrisConfig | None = None,
) -> dict[str, str] | None:
    if isinstance(proxy, dict):
        return dict(proxy) if proxy else None
    if proxy is not None:
        cleaned = proxy.strip()
        return {"http": cleaned, "https": cleaned} if cleaned else None
    if config is not None:
        configured = config.proxy.strip() if isinstance(config.proxy, str) else None
    else:
        configured = resolve_proxy()
    if configured:
        return {"http": configured, "https": configured}
    return None


def _is_tcp_connect_timeout(exc: BaseException) -> bool:
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return True
    if isinstance(exc, requests.exceptions.ConnectionError):
        detail = str(exc).lower()
        return "timed out" in detail or "connect timeout" in detail
    return False


def _extract_http_error_message(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        for key in ("message", "error", "detail"):
            value = body.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    text = (response.text or "").strip()
    if text:
        return text[:300]
    return response.reason or f"HTTP {response.status_code}"


def _extract_envelope_data(payload: dict[str, Any], path: str) -> list[dict[str, Any]]:
    status_code = payload.get("statusCode")
    message = str(payload.get("message") or "").strip()
    data = payload.get("data")
    if status_code == 200:
        if data is None:
            return []
        if isinstance(data, list):
            return data
        raise ApiError(f"Unexpected data payload type from {path}", status_code=200)
    if status_code == 500:
        lowered = message.lower()
        if any(marker in lowered for marker in _EMPTY_DATA_MARKERS):
            return []
    code_int = status_code if isinstance(status_code, int) else None
    error_message = message or f"Unexpected WRIS response status {status_code} from {path}"
    raise ApiError(error_message, status_code=code_int)


class BaseHttpClient:
    _geoblock_host: str = ""

    def __init__(
        self,
        config: WrisConfig | None = None,
        proxy: str | dict[str, str] | None = None,
        session: requests.Session | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        *,
        base_url: str | None = None,
    ) -> None:
        self._config: WrisConfig = replace(config) if config is not None else replace(get_config())
        self._proxy_arg: str | dict[str, str] | None = proxy
        resolved_base = self._config.base_url if base_url is None else str(base_url)
        self._base_url: str = resolved_base.rstrip("/")
        self._sleep: Callable[[float], None] = sleep_fn if sleep_fn is not None else time.sleep
        self._limiter: TokenBucket = TokenBucket(
            self._config.rate_limit,
            sleep_fn=self._sleep,
        )
        self._owns_session: bool = session is None
        self._session: requests.Session = session if session is not None else requests.Session()
        if self._owns_session:
            self._mount_tls_adapters()
        self._configure_session_headers()
        proxies = build_proxy_dict(proxy, config=self._config if config is not None else None)
        if proxies:
            self._session.proxies.update(proxies)
        self._has_proxy: bool = bool(
            proxies
            or self._session.proxies
            or (self._session.trust_env and _has_env_proxy())
        )

    def _mount_tls_adapters(self) -> None:
        return None

    def _configure_session_headers(self) -> None:
        headers = {
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Origin": self._base_url,
            "Referer": f"{self._base_url}/",
        }
        if self._owns_session:
            self._session.headers.update(headers)
        else:
            for key, value in headers.items():
                self._session.headers.setdefault(key, value)

    def _backoff_delay(self, attempt: int) -> float:
        index = min(attempt, len(RETRY_DELAYS) - 1)
        return RETRY_DELAYS[index]

    def _should_raise_geoblock(self, exc: BaseException) -> bool:
        if self._has_proxy or not self._geoblock_host:
            return False
        if self._geoblock_host not in self._base_url.lower():
            return False
        return _is_tcp_connect_timeout(exc)

    def _geoblock_message(self, path: str) -> str:
        return (
            f"Connection to {self._base_url}{path} timed out without a proxy. "
            "Check your connection or configure a proxy via WRIS_PROXY."
        )

    def _network_error_message(self, path: str, exc: BaseException) -> str:
        return f"Network error requesting {path}: {exc}"

    def _send_http(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        verify: bool | str,
    ) -> requests.Response:
        if method == "GET":
            return self._session.get(
                url,
                params=params,
                timeout=self._config.timeout,
                verify=verify,
            )
        if method == "POST":
            return self._session.post(
                url,
                params=params,
                json=json_body,
                timeout=self._config.timeout,
                verify=verify,
            )
        raise ValueError(f"Unsupported HTTP method: {method!r}")

    def _request_json_with_status(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        empty_on_500_markers: tuple[str, ...] = (),
    ) -> tuple[Any, int]:
        url = f"{self._base_url}/{path.lstrip('/')}"
        verify = resolve_verify_ssl(self._config.verify_ssl, session=self._session)
        max_attempts = self._config.max_retries + 1
        for attempt in range(max_attempts):
            self._limiter.acquire()
            try:
                response = self._send_http(
                    method,
                    url,
                    params=params,
                    json_body=json_body,
                    verify=verify,
                )
            except requests.exceptions.SSLError as exc:
                raise ApiError(
                    f"TLS verification or handshake failed for {self._base_url}. "
                    "Check the server certificate chain and your configured CA bundle."
                ) from exc
            except _RETRYABLE_REQUEST_ERRORS as exc:
                if attempt < self._config.max_retries:
                    self._sleep(self._backoff_delay(attempt))
                    continue
                if self._should_raise_geoblock(exc):
                    raise GeoBlockError(self._geoblock_message(path)) from exc
                raise ApiError(
                    self._network_error_message(path, exc),
                    status_code=None,
                ) from exc
            except requests.RequestException as exc:
                raise ApiError(
                    self._network_error_message(path, exc),
                    status_code=None,
                ) from exc
            if response.status_code >= 500:
                message = _extract_http_error_message(response)
                if response.status_code == 500 and empty_on_500_markers:
                    haystack = f"{message}\n{response.text or ''}".lower()
                    if any(marker.lower() in haystack for marker in empty_on_500_markers):
                        return [], response.status_code
                if attempt < self._config.max_retries:
                    self._sleep(self._backoff_delay(attempt))
                    continue
                raise ApiError(message, status_code=response.status_code)
            if response.status_code >= 400:
                message = _extract_http_error_message(response)
                raise ApiError(message, status_code=response.status_code)
            try:
                payload = response.json()
            except ValueError as exc:
                raise ApiError(
                    f"Invalid JSON response from {path}",
                    status_code=response.status_code,
                ) from exc
            except requests.RequestException as exc:
                raise ApiError(
                    self._network_error_message(path, exc),
                    status_code=None,
                ) from exc
            return payload, response.status_code
        raise ApiError(f"Request retries exhausted for {path}", status_code=None)

    def close(self) -> None:
        if self._owns_session:
            self._session.close()

    def __enter__(self: _SelfT) -> _SelfT:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class WrisClient(BaseHttpClient):
    _geoblock_host: str = "indiawris.gov.in"

    def __init__(
        self,
        config: WrisConfig | None = None,
        proxy: str | dict[str, str] | None = None,
        session: requests.Session | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        super().__init__(
            config=config,
            proxy=proxy,
            session=session,
            sleep_fn=sleep_fn,
        )

    def clone(self) -> WrisClient:
        worker = WrisClient(
            config=self._config,
            proxy=self._proxy_arg,
            sleep_fn=self._sleep,
        )
        worker._config = self._config
        worker._limiter = self._limiter
        if self._session.proxies:
            worker._session.proxies.update(self._session.proxies)
            worker._has_proxy = True
        return worker

    def _mount_tls_adapters(self) -> None:
        mount_wris_tls(self._session, self._base_url)

    def _geoblock_message(self, path: str) -> str:
        return (
            f"Connection to {self._base_url}{path} timed out without a proxy. "
            "Check your connection. If India-WRIS geo-blocks non-Indian IP addresses, "
            "an Indian proxy configured via WRIS_PROXY may help."
        )

    def _network_error_message(self, path: str, exc: BaseException) -> str:
        if isinstance(exc, requests.exceptions.ConnectionError):
            return (
                f"Could not connect to {self._base_url} ({type(exc).__name__}). "
                "Check your network and proxy settings, then retry."
            )
        return super()._network_error_message(path, exc)

    def _post_raw_json_with_status(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        empty_on_500_markers: tuple[str, ...] = (),
    ) -> tuple[Any, int]:
        return self._request_json_with_status(
            "POST",
            path,
            params=params,
            json_body=json_body,
            empty_on_500_markers=empty_on_500_markers,
        )

    def post_raw_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        empty_on_500_markers: tuple[str, ...] = (),
    ) -> Any:
        payload, _ = self._post_raw_json_with_status(
            path,
            params=params,
            json_body=json_body,
            empty_on_500_markers=empty_on_500_markers,
        )
        return payload

    def post_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload, status_code = self._post_raw_json_with_status(
            path,
            params=params,
            json_body=json_body,
        )
        if not isinstance(payload, dict):
            raise ApiError(
                f"Expected JSON object from {path}",
                status_code=status_code,
            )
        return payload

    def post_dataset(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        payload = self.post_json(path, params=params)
        return _extract_envelope_data(payload, path)

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        payload = self.post_json(path, json_body=json_body)
        return _extract_envelope_data(payload, path)


class ClientScope(Generic[_ClientT]):
    def __init__(
        self,
        external_client: _ClientT | None,
        proxy: str | None,
        client_cls: Callable[..., _ClientT] | None = None,
    ) -> None:
        self._client: _ClientT | None = external_client
        self._proxy: str | None = proxy
        self._factory: Callable[..., Any] = WrisClient if client_cls is None else client_cls
        self._owned: bool = False

    def get(self) -> _ClientT:
        if self._client is None:
            self._client = self._factory(proxy=self._proxy)
            self._owned = True
        return self._client

    def __enter__(self) -> ClientScope[_ClientT]:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._owned and self._client is not None:
            self._client.close()
