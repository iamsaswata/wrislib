"""Complete India-WRIS's missing issuer chain without allowing intermediate trust anchors."""

import ssl
from importlib.resources import files
from urllib.parse import urlsplit

from requests.adapters import DEFAULT_CA_BUNDLE_PATH, HTTPAdapter

_HOST = "indiawris.gov.in"


def _verified_context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    context.hostname_checks_common_name = False
    issuer = files("wrislib").joinpath("data", "sectigo-dv-r36.pem").read_text(encoding="ascii")
    context.load_verify_locations(cadata=issuer)
    return context


class _WrisAdapter(HTTPAdapter):
    """Use a separate verified connection pool for the default India-WRIS trust policy."""

    def __init__(self):
        self._context = _verified_context()
        self._custom = HTTPAdapter()
        self._unverified = HTTPAdapter()
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        return super().init_poolmanager(*args, ssl_context=self._context, **kwargs)

    def proxy_manager_for(self, proxy, **kwargs):
        return super().proxy_manager_for(proxy, ssl_context=self._context, **kwargs)

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
        if verify is True:
            return super().send(request, stream, timeout, DEFAULT_CA_BUNDLE_PATH, cert, proxies)
        adapter = self._unverified if verify is False else self._custom
        return adapter.send(request, stream, timeout, verify, cert, proxies)

    def close(self):
        super().close()
        self._custom.close()
        self._unverified.close()


def mount_wris_tls(session, base_url):
    url = urlsplit(base_url)
    if url.scheme == "https" and url.hostname == _HOST and url.port in (None, 443):
        session.mount(f"https://{url.netloc}/", _WrisAdapter())
