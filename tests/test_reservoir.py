from __future__ import annotations

import json
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import requests

import wrislib
from wrislib.config import (
    DEFAULT_DATA_RELEASE_BASE_URL,
    WrisConfig,
    resolve_bulletin_url,
    resolve_catalog_url,
)
from wrislib.core.client import RETRY_DELAYS, WrisClient
from wrislib.core.datasets import DATASETS, get_dataset
from wrislib.exceptions import (
    AmbiguousLocationError,
    ApiError,
    DataNotAvailableError,
    LocationNotFoundError,
)
from wrislib.reservoir.adapter import RESERVOIR_COLUMNS, ReservoirAdapter
from wrislib.reservoir.bulletins import DEFAULT_BULLETIN_URL, BulletinStore
from wrislib.reservoir.engine import fetch_reservoir
from wrislib.reservoir.operations import FFS_CATALOG_COLUMNS
from wrislib.reservoir.registry import RESERVOIR_CATALOG_COLUMNS, get_reservoir_registry

SAMPLE_BULLETIN_PATH: Path = (
    Path(__file__).resolve().parent / "fixtures" / "cwc_weekly_sample.parquet"
)


def _make_http_response(
    status_code: int = 200,
    json_data: Any = None,
    text: str | None = None,
    content: bytes | None = None,
    headers: dict[str, str] | None = None,
    reason: str = "OK",
) -> requests.Response:
    response = requests.Response()
    response.status_code = status_code
    response.reason = reason
    if headers:
        response.headers.update(headers)
    if content is not None:
        response._content = content
    elif json_data is not None:
        response._content = json.dumps(json_data).encode("utf-8")
        response.headers.setdefault("Content-Type", "application/json")
    elif text is not None:
        response._content = text.encode("utf-8")
    else:
        response._content = b""
    return response


class FakeReservoirClient:
    def __init__(self, handler: Any = None) -> None:
        self.raw_calls: list[tuple[str, dict[str, Any] | None, tuple[str, ...]]] = []
        self._handler = handler

    def post_raw_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        empty_on_500_markers: tuple[str, ...] = (),
    ) -> Any:
        self.raw_calls.append((path, json_body, empty_on_500_markers))
        if self._handler is None:
            return []
        return self._handler(path, json_body, empty_on_500_markers)

    def close(self) -> None:
        return None


def _wris_reservoir_row(
    *,
    reservoir_name: str,
    date_str: str,
    level: Any = 800.0,
    storage: Any = 1.5,
    agency: str = "CWC",
    state: str = "Uttarakhand",
    district: str = "Tehri Garhwal",
    basin: str = "Ganga Basin",
    sub_basin: str | None = "Above Ramganga Confluence",
    frl: Any = 830.0,
    live_cap: Any = 2.615,
    latitude: Any = 30.3778,
    longitude: Any = 78.4806,
) -> dict[str, Any]:
    return {
        "Reservoir Name": reservoir_name,
        "Agency Name": agency,
        "Parent": state,
        "Child": district,
        "basinName": basin,
        "subBasinName": sub_basin,
        "Date": date_str,
        "FRL": frl,
        "Live Cap FRL": live_cap,
        "Level": level,
        "Current Live Storage": storage,
        "latitude": latitude,
        "longitude": longitude,
    }


def _date_filtered_wris_handler(rows: list[dict[str, Any]]) -> Any:
    def _handle(
        path: str,
        json_body: dict[str, Any] | None,
        empty_on_500_markers: tuple[str, ...],
    ) -> list[dict[str, Any]]:
        assert path == "/resdnlddata"
        stn = (json_body or {}).get("stnVal", {})
        start_str = stn.get("Startdate")
        end_str = stn.get("Enddate")
        if not start_str or not end_str:
            return list(rows)
        return [
            row
            for row in rows
            if start_str <= str(row["Date"]) <= end_str
        ]

    return _handle


def test_registry_loads_178_dams_bisalpur_and_curve_step_dams() -> None:
    registry = get_reservoir_registry()
    records = registry.list_reservoirs()
    assert len(records) == 178

    bisalpur = registry.resolve_reservoir("Bisalpur")
    assert bisalpur.reservoir_id == "D00087"
    assert bisalpur.frl_m == pytest.approx(315.5)

    for rid in ("D05864", "D02984", "D02925"):
        rec = registry.get_by_id(rid)
        assert rec is not None
        assert rec.dsl_m is None

    step_records = [rec for rec in records if rec.storage_curve_step]
    assert len(step_records) == 14
    assert {rec.reservoir_id for rec in step_records} == {
        "D04426",
        "D02987",
        "D03140",
        "D05454",
        "D00613",
        "D00436",
        "D00012",
        "D01415",
        "D00009",
        "D02564",
        "D00812",
        "D00750",
        "D00647",
        "D00747",
    }
    assert {rec.name for rec in step_records} == {
        "Bhadra",
        "Chaskaman",
        "Ghataprabha",
        "Malaprabha",
        "Shetrunji",
        "Jirgo",
        "Kangsabati",
        "Tenughat",
        "Mayurakshi",
        "Omkareshwar",
        "Panchet Hill",
        "Somasila",
        "Kaddam",
        "Singur",
    }

    catalog = wrislib.reservoirs()
    assert len(catalog) == 178
    assert list(catalog.columns) == RESERVOIR_CATALOG_COLUMNS
    bisalpur_row = catalog.loc[catalog["reservoir_id"] == "D00087"]
    assert len(bisalpur_row) == 1
    assert bisalpur_row["frl_m"].iloc[0] == pytest.approx(315.5)


@pytest.mark.parametrize(
    ("query", "expected_id", "expected_name"),
    [
        ("Tehri", "D00742", "Tehri"),
        ("Bhakra", "D00993", "Gobind Sagar"),
        ("KRS", "D05445", "Krishnaraja Sagara"),
        ("Koyna", "D05104", "Koyana"),
        ("D00742", "D00742", "Tehri"),
        ("d00742", "D00742", "Tehri"),
        ("Tehri Reservoir", "D00742", "Tehri"),
        ("Gobind Sagar-Bhakra Reservoir", "D00993", "Gobind Sagar"),
    ],
)
def test_registry_resolves_friendly_names_nrld_id_and_wris_names(
    query: str,
    expected_id: str,
    expected_name: str,
) -> None:
    registry = get_reservoir_registry()
    resolved = registry.resolve_reservoir(query)
    assert resolved.reservoir_id == expected_id
    assert resolved.name == expected_name


def test_registry_resolves_by_wris_name_directly() -> None:
    registry = get_reservoir_registry()
    tehri = registry.resolve_by_wris_name("Tehri Reservoir")
    hidkal = registry.resolve_by_wris_name("GhatPrabha\\Hidkal Reservoir")
    koyna = registry.resolve_by_wris_name("Koyana/Shivaji Sagar")

    assert tehri is not None and tehri.reservoir_id == "D00742"
    assert hidkal is not None and hidkal.reservoir_id == "D03140"
    assert koyna is not None and koyna.reservoir_id == "D05104"


def test_registry_basin_normalization_and_aliases() -> None:
    registry = get_reservoir_registry()
    assert registry.resolve_basin("Godavari Basin") == "Godavari"
    assert registry.resolve_basin("Godavari") == "Godavari"
    assert registry.resolve_basin("Brahamaputra") == "Brahmaputra"
    assert registry.resolve_basin("Brahamaputra Basin") == "Brahmaputra"
    assert registry.resolve_basin("Kaveri") == "Cauvery"
    assert registry.resolve_basin("Subernarekha") == "Subarnarekha"

    godavari_with_suffix = wrislib.reservoirs(basin="Godavari Basin")
    godavari_plain = wrislib.reservoirs(basin="Godavari")
    assert len(godavari_with_suffix) == 25
    assert list(godavari_with_suffix["reservoir_id"]) == list(godavari_plain["reservoir_id"])

    brahmaputra_df = wrislib.reservoirs(basin="Brahamaputra")
    assert len(brahmaputra_df) == 4
    assert (brahmaputra_df["basin"] == "Brahmaputra").all()


def test_registry_ambiguity_and_not_found_with_fuzzy_suggestions() -> None:
    registry = get_reservoir_registry()

    with pytest.raises(AmbiguousLocationError, match="ambiguous"):
        registry.resolve_reservoir("Sagar")

    with pytest.raises(LocationNotFoundError, match=r"Did you mean:.*Tehri"):
        registry.resolve_reservoir("Tehrii")

    with pytest.raises(LocationNotFoundError, match=r"Did you mean:.*Godavari"):
        registry.resolve_basin("Godavri")


def test_reservoirs_and_stations_spatial_filtering_offline() -> None:
    near_df = wrislib.reservoirs(near=(12.42, 76.57, 150))
    assert len(near_df) == 6
    assert "distance_km" in near_df.columns
    assert near_df["distance_km"].is_monotonic_increasing
    assert (near_df["distance_km"] <= 150.0).all()
    assert near_df["reservoir_name"].iloc[0] == "Krishnaraja Sagara"

    bbox_df = wrislib.reservoirs(bbox=(75.0, 11.5, 78.0, 14.0))
    assert len(bbox_df) == 9
    assert bbox_df["longitude"].between(75.0, 78.0).all()
    assert bbox_df["latitude"].between(11.5, 14.0).all()
    assert "Krishnaraja Sagara" in set(bbox_df["reservoir_name"])

    stations_all = wrislib.stations("reservoir")
    assert len(stations_all) == 178

    stations_near = wrislib.stations("reservoir", near=(12.42, 76.57, 150))
    assert list(stations_near["reservoir_id"]) == list(near_df["reservoir_id"])

    stations_bbox = wrislib.stations("reservoir", bbox=(75.0, 11.5, 78.0, 14.0))
    assert list(stations_bbox["reservoir_id"]) == list(bbox_df["reservoir_id"])

    stations_multi = wrislib.stations(
        "reservoir",
        state="Karnataka",
        district=["Chikkamagaluru", "Hassan"],
    )
    assert not stations_multi.empty
    assert (stations_multi["state"] == "Karnataka").all()
    assert stations_multi["reservoir_id"].is_unique


def test_adapter_normalizes_resdnlddata_preserves_null_as_nan_and_computes_pct() -> None:
    adapter = ReservoirAdapter()
    records = [
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-08",
            level=800.0,
            storage=1.3075,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="19.02.2024",
            level=None,
            storage=None,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-20",
            level="-",
            storage="N/A",
        ),
    ]

    df = adapter.normalize_wris_records(records)
    assert list(df.columns) == RESERVOIR_COLUMNS
    assert len(df) == 3

    row_ok = df.iloc[0]
    assert row_ok["reservoir_id"] == "D00742"
    assert row_ok["reservoir_name"] == "Tehri"
    assert row_ok["date"] == pd.Timestamp("2024-02-08")
    assert row_ok["level_m"] == pytest.approx(800.0)
    assert row_ok["storage_bcm"] == pytest.approx(1.3075)
    assert row_ok["storage_pct"] == pytest.approx(50.0)
    assert row_ok["source"] == "wris"
    assert row_ok["cadence"] == "daily"
    assert row_ok["qc_flag"] is None

    for idx, expected_date in ((1, "2024-02-19"), (2, "2024-02-20")):
        row_null = df.iloc[idx]
        assert row_null["date"] == pd.Timestamp(expected_date)
        assert np.isnan(row_null["level_m"])
        assert np.isnan(row_null["storage_bcm"])
        assert np.isnan(row_null["storage_pct"])
        assert row_null["qc_flag"] == "MISSING_VALUE"


def test_adapter_handles_non_cwc_agencies_apwrims_and_gujarat() -> None:
    adapter = ReservoirAdapter()
    records = [
        _wris_reservoir_row(
            reservoir_name="Srisailam Project",
            date_str="2026-12-01",
            level=265.0,
            storage=3.055,
            agency="APWRIMS",
            state="Andhra Pradesh",
            district="Kurnool",
            basin="Krishna Basin",
            sub_basin="Lower Krishna",
            frl=269.75,
            live_cap=6.11,
            latitude=16.0869,
            longitude=78.8967,
        ),
        _wris_reservoir_row(
            reservoir_name="Aji-1 Dam",
            date_str="2026-12-02",
            level=135.0,
            storage=0.25,
            agency="Gujarat",
            state="Gujrat",
            district="Rajkot",
            basin="Brahamaputra Basin",
            sub_basin=None,
            frl=140.0,
            live_cap=0.5,
            latitude=22.25,
            longitude=70.85,
        ),
    ]

    df = adapter.normalize_wris_records(records, agency="APWRIMS")
    assert len(df) == 2

    ap = df.loc[df["agency"] == "APWRIMS"].iloc[0]
    assert pd.isna(ap["reservoir_id"])
    assert ap["reservoir_name"] == "Srisailam Project"
    assert ap["state"] == "Andhra Pradesh"
    assert ap["basin"] == "Krishna"
    assert ap["storage_pct"] == pytest.approx(50.0)
    assert ap["source"] == "wris"
    assert ap["cadence"] == "daily"
    assert ap["qc_flag"] is None

    gj = df.loc[df["agency"] == "Gujarat"].iloc[0]
    assert pd.isna(gj["reservoir_id"])
    assert gj["reservoir_name"] == "Aji-1 Dam"
    assert gj["state"] == "Gujarat"
    assert gj["basin"] == "Brahmaputra"
    assert gj["storage_pct"] == pytest.approx(50.0)
    assert gj["qc_flag"] is None


def test_adapter_qc_flags_all_standard_categories() -> None:
    adapter = ReservoirAdapter()
    records = [
        _wris_reservoir_row(
            reservoir_name="Gobind Sagar-Bhakra Reservoir",
            date_str="2024-03-01",
            level=490.0,
            storage=4.0,
            state="Himachal Pradesh",
        ),
        _wris_reservoir_row(
            reservoir_name="Gobind Sagar-Bhakra Reservoir",
            date_str="2024-03-02",
            level=None,
            storage=None,
            state="Himachal Pradesh",
        ),
        _wris_reservoir_row(
            reservoir_name="Gobind Sagar-Bhakra Reservoir",
            date_str="2024-03-03",
            level=460.0,
            storage=-0.12,
            state="Himachal Pradesh",
        ),
        _wris_reservoir_row(
            reservoir_name="Gobind Sagar-Bhakra Reservoir",
            date_str="2024-03-04",
            level=510.0,
            storage=6.8,
            state="Himachal Pradesh",
        ),
        _wris_reservoir_row(
            reservoir_name="Gobind Sagar-Bhakra Reservoir",
            date_str="2024-03-05",
            level=513.0,
            storage=6.0,
            state="Himachal Pradesh",
        ),
        _wris_reservoir_row(
            reservoir_name="Gobind Sagar-Bhakra Reservoir",
            date_str="2024-03-06",
            level=443.0,
            storage=0.1,
            state="Himachal Pradesh",
        ),
    ]

    df = adapter.normalize_wris_records(records)
    flags_by_date = dict(zip(df["date"].dt.strftime("%Y-%m-%d"), df["qc_flag"]))

    assert flags_by_date == {
        "2024-03-01": None,
        "2024-03-02": "MISSING_VALUE",
        "2024-03-03": "NEGATIVE_STORAGE",
        "2024-03-04": "EXCEEDS_CAPACITY",
        "2024-03-05": "EXCEEDS_FRL",
        "2024-03-06": "BELOW_DSL",
    }


def test_adapter_qc_flag_storage_curve_step_on_bhadra_and_chaskaman() -> None:
    adapter = ReservoirAdapter()
    records = [
        _wris_reservoir_row(
            reservoir_name="Bhadra Reservoir",
            date_str="2025-04-30",
            level=645.0,
            storage=0.9,
            state="Karnataka",
        ),
        _wris_reservoir_row(
            reservoir_name="Bhadra Reservoir",
            date_str="2025-05-01",
            level=645.0,
            storage=0.9,
            state="Karnataka",
        ),
        _wris_reservoir_row(
            reservoir_name="CHASKAMAN",
            date_str="2025-04-30",
            level=640.0,
            storage=0.1,
            state="Maharashtra",
        ),
        _wris_reservoir_row(
            reservoir_name="CHASKAMAN",
            date_str="2025-07-10",
            level=647.0,
            storage=0.14,
            state="Maharashtra",
        ),
        _wris_reservoir_row(
            reservoir_name="CHASKAMAN",
            date_str="2025-07-11",
            level=620.0,
            storage=-0.05,
            state="Maharashtra",
        ),
    ]

    df = adapter.normalize_wris_records(records)
    by_key = {
        (row["reservoir_name"], row["date"].strftime("%Y-%m-%d")): row["qc_flag"]
        for _, row in df.iterrows()
    }
    assert by_key[("Bhadra", "2025-04-30")] is None
    assert by_key[("Bhadra", "2025-05-01")] == "STORAGE_CURVE_STEP"
    assert by_key[("Chaskaman", "2025-04-30")] is None
    assert by_key[("Chaskaman", "2025-07-10")] == "STORAGE_CURVE_STEP"
    assert by_key[("Chaskaman", "2025-07-11")] == "NEGATIVE_STORAGE,BELOW_DSL,STORAGE_CURVE_STEP"

    sample_raw = pd.read_parquet(SAMPLE_BULLETIN_PATH)
    sample_norm = adapter.normalize_bulletin_frame(sample_raw)
    bhadra_flags = sample_norm.loc[sample_norm["reservoir_id"] == "D04426", "qc_flag"]
    chaskaman_flags = sample_norm.loc[sample_norm["reservoir_id"] == "D02987", "qc_flag"]
    tehri_flags = sample_norm.loc[sample_norm["reservoir_id"] == "D00742", "qc_flag"]

    assert not bhadra_flags.empty
    assert bhadra_flags.str.contains("STORAGE_CURVE_STEP").all()
    assert not chaskaman_flags.empty
    assert chaskaman_flags.str.contains("STORAGE_CURVE_STEP").all()
    assert tehri_flags.isna().all()


def test_adapter_qc_flag_implausible_level_for_dsl_none_dams() -> None:
    adapter = ReservoirAdapter()
    records = [
        _wris_reservoir_row(
            reservoir_name="Rihand",
            date_str="2024-03-01",
            level=250.0,
            storage=2.0,
            state="Uttar Pradesh",
        ),
        _wris_reservoir_row(
            reservoir_name="Rihand",
            date_str="2024-03-02",
            level=76.0,
            storage=2.0,
            state="Uttar Pradesh",
        ),
        _wris_reservoir_row(
            reservoir_name="Rihand",
            date_str="2024-03-03",
            level=0.0,
            storage=0.1,
            state="Uttar Pradesh",
        ),
        _wris_reservoir_row(
            reservoir_name="Idukki",
            date_str="2024-03-04",
            level=103.2,
            storage=0.5,
            state="Kerala",
        ),
        _wris_reservoir_row(
            reservoir_name="Balimela",
            date_str="2024-03-05",
            level=440.0,
            storage=1.2,
            state="Odisha",
        ),
        _wris_reservoir_row(
            reservoir_name="Coastal Tank",
            date_str="2024-03-06",
            level=15.0,
            storage=0.05,
            agency="APWRIMS",
            state="Andhra Pradesh",
            frl=35.0,
            live_cap=0.1,
        ),
        _wris_reservoir_row(
            reservoir_name="Coastal Tank",
            date_str="2024-03-07",
            level=0.0,
            storage=0.01,
            agency="APWRIMS",
            state="Andhra Pradesh",
            frl=35.0,
            live_cap=0.1,
        ),
    ]

    df = adapter.normalize_wris_records(records)
    flags_by_date = dict(zip(df["date"].dt.strftime("%Y-%m-%d"), df["qc_flag"]))
    assert flags_by_date == {
        "2024-03-01": None,
        "2024-03-02": "IMPLAUSIBLE_LEVEL",
        "2024-03-03": "IMPLAUSIBLE_LEVEL",
        "2024-03-04": "IMPLAUSIBLE_LEVEL",
        "2024-03-05": None,
        "2024-03-06": None,
        "2024-03-07": "IMPLAUSIBLE_LEVEL",
    }


def test_bulletin_store_reads_local_path_and_file_uri(tmp_path: Path) -> None:
    store_local = BulletinStore(bulletin_url=SAMPLE_BULLETIN_PATH)
    df_local = store_local.load()
    assert not df_local.empty
    assert pd.to_datetime(df_local["date"]).max() == pd.Timestamp("2026-12-03")

    store_uri = BulletinStore(bulletin_url=SAMPLE_BULLETIN_PATH.as_uri())
    df_uri = store_uri.load()
    assert df_uri.shape == df_local.shape
    assert pd.to_datetime(df_uri["date"]).max() == pd.Timestamp("2026-12-03")

    missing_store = BulletinStore(bulletin_url=tmp_path / "missing_bulletins.parquet")
    with pytest.raises(DataNotAvailableError, match="not found"):
        missing_store.load()


def test_bulletin_store_http_download_caches_atomically_and_honors_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_bytes = SAMPLE_BULLETIN_PATH.read_bytes()
    remote_url = "https://example.test/releases/cwc_weekly_bulletins.parquet"
    cache_dir = tmp_path / "bulletin_cache"
    store = BulletinStore(cache_dir=cache_dir, bulletin_url=remote_url, ttl_hours=24.0)

    with pytest.raises(DataNotAvailableError, match="offline=True"):
        store.load(offline=True)

    calls: list[tuple[str, dict[str, Any]]] = []

    class FakeSession:
        def get(self, url: str, **kwargs: Any) -> requests.Response:
            calls.append((url, kwargs))
            return _make_http_response(
                status_code=200,
                content=raw_bytes,
                headers={
                    "ETag": '"etag-v1"',
                    "Last-Modified": "Thu, 03 Dec 2026 00:00:00 GMT",
                },
            )

    fake_session = FakeSession()
    df_first = store.load(session=fake_session)
    assert len(calls) == 1
    assert calls[0][0] == remote_url
    assert not df_first.empty
    assert store.parquet_path.is_file()
    assert store.manifest_path.is_file()
    assert list(store.parquet_path.parent.glob("*.tmp")) == []

    manifest = json.loads(store.manifest_path.read_text(encoding="utf-8"))
    assert manifest["url"] == remote_url
    assert manifest["size_bytes"] == len(raw_bytes)
    assert manifest["etag"] == '"etag-v1"'
    assert manifest["last_modified"] == "Thu, 03 Dec 2026 00:00:00 GMT"

    df_cached = store.load(session=fake_session)
    assert len(calls) == 1
    assert len(df_cached) == len(df_first)

    stale_ts = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    manifest["fetched_at"] = stale_ts
    store.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    df_offline = store.load(offline=True)
    assert len(calls) == 1
    assert len(df_offline) == len(df_first)

    get_calls: list[str] = []

    def fake_requests_get(url: str, **kwargs: Any) -> requests.Response:
        get_calls.append(url)
        return _make_http_response(status_code=200, content=raw_bytes)

    monkeypatch.setattr(requests, "get", fake_requests_get)
    df_refreshed = store.load()
    assert get_calls == [remote_url]
    assert len(df_refreshed) == len(df_first)

    err_store = BulletinStore(
        cache_dir=tmp_path / "err_cache",
        bulletin_url="https://example.test/not-found.parquet",
    )
    monkeypatch.setattr(
        requests,
        "get",
        lambda url, **kwargs: _make_http_response(status_code=404, text="Not Found"),
    )
    with pytest.raises(DataNotAvailableError, match="HTTP 404"):
        err_store.load()
    assert not err_store.parquet_path.exists()


def test_bulletin_and_catalog_url_config_and_env_precedence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert BulletinStore().bulletin_url == DEFAULT_BULLETIN_URL
    assert resolve_bulletin_url() is None
    assert resolve_catalog_url() is None

    monkeypatch.setenv("WRIS_BULLETIN_URL", str(SAMPLE_BULLETIN_PATH))
    monkeypatch.setenv("WRIS_CATALOG_URL", "https://env.example/catalog.json")
    assert BulletinStore().bulletin_url == str(SAMPLE_BULLETIN_PATH)
    assert resolve_catalog_url() == "https://env.example/catalog.json"
    assert not BulletinStore().load().empty

    wrislib.configure(
        bulletin_url="https://cfg.example/bulletins.parquet",
        catalog_url="https://cfg.example/catalog.json",
    )
    assert BulletinStore().bulletin_url == "https://cfg.example/bulletins.parquet"
    assert resolve_catalog_url() == "https://cfg.example/catalog.json"

    explicit_store = BulletinStore(bulletin_url="https://override.example/b.parquet")
    assert explicit_store.bulletin_url == "https://override.example/b.parquet"


def test_client_post_raw_json_accepts_list_and_handles_empty_500_markers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = requests.Session()
    list_payload = [{"Reservoir Name": "Tehri Reservoir", "Level": 800.0}]

    monkeypatch.setattr(
        session,
        "post",
        lambda url, **kwargs: _make_http_response(status_code=200, json_data=list_payload),
    )
    cfg = WrisConfig(rate_limit=0.0, max_retries=2)
    client = WrisClient(config=cfg, session=session, sleep_fn=lambda _: None)

    assert client.post_raw_json("/resdnlddata", json_body={"stnVal": {}}) == list_payload
    with pytest.raises(ApiError, match="Expected JSON object"):
        client.post_json("/resdnlddata", json_body={"stnVal": {}})

    marker_attempts = 0
    marker_sleeps: list[float] = []

    def fake_post_marker_500(url: str, **kwargs: Any) -> requests.Response:
        nonlocal marker_attempts
        marker_attempts += 1
        return _make_http_response(
            status_code=500,
            text='KeyError: "[\'Reservoir\'] not in index"',
            reason="Internal Server Error",
        )

    monkeypatch.setattr(session, "post", fake_post_marker_500)
    client_marker = WrisClient(config=cfg, session=session, sleep_fn=marker_sleeps.append)
    result = client_marker.post_raw_json(
        "/resdnlddata",
        json_body={"stnVal": {}},
        empty_on_500_markers=("not in index",),
    )
    assert result == []
    assert marker_attempts == 1
    assert marker_sleeps == []

    fail_attempts = 0
    fail_sleeps: list[float] = []

    def fake_post_real_500(url: str, **kwargs: Any) -> requests.Response:
        nonlocal fail_attempts
        fail_attempts += 1
        return _make_http_response(
            status_code=500,
            json_data={"message": "Database backend unreachable"},
            reason="Internal Server Error",
        )

    monkeypatch.setattr(session, "post", fake_post_real_500)
    client_fail = WrisClient(config=cfg, session=session, sleep_fn=fail_sleeps.append)
    with pytest.raises(ApiError) as exc_info:
        client_fail.post_raw_json(
            "/resdnlddata",
            json_body={"stnVal": {}},
            empty_on_500_markers=("not in index",),
        )
    assert exc_info.value.status_code == 500
    assert "Database backend unreachable" in exc_info.value.message
    assert fail_attempts == 3
    assert fail_sleeps == [RETRY_DELAYS[0], RETRY_DELAYS[1]]


def test_reservoir_latest_snapshot_offline_and_filters() -> None:
    def _fail_if_called(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("WRIS must not be called for snapshot without start=")

    client = FakeReservoirClient(handler=_fail_if_called)
    wrislib.configure(bulletin_url=str(SAMPLE_BULLETIN_PATH), progress=False)

    snap = wrislib.reservoir(client=client)
    assert len(client.raw_calls) == 0
    assert len(snap) == 178
    assert list(snap.columns) == RESERVOIR_COLUMNS
    assert snap["date"].nunique() == 1
    assert snap["date"].iloc[0] == pd.Timestamp("2026-12-03")
    assert list(snap["source"].unique()) == ["rsms_bulletin"]
    assert list(snap["cadence"].unique()) == ["weekly"]
    assert snap.attrs["reservoir_count"] == 178
    assert snap.attrs["start"] == "2026-12-03"
    assert snap.attrs["end"] == "2026-12-03"
    assert snap.attrs["chunks_fetched"] == 0

    snap_tehri = wrislib.reservoir("Tehri", client=client)
    assert len(snap_tehri) == 1
    assert snap_tehri["reservoir_id"].iloc[0] == "D00742"
    assert snap_tehri["level_m"].iloc[0] == pytest.approx(823.05)
    assert snap_tehri["storage_bcm"].iloc[0] == pytest.approx(2.234)

    snap_godavari = wrislib.reservoir(basin="Godavari Basin", client=client)
    assert len(snap_godavari) == 25
    assert (snap_godavari["basin"] == "Godavari").all()

    snap_uk = wrislib.reservoir(state="Uttarakhand", client=client)
    assert len(snap_uk) == 3
    assert set(snap_uk["reservoir_name"]) == {"Nanak Sagar", "Ramganga", "Tehri"}

    with pytest.raises(ValueError, match="Provide start= when passing end="):
        wrislib.reservoir(end=2023)

    with pytest.raises(ValueError, match="Provide start= for non-CWC agencies"):
        wrislib.reservoir(agency="APWRIMS")

    with pytest.raises(ValueError, match="freq='daily' or source='wris'"):
        wrislib.reservoir(freq="daily")

    with pytest.raises(ValueError, match="freq='daily' or source='wris'"):
        wrislib.reservoir(source="wris")

    with pytest.raises(TypeError):
        wrislib.reservoir(latest=True)


def test_reservoir_weekly_harmonizes_wris_and_stitches_bulletin_with_overlap_priority(
    tmp_path: Path,
) -> None:
    wris_rows = [
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-05",
            level=790.0,
            storage=1.100,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-07",
            level=792.0,
            storage=1.150,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-08",
            level=None,
            storage=None,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-12",
            level=794.0,
            storage=1.200,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-14",
            level=795.0,
            storage=1.250,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2025-07-08",
            level=769.0,
            storage=0.690,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2025-07-10",
            level=770.0,
            storage=0.700,
        ),
    ]
    client = FakeReservoirClient(handler=_date_filtered_wris_handler(wris_rows))

    df = wrislib.reservoir(
        "Tehri",
        start="2024-02-01",
        end="2026-12-07",
        bulletin_url=SAMPLE_BULLETIN_PATH,
        cache_dir=tmp_path / "weekly_cache",
        progress=False,
        client=client,
    )

    assert list(df.columns) == RESERVOIR_COLUMNS
    assert df["date"].is_unique
    assert (df["date"].dt.day_of_week == 3).all()
    assert list(df["cadence"].unique()) == ["weekly"]
    assert set(df["source"].unique()) == {"wris", "rsms_bulletin"}

    by_date = {row["date"].strftime("%Y-%m-%d"): row for _, row in df.iterrows()}
    assert set(by_date.keys()) == {
        "2024-02-08",
        "2024-02-15",
        "2025-06-26",
        "2025-07-10",
        "2025-07-31",
        "2026-12-03",
    }

    assert by_date["2024-02-08"]["source"] == "wris"
    assert by_date["2024-02-08"]["level_m"] == pytest.approx(792.0)
    assert by_date["2024-02-08"]["storage_bcm"] == pytest.approx(1.150)

    assert by_date["2024-02-15"]["source"] == "wris"
    assert by_date["2024-02-15"]["level_m"] == pytest.approx(795.0)
    assert by_date["2024-02-15"]["storage_bcm"] == pytest.approx(1.250)

    overlap = by_date["2025-07-10"]
    assert overlap["source"] == "rsms_bulletin"
    assert overlap["level_m"] == pytest.approx(775.6)
    assert overlap["storage_bcm"] == pytest.approx(0.775)

    assert by_date["2025-06-26"]["source"] == "rsms_bulletin"
    assert by_date["2025-07-31"]["source"] == "rsms_bulletin"
    assert by_date["2026-12-03"]["source"] == "rsms_bulletin"


def test_reservoir_monthly_freq_raises_value_error(tmp_path: Path) -> None:
    def _fail_if_called(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("WRIS must not be called when freq='monthly'")

    client = FakeReservoirClient(handler=_fail_if_called)

    with pytest.raises(ValueError, match="Invalid freq"):
        wrislib.reservoir(
            "Tehri",
            start="2024-02-01",
            end="2026-12-07",
            freq="monthly",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=tmp_path / "monthly_cache",
            progress=False,
            client=client,
        )
    assert len(client.raw_calls) == 0


def test_reservoir_daily_post_cutoff_raises_without_client_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_bulletin_load(self: Any, **kwargs: Any) -> pd.DataFrame:
        raise AssertionError("BulletinStore must not be loaded for freq='daily'")

    def _fail_wris(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("WRIS must not be called for start > 2025-07-11")

    monkeypatch.setattr(BulletinStore, "load", _fail_bulletin_load)
    client = FakeReservoirClient(handler=_fail_wris)

    with pytest.raises(DataNotAvailableError, match="2025-07-11"):
        wrislib.reservoir(
            "Tehri",
            start="2025-08-01",
            end="2025-08-31",
            freq="daily",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=tmp_path / "daily_post_cutoff_cache",
            progress=False,
            client=client,
        )
    assert len(client.raw_calls) == 0


def test_reservoir_daily_crossing_cutoff_warns_and_truncates_without_note(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_bulletin_load(self: Any, **kwargs: Any) -> pd.DataFrame:
        raise AssertionError("BulletinStore must not be loaded for freq='daily'")

    monkeypatch.setattr(BulletinStore, "load", _fail_bulletin_load)

    wris_rows = [
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2025-07-05",
            level=773.0,
            storage=0.730,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2025-07-10",
            level=775.0,
            storage=0.770,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2025-07-11",
            level=776.0,
            storage=0.780,
        ),
    ]
    client = FakeReservoirClient(handler=_date_filtered_wris_handler(wris_rows))
    cache_dir = tmp_path / "daily_cache"

    with pytest.warns(UserWarning, match="2025-07-11"):
        df_past_cutoff = wrislib.reservoir(
            "Tehri",
            start="2025-07-01",
            end="2025-08-01",
            freq="daily",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )
    assert len(df_past_cutoff) == 3
    assert (df_past_cutoff["date"] <= pd.Timestamp("2025-07-11")).all()
    assert list(df_past_cutoff["source"].unique()) == ["wris"]
    assert list(df_past_cutoff["cadence"].unique()) == ["daily"]
    assert "note" not in df_past_cutoff.attrs

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        df_within_cutoff = wrislib.reservoir(
            "Tehri",
            start="2025-07-01",
            end="2025-07-11",
            freq="daily",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )
    assert len(caught) == 0
    assert len(df_within_cutoff) == 3
    assert "note" not in df_within_cutoff.attrs


def test_reservoir_daily_rsms_only_dam_raises_data_not_available(
    tmp_path: Path,
) -> None:
    registry = get_reservoir_registry()
    rsms_only = [rec for rec in registry.list_reservoirs() if rec.wris_name is None]
    assert len(rsms_only) == 28

    def _fail_wris(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("WRIS must not be called for RSMS-only dams")

    client = FakeReservoirClient(handler=_fail_wris)
    target = rsms_only[0]

    with pytest.raises(DataNotAvailableError, match="freq='weekly'"):
        wrislib.reservoir(
            target.name,
            start="2024-01-01",
            end="2024-03-31",
            freq="daily",
            cache_dir=tmp_path / "rsms_only_cache",
            progress=False,
            client=client,
        )
    assert len(client.raw_calls) == 0


def test_reservoir_daily_strictly_inside_blackout_empty_raises_data_not_available(
    tmp_path: Path,
) -> None:
    client = FakeReservoirClient(handler=lambda path, body, markers: [])

    with pytest.raises(DataNotAvailableError, match="blackout"):
        wrislib.reservoir(
            "Tehri",
            start="2024-06-01",
            end="2024-07-01",
            freq="daily",
            cache_dir=tmp_path / "blackout_cache",
            progress=False,
            client=client,
        )
    assert len(client.raw_calls) == 2


def test_reservoir_daily_overlapping_blackout_emits_user_warning(
    tmp_path: Path,
) -> None:
    wris_rows = [
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-05-25",
            level=760.0,
            storage=0.500,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-05-26",
            level=761.0,
            storage=0.510,
        ),
    ]
    client = FakeReservoirClient(handler=_date_filtered_wris_handler(wris_rows))
    cache_dir = tmp_path / "blackout_warn_cache"

    with pytest.warns(UserWarning, match=r"blackout.*freq='weekly'"):
        df = wrislib.reservoir(
            "Tehri",
            start="2024-05-20",
            end="2024-06-15",
            freq="daily",
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )
    assert len(df) == 2

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        df_pre = wrislib.reservoir(
            "Tehri",
            start="2024-05-20",
            end="2024-05-26",
            freq="daily",
            cache_dir=cache_dir,
            progress=False,
            client=client,
        )
    assert len(caught) == 0
    assert len(df_pre) == 2


def test_reservoir_non_cwc_spatial_and_basin_filters_emit_user_warning(
    tmp_path: Path,
) -> None:
    ap_rows = [
        _wris_reservoir_row(
            reservoir_name="Srisailam Project",
            date_str="2026-12-01",
            level=265.0,
            storage=3.055,
            agency="APWRIMS",
            state="Andhra Pradesh",
            district="Kurnool",
            basin=None,
            latitude=None,
            longitude=None,
        ),
    ]
    client = FakeReservoirClient(handler=_date_filtered_wris_handler(ap_rows))
    cache_dir = tmp_path / "non_cwc_warn_cache"

    for extra_kwargs in (
        {"near": (16.08, 78.89, 50.0)},
        {"bbox": (78.0, 15.0, 79.5, 17.0)},
        {"basin": "Krishna"},
    ):
        with pytest.warns(UserWarning, match="coordinate and basin metadata"):
            wrislib.reservoir(
                agency="APWRIMS",
                state="Andhra Pradesh",
                start="2026-12-01",
                end="2026-12-02",
                freq="daily",
                cache_dir=cache_dir,
                progress=False,
                client=client,
                **extra_kwargs,
            )


def test_reservoir_weekly_boundary_guards_raise_data_not_available(
    tmp_path: Path,
) -> None:
    def _fail_wris(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("WRIS must not be called when range is rejected upfront")

    strict_client = FakeReservoirClient(handler=_fail_wris)

    with pytest.raises(DataNotAvailableError, match="2024-05-24"):
        wrislib.reservoir(
            "Tehri",
            start="2020-01-01",
            end="2020-12-31",
            freq="weekly",
            source="bulletin",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=tmp_path / "guard_cache_1",
            progress=False,
            client=strict_client,
        )

    with pytest.raises(DataNotAvailableError, match="2025-07-11"):
        wrislib.reservoir(
            "Tehri",
            start="2025-08-01",
            end="2025-09-01",
            freq="weekly",
            source="wris",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=tmp_path / "guard_cache_2",
            progress=False,
            client=strict_client,
        )

    with pytest.raises(DataNotAvailableError, match="1991-01-01"):
        wrislib.reservoir(
            "Tehri",
            start="1985-01-01",
            end="1985-12-31",
            freq="weekly",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=tmp_path / "guard_cache_3",
            progress=False,
            client=strict_client,
        )

    with pytest.raises(DataNotAvailableError, match="latest available weekly bulletin"):
        wrislib.reservoir(
            "Tehri",
            start="2028-01-01",
            end="2028-02-01",
            freq="weekly",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=tmp_path / "guard_cache_4",
            progress=False,
            client=strict_client,
        )
    assert len(strict_client.raw_calls) == 0


def test_reservoir_weekly_multi_year_stitches_cleanly_without_warnings(
    tmp_path: Path,
) -> None:
    wris_rows = [
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-07",
            level=792.0,
            storage=1.150,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2025-07-10",
            level=770.0,
            storage=0.700,
        ),
    ]
    client = FakeReservoirClient(handler=_date_filtered_wris_handler(wris_rows))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        df = wrislib.reservoir(
            "Tehri",
            start=2024,
            end=2026,
            freq="weekly",
            bulletin_url=SAMPLE_BULLETIN_PATH,
            cache_dir=tmp_path / "weekly_no_warn_cache",
            progress=False,
            client=client,
        )

    assert len(caught) == 0
    assert list(df.columns) == RESERVOIR_COLUMNS
    assert not df.empty
    assert list(df["cadence"].unique()) == ["weekly"]
    assert set(df["source"].unique()) == {"wris", "rsms_bulletin"}
    assert (df["date"].dt.day_of_week == 3).all()
    assert "note" not in df.attrs


def test_reservoirs_operations_flag_returns_145_row_ffs_catalog() -> None:
    catalog = wrislib.reservoirs(operations=True)
    assert len(catalog) == 145
    assert list(catalog.columns) == FFS_CATALOG_COLUMNS
    assert "5635" not in set(catalog["ffs_station_code"])


def test_reservoir_zero_waste_routing_pre_bulletin_and_bulletin_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wris_rows = [
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-05-16",
            level=760.0,
            storage=0.450,
        ),
    ]
    wris_client = FakeReservoirClient(handler=_date_filtered_wris_handler(wris_rows))

    class FailingBulletinStore(BulletinStore):
        def load(self, **kwargs: Any) -> pd.DataFrame:
            raise AssertionError("BulletinStore must not be touched for pre-bulletin end dates")

    df_pre = fetch_reservoir(
        "Tehri",
        start="2024-05-01",
        end="2024-05-23",
        freq="weekly",
        cache_dir=tmp_path / "pre_cache",
        progress=False,
        client=wris_client,
        bulletin_store=FailingBulletinStore(),
    )
    assert len(df_pre) == 1
    assert list(df_pre["source"].unique()) == ["wris"]
    assert len(wris_client.raw_calls) == 1

    def _fail_wris(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("WRIS must not be touched when source='bulletin' or start > 2025-07-11")

    strict_client = FakeReservoirClient(handler=_fail_wris)

    df_bulletin_only = wrislib.reservoir(
        "Tehri",
        start="2024-01-01",
        end="2026-12-07",
        source="bulletin",
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
        client=strict_client,
    )
    assert len(strict_client.raw_calls) == 0
    assert len(df_bulletin_only) == 4
    assert list(df_bulletin_only["source"].unique()) == ["rsms_bulletin"]

    df_post_wris = wrislib.reservoir(
        "Tehri",
        start="2025-07-12",
        end="2026-12-07",
        source="auto",
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
        client=strict_client,
    )
    assert len(strict_client.raw_calls) == 0
    assert len(df_post_wris) == 2
    assert list(df_post_wris["source"].unique()) == ["rsms_bulletin"]


def test_reservoir_caching_reuses_wris_chunks_on_second_call(tmp_path: Path) -> None:
    wris_rows = [
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2024-02-08",
            level=792.0,
            storage=1.150,
        ),
        _wris_reservoir_row(
            reservoir_name="Tehri Reservoir",
            date_str="2025-07-10",
            level=770.0,
            storage=0.700,
        ),
    ]
    client = FakeReservoirClient(handler=_date_filtered_wris_handler(wris_rows))
    cache_dir = tmp_path / "reuse_cache"

    df1 = wrislib.reservoir(
        "Tehri",
        start="2024-02-01",
        end="2026-12-07",
        freq="weekly",
        bulletin_url=SAMPLE_BULLETIN_PATH,
        cache_dir=cache_dir,
        progress=False,
        client=client,
    )
    first_calls = len(client.raw_calls)
    assert first_calls == 2
    assert df1.attrs["chunks_fetched"] == 2
    assert df1.attrs["chunks_cached"] == 0

    df2 = wrislib.reservoir(
        "Tehri",
        start="2024-02-01",
        end="2026-12-07",
        freq="weekly",
        bulletin_url=SAMPLE_BULLETIN_PATH,
        cache_dir=cache_dir,
        offline=True,
        progress=False,
        client=client,
    )
    assert len(client.raw_calls) == first_calls
    assert df2.attrs["chunks_fetched"] == 0
    assert df2.attrs["chunks_cached"] == 2
    pd.testing.assert_frame_equal(df1, df2)


def test_reservoir_non_cwc_agency_routes_directly_to_wris(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_bulletin_load(self: Any, **kwargs: Any) -> pd.DataFrame:
        raise AssertionError("BulletinStore must not be called for non-CWC agencies")

    monkeypatch.setattr(BulletinStore, "load", _fail_bulletin_load)

    ap_rows = [
        _wris_reservoir_row(
            reservoir_name="Srisailam Project",
            date_str="2026-12-01",
            level=265.0,
            storage=3.055,
            agency="APWRIMS",
            state="Andhra Pradesh",
            district="Kurnool",
            basin="Krishna Basin",
            frl=269.75,
            live_cap=6.11,
            latitude=16.0869,
            longitude=78.8967,
        ),
        _wris_reservoir_row(
            reservoir_name="Srisailam Project",
            date_str="2026-12-02",
            level=265.2,
            storage=3.100,
            agency="APWRIMS",
            state="Andhra Pradesh",
            district="Kurnool",
            basin="Krishna Basin",
            frl=269.75,
            live_cap=6.11,
            latitude=16.0869,
            longitude=78.8967,
        ),
    ]
    client = FakeReservoirClient(handler=_date_filtered_wris_handler(ap_rows))

    df = wrislib.reservoir(
        agency="APWRIMS",
        state="Andhra Pradesh",
        start="2026-12-01",
        end="2026-12-07",
        freq="daily",
        cache_dir=tmp_path / "ap_cache",
        progress=False,
        client=client,
    )

    assert len(client.raw_calls) == 1
    sent_stn = (client.raw_calls[0][1] or {}).get("stnVal", {})
    assert sent_stn["Agencyname"] == "APWRIMS"
    assert sent_stn["Parent"] == "Andhra Pradesh"
    assert sent_stn["Reservoir"] == "All"

    assert len(df) == 2
    assert list(df["agency"].unique()) == ["APWRIMS"]
    assert list(df["source"].unique()) == ["wris"]
    assert list(df["cadence"].unique()) == ["daily"]
    assert df.attrs["agency"] == "APWRIMS"


def test_reservoir_out_exports_parquet_csv_and_geojson(tmp_path: Path) -> None:
    parquet_out = tmp_path / "reservoirs.parquet"
    csv_out = tmp_path / "reservoirs.csv"
    geojson_out = tmp_path / "reservoirs.geojson"

    df_parquet = wrislib.reservoir(
        ["Tehri", "Bhakra"],
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
        out=parquet_out,
    )
    assert parquet_out.is_file()
    loaded_parquet = pd.read_parquet(parquet_out)
    assert len(loaded_parquet) == 2
    assert list(loaded_parquet.columns) == RESERVOIR_COLUMNS
    assert set(loaded_parquet["reservoir_id"]) == {"D00742", "D00993"}

    wrislib.reservoir(
        ["Tehri", "Bhakra"],
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
        out=csv_out,
    )
    assert csv_out.is_file()
    loaded_csv = pd.read_csv(csv_out)
    assert len(loaded_csv) == 2
    assert set(loaded_csv["reservoir_id"]) == {"D00742", "D00993"}

    wrislib.reservoir(
        ["Tehri", "Bhakra"],
        bulletin_url=SAMPLE_BULLETIN_PATH,
        progress=False,
        out=geojson_out,
    )
    assert geojson_out.is_file()
    geo_payload = json.loads(geojson_out.read_text(encoding="utf-8"))
    assert geo_payload["type"] == "FeatureCollection"
    assert len(geo_payload["features"]) == len(df_parquet) == 2
    for feature in geo_payload["features"]:
        assert feature["type"] == "Feature"
        assert feature["geometry"]["type"] == "Point"
        lon, lat = feature["geometry"]["coordinates"]
        assert 65.0 < lon < 100.0
        assert 5.0 < lat < 40.0


def test_fetch_reservoir_raises_value_error_and_dataset_paths_removed() -> None:
    spec = DATASETS["reservoir"]
    assert spec.admin_path is None
    assert spec.basin_path is None

    with pytest.raises(ValueError, match=r"wris\.reservoir"):
        wrislib.fetch("reservoir", state="Goa", start=2024)

    ops_spec = DATASETS["reservoir_operations"]
    assert ops_spec.code is None
    assert ops_spec.admin_path is None
    assert ops_spec.basin_path is None
    assert ops_spec.default_agency == "CWC"
    assert ops_spec.supports_station_code is False
    assert len(wrislib.list_datasets()) == 15
    assert "reservoir_operations" in wrislib.list_datasets()
    for alias in ("reservoir_operations", "reservoir operations", "operations", "ffs"):
        assert get_dataset(alias).name == "reservoir_operations"
        with pytest.raises(ValueError, match=r"wris\.reservoir_operations"):
            wrislib.fetch(alias, state="Goa", start=2024)


def test_reservoirs_and_stations_sequence_filters_and_empty_sequence_validation() -> None:
    multi_basin = wrislib.stations("reservoir", basin=["Krishna", "Cauvery"])
    assert set(multi_basin["basin"]) == {"Krishna", "Cauvery"}
    pd.testing.assert_frame_equal(
        multi_basin,
        wrislib.reservoirs(basin=["Krishna", "Cauvery"]),
    )

    multi_state = wrislib.stations("reservoir", state=["Karnataka", "Kerala"])
    assert set(multi_state["state"]) == {"Karnataka", "Kerala"}

    multi_sub = wrislib.stations("reservoir", sub_basin=["Cauvery Upper", "Krishna Upper"])
    assert not multi_sub.empty
    assert set(multi_sub["sub_basin"]).issubset({"Cauvery Upper", "Krishna Upper"})

    ops_stations = wrislib.stations("reservoir_operations", basin=["Krishna", "Ganga"])
    assert list(ops_stations.columns) == FFS_CATALOG_COLUMNS
    assert set(ops_stations["basin"]) == {"Krishna", "Ganga"}
    pd.testing.assert_frame_equal(
        ops_stations,
        wrislib.reservoirs(basin=["Krishna", "Ganga"], operations=True),
    )
    pd.testing.assert_frame_equal(
        wrislib.stations("ffs", state="Uttarakhand"),
        wrislib.reservoirs(state="Uttarakhand", operations=True),
    )

    for kwargs in (
        {"district": []},
        {"basin": []},
        {"sub_basin": []},
        {"state": []},
    ):
        with pytest.raises(ValueError, match="cannot be empty"):
            wrislib.stations("reservoir", **kwargs)
        with pytest.raises(ValueError, match="cannot be empty"):
            wrislib.reservoirs(**kwargs)


def test_bulletin_store_refresh_proxy_and_unified_default_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert DEFAULT_BULLETIN_URL == (
        f"{DEFAULT_DATA_RELEASE_BASE_URL}/cwc_weekly_bulletins.parquet"
    )

    sample_bytes = SAMPLE_BULLETIN_PATH.read_bytes()
    remote_url = "https://example.invalid/cwc_weekly_bulletins.parquet"
    calls: list[dict[str, Any]] = []

    def fake_get(url: str, **kwargs: Any) -> requests.Response:
        calls.append({"url": url, "kwargs": dict(kwargs)})
        return _make_http_response(status_code=200, content=sample_bytes)

    monkeypatch.setattr(requests, "get", fake_get)

    cache_dir = tmp_path / "bulletin_refresh_cache"
    store = BulletinStore(cache_dir=cache_dir, bulletin_url=remote_url, ttl_hours=24.0)
    store.load()
    assert len(calls) == 1
    store.load()
    assert len(calls) == 1
    store.load(refresh=True)
    assert len(calls) == 2
    store.load(offline=True, refresh=True)
    assert len(calls) == 2

    wrislib.configure(proxy="socks5://cfg-proxy:1080")
    wrislib.reservoir(
        "Tehri",
        cache=False,
        cache_dir=cache_dir,
        bulletin_url=remote_url,
        progress=False,
    )
    assert len(calls) == 3
    assert calls[-1]["kwargs"]["proxies"] == {
        "http": "socks5://cfg-proxy:1080",
        "https": "socks5://cfg-proxy:1080",
    }

    wrislib.reservoir(
        "Tehri",
        start="2026-11-01",
        end="2026-12-07",
        source="bulletin",
        cache=False,
        cache_dir=cache_dir,
        bulletin_url=remote_url,
        progress=False,
    )
    assert len(calls) == 4
    assert calls[-1]["kwargs"]["proxies"] == {
        "http": "socks5://cfg-proxy:1080",
        "https": "socks5://cfg-proxy:1080",
    }

    wrislib.configure(proxy=None)
    monkeypatch.setenv("WRIS_PROXY", "http://env-proxy:8080")
    wrislib.reservoir(
        "Tehri",
        cache=False,
        cache_dir=cache_dir,
        bulletin_url=remote_url,
        progress=False,
    )
    assert len(calls) == 5
    assert calls[-1]["kwargs"]["proxies"] == {
        "http": "http://env-proxy:8080",
        "https": "http://env-proxy:8080",
    }


def test_bulletin_store_honors_verify_ssl_and_session_verify(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_bytes = SAMPLE_BULLETIN_PATH.read_bytes()
    remote_url = "https://example.test/releases/cwc_weekly_bulletins.parquet"
    ca_bundle = tmp_path / "corp-ca.pem"
    session_ca = tmp_path / "session-ca.pem"
    verify_calls: list[Any] = []

    def fake_get(url: str, **kwargs: Any) -> requests.Response:
        verify_calls.append(kwargs.get("verify"))
        return _make_http_response(status_code=200, content=raw_bytes)

    monkeypatch.setattr(requests, "get", fake_get)
    store = BulletinStore(cache_dir=tmp_path / "tls_bulletin_cache", bulletin_url=remote_url)

    wrislib.configure(verify_ssl=ca_bundle)
    store.load(refresh=True)
    assert verify_calls[-1] == str(ca_bundle)

    wrislib.configure(verify_ssl=False)
    store.load(refresh=True)
    assert verify_calls[-1] is False

    wrislib.reset_config()
    session_verify_calls: list[Any] = []
    with requests.Session() as session:
        session.verify = str(session_ca)

        def fake_session_get(url: str, **kwargs: Any) -> requests.Response:
            session_verify_calls.append(kwargs.get("verify"))
            return _make_http_response(status_code=200, content=raw_bytes)

        monkeypatch.setattr(session, "get", fake_session_get)
        store.load(refresh=True, session=session)
        assert session_verify_calls[-1] == str(session_ca)

        session.verify = False
        store.load(refresh=True, session=session)
        assert session_verify_calls[-1] is False

        wrislib.configure(verify_ssl=ca_bundle)
        store.load(refresh=True, session=session)
        assert session_verify_calls[-1] == str(ca_bundle)

    wrislib.reset_config()

    def fake_ssl_error(url: str, **kwargs: Any) -> requests.Response:
        raise requests.exceptions.SSLError("certificate verify failed")

    monkeypatch.setattr(requests, "get", fake_ssl_error)
    with pytest.raises(DataNotAvailableError, match="Failed to download") as caught:
        store.load(refresh=True)
    assert isinstance(caught.value.__cause__, requests.exceptions.SSLError)


@pytest.mark.parametrize("invalid", ["html", "truncated", "empty", "missing_date", "missing_storage"])
def test_invalid_bulletin_refresh_preserves_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    invalid: str,
) -> None:
    good_frame = pd.read_parquet(SAMPLE_BULLETIN_PATH)
    good_bytes = SAMPLE_BULLETIN_PATH.read_bytes()
    bad_bytes = {
        "html": b"<html>Service unavailable</html>",
        "truncated": good_bytes[:-16],
        "empty": good_frame.iloc[:0].to_parquet(index=False),
        "missing_date": good_frame.drop(columns="date").to_parquet(index=False),
        "missing_storage": good_frame.drop(columns="storage_bcm").to_parquet(index=False),
    }[invalid]

    store = BulletinStore(
        cache_dir=tmp_path / "corrupt_bulletin_cache",
        bulletin_url="https://example.test/cwc_weekly_bulletins.parquet",
    )
    monkeypatch.setattr(
        requests,
        "get",
        lambda *a, **kw: _make_http_response(status_code=200, content=good_bytes),
    )
    original = store.load()
    manifest_bytes = store.manifest_path.read_bytes()

    monkeypatch.setattr(
        requests,
        "get",
        lambda *a, **kw: _make_http_response(status_code=200, content=bad_bytes),
    )
    with pytest.raises(DataNotAvailableError, match="Invalid CWC weekly bulletin"):
        store.load(refresh=True)

    assert store.parquet_path.read_bytes() == good_bytes
    assert store.manifest_path.read_bytes() == manifest_bytes
    pd.testing.assert_frame_equal(store.load(offline=True), original)


def test_offline_bulletin_cannot_silently_switch_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good_bytes = SAMPLE_BULLETIN_PATH.read_bytes()
    monkeypatch.setattr(
        requests,
        "get",
        lambda *a, **kw: _make_http_response(status_code=200, content=good_bytes),
    )
    cache_dir = tmp_path / "offline_switch_cache"
    store = BulletinStore(cache_dir=cache_dir, bulletin_url="https://example.test/v1.parquet")
    original = store.load()

    other = BulletinStore(cache_dir=cache_dir, bulletin_url="https://example.test/v2.parquet")
    with pytest.raises(DataNotAvailableError, match="different source"):
        other.load(offline=True)

    pd.testing.assert_frame_equal(store.load(offline=True), original)
