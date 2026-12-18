from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest

import wrislib
from wrislib.discharge.nwdp import (
    NwdpClient,
    _resource_matches_state,
    clear_nwdp_memory_cache,
    parse_resource_year_span,
    resource_overlaps_years,
)
from wrislib.exceptions import ApiError


class _FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        json_payload: Any = None,
        text_payload: str = "",
    ) -> None:
        self.status_code = status_code
        self._json_payload = json_payload
        self.text = text_payload
        self.content = text_payload.encode("utf-8")

    def json(self) -> Any:
        if self._json_payload is None:
            raise ValueError("No JSON payload")
        return self._json_payload

    def close(self) -> None:
        return None


class _FakeSession:
    def __init__(self, handler: Any) -> None:
        self.headers: dict[str, str] = {}
        self.proxies: dict[str, str] = {}
        self.calls: list[tuple[str, dict[str, Any] | None]] = []
        self._handler = handler

    def get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        timeout: float = 30.0,
        verify: bool = True,
        stream: bool = False,
    ) -> _FakeResponse:
        assert verify is True
        self.calls.append((url, params))
        return self._handler(url, params)

    def close(self) -> None:
        return None


@pytest.fixture(autouse=True)
def _reset_nwdp_cache() -> Any:
    clear_nwdp_memory_cache()
    yield
    clear_nwdp_memory_cache()


def test_parse_resource_year_span_handles_future_ranges() -> None:
    assert parse_resource_year_span("CWC Manual - Odisha (1950 - 2000)") == (1950, 2000)
    assert parse_resource_year_span("CWC Manual - Odisha (2026-2030)") == (2026, 2030)
    assert parse_resource_year_span("CWC Manual - Odisha (2031 - 2040)") == (2031, 2040)
    assert parse_resource_year_span(None, "https://x/cwc_od_2031_2035.csv") == (2031, 2035)
    assert parse_resource_year_span("Single year 2032 release") == (2032, 2032)
    assert parse_resource_year_span("Bihar Daily River Discharge") == (None, None)


def test_resource_overlaps_years() -> None:
    assert resource_overlaps_years((1950, 2000), 1998, 2002) is True
    assert resource_overlaps_years((2001, 2025), 2026, 2030) is False
    assert resource_overlaps_years((2031, 2040), 2030, 2032) is True
    assert resource_overlaps_years((None, None), 2035, 2036) is True


def test_select_resources_dynamic_past_2030_and_state_slicing(tmp_path: Path) -> None:
    package_payload = {
        "success": True,
        "result": {
            "name": "cwc-manual",
            "resources": [
                {
                    "id": "r-od-old",
                    "name": "River Discharge - Odisha (2001 - 2025)",
                    "url": "https://nwdp.nwic.gov.in/cwc_od_2001_2025.csv",
                    "format": "CSV",
                    "datastore_active": True,
                },
                {
                    "id": "r-od-cur",
                    "name": "River Discharge - Odisha (2026 - 2030)",
                    "url": "https://nwdp.nwic.gov.in/cwc_od_2026_2030.csv",
                    "format": "CSV",
                    "datastore_active": True,
                },
                {
                    "id": "r-od-future",
                    "name": "River Discharge - Odisha (2031 - 2040)",
                    "url": "https://nwdp.nwic.gov.in/cwc_od_2031_2040.csv",
                    "format": "CSV",
                    "datastore_active": True,
                },
                {
                    "id": "r-mh-future",
                    "name": "River Discharge - Maharashtra (2031 - 2040)",
                    "url": "https://nwdp.nwic.gov.in/cwc_mh_2031_2040.csv",
                    "format": "CSV",
                    "datastore_active": True,
                },
            ],
        },
    }

    def handler(url: str, params: dict[str, Any] | None) -> _FakeResponse:
        assert url.endswith("/api/3/action/package_show")
        return _FakeResponse(json_payload=package_payload)

    session = _FakeSession(handler)
    client = NwdpClient(cache_dir=tmp_path, session=session)
    selected = client.select_resources(
        "cwc-manual",
        start_year=2029,
        end_year=2032,
        state_hints=("Odisha", "od"),
    )
    assert [r["id"] for r in selected] == ["r-od-cur", "r-od-future"]
    assert len(session.calls) == 1

    clear_nwdp_memory_cache()
    selected_cached = client.select_resources(
        "cwc-manual",
        start_year=2029,
        end_year=2032,
        state_hints=("Odisha",),
        offline=True,
    )
    assert [r["id"] for r in selected_cached] == ["r-od-cur", "r-od-future"]
    assert len(session.calls) == 1


def test_fetch_station_records_paginates_datastore(tmp_path: Path) -> None:
    def handler(url: str, params: dict[str, Any] | None) -> _FakeResponse:
        assert url.endswith("/api/3/action/datastore_search")
        assert params is not None
        assert json.loads(params["filters"]) == {"Station": "Karad"}
        offset = int(params["offset"])
        if offset == 0:
            rows = [{"Station": "Karad", "i": 1}, {"Station": "Karad", "i": 2}]
        else:
            rows = [{"Station": "Karad", "i": 3}]
        return _FakeResponse(json_payload={"success": True, "result": {"records": rows, "total": 3}})

    session = _FakeSession(handler)
    client = NwdpClient(cache_dir=tmp_path, session=session)
    rows = client.fetch_station_records(
        {"id": "res-1", "url": "https://nwdp.nwic.gov.in/x.csv", "datastore_active": True},
        filter_field="Station",
        filter_value="Karad",
        limit=2,
    )
    assert [r["i"] for r in rows] == [1, 2, 3]
    assert len(session.calls) == 2


def test_fetch_station_records_csv_fallback_handles_embedded_newline(tmp_path: Path) -> None:
    csv_body = (
        'Station,River,Data Acquisition Time,"Manual Daily River Water Discharge (m3/sec)"\n'
        'KONDAZHY,"Bharatapuzha\n",01-06-2025 08:00,42.5\n'
        'OTHER,"Periyar",01-06-2025 08:00,10.0\n'
    )

    def handler(url: str, params: dict[str, Any] | None) -> _FakeResponse:
        if "datastore_search" in url:
            return _FakeResponse(status_code=404, text_payload="not found")
        return _FakeResponse(status_code=200, text_payload=csv_body)

    session = _FakeSession(handler)
    client = NwdpClient(cache_dir=tmp_path, session=session)
    rows = client.fetch_station_records(
        {"id": "res-kl", "url": "https://nwdp.nwic.gov.in/kl.csv", "datastore_active": True},
        filter_field="Station",
        filter_value="KONDAZHY",
    )
    assert len(rows) == 1
    assert rows[0]["Station"] == "KONDAZHY"
    assert rows[0]["Manual Daily River Water Discharge (m3/sec)"] == "42.5"


def test_offline_missing_package_raises(tmp_path: Path) -> None:
    session = _FakeSession(lambda u, p: _FakeResponse(status_code=500))
    client = NwdpClient(cache_dir=tmp_path, session=session)
    with pytest.raises(ApiError, match="Offline mode"):
        client.get_package_resources("missing-pkg", offline=True)


def test_memory_cache_scoping_and_disk_invalidation(tmp_path: Path) -> None:
    dir_a = tmp_path / "cache_a"
    dir_b = tmp_path / "cache_b"
    payload = {
        "success": True,
        "result": {
            "resources": [
                {
                    "id": "res-a",
                    "name": "Test (2020 - 2025)",
                    "url": "https://server-a/test.csv",
                    "format": "CSV",
                }
            ]
        },
    }
    c_a = NwdpClient(
        base_url="https://server-a",
        cache_dir=dir_a,
        session=_FakeSession(lambda u, p: _FakeResponse(json_payload=payload)),
    )
    c_b = NwdpClient(
        base_url="https://server-b",
        cache_dir=dir_b,
        session=_FakeSession(lambda u, p: _FakeResponse(status_code=500)),
    )
    assert c_a.get_package_resources("pkg-shared", cache=True)[0]["id"] == "res-a"
    with pytest.raises(ApiError, match="Offline mode"):
        c_b.get_package_resources("pkg-shared", offline=True)

    c_same_dir_other_base = NwdpClient(
        base_url="https://server-b",
        cache_dir=dir_a,
        session=_FakeSession(lambda u, p: _FakeResponse(status_code=500)),
    )
    with pytest.raises(ApiError, match="Offline mode"):
        c_same_dir_other_base.get_package_resources("pkg-shared", offline=True)

    wrislib.configure(cache_dir=dir_a)
    try:
        assert wrislib.cache.clear("catalog") == 1
        assert not c_a.resource_cache_path.exists()
        with pytest.raises(ApiError, match="Offline mode"):
            c_a.get_package_resources("pkg-shared", offline=True)
    finally:
        wrislib.reset_config()


def test_state_matching_ampersand_and_priority_ordered_hints(tmp_path: Path) -> None:
    res_jk = {
        "name": "River Discharge CWC Jammu & Kashmir (1970 - 2025)",
        "url": "https://nwdp.nwic.gov.in/cwc_jk_1970_2025.csv",
    }
    res_dd = {
        "name": "River Discharge CWC Daman & Diu (2001 - 2025)",
        "url": "https://nwdp.nwic.gov.in/cwc_dd_2001_2025.csv",
    }
    assert _resource_matches_state(res_jk, "Jammu & Kashmir") is True
    assert _resource_matches_state(res_jk, "Jammu and Kashmir") is True
    assert _resource_matches_state(res_dd, "Daman & Diu") is True
    assert _resource_matches_state(res_dd, "Daman and Diu") is True

    pkg_payload = {
        "success": True,
        "result": {
            "resources": [
                {
                    "id": "r-gj",
                    "name": "River Discharge - Gujarat (2001 - 2025)",
                    "url": "https://nwdp.nwic.gov.in/gj.csv",
                    "format": "CSV",
                },
                {
                    "id": "r-mp",
                    "name": "River Discharge - Madhya Pradesh (2001 - 2025)",
                    "url": "https://nwdp.nwic.gov.in/mp.csv",
                    "format": "CSV",
                },
            ]
        },
    }
    client = NwdpClient(
        cache_dir=tmp_path,
        session=_FakeSession(lambda u, p: _FakeResponse(json_payload=pkg_payload)),
    )
    first_only = client.select_resources(
        "cwc-manual",
        start_year=2024,
        end_year=2024,
        state_hints=("Gujarat", "Madhya Pradesh"),
    )
    assert [r["id"] for r in first_only] == ["r-gj"]

    fallback_second = client.select_resources(
        "cwc-manual",
        start_year=2024,
        end_year=2024,
        state_hints=("Goa", "Madhya Pradesh"),
    )
    assert [r["id"] for r in fallback_second] == ["r-mp"]


def test_datastore_pagination_respects_total_when_server_caps_page_size(tmp_path: Path) -> None:
    def capped_handler(url: str, params: dict[str, Any] | None) -> _FakeResponse:
        assert params is not None
        offset = int(params["offset"])
        batch = [{"Station": "S1", "i": i} for i in range(offset, min(offset + 10, 25))]
        return _FakeResponse(json_payload={"success": True, "result": {"records": batch, "total": 25}})

    session = _FakeSession(capped_handler)
    client = NwdpClient(cache_dir=tmp_path, session=session)
    rows = client.fetch_station_records(
        {"id": "r1", "url": "https://nwdp.nwic.gov.in/a.csv", "datastore_active": True},
        filter_field="Station",
        filter_value="S1",
        limit=32000,
    )
    assert len(rows) == 25
    assert [r["i"] for r in rows] == list(range(25))
    assert len(session.calls) == 3


def test_single_flight_package_show_under_concurrency(tmp_path: Path) -> None:
    call_count = {"n": 0}
    count_lock = threading.Lock()
    barrier = threading.Barrier(16)

    def handler(url: str, params: dict[str, Any] | None) -> _FakeResponse:
        assert params is not None
        with count_lock:
            call_count["n"] += 1
        pkg = params["id"]
        return _FakeResponse(
            json_payload={
                "success": True,
                "result": {
                    "resources": [
                        {
                            "id": f"r-{pkg}",
                            "name": f"{pkg} (2020 - 2025)",
                            "url": f"https://x/{pkg}.csv",
                            "format": "CSV",
                        }
                    ]
                },
            }
        )

    errors: list[Exception] = []

    def worker(i: int) -> None:
        try:
            barrier.wait()
            c = NwdpClient(cache_dir=tmp_path, session=_FakeSession(handler))
            c.get_package_resources(f"pkg-{i % 4}", cache=True)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert call_count["n"] == 4


def test_nwdp_request_respects_verify_ssl_config(tmp_path: Path) -> None:
    seen_verify: list[Any] = []

    class _RecordingSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.proxies: dict[str, str] = {}

        def get(self, url: str, *, verify: Any = True, **kwargs: Any) -> _FakeResponse:
            seen_verify.append(verify)
            return _FakeResponse(json_payload={"success": True, "result": {"resources": []}})

        def close(self) -> None:
            return None

    wrislib.configure(verify_ssl=False)
    try:
        c1 = NwdpClient(cache_dir=tmp_path / "c1", session=_RecordingSession())
        c1.get_package_resources("pkg-ssl-1", cache=False)
        assert seen_verify[-1] is False

        ca_bundle = str(tmp_path / "custom.pem")
        wrislib.configure(verify_ssl=ca_bundle)
        c2 = NwdpClient(cache_dir=tmp_path / "c2", session=_RecordingSession())
        c2.get_package_resources("pkg-ssl-2", cache=False)
        assert seen_verify[-1] == ca_bundle
    finally:
        wrislib.reset_config()
