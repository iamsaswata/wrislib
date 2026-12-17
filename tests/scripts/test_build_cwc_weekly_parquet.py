from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

SCRIPT_PATH = (
    Path(__file__).resolve().parents[2] / "scripts" / "build_cwc_weekly_parquet.py"
)


def _load_builder_module() -> Any:
    spec = importlib.util.spec_from_file_location("build_cwc_weekly_parquet", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


builder = _load_builder_module()


class FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        content: bytes = b"",
        json_data: Any = None,
        url: str = "https://rsms.cwc.gov.in/admin/storage/bulletins/test.pdf",
    ) -> None:
        self.status_code = status_code
        self.content = content
        self._json_data = json_data
        self.url = url

    def json(self) -> Any:
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


class FakeSession:
    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.headers: dict[str, str] = {}
        self.proxies: dict[str, str] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.closed = False

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append((url, dict(kwargs)))
        result = self._handler(url, kwargs)
        if isinstance(result, Exception):
            raise result
        return result

    def close(self) -> None:
        self.closed = True


def _write_crosswalk(path: Path) -> Path:
    payload = {
        "reservoirs": [
            {
                "reservoir_id": "D00390",
                "name": "Aliyar",
                "rsms_name": "ALIYAR",
                "state": "Tamil Nadu",
                "district": "Coimbatore",
                "basin": "West flowing rivers from Tadri to Kanyakumari",
                "sub_basin": "Varrar and others",
                "latitude": 10.480842,
                "longitude": 76.966908,
                "frl_m": 320.04,
                "live_cap_bcm": 0.095,
                "aliases": [],
            },
            {
                "reservoir_id": "D01001",
                "name": "Tehri",
                "rsms_name": "TEHRI",
                "state": "Uttarakhand",
                "district": "Tehri Garhwal",
                "basin": "Ganga",
                "sub_basin": "Above Ramganga Confluence",
                "latitude": 30.3778,
                "longitude": 78.4803,
                "frl_m": 830.0,
                "live_cap_bcm": 2.615,
                "aliases": [],
            },
        ]
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _sample_record(
    *,
    date_iso: str,
    rsms_name: str = "ALIYAR",
    state: str = "Tamil Nadu",
    storage_bcm: float = 0.05,
    source: str = "rsms_bulletin",
) -> dict[str, Any]:
    return {
        "rsms_name": rsms_name,
        "raw_name": rsms_name,
        "state": state,
        "frl_m": 320.04,
        "live_cap_bcm": 0.095,
        "date": date_iso,
        "level_m": 310.5,
        "storage_bcm": storage_bcm,
        "storage_pct": 52.63,
        "last_year_storage_bcm": 0.04,
        "normal_10yr_storage_bcm": 0.045,
        "source": source,
        "cadence": "weekly",
    }


def _read_log_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def test_fetch_wayback_pdf_bytes_success_uses_if_modifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target_url = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"
    expected_wb_url = (
        f"https://web.archive.org/web/20260120123456if_/{target_url}"
    )
    fake_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"
    created: list[FakeSession] = []

    def handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if url == builder.WAYBACK_AVAILABLE_URL:
            assert kwargs.get("params") == {"url": target_url}
            return FakeResponse(
                status_code=200,
                json_data={
                    "archived_snapshots": {
                        "closest": {
                            "available": True,
                            "timestamp": "20260120123456",
                            "url": f"http://web.archive.org/web/20260120123456/{target_url}",
                        }
                    }
                },
            )
        assert url == expected_wb_url
        return FakeResponse(status_code=200, content=fake_pdf, url=url)

    def make_session() -> FakeSession:
        sess = FakeSession(handler)
        created.append(sess)
        return sess

    monkeypatch.setattr(builder.requests, "Session", make_session)

    pdf_bytes, wb_url, status = builder._fetch_wayback_pdf_bytes(target_url, timeout=15.0)
    assert pdf_bytes == fake_pdf
    assert wb_url == expected_wb_url
    assert status == 200
    assert len(created) == 1
    assert created[0].closed is True
    assert created[0].proxies == {}


def test_fetch_wayback_pdf_bytes_rejects_html_wrapper_and_handles_outages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target_url = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"

    def html_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if url == builder.WAYBACK_AVAILABLE_URL:
            return FakeResponse(
                status_code=200,
                json_data={
                    "archived_snapshots": {
                        "closest": {
                            "available": True,
                            "timestamp": "20260120123456",
                            "url": f"http://web.archive.org/web/20260120123456/{target_url}",
                        }
                    }
                },
            )
        return FakeResponse(status_code=200, content=b"<html>toolbar</html>", url=url)

    monkeypatch.setattr(builder.requests, "Session", lambda: FakeSession(html_handler))
    assert builder._fetch_wayback_pdf_bytes(target_url) == (None, None, 200)

    def miss_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        return FakeResponse(status_code=200, json_data={"archived_snapshots": {}})

    monkeypatch.setattr(builder.requests, "Session", lambda: FakeSession(miss_handler))
    assert builder._fetch_wayback_pdf_bytes(target_url) == (None, None, None)

    def outage_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        raise requests.ConnectionError("archive.org unreachable")

    monkeypatch.setattr(builder.requests, "Session", lambda: FakeSession(outage_handler))
    assert builder._fetch_wayback_pdf_bytes(target_url) == (None, None, None)


def test_run_fetch_live_404_recovers_from_wayback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    log_path = tmp_path / "bulletin_log.csv"

    url_ok = "https://rsms.cwc.gov.in/admin/storage/bulletins/01_01_2026.pdf"
    url_404 = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"
    wb_url = f"https://web.archive.org/web/20260116000000if_/{url_404}"

    def rsms_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if url == url_ok:
            return FakeResponse(status_code=200, content=b"%PDF-ok", url=url)
        if url == url_404:
            return FakeResponse(status_code=404, content=b"Not Found", url=url)
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(builder, "_make_session", lambda proxy: FakeSession(rsms_handler))
    monkeypatch.setattr(
        builder,
        "fetch_rsms_bulletin_catalog",
        lambda session, since, timeout=30.0: [
            {"date": "2026-01-01", "url": url_ok, "source": "rsms_bulletin"},
            {"date": "2026-01-15", "url": url_404, "source": "rsms_bulletin"},
        ],
    )
    monkeypatch.setattr(
        builder,
        "fetch_cwc_legacy_catalog",
        lambda *args, **kwargs: [],
    )
    monkeypatch.setattr(
        builder,
        "_fetch_wayback_pdf_bytes",
        lambda url, timeout=30.0: (
            (b"%PDF-wb", wb_url, 200) if url == url_404 else (None, None, None)
        ),
    )

    def fake_parse(pdf_bytes: bytes, report_date: str | None = None) -> list[dict[str, Any]]:
        if pdf_bytes == b"%PDF-ok":
            return [_sample_record(date_iso="2026-01-01", rsms_name="ALIYAR")]
        if pdf_bytes == b"%PDF-wb":
            return [
                _sample_record(date_iso="2026-01-15", rsms_name="ALIYAR"),
                _sample_record(
                    date_iso="2026-01-15",
                    rsms_name="TEHRI",
                    state="Uttarakhand",
                    storage_bcm=1.5,
                ),
            ]
        return []

    monkeypatch.setattr(builder, "parse_rsms_bulletin_pdf", fake_parse)

    summary = builder.run_fetch_live(
        crosswalk_path=crosswalk_path,
        output_path=out_path,
        since="2026-01-01",
        proxy=None,
        log_path=log_path,
    )

    assert summary["rows"] == 3
    assert summary["unique_dates"] == ["2026-01-01", "2026-01-15"]
    assert summary["recovered_wayback_count"] == 1
    assert summary["failed_dates_count"] == 0

    df = pd.read_parquet(out_path)
    dates = sorted(pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d").unique().tolist())
    assert dates == ["2026-01-01", "2026-01-15"]
    assert len(df[pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d") == "2026-01-15"]) == 2

    fieldnames, rows = _read_log_csv(log_path)
    assert fieldnames == list(builder.BULLETIN_LOG_COLUMNS)
    by_date = {row["bulletin_date"]: row for row in rows}
    assert by_date["2026-01-01"]["status"] == "ok"
    assert by_date["2026-01-01"]["rows"] == "1"
    assert by_date["2026-01-01"]["http_status"] == "200"
    assert by_date["2026-01-15"]["status"] == "recovered_wayback"
    assert by_date["2026-01-15"]["rows"] == "2"
    assert by_date["2026-01-15"]["http_status"] == "200"
    assert by_date["2026-01-15"]["url"] == wb_url
    assert by_date["2026-01-15"]["error"] == ""


def test_run_fetch_live_404_miss_and_request_error_skip_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    log_path = tmp_path / "bulletin_log.csv"

    url_404 = "https://rsms.cwc.gov.in/admin/storage/bulletins/08_01_2026.pdf"
    url_timeout = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"
    url_ok = "https://rsms.cwc.gov.in/admin/storage/bulletins/22_01_2026.pdf"

    def rsms_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if url == url_404:
            return FakeResponse(status_code=404, content=b"Not Found", url=url)
        if url == url_timeout:
            raise requests.ReadTimeout("timed out")
        if url == url_ok:
            return FakeResponse(status_code=200, content=b"%PDF-ok", url=url)
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(builder, "_make_session", lambda proxy: FakeSession(rsms_handler))
    monkeypatch.setattr(
        builder,
        "fetch_rsms_bulletin_catalog",
        lambda session, since, timeout=30.0: [
            {"date": "2026-01-08", "url": url_404, "source": "rsms_bulletin"},
            {"date": "2026-01-15", "url": url_timeout, "source": "rsms_bulletin"},
            {"date": "2026-01-22", "url": url_ok, "source": "rsms_bulletin"},
        ],
    )
    monkeypatch.setattr(builder, "fetch_cwc_legacy_catalog", lambda *a, **kw: [])
    monkeypatch.setattr(
        builder,
        "_fetch_wayback_pdf_bytes",
        lambda url, timeout=30.0: (None, None, None),
    )
    monkeypatch.setattr(
        builder,
        "parse_rsms_bulletin_pdf",
        lambda pdf_bytes, report_date=None: [
            _sample_record(date_iso=str(report_date), rsms_name="ALIYAR")
        ],
    )

    summary = builder.run_fetch_live(
        crosswalk_path=crosswalk_path,
        output_path=out_path,
        since="2026-01-01",
        proxy=None,
        log_path=log_path,
    )

    assert summary["rows"] == 1
    assert summary["unique_dates"] == ["2026-01-22"]
    assert summary["failed_dates_count"] == 2
    assert summary["failed_dates"] == ["2026-01-08", "2026-01-15"]

    captured = capsys.readouterr()
    assert "WARNING:" in captured.err
    assert "2026-01-08" in captured.err
    assert "2026-01-15" in captured.err

    _, rows = _read_log_csv(log_path)
    by_date = {row["bulletin_date"]: row for row in rows}
    assert by_date["2026-01-08"]["status"] == "failed"
    assert by_date["2026-01-08"]["http_status"] == "404"
    assert by_date["2026-01-08"]["rows"] == "0"
    assert "404" in by_date["2026-01-08"]["error"]
    assert by_date["2026-01-15"]["status"] == "failed"
    assert by_date["2026-01-15"]["rows"] == "0"
    assert "timed out" in by_date["2026-01-15"]["error"]
    assert by_date["2026-01-22"]["status"] == "ok"
    assert by_date["2026-01-22"]["rows"] == "1"


def test_bulletin_log_incremental_merge_preserves_ok_seeds_parquet_and_overwrites_failed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    log_path = tmp_path / "bulletin_log.csv"

    builder.build_parquet_from_records(
        [
            _sample_record(date_iso="2025-12-25", rsms_name="ALIYAR"),
            _sample_record(
                date_iso="2025-12-25",
                rsms_name="TEHRI",
                state="Uttarakhand",
                storage_bcm=1.4,
            ),
            _sample_record(date_iso="2026-01-01", rsms_name="ALIYAR"),
        ],
        crosswalk_path=crosswalk_path,
        output_path=out_path,
    )

    builder._write_bulletin_log(
        log_path,
        {
            ("2026-01-01", "rsms_bulletin"): {
                "bulletin_date": "2026-01-01",
                "source": "rsms_bulletin",
                "status": "ok",
                "rows": 1,
                "http_status": 200,
                "url": "https://rsms.cwc.gov.in/admin/storage/bulletins/01_01_2026.pdf",
                "error": "",
                "checked_at": "2026-01-02T00:00:00Z",
            },
            ("2026-01-08", "rsms_bulletin"): {
                "bulletin_date": "2026-01-08",
                "source": "rsms_bulletin",
                "status": "failed",
                "rows": 0,
                "http_status": 404,
                "url": "https://rsms.cwc.gov.in/admin/storage/bulletins/08_01_2026.pdf",
                "error": "HTTP 404 (no Wayback snapshot)",
                "checked_at": "2026-01-09T00:00:00Z",
            },
        },
    )

    url_01 = "https://rsms.cwc.gov.in/admin/storage/bulletins/01_01_2026.pdf"
    url_08 = "https://rsms.cwc.gov.in/admin/storage/bulletins/08_01_2026.pdf"
    url_15 = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"
    wb_08 = f"https://web.archive.org/web/20260110000000if_/{url_08}"

    def rsms_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if url == url_08:
            return FakeResponse(status_code=404, content=b"Not Found", url=url)
        if url == url_15:
            return FakeResponse(status_code=200, content=b"%PDF-empty", url=url)
        raise AssertionError(f"Should not re-fetch existing date URL {url}")

    monkeypatch.setattr(builder, "_make_session", lambda proxy: FakeSession(rsms_handler))
    monkeypatch.setattr(
        builder,
        "fetch_rsms_bulletin_catalog",
        lambda session, since, timeout=30.0: [
            {"date": "2026-01-01", "url": url_01, "source": "rsms_bulletin"},
            {"date": "2026-01-08", "url": url_08, "source": "rsms_bulletin"},
            {"date": "2026-01-15", "url": url_15, "source": "rsms_bulletin"},
        ],
    )
    monkeypatch.setattr(builder, "fetch_cwc_legacy_catalog", lambda *a, **kw: [])
    monkeypatch.setattr(
        builder,
        "_fetch_wayback_pdf_bytes",
        lambda url, timeout=30.0: (
            (b"%PDF-wb-08", wb_08, 200) if url == url_08 else (None, None, None)
        ),
    )

    def fake_parse(pdf_bytes: bytes, report_date: str | None = None) -> list[dict[str, Any]]:
        if pdf_bytes == b"%PDF-wb-08":
            return [_sample_record(date_iso="2026-01-08", rsms_name="ALIYAR")]
        return []

    monkeypatch.setattr(builder, "parse_rsms_bulletin_pdf", fake_parse)

    summary = builder.run_fetch_live(
        crosswalk_path=crosswalk_path,
        output_path=out_path,
        since="2025-12-01",
        proxy=None,
        log_path=log_path,
    )

    assert summary["unique_dates"] == ["2025-12-25", "2026-01-01", "2026-01-08"]
    assert summary["skipped_existing_dates_count"] == 1
    assert summary["recovered_wayback_count"] == 1
    assert summary["failed_dates_count"] == 0

    _, rows = _read_log_csv(log_path)
    assert [row["bulletin_date"] for row in rows] == [
        "2025-12-25",
        "2026-01-01",
        "2026-01-08",
        "2026-01-15",
    ]
    by_date = {row["bulletin_date"]: row for row in rows}
    assert by_date["2025-12-25"]["status"] == "ok"
    assert by_date["2025-12-25"]["rows"] == "2"
    assert by_date["2026-01-01"]["status"] == "ok"
    assert by_date["2026-01-01"]["checked_at"] == "2026-01-02T00:00:00Z"
    assert by_date["2026-01-08"]["status"] == "recovered_wayback"
    assert by_date["2026-01-08"]["rows"] == "1"
    assert by_date["2026-01-08"]["http_status"] == "200"
    assert by_date["2026-01-08"]["url"] == wb_08
    assert by_date["2026-01-08"]["error"] == ""
    assert by_date["2026-01-15"]["status"] == "empty"
    assert by_date["2026-01-15"]["rows"] == "0"
    assert by_date["2026-01-15"]["http_status"] == "200"


def test_run_fetch_live_geoblock_error_propagates_immediately(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    log_path = tmp_path / "bulletin_log.csv"

    url_blocked = "https://rsms.cwc.gov.in/admin/storage/bulletins/08_01_2026.pdf"
    url_second = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"
    called_urls: list[str] = []

    def rsms_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        called_urls.append(url)
        return FakeResponse(status_code=401, content=b"Unauthorized", url=url)

    monkeypatch.setattr(builder, "_make_session", lambda proxy: FakeSession(rsms_handler))
    monkeypatch.setattr(
        builder,
        "fetch_rsms_bulletin_catalog",
        lambda session, since, timeout=30.0: [
            {"date": "2026-01-08", "url": url_blocked, "source": "rsms_bulletin"},
            {"date": "2026-01-15", "url": url_second, "source": "rsms_bulletin"},
        ],
    )
    monkeypatch.setattr(builder, "fetch_cwc_legacy_catalog", lambda *a, **kw: [])

    with pytest.raises(builder.GeoBlockError):
        builder.run_fetch_live(
            crosswalk_path=crosswalk_path,
            output_path=out_path,
            since="2026-01-01",
            proxy=None,
            log_path=log_path,
        )

    assert called_urls == [url_blocked]
    assert not out_path.exists()
    assert not log_path.exists()


def test_run_fetch_live_logs_unmatched_and_warns_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    log_path = tmp_path / "bulletin_log.csv"

    url_clean = "https://rsms.cwc.gov.in/admin/storage/bulletins/01_01_2026.pdf"
    url_mixed = "https://rsms.cwc.gov.in/admin/storage/bulletins/08_01_2026.pdf"
    url_wb = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"
    wb_url = f"https://web.archive.org/web/20260116000000if_/{url_wb}"

    def rsms_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if url == url_clean:
            return FakeResponse(status_code=200, content=b"%PDF-clean", url=url)
        if url == url_mixed:
            return FakeResponse(status_code=200, content=b"%PDF-mixed", url=url)
        if url == url_wb:
            return FakeResponse(status_code=404, content=b"Not Found", url=url)
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(builder, "_make_session", lambda proxy: FakeSession(rsms_handler))
    monkeypatch.setattr(
        builder,
        "fetch_rsms_bulletin_catalog",
        lambda session, since, timeout=30.0: [
            {"date": "2026-01-01", "url": url_clean, "source": "rsms_bulletin"},
            {"date": "2026-01-08", "url": url_mixed, "source": "rsms_bulletin"},
            {"date": "2026-01-15", "url": url_wb, "source": "rsms_bulletin"},
        ],
    )
    monkeypatch.setattr(builder, "fetch_cwc_legacy_catalog", lambda *a, **kw: [])
    monkeypatch.setattr(
        builder,
        "_fetch_wayback_pdf_bytes",
        lambda url, timeout=30.0: (
            (b"%PDF-wb", wb_url, 200) if url == url_wb else (None, None, None)
        ),
    )

    def fake_parse(pdf_bytes: bytes, report_date: str | None = None) -> list[dict[str, Any]]:
        if pdf_bytes == b"%PDF-clean":
            return [_sample_record(date_iso="2026-01-01", rsms_name="ALIYAR")]
        if pdf_bytes == b"%PDF-mixed":
            return [
                _sample_record(date_iso="2026-01-08", rsms_name="ALIYAR"),
                _sample_record(date_iso="2026-01-08", rsms_name="ZETA DAM"),
                _sample_record(date_iso="2026-01-08", rsms_name="ALPHA DAM"),
                _sample_record(date_iso="2026-01-08", rsms_name="ALPHA DAM"),
            ]
        if pdf_bytes == b"%PDF-wb":
            return [
                _sample_record(date_iso="2026-01-15", rsms_name="TEHRI"),
                _sample_record(date_iso="2026-01-15", rsms_name="NEW CWC DAM"),
            ]
        return []

    monkeypatch.setattr(builder, "parse_rsms_bulletin_pdf", fake_parse)

    summary = builder.run_fetch_live(
        crosswalk_path=crosswalk_path,
        output_path=out_path,
        since="2026-01-01",
        proxy=None,
        log_path=log_path,
    )

    assert summary["rows"] == 3
    assert summary["unmatched_by_date"] == {
        "2026-01-08": ["ALPHA DAM", "ZETA DAM"],
        "2026-01-15": ["NEW CWC DAM"],
    }

    captured = capsys.readouterr()
    assert "WARNING:" in captured.err
    assert "2026-01-08" in captured.err
    assert "ALPHA DAM; ZETA DAM" in captured.err
    assert "2026-01-15" in captured.err
    assert "NEW CWC DAM" in captured.err
    assert "2026-01-01" not in captured.err

    fieldnames, rows = _read_log_csv(log_path)
    assert fieldnames == list(builder.BULLETIN_LOG_COLUMNS)
    assert "unmatched" in fieldnames
    by_date = {row["bulletin_date"]: row for row in rows}
    assert by_date["2026-01-01"]["unmatched"] == ""
    assert by_date["2026-01-08"]["unmatched"] == "ALPHA DAM; ZETA DAM"
    assert by_date["2026-01-15"]["status"] == "recovered_wayback"
    assert by_date["2026-01-15"]["unmatched"] == "NEW CWC DAM"


def test_run_fetch_live_refetch_since_skips_older_and_backfills_new_reservoir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    log_path = tmp_path / "bulletin_log.csv"

    builder.build_parquet_from_records(
        [
            _sample_record(date_iso="2026-01-01", rsms_name="ALIYAR", storage_bcm=0.05),
            _sample_record(date_iso="2026-01-08", rsms_name="ALIYAR", storage_bcm=0.051),
            _sample_record(date_iso="2026-01-15", rsms_name="ALIYAR", storage_bcm=0.052),
        ],
        crosswalk_path=crosswalk_path,
        output_path=out_path,
    )

    expanded_payload = json.loads(crosswalk_path.read_text(encoding="utf-8"))
    expanded_payload["reservoirs"].append(
        {
            "reservoir_id": "D09999",
            "name": "New Dam",
            "rsms_name": "NEW DAM",
            "state": "Karnataka",
            "district": "Mysuru",
            "basin": "Cauvery",
            "sub_basin": "Cauvery Upper",
            "latitude": 12.42,
            "longitude": 76.57,
            "frl_m": 124.8,
            "live_cap_bcm": 1.25,
            "aliases": [],
        }
    )
    crosswalk_path.write_text(json.dumps(expanded_payload), encoding="utf-8")

    url_01 = "https://rsms.cwc.gov.in/admin/storage/bulletins/01_01_2026.pdf"
    url_08 = "https://rsms.cwc.gov.in/admin/storage/bulletins/08_01_2026.pdf"
    url_15 = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"
    url_22 = "https://rsms.cwc.gov.in/admin/storage/bulletins/22_01_2026.pdf"
    requested_urls: list[str] = []

    def rsms_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        requested_urls.append(url)
        if url == url_01:
            raise AssertionError("Should skip date before refetch_since")
        if url == url_08:
            return FakeResponse(status_code=200, content=b"%PDF-08", url=url)
        if url == url_15:
            return FakeResponse(status_code=500, content=b"Server Error", url=url)
        if url == url_22:
            return FakeResponse(status_code=200, content=b"%PDF-22", url=url)
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(builder, "_make_session", lambda proxy: FakeSession(rsms_handler))
    monkeypatch.setattr(
        builder,
        "fetch_rsms_bulletin_catalog",
        lambda session, since, timeout=30.0: [
            {"date": "2026-01-01", "url": url_01, "source": "rsms_bulletin"},
            {"date": "2026-01-08", "url": url_08, "source": "rsms_bulletin"},
            {"date": "2026-01-15", "url": url_15, "source": "rsms_bulletin"},
            {"date": "2026-01-22", "url": url_22, "source": "rsms_bulletin"},
        ],
    )
    monkeypatch.setattr(builder, "fetch_cwc_legacy_catalog", lambda *a, **kw: [])

    def fake_parse(pdf_bytes: bytes, report_date: str | None = None) -> list[dict[str, Any]]:
        if pdf_bytes == b"%PDF-08":
            return [
                _sample_record(date_iso="2026-01-08", rsms_name="ALIYAR", storage_bcm=0.061),
                _sample_record(
                    date_iso="2026-01-08",
                    rsms_name="NEW DAM",
                    state="Karnataka",
                    storage_bcm=0.9,
                ),
            ]
        if pdf_bytes == b"%PDF-22":
            return [
                _sample_record(date_iso="2026-01-22", rsms_name="ALIYAR", storage_bcm=0.055),
                _sample_record(
                    date_iso="2026-01-22",
                    rsms_name="NEW DAM",
                    state="Karnataka",
                    storage_bcm=0.95,
                ),
            ]
        return []

    monkeypatch.setattr(builder, "parse_rsms_bulletin_pdf", fake_parse)

    summary = builder.run_fetch_live(
        crosswalk_path=crosswalk_path,
        output_path=out_path,
        since="2026-01-01",
        proxy=None,
        log_path=log_path,
        refetch_since="2026-01-08",
    )

    assert requested_urls == [url_08, url_15, url_22]
    assert summary["skipped_existing_dates_count"] == 1
    assert summary["refetched_dates_count"] == 1
    assert summary["fetched_dates_count"] == 2
    assert summary["failed_dates_count"] == 1
    assert summary["failed_dates"] == ["2026-01-15"]
    assert summary["unmatched_by_date"] == {}

    df = pd.read_parquet(out_path)
    df["date_str"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    assert sorted(df["date_str"].unique().tolist()) == [
        "2026-01-01",
        "2026-01-08",
        "2026-01-15",
        "2026-01-22",
    ]
    row_08_new = df[(df["date_str"] == "2026-01-08") & (df["reservoir_id"] == "D09999")]
    assert len(row_08_new) == 1
    assert float(row_08_new.iloc[0]["storage_bcm"]) == pytest.approx(0.9)
    row_15_preserved = df[(df["date_str"] == "2026-01-15") & (df["reservoir_id"] == "D00390")]
    assert len(row_15_preserved) == 1
    assert float(row_15_preserved.iloc[0]["storage_bcm"]) == pytest.approx(0.052)
    assert len(df) == 6

    _, log_rows = _read_log_csv(log_path)
    by_date = {row["bulletin_date"]: row for row in log_rows}
    assert by_date["2026-01-08"]["status"] == "ok"
    assert by_date["2026-01-08"]["rows"] == "2"
    assert by_date["2026-01-08"]["unmatched"] == ""
    assert by_date["2026-01-15"]["status"] == "failed"


def test_load_legacy_bulletin_log_without_unmatched_column(tmp_path: Path) -> None:
    log_path = tmp_path / "legacy_bulletin_log.csv"
    legacy_header = [
        "bulletin_date",
        "source",
        "status",
        "rows",
        "http_status",
        "url",
        "error",
        "checked_at",
    ]
    with log_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=legacy_header)
        writer.writeheader()
        writer.writerow(
            {
                "bulletin_date": "2026-01-01",
                "source": "rsms_bulletin",
                "status": "ok",
                "rows": "161",
                "http_status": "200",
                "url": "https://rsms.cwc.gov.in/admin/storage/bulletins/01_01_2026.pdf",
                "error": "",
                "checked_at": "2026-01-02T00:00:00Z",
            }
        )

    loaded = builder._load_bulletin_log(log_path)
    entry = loaded[("2026-01-01", "rsms_bulletin")]
    assert entry["rows"] == 161
    assert entry["unmatched"] == ""
    assert entry["status"] == "ok"

    builder._write_bulletin_log(log_path, loaded)
    fieldnames, rows = _read_log_csv(log_path)
    assert fieldnames == list(builder.BULLETIN_LOG_COLUMNS)
    assert len(rows) == 1
    assert rows[0]["bulletin_date"] == "2026-01-01"
    assert rows[0]["unmatched"] == ""


def test_parse_legacy_cwc_pages_uses_bulletin_week_ending_date() -> None:
    landscape_pages = [
        {
            "page": 1,
            "lines": [
                {
                    "y": 550.0,
                    "cells": [(100.0, "WEEKLY REPORT OF 155 IMPORTANT RESERVOIRS OF INDIA")],
                    "text": "WEEKLY REPORT OF 155 IMPORTANT RESERVOIRS OF INDIA",
                },
                {
                    "y": 530.0,
                    "cells": [(100.0, "WEEK ENDING 13.06.2024")],
                    "text": "WEEK ENDING 13.06.2024",
                },
                {
                    "y": 480.0,
                    "cells": [
                        (30.0, "1"),
                        (120.0, "ALIYAR"),
                        (210.0, "TN"),
                        (290.0, "320.04"),
                        (320.0, "0.095"),
                        (360.0, "11.06.2024"),
                        (410.0, "310.5"),
                        (440.0, "0.050"),
                        (470.0, "52.63"),
                    ],
                    "text": "1 | ALIYAR | TN | 320.04 | 0.095 | 11.06.2024 | 310.5 | 0.050 | 52.63",
                },
                {
                    "y": 460.0,
                    "cells": [
                        (30.0, "2"),
                        (120.0, "TEHRI"),
                        (210.0, "UK"),
                        (290.0, "830.0"),
                        (320.0, "2.615"),
                        (360.0, "13.06.2024"),
                        (410.0, "790.0"),
                        (440.0, "1.100"),
                        (470.0, "42.07"),
                    ],
                    "text": "2 | TEHRI | UK | 830.0 | 2.615 | 13.06.2024 | 790.0 | 1.100 | 42.07",
                },
            ],
        }
    ]
    parsed_from_header = builder._parse_legacy_landscape_pages(
        landscape_pages,
        report_date=None,
    )
    assert len(parsed_from_header) == 2
    assert {rec["date"] for rec in parsed_from_header} == {"2024-06-13"}

    parsed_from_arg = builder._parse_legacy_landscape_pages(
        landscape_pages,
        report_date="2024-06-14",
    )
    assert {rec["date"] for rec in parsed_from_arg} == {"2024-06-14"}

    mpdf_pages = [
        {
            "page": 1,
            "lines": [
                {
                    "y": 750.0,
                    "cells": [(50.0, "WEEKLY REPORT OF IMPORTANT RESERVOIRS OF INDIA")],
                    "text": "WEEKLY REPORT OF IMPORTANT RESERVOIRS OF INDIA",
                },
                {
                    "y": 730.0,
                    "cells": [(50.0, "AS ON 20.03.2025")],
                    "text": "AS ON 20.03.2025",
                },
                {
                    "y": 700.0,
                    "cells": [
                        (10.0, "1"),
                        (40.0, "ALIYAR"),
                        (90.0, "TN"),
                        (130.0, "0"),
                        (150.0, "0"),
                        (170.0, "320.04"),
                        (190.0, "0.095"),
                        (220.0, "19.03.2025"),
                        (260.0, "310.5"),
                        (290.0, "0.050"),
                        (320.0, "52.63"),
                    ],
                    "text": "1 | ALIYAR | TN | 0 | 0 | 320.04 | 0.095 | 19.03.2025 | 310.5 | 0.050 | 52.63",
                },
            ],
        }
    ]
    cwc_mpdf = builder._parse_mpdf_weekly_pages(
        mpdf_pages,
        report_date="2025-03-20",
        source_label="cwc_bulletin",
    )
    assert len(cwc_mpdf) == 1
    assert cwc_mpdf[0]["date"] == "2025-03-20"


def test_harmonize_legacy_bulletin_dates_and_cli(tmp_path: Path) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    raw_parquet = tmp_path / "raw_fragmented.parquet"
    fixed_parquet = tmp_path / "fixed.parquet"

    records = [
        _sample_record(
            date_iso="2024-06-05",
            rsms_name="ALIYAR",
            source="cwc_bulletin",
        ),
        _sample_record(
            date_iso="2024-06-06",
            rsms_name="TEHRI",
            state="Uttarakhand",
            storage_bcm=1.2,
            source="cwc_bulletin",
        ),
        _sample_record(
            date_iso="2025-04-03",
            rsms_name="ALIYAR",
            source="rsms_bulletin",
        ),
    ]
    harmonized = builder.harmonize_legacy_bulletin_dates(
        records,
        min_major_dams=1,
        max_snap_days=7,
    )
    assert len(harmonized) == 3

    major_plus_minor = [
        {
            "reservoir_id": f"D{i:05d}",
            "date": "2024-06-06",
            "source": "cwc_bulletin",
        }
        for i in range(1, 95)
    ] + [
        {
            "reservoir_id": "D00999",
            "date": "2024-06-05",
            "source": "cwc_bulletin",
        },
        {
            "reservoir_id": "D00999",
            "date": "2025-04-03",
            "source": "rsms_bulletin",
        },
    ]
    snapped = builder.harmonize_legacy_bulletin_dates(major_plus_minor)
    cwc_dates = {
        rec["date"] for rec in snapped if rec["source"] == "cwc_bulletin"
    }
    rsms_dates = {
        rec["date"] for rec in snapped if rec["source"] == "rsms_bulletin"
    }
    assert cwc_dates == {"2024-06-06"}
    assert rsms_dates == {"2025-04-03"}

    builder.build_parquet_from_records(
        records,
        crosswalk_path=crosswalk_path,
        output_path=raw_parquet,
    )
    rc = builder.main(
        [
            "--harmonize-existing",
            str(raw_parquet),
            "--crosswalk",
            str(crosswalk_path),
            "--out",
            str(fixed_parquet),
        ]
    )
    assert rc == 0
    assert fixed_parquet.is_file()
    out_df = pd.read_parquet(fixed_parquet)
    assert len(out_df) == 3


def test_run_fetch_live_relay_happy_path_and_unmatched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    log_path = tmp_path / "bulletin_log.csv"
    relay_base = "https://wrislib-cwc-relay.vercel.app"
    token = "test-relay-secret-token"

    builder.build_parquet_from_records(
        [_sample_record(date_iso="2026-01-01", rsms_name="ALIYAR")],
        crosswalk_path=crosswalk_path,
        output_path=out_path,
    )

    url_01 = "https://rsms.cwc.gov.in/admin/storage/bulletins/01_01_2026.pdf"
    url_08 = "https://rsms.cwc.gov.in/admin/storage/bulletins/08_01_2026.pdf"
    url_15 = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"

    def relay_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        assert kwargs.get("headers") == {"Authorization": f"Bearer {token}"}
        if url == f"{relay_base}/catalog":
            assert kwargs.get("params") == {"since": "2026-01-01"}
            return FakeResponse(
                status_code=200,
                url=url,
                json_data={
                    "ok": True,
                    "region": "bom1",
                    "since": "2026-01-01",
                    "entries": [
                        {"date": "2026-01-01", "url": url_01, "source": "rsms_bulletin"},
                        {"date": "2026-01-08", "url": url_08, "source": "rsms_bulletin"},
                        {"date": "2026-01-15", "url": url_15, "source": "rsms_bulletin"},
                    ],
                },
            )
        if url == f"{relay_base}/parse":
            params = kwargs.get("params") or {}
            if params["url"] == url_08:
                assert params == {
                    "url": url_08,
                    "date": "2026-01-08",
                    "source": "rsms_bulletin",
                }
                return FakeResponse(
                    status_code=200,
                    url=url,
                    json_data={
                        "ok": True,
                        "region": "bom1",
                        "http_status": 200,
                        "bytes": 123456,
                        "rows": [
                            _sample_record(date_iso="2026-01-08", rsms_name="ALIYAR"),
                            _sample_record(
                                date_iso="2026-01-08",
                                rsms_name="TEHRI",
                                state="Uttarakhand",
                                storage_bcm=1.6,
                            ),
                        ],
                    },
                )
            if params["url"] == url_15:
                assert params == {
                    "url": url_15,
                    "date": "2026-01-15",
                    "source": "rsms_bulletin",
                }
                return FakeResponse(
                    status_code=200,
                    url=url,
                    json_data={
                        "ok": True,
                        "region": "bom1",
                        "http_status": 200,
                        "bytes": 98765,
                        "rows": [
                            _sample_record(date_iso="2026-01-15", rsms_name="ALIYAR"),
                            _sample_record(date_iso="2026-01-15", rsms_name="UNKNOWN DAM"),
                        ],
                    },
                )
            raise AssertionError(f"Unexpected parse URL {params}")
        raise AssertionError(f"Unexpected relay URL {url}")

    created_sessions: list[FakeSession] = []

    def make_fake_session(proxy: str | None) -> FakeSession:
        assert proxy is None
        sess = FakeSession(relay_handler)
        created_sessions.append(sess)
        return sess

    monkeypatch.setattr(builder, "_make_session", make_fake_session)

    summary = builder.run_fetch_live(
        crosswalk_path=crosswalk_path,
        output_path=out_path,
        since="2026-01-01",
        proxy=None,
        log_path=log_path,
        relay_url=f"{relay_base}/",
        relay_token=token,
    )

    assert len(created_sessions) == 1
    assert [call[0] for call in created_sessions[0].calls] == [
        f"{relay_base}/catalog",
        f"{relay_base}/parse",
        f"{relay_base}/parse",
    ]
    assert summary["rows"] == 4
    assert summary["unique_dates"] == ["2026-01-01", "2026-01-08", "2026-01-15"]
    assert summary["skipped_existing_dates_count"] == 1
    assert summary["fetched_dates_count"] == 2
    assert summary["failed_dates_count"] == 0
    assert summary["failed_dates"] == []
    assert summary["unmatched_by_date"] == {"2026-01-15": ["UNKNOWN DAM"]}

    df = pd.read_parquet(out_path)
    assert len(df) == 4
    assert sorted(df["reservoir_id"].unique().tolist()) == ["D00390", "D01001"]

    fieldnames, log_rows = _read_log_csv(log_path)
    assert fieldnames == list(builder.BULLETIN_LOG_COLUMNS)
    by_date = {row["bulletin_date"]: row for row in log_rows}
    assert by_date["2026-01-01"]["status"] == "ok"
    assert by_date["2026-01-01"]["url"] == url_01
    assert by_date["2026-01-08"]["status"] == "ok"
    assert by_date["2026-01-08"]["rows"] == "2"
    assert by_date["2026-01-08"]["http_status"] == "200"
    assert by_date["2026-01-15"]["status"] == "ok"
    assert by_date["2026-01-15"]["rows"] == "2"
    assert by_date["2026-01-15"]["unmatched"] == "UNKNOWN DAM"


def test_run_fetch_live_relay_handles_bulletin_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    log_path = tmp_path / "bulletin_log.csv"
    relay_base = "https://wrislib-cwc-relay.vercel.app"
    token = "test-relay-secret-token"

    url_500 = "https://rsms.cwc.gov.in/admin/storage/bulletins/08_01_2026.pdf"
    url_404 = "https://rsms.cwc.gov.in/admin/storage/bulletins/15_01_2026.pdf"
    url_timeout = "https://rsms.cwc.gov.in/admin/storage/bulletins/22_01_2026.pdf"
    url_ok = "https://rsms.cwc.gov.in/admin/storage/bulletins/29_01_2026.pdf"

    def relay_handler(url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if url == f"{relay_base}/catalog":
            return FakeResponse(
                status_code=200,
                url=url,
                json_data={
                    "ok": True,
                    "region": "bom1",
                    "since": "2026-01-01",
                    "entries": [
                        {"date": "2026-01-08", "url": url_500, "source": "rsms_bulletin"},
                        {"date": "2026-01-15", "url": url_404, "source": "rsms_bulletin"},
                        {"date": "2026-01-22", "url": url_timeout, "source": "rsms_bulletin"},
                        {"date": "2026-01-29", "url": url_ok, "source": "rsms_bulletin"},
                    ],
                },
            )
        if url == f"{relay_base}/parse":
            target = (kwargs.get("params") or {}).get("url")
            if target == url_500:
                return FakeResponse(
                    status_code=502,
                    url=url,
                    json_data={
                        "ok": False,
                        "region": "bom1",
                        "http_status": 500,
                        "error": "HTTP 500",
                    },
                )
            if target == url_404:
                return FakeResponse(
                    status_code=502,
                    url=url,
                    json_data={
                        "ok": False,
                        "region": "bom1",
                        "http_status": 404,
                        "error": "HTTP 404",
                    },
                )
            if target == url_timeout:
                raise requests.ReadTimeout("relay timed out")
            if target == url_ok:
                return FakeResponse(
                    status_code=200,
                    url=url,
                    json_data={
                        "ok": True,
                        "region": "bom1",
                        "http_status": 200,
                        "bytes": 42000,
                        "rows": [_sample_record(date_iso="2026-01-29", rsms_name="ALIYAR")],
                    },
                )
        raise AssertionError(f"Unexpected call {url} {kwargs}")

    monkeypatch.setattr(builder, "_make_session", lambda proxy: FakeSession(relay_handler))
    monkeypatch.setattr(
        builder,
        "_fetch_wayback_pdf_bytes",
        lambda url, timeout=30.0: (None, None, None),
    )

    summary = builder.run_fetch_live(
        crosswalk_path=crosswalk_path,
        output_path=out_path,
        since="2026-01-01",
        proxy=None,
        log_path=log_path,
        relay_url=relay_base,
        relay_token=token,
    )

    assert summary["rows"] == 1
    assert summary["unique_dates"] == ["2026-01-29"]
    assert summary["failed_dates_count"] == 3
    assert summary["failed_dates"] == ["2026-01-08", "2026-01-15", "2026-01-22"]

    _, log_rows = _read_log_csv(log_path)
    by_date = {row["bulletin_date"]: row for row in log_rows}
    assert by_date["2026-01-08"]["status"] == "failed"
    assert by_date["2026-01-08"]["http_status"] == "500"
    assert by_date["2026-01-08"]["error"] == "HTTP 500"
    assert by_date["2026-01-15"]["status"] == "failed"
    assert by_date["2026-01-15"]["http_status"] == "404"
    assert "404" in by_date["2026-01-15"]["error"]
    assert by_date["2026-01-22"]["status"] == "failed"
    assert "relay timed out" in by_date["2026-01-22"]["error"]
    assert by_date["2026-01-29"]["status"] == "ok"
    assert by_date["2026-01-29"]["rows"] == "1"


def test_run_fetch_live_relay_auth_and_geoblock_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crosswalk_path = _write_crosswalk(tmp_path / "crosswalk.json")
    out_path = tmp_path / "bulletins.parquet"
    relay_base = "https://wrislib-cwc-relay.vercel.app"

    monkeypatch.delenv("CWC_RELAY_URL", raising=False)
    monkeypatch.delenv("CWC_RELAY_TOKEN", raising=False)

    with pytest.raises(ValueError, match="CWC_RELAY_TOKEN"):
        builder.main(
            [
                "--fetch-live",
                "--crosswalk",
                str(crosswalk_path),
                "--out",
                str(out_path),
                "--relay-url",
                relay_base,
            ]
        )

    with pytest.raises(ValueError, match="Cannot combine --relay-url with --proxy"):
        builder.run_fetch_live(
            crosswalk_path=crosswalk_path,
            output_path=out_path,
            since="2026-01-01",
            proxy="socks5://127.0.0.1:1080",
            relay_url=relay_base,
            relay_token="some-token",
        )

    monkeypatch.setattr(
        builder,
        "_make_session",
        lambda proxy: FakeSession(
            lambda url, kwargs: FakeResponse(
                status_code=401,
                url=url,
                json_data={"ok": False, "error": "Unauthorized"},
            )
        ),
    )
    with pytest.raises(RuntimeError, match="HTTP 401"):
        builder.run_fetch_live(
            crosswalk_path=crosswalk_path,
            output_path=out_path,
            since="2026-01-01",
            proxy=None,
            relay_url=relay_base,
            relay_token="bad-token",
        )

    monkeypatch.setattr(
        builder,
        "_make_session",
        lambda proxy: FakeSession(
            lambda url, kwargs: FakeResponse(
                status_code=502,
                url=url,
                json_data={
                    "ok": False,
                    "http_status": 401,
                    "error": "HTTP 401 geo-block from https://rsms.cwc.gov.in/admin/get-secret-keys",
                },
            )
        ),
    )
    with pytest.raises(builder.GeoBlockError):
        builder.run_fetch_live(
            crosswalk_path=crosswalk_path,
            output_path=out_path,
            since="2026-01-01",
            proxy=None,
            relay_url=relay_base,
            relay_token="good-token",
        )
