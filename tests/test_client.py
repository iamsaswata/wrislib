from __future__ import annotations

import json
from typing import Any

import pytest
import requests

import wrislib
from wrislib.core.client import RETRY_DELAYS, TokenBucket, WrisClient
from wrislib.config import WrisConfig, resolve_proxy
from wrislib.exceptions import ApiError, GeoBlockError


def _make_response(
    status_code: int = 200,
    json_data: Any = None,
    text: str | None = None,
    reason: str = "OK",
) -> requests.Response:
    response = requests.Response()
    response.status_code = status_code
    response.reason = reason
    if json_data is not None:
        response._content = json.dumps(json_data).encode("utf-8")
        response.headers["Content-Type"] = "application/json"
    elif text is not None:
        response._content = text.encode("utf-8")
    else:
        response._content = b""
    return response


def test_token_bucket_schedules_sleeps_with_fake_clock() -> None:
    now = [100.0]
    sleeps: list[float] = []

    def fake_clock() -> float:
        return now[0]

    def fake_sleep(delay: float) -> None:
        sleeps.append(delay)
        now[0] += delay

    bucket = TokenBucket(rate_per_sec=2.0, clock=fake_clock, sleep_fn=fake_sleep)
    bucket.acquire()
    assert sleeps == []

    bucket.acquire()
    assert sleeps == [pytest.approx(0.5)]

    now[0] += 1.0
    bucket.acquire()
    assert len(sleeps) == 1


def test_token_bucket_zero_rate_never_sleeps() -> None:
    sleeps: list[float] = []
    bucket = TokenBucket(rate_per_sec=0.0, clock=lambda: 0.0, sleep_fn=sleeps.append)
    for _ in range(5):
        bucket.acquire()
    assert sleeps == []


def test_retries_and_backoff_recover_after_transient_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    attempts = 0
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise requests.exceptions.ConnectionError("temporary reset")
        if attempts == 2:
            return _make_response(
                status_code=503,
                json_data={"message": "Service temporarily unavailable"},
                reason="Service Unavailable",
            )
        return _make_response(
            status_code=200,
            json_data={"statusCode": 200, "message": "Data fetched successfully", "data": [{"ok": 1}]},
        )

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(rate_limit=0.0, max_retries=3)
    client = WrisClient(config=cfg, session=session, sleep_fn=sleeps.append)

    rows = client.post_dataset("/Dataset/Ground Water Level", {"stateName": "Maharashtra"})
    assert rows == [{"ok": 1}]
    assert attempts == 3
    assert sleeps == [RETRY_DELAYS[0], RETRY_DELAYS[1]]


def test_retries_exhausted_on_http_502_raises_api_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    attempts = 0
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        nonlocal attempts
        attempts += 1
        return _make_response(
            status_code=502,
            json_data={"error": "Bad Gateway"},
            reason="Bad Gateway",
        )

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(rate_limit=0.0, max_retries=3)
    client = WrisClient(config=cfg, session=session, sleep_fn=sleeps.append)

    with pytest.raises(ApiError) as exc_info:
        client.post_dataset("/Dataset/Ground Water Level", {})

    assert exc_info.value.status_code == 502
    assert "Bad Gateway" in exc_info.value.message
    assert attempts == 4
    assert sleeps == list(RETRY_DELAYS)


def test_connect_timeout_without_proxy_raises_geoblock_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        raise requests.exceptions.ConnectTimeout("connect timed out")

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(rate_limit=0.0, max_retries=2)
    client = WrisClient(config=cfg, session=session, sleep_fn=sleeps.append)

    with pytest.raises(GeoBlockError, match="geo-blocks non-Indian IP"):
        client.post_dataset("/Dataset/Ground Water Level", {})

    assert sleeps == [RETRY_DELAYS[0], RETRY_DELAYS[1]]


def test_connection_error_with_timeout_text_without_proxy_raises_geoblock_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        raise requests.exceptions.ConnectionError("HTTPSConnectionPool: Connection timed out")

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(rate_limit=0.0, max_retries=0)
    client = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)

    with pytest.raises(GeoBlockError):
        client.post_dataset("/Dataset/Ground Water Level", {})


def test_connect_timeout_with_proxy_raises_api_error_not_geoblock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        raise requests.exceptions.ConnectTimeout("proxy connect timed out")

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(rate_limit=0.0, max_retries=0)
    client = WrisClient(
        config=cfg,
        proxy="socks5://127.0.0.1:1080",
        session=session,
        sleep_fn=lambda _: None,
    )

    with pytest.raises(ApiError) as exc_info:
        client.post_dataset("/Dataset/Ground Water Level", {})
    assert not isinstance(exc_info.value, GeoBlockError)
    assert exc_info.value.status_code is None


@pytest.mark.parametrize("env_var", ["HTTPS_PROXY", "ALL_PROXY"])
def test_env_proxy_sets_has_proxy_and_prevents_false_geoblock(
    monkeypatch: pytest.MonkeyPatch,
    env_var: str,
) -> None:
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        raise requests.exceptions.ConnectTimeout("connect timed out")

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(rate_limit=0.0, max_retries=0)

    monkeypatch.setenv(env_var, "socks5://127.0.0.1:1080")
    client_with_env = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)
    assert client_with_env._has_proxy is True
    with pytest.raises(ApiError) as exc_info:
        client_with_env.post_dataset("/Dataset/Ground Water Level", {})
    assert not isinstance(exc_info.value, GeoBlockError)

    monkeypatch.delenv(env_var, raising=False)
    client_without_env = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)
    assert client_without_env._has_proxy is False
    with pytest.raises(GeoBlockError):
        client_without_env.post_dataset("/Dataset/Ground Water Level", {})


def test_read_timeout_without_proxy_raises_api_error_not_geoblock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        raise requests.exceptions.ReadTimeout("read timed out")

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(rate_limit=0.0, max_retries=0)
    client = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)

    with pytest.raises(ApiError) as exc_info:
        client.post_dataset("/Dataset/Ground Water Level", {})
    assert not isinstance(exc_info.value, GeoBlockError)


def test_connect_timeout_on_non_wris_base_url_raises_api_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        raise requests.exceptions.ConnectTimeout("connect timed out")

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(base_url="https://mirror.example.org", rate_limit=0.0, max_retries=0)
    client = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)

    with pytest.raises(ApiError) as exc_info:
        client.post_dataset("/Dataset/Ground Water Level", {})
    assert not isinstance(exc_info.value, GeoBlockError)


@pytest.mark.parametrize(
    "message",
    [
        "No data found for the given criteria.",
        "Data not fetch",
        "Required data not found in database",
    ],
)
def test_http_200_status_500_empty_markers_return_empty_list(
    monkeypatch: pytest.MonkeyPatch,
    message: str,
) -> None:
    session = requests.Session()
    monkeypatch.setattr(
        session,
        "post",
        lambda url, **kwargs: _make_response(
            status_code=200,
            json_data={"statusCode": 500, "message": message, "data": []},
        ),
    )
    cfg = WrisConfig(rate_limit=0.0, max_retries=0)
    client = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)

    assert client.post_dataset("/Dataset/Ground Water Level", {}) == []


def test_http_200_status_500_real_server_error_raises_api_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = requests.Session()
    monkeypatch.setattr(
        session,
        "post",
        lambda url, **kwargs: _make_response(
            status_code=200,
            json_data={"statusCode": 500, "message": "NullPointerException in query executor", "data": None},
        ),
    )
    cfg = WrisConfig(rate_limit=0.0, max_retries=0)
    client = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)

    with pytest.raises(ApiError) as exc_info:
        client.post_dataset("/Dataset/Ground Water Level", {})
    assert exc_info.value.status_code == 500
    assert "NullPointerException" in exc_info.value.message


def test_http_200_null_data_and_invalid_payloads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = requests.Session()
    cfg = WrisConfig(rate_limit=0.0, max_retries=0)
    client = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)

    monkeypatch.setattr(
        session,
        "post",
        lambda url, **kwargs: _make_response(
            status_code=200,
            json_data={"statusCode": 200, "message": "ok", "data": None},
        ),
    )
    assert client.post_master("/masterAgency/AgencyListInAnyCase", {}) == []

    monkeypatch.setattr(
        session,
        "post",
        lambda url, **kwargs: _make_response(
            status_code=200,
            json_data={"statusCode": 200, "message": "ok", "data": {"unexpected": True}},
        ),
    )
    with pytest.raises(ApiError, match="Unexpected data payload type"):
        client.post_dataset("/Dataset/Ground Water Level", {})

    monkeypatch.setattr(
        session,
        "post",
        lambda url, **kwargs: _make_response(status_code=200, text="<html>not json</html>"),
    )
    with pytest.raises(ApiError, match="Invalid JSON response"):
        client.post_dataset("/Dataset/Ground Water Level", {})


def test_http_400_spring_error_does_not_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    attempts = 0
    session = requests.Session()

    def fake_post(url: str, **kwargs: Any) -> requests.Response:
        nonlocal attempts
        attempts += 1
        return _make_response(
            status_code=400,
            json_data={
                "timestamp": "2024-01-01T00:00:00.000+00:00",
                "status": 400,
                "error": "Bad Request",
                "message": "Required String parameter 'stateName' is not present",
                "path": "/Dataset/Ground Water Level",
            },
            reason="Bad Request",
        )

    monkeypatch.setattr(session, "post", fake_post)
    cfg = WrisConfig(rate_limit=0.0, max_retries=3)
    client = WrisClient(config=cfg, session=session, sleep_fn=sleeps.append)

    with pytest.raises(ApiError) as exc_info:
        client.post_dataset("/Dataset/Ground Water Level", {})

    assert exc_info.value.status_code == 400
    assert "stateName" in exc_info.value.message
    assert attempts == 1
    assert sleeps == []


def test_configure_and_wris_proxy_precedence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WRIS_PROXY", "socks5://env-proxy:1080")
    assert resolve_proxy() == "socks5://env-proxy:1080"

    client_env = WrisClient()
    assert client_env._session.proxies == {
        "http": "socks5://env-proxy:1080",
        "https": "socks5://env-proxy:1080",
    }
    client_env.close()

    wrislib.configure(proxy="http://cfg-proxy:8080")
    assert resolve_proxy() == "http://cfg-proxy:8080"

    client_cfg = WrisClient()
    assert client_cfg._session.proxies == {
        "http": "http://cfg-proxy:8080",
        "https": "http://cfg-proxy:8080",
    }
    client_cfg.close()

    client_override = WrisClient(proxy="socks5://call-proxy:9050")
    assert client_override._session.proxies == {
        "http": "socks5://call-proxy:9050",
        "https": "socks5://call-proxy:9050",
    }
    client_override.close()

    client_dict = WrisClient(proxy={"https": "http://https-only:8443"})
    assert client_dict._session.proxies == {"https": "http://https-only:8443"}
    client_dict.close()

    wrislib.reset_config()
    assert wrislib.get_config().proxy is None
    assert resolve_proxy() == "socks5://env-proxy:1080"


def test_configure_validation_errors() -> None:
    with pytest.raises(ValueError, match="timeout"):
        wrislib.configure(timeout=0)
    with pytest.raises(ValueError, match="rate_limit"):
        wrislib.configure(rate_limit=-1)
    with pytest.raises(ValueError, match="max_retries"):
        wrislib.configure(max_retries=-1)
    with pytest.raises(ValueError, match="max_workers"):
        wrislib.configure(max_workers=0)


def test_wris_client_clone_creates_independent_session_with_shared_limiter() -> None:
    cfg = WrisConfig(rate_limit=5.0, timeout=20.0)
    with WrisClient(config=cfg, proxy="socks5://127.0.0.1:1080") as base:
        with base.clone() as cloned:
            assert cloned._session is not base._session
            assert cloned._limiter is base._limiter
            assert cloned._config is base._config
            assert cloned._session.proxies == base._session.proxies
            assert cloned._has_proxy is True
