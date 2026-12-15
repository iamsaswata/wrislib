"""Complete India-WRIS's missing issuer chain without allowing intermediate trust anchors."""

from __future__ import annotations

import ssl
from collections.abc import Mapping
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests
from requests.adapters import DEFAULT_CA_BUNDLE_PATH, HTTPAdapter

from ..config import _tls_setting

_HOST: str = "indiawris.gov.in"


def tls_setting(value: Any) -> bool | str:
    return _tls_setting(value)


def resolve_verify_ssl(
    verify_ssl: bool | str | Path,
    session: Any | None = None,
) -> bool | str:
    verify = tls_setting(verify_ssl)
    if verify is True and session is not None:
        session_verify = getattr(session, "verify", None)
        if session_verify is False:
            return False
        if isinstance(session_verify, (str, Path)) and str(session_verify).strip():
            return tls_setting(session_verify)
    return verify


@lru_cache(maxsize=1)
def _load_issuer_pem() -> str:
    return files("wrislib").joinpath("data", "sectigo-dv-r36.pem").read_text(encoding="ascii")


def _verified_context() -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    context.hostname_checks_common_name = False
    context.load_verify_locations(cadata=_load_issuer_pem())
    return context


class _WrisAdapter(HTTPAdapter):
    """Use a separate verified connection pool for the default India-WRIS trust policy."""

    def __init__(self) -> None:
        self._context: ssl.SSLContext = _verified_context()
        self._custom: HTTPAdapter = HTTPAdapter()
        self._unverified: HTTPAdapter = HTTPAdapter()
        super().__init__()

    def init_poolmanager(self, *args: Any, **kwargs: Any) -> Any:
        return super().init_poolmanager(*args, ssl_context=self._context, **kwargs)

    def proxy_manager_for(self, proxy: str, **kwargs: Any) -> Any:
        return super().proxy_manager_for(proxy, ssl_context=self._context, **kwargs)

    def send(
        self,
        request: requests.PreparedRequest,
        stream: bool = False,
        timeout: float | tuple[float, float] | tuple[float, None] | None = None,
        verify: bool | str = True,
        cert: bytes | str | tuple[bytes | str, bytes | str] | None = None,
        proxies: Mapping[str, str] | None = None,
    ) -> requests.Response:
        if verify is True:
            return super().send(request, stream, timeout, DEFAULT_CA_BUNDLE_PATH, cert, proxies)
        adapter = self._unverified if verify is False else self._custom
        return adapter.send(request, stream, timeout, verify, cert, proxies)

    def close(self) -> None:
        super().close()
        self._custom.close()
        self._unverified.close()


def mount_wris_tls(session: requests.Session, base_url: str) -> None:
    url = urlsplit(base_url)
    if url.scheme == "https" and url.hostname == _HOST and url.port in (None, 443):
        session.mount(f"https://{url.netloc}/", _WrisAdapter())
