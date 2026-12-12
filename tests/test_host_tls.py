import hashlib
import ssl
from unittest.mock import Mock

import pytest
import requests
from requests.adapters import DEFAULT_CA_BUNDLE_PATH, HTTPAdapter

from wrislib.config import WrisConfig, configure
from wrislib.core.client import WrisClient
from wrislib.core.tls import _WrisAdapter
from wrislib.exceptions import ApiError

HOST = "https://indiawris.gov.in"


@pytest.mark.parametrize("base", [HOST, HOST + ":443", HOST + "/api"])
def test_default_verification_and_chain_scope(base):
    with WrisClient(config=WrisConfig(base_url=base)) as client:
        assert client._config.verify_ssl is True
        session = client._session
        adapter = session.get_adapter(base + "/data")
        assert isinstance(adapter, _WrisAdapter)
        context = adapter._context
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
        assert not context.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN
        issuer, = context.get_ca_certs(binary_form=True)
        assert hashlib.sha256(issuer).hexdigest() == "8c54c334b66ba4e426772af4a3f9136c19a1aec729fdb28c535c07a5a4ef22e0"
        assert adapter.poolmanager.connection_pool_kw["ssl_context"] is context
        manager = adapter.proxy_manager_for("socks5://localhost:1080")
        assert manager.connection_pool_kw["ssl_context"] is context
        for url in (HOST + ".example.com/", HOST + ":444/", "https://other.example/", "http://indiawris.gov.in/"):
            assert type(session.get_adapter(url)) is HTTPAdapter


def test_foreign_base_and_user_sessions_keep_their_adapters(tmp_path):
    with WrisClient(config=WrisConfig(base_url=HOST + ".example.org")) as client:
        assert type(client._session.get_adapter(HOST + "/")) is HTTPAdapter
    with requests.Session() as session:
        session.verify = str(tmp_path / "custom-ca.pem")
        original = dict(session.adapters)
        session.post = Mock(return_value=Mock(status_code=200))
        with WrisClient(session=session) as client:
            client.post_raw_json("/anything")
        assert original == session.adapters
        assert session.post.call_args.kwargs["verify"] == session.verify


def test_failed_handshake_stops_without_fallback(monkeypatch):
    with WrisClient() as client:
        post = Mock(side_effect=requests.exceptions.SSLError("issuer not found"))
        monkeypatch.setattr(client._session, "post", post)
        with pytest.raises(ApiError, match="TLS") as caught:
            client.post_raw_json("/data")
        assert isinstance(caught.value.__cause__, requests.exceptions.SSLError)
        post.assert_called_once()
        assert post.call_args.kwargs["verify"] is True


def test_custom_ca_and_explicit_opt_out_use_separate_pools(monkeypatch, tmp_path):
    calls = []

    def capture(adapter, request, stream, timeout, verify, cert, proxies):
        calls.append((adapter, verify))

    monkeypatch.setattr(HTTPAdapter, "send", capture)
    adapter = _WrisAdapter()
    custom = str(tmp_path / "custom-ca.pem")
    assert configure(verify_ssl=tmp_path / "custom-ca.pem").verify_ssl == custom
    for verify in (True, custom, False, True):
        adapter.send(object(), verify=verify)
    assert [value for _, value in calls] == [DEFAULT_CA_BUNDLE_PATH, custom, False, DEFAULT_CA_BUNDLE_PATH]
    assert len({pool for pool, _ in calls}) == 3
    adapter.close()


@pytest.mark.parametrize("value", [None, "", 0])
def test_invalid_setting_never_disables_tls(value):
    with pytest.raises(ValueError, match="verify_ssl"):
        configure(verify_ssl=value)
