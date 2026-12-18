from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import wrislib
from wrislib.core.client import WrisClient
from wrislib.discharge.adapter import DISCHARGE_COLUMNS
from wrislib.discharge.nwdp import NwdpClient, clear_nwdp_memory_cache
from wrislib.exceptions import AmbiguousLocationError, ApiError, DataNotAvailableError


def _write_boundary_fixture(base_dir: Path) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "meta": {"version": "2026"},
        "states": ["Karnataka", "Maharashtra", "Odisha", "Madhya Pradesh"],
        "districts": [
            {"district": "Shivamogga", "state": "Karnataka", "lgd_code": 546},
            {"district": "Bengaluru Rural", "state": "Karnataka", "lgd_code": 526},
            {"district": "Bengaluru Urban", "state": "Karnataka", "lgd_code": 525},
            {"district": "Pune", "state": "Maharashtra", "lgd_code": 490},
            {"district": "Dhule", "state": "Maharashtra", "lgd_code": 472},
            {"district": "Cuttack", "state": "Odisha", "lgd_code": 353},
            {"district": "Jhabua", "state": "Madhya Pradesh", "lgd_code": 409},
        ],
        "basins": ["Krishna", "Mahanadi", "Tapi", "Mahi"],
        "sub_basins": [
            {"sub_basin": "Tungabhadra Upper", "basin": "Krishna"},
            {"sub_basin": "Bhima Upper", "basin": "Krishna"},
            {"sub_basin": "Mahanadi Lower", "basin": "Mahanadi"},
            {"sub_basin": "Tapi Middle", "basin": "Tapi"},
            {"sub_basin": "Mahi Upper", "basin": "Mahi"},
        ],
        "state_aliases": {"orissa": "Odisha"},
        "district_aliases": {"poona": [{"district": "Pune", "state": "Maharashtra"}]},
        "split_districts": {
            "bengaluru": {"state": "Karnataka", "districts": ["Bengaluru Rural", "Bengaluru Urban"]}
        },
        "newer_districts": {},
        "not_districts": {},
    }
    (base_dir / "boundaries_2026_index.json").write_text(json.dumps(payload), encoding="utf-8")
    return base_dir


_CAT_KEYS = (
    "station_code", "station_name", "agency", "state", "district",
    "basin", "sub_basin", "river", "latitude", "longitude", "mode", "source",
    "nwdp_package", "nwdp_station", "nwdp_filter_field", "nwdp_state_hint", "wris_station_code",
)


def _cat_row(*values: Any) -> dict[str, Any]:
    return dict(zip(_CAT_KEYS, values))


def _write_engine_catalog(path: Path) -> Path:
    rows = [
        _cat_row(
            "001-CDBNG", "Shimoga", "CWC", "Karnataka", "Shivamogga",
            "Krishna", "Tungabhadra Upper", "Krishna", 13.9269, 75.585,
            "Manual", "nwdp", "cwc-manual", "Shimoga", "Station", "Karnataka", "001-CDBNG",
        ),
        _cat_row(
            "029-MAHGAND", "Mahgand Gauge", "CWC", "Madhya Pradesh", "Jhabua",
            "Mahi", "Mahi Upper", "Mahi", 23.05, 74.32,
            "Manual", "nwdp", "cwc-manual", "Mahgand Gauge", "Station", "Gujarat", "029-MAHGAND",
        ),
        _cat_row(
            "NWDP-ONLY-1", "Pune Bridge", "Maharashtra SW", "Maharashtra", "Pune",
            "Krishna", "Bhima Upper", "Bhima", 18.52, 73.86,
            "Manual", "nwdp", "mh-manual", "Pune Bridge", "Station", None, None,
        ),
        _cat_row(
            "01 02 17 014", "GIDHADE", "CWC", "Maharashtra", "Dhule",
            "Tapi", "Tapi Middle", "Unch", 21.2969, 74.8108,
            "Telemetric", "wris", None, None, None, None, "01 02 17 014",
        ),
        _cat_row(
            "A-B", "Dash Station", "Odisha SW", "Odisha", "Cuttack",
            "Mahanadi", "Mahanadi Lower", "Mahanadi", 20.46, 85.77,
            "Manual", "nwdp", "od-manual", "Dash Station", "Station", "Odisha", None,
        ),
        _cat_row(
            "A_B", "Underscore Station", "Odisha SW", "Odisha", "Cuttack",
            "Mahanadi", "Mahanadi Lower", "Mahanadi", 20.47, 85.78,
            "Manual", "nwdp", "od-manual", "Underscore Station", "Station", "Odisha", None,
        ),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False)
    return path


class _FakeNwdpClient:
    def __init__(self, records_by_station: dict[str, Any]) -> None:
        self.records_by_station = records_by_station
        self.select_calls: list[dict[str, Any]] = []
        self.fetch_calls: list[dict[str, Any]] = []

    def select_resources(
        self,
        package_id: str,
        *,
        start_year: int,
        end_year: int,
        state_hints: tuple[str, ...] = (),
        cache: bool = True,
        refresh: bool = False,
        offline: bool = False,
    ) -> list[dict[str, Any]]:
        self.select_calls.append(
            {"package_id": package_id, "start_year": start_year, "end_year": end_year, "state_hints": state_hints}
        )
        return [{"id": f"{package_id}-r1", "url": "https://nwdp.nwic.gov.in/r1.csv"}]

    def fetch_station_records(
        self,
        resource: dict[str, Any],
        *,
        filter_field: str,
        filter_value: str,
        limit: int = 32000,
    ) -> list[dict[str, Any]]:
        self.fetch_calls.append({"resource": resource["id"], "field": filter_field, "value": filter_value})
        entry = self.records_by_station.get(filter_value, [])
        if isinstance(entry, Exception):
            raise entry
        return list(entry)


class _FakeWrisClient:
    def __init__(self, handler: Any) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._handler = handler

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        self.calls.append((path, dict(json_body)))
        return self._handler(path, json_body)

    def close(self) -> None:
        return None


def _nwdp_row(station: str, dt: str, value: float) -> dict[str, Any]:
    return {
        "Station": station,
        "Data Acquisition Time": dt,
        "Manual Daily River Water Discharge (m3/sec)": str(value),
    }


def _wris_row(dt: str, value: float, dt_code: str = "QOB") -> dict[str, Any]:
    return {"dataTime": dt, "dataValue": value, "unitCode": "m3/sec", "datatypeCode": dt_code}


def test_nwdp_primary_never_instantiates_wris_and_transforms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat_path = _write_engine_catalog(tmp_path / "discharge_catalog.parquet")
    cache_dir = tmp_path / "cache"

    def _forbid_wris(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("WrisClient must not be instantiated for pure NWDP query")

    monkeypatch.setattr(WrisClient, "__init__", _forbid_wris)
    nwdp = _FakeNwdpClient(
        {
            "Shimoga": [
                _nwdp_row("Shimoga", "01-06-2024 08:00", 120.0),
                _nwdp_row("Shimoga", "02-06-2024 08:00", 150.0),
                _nwdp_row("Shimoga", "01-10-2024 08:00", 40.0),
            ]
        }
    )
    out_csv = tmp_path / "shimoga.csv"
    df = wrislib.discharge(
        "001-CDBNG",
        start="2024-06-01",
        end="2024-10-31",
        catalog_url=cat_path,
        cache_dir=cache_dir,
        progress=False,
        out=out_csv,
        nwdp_client=nwdp,
    )
    assert list(df.columns) == DISCHARGE_COLUMNS
    assert len(df) == 3
    assert df.attrs["dataset"] == "river_discharge"
    assert df.attrs["sources"] == ["nwdp"]
    assert df.attrs["stations_requested"] == 1
    assert df.attrs["stations_fetched"] == 1
    assert df.attrs["stations_cached"] == 0
    assert out_csv.is_file()
    assert nwdp.select_calls[0]["state_hints"] == ("Karnataka",)

    wide = wrislib.to_wide(df, freq="D")
    assert "001-CDBNG" in wide.columns
    assert wide.loc[pd.Timestamp("2024-06-01"), "001-CDBNG"] == pytest.approx(120.0)

    summary = wrislib.seasonal_summary(df)
    by_season = dict(zip(summary["season"], summary["value"]))
    assert by_season == {"monsoon": pytest.approx(135.0), "post_monsoon": pytest.approx(40.0)}

    extracted = wrislib.stations.from_dataframe(df)
    assert list(extracted["station_code"]) == ["001-CDBNG"]


def test_wris_fallback_trailing_space_and_no_fallback_without_wris_code(tmp_path: Path) -> None:
    cat_path = _write_engine_catalog(tmp_path / "discharge_catalog.parquet")
    cache_dir = tmp_path / "cache"

    nwdp_err = _FakeNwdpClient({"Mahgand Gauge": ApiError("NWDP 503", status_code=503)})
    wris_fake = _FakeWrisClient(lambda p, b: [_wris_row("2024-07-01T08:00:00", 55.5, "QOB")])
    df_fb = wrislib.discharge(
        "029-MAHGAND",
        start="2024-07-01",
        end="2024-07-05",
        catalog_url=cat_path,
        cache=False,
        progress=False,
        client=wris_fake,
        nwdp_client=nwdp_err,
    )
    assert df_fb.loc[0, "source"] == "wris"
    assert df_fb.attrs["sources"] == ["wris"]
    assert wris_fake.calls[0][1]["station_code"] == "029-MAHGAND "
    assert wris_fake.calls[0][1]["dataset"] == "DISCHARG"
    assert nwdp_err.select_calls[0]["state_hints"] == ("Gujarat", "Madhya Pradesh")

    nwdp_empty = _FakeNwdpClient({"Shimoga": []})
    wris_empty_fb = _FakeWrisClient(lambda p, b: [_wris_row("2024-07-02T08:00:00", 88.0, "IQ0")])
    df_empty_fb = wrislib.discharge(
        "001-CDBNG",
        start="2024-07-01",
        end="2024-07-05",
        catalog_url=cat_path,
        cache=False,
        progress=False,
        client=wris_empty_fb,
        nwdp_client=nwdp_empty,
    )
    assert df_empty_fb.loc[0, "mode"] == "Telemetric"
    assert len(wris_empty_fb.calls) == 1

    strict_wris = _FakeWrisClient(
        lambda p, b: (_ for _ in ()).throw(AssertionError("WRIS must not be called"))
    )
    with pytest.raises(ApiError, match="NWDP down"):
        wrislib.discharge(
            "NWDP-ONLY-1",
            start="2024-07-01",
            end="2024-07-05",
            catalog_url=cat_path,
            cache=False,
            progress=False,
            client=strict_wris,
            nwdp_client=_FakeNwdpClient({"Pune Bridge": ApiError("NWDP down", status_code=503)}),
        )
    with pytest.raises(DataNotAvailableError, match="No discharge observations"):
        wrislib.discharge(
            "NWDP-ONLY-1",
            start="2024-07-01",
            end="2024-07-05",
            catalog_url=cat_path,
            cache=False,
            progress=False,
            client=strict_wris,
            nwdp_client=_FakeNwdpClient({"Pune Bridge": []}),
        )
    assert strict_wris.calls == []

    wris_direct = _FakeWrisClient(lambda p, b: [_wris_row("2024-08-01T08:00:00", 22.0, "IQ0")])
    df_direct = wrislib.discharge(
        ["01 02 17 014", "UNLISTED-99"],
        start="2024-08-01",
        end="2024-08-05",
        catalog_url=cat_path,
        cache_dir=cache_dir,
        progress=False,
        client=wris_direct,
        nwdp_client=nwdp_empty,
    )
    assert set(df_direct["station_code"]) == {"01 02 17 014", "UNLISTED-99"}
    assert len(wris_direct.calls) == 2


def test_post_fetch_mode_filter_cache_collision_offline_and_boundaries(tmp_path: Path) -> None:
    cat_path = _write_engine_catalog(tmp_path / "discharge_catalog.parquet")
    bnd_dir = _write_boundary_fixture(tmp_path / "boundaries")
    cache_dir = tmp_path / "cache"

    mixed_wris = _FakeWrisClient(
        lambda p, b: [
            _wris_row("2024-07-01T08:00:00", 10.0, "QOB"),
            _wris_row("2024-07-01T09:00:00", 12.0, "IQ0"),
        ]
    )
    df_tele = wrislib.discharge(
        "01 02 17 014",
        start="2024-07-01",
        end="2024-07-05",
        mode="telemetric",
        catalog_url=cat_path,
        cache_dir=cache_dir,
        progress=False,
        client=mixed_wris,
    )
    assert list(df_tele["mode"]) == ["Telemetric"]
    assert len(mixed_wris.calls) == 1

    df_man = wrislib.discharge(
        "01 02 17 014",
        start="2024-07-01",
        end="2024-07-05",
        mode="manual",
        offline=True,
        catalog_url=cat_path,
        cache_dir=cache_dir,
        progress=False,
        client=mixed_wris,
    )
    assert list(df_man["mode"]) == ["Manual"]
    assert df_man.attrs["stations_cached"] == 1
    assert df_man.attrs["stations_fetched"] == 0

    with pytest.raises(DataNotAvailableError, match="Offline mode: missing 1 cached"):
        wrislib.discharge(
            "01 02 17 014",
            start="2024-07-01",
            end="2025-01-10",
            offline=True,
            catalog_url=cat_path,
            cache_dir=cache_dir,
            progress=False,
            client=mixed_wris,
        )

    nwdp_od = _FakeNwdpClient(
        {
            "Dash Station": [_nwdp_row("Dash Station", "10-07-2024 08:00", 11.0)],
            "Underscore Station": [_nwdp_row("Underscore Station", "10-07-2024 08:00", 99.0)],
        }
    )
    df_od = wrislib.discharge(
        state="Orissa",
        basin="Mahanadi",
        start="2024-07-01",
        end="2024-07-15",
        catalog_url=cat_path,
        boundary_url=bnd_dir,
        cache_dir=cache_dir,
        progress=False,
        nwdp_client=nwdp_od,
    )
    agency_idx = list(df_od.columns).index("agency")
    assert list(df_od.columns)[agency_idx + 1 : agency_idx + 5] == [
        "state", "district", "basin", "sub_basin"
    ]
    assert df_od.attrs["boundary_version"] == "2026"
    assert dict(zip(df_od["station_code"], df_od["discharge_cumecs"])) == {
        "A-B": pytest.approx(11.0),
        "A_B": pytest.approx(99.0),
    }

    df_a = wrislib.discharge(
        "A-B", start="2024-07-01", end="2024-07-15", offline=True,
        catalog_url=cat_path, cache_dir=cache_dir, progress=False,
    )
    df_b = wrislib.discharge(
        "A_B", start="2024-07-01", end="2024-07-15", offline=True,
        catalog_url=cat_path, cache_dir=cache_dir, progress=False,
    )
    assert df_a.loc[0, "discharge_cumecs"] == pytest.approx(11.0)
    assert df_b.loc[0, "discharge_cumecs"] == pytest.approx(99.0)

    with pytest.raises(AmbiguousLocationError, match="split"):
        wrislib.discharge(
            district="Bengaluru",
            start="2024-07-01",
            end="2024-07-15",
            catalog_url=cat_path,
            boundary_url=bnd_dir,
            cache_dir=cache_dir,
            progress=False,
        )


def test_cache_clear_preserves_user_files_and_non_clonable_session(tmp_path: Path) -> None:
    clear_nwdp_memory_cache()
    cat_path = _write_engine_catalog(tmp_path / "discharge_catalog.parquet")
    cache_dir = tmp_path / "cache"

    wrislib.discharge(
        "001-CDBNG",
        start="2024-07-01",
        end="2024-07-20",
        catalog_url=cat_path,
        cache_dir=cache_dir,
        progress=False,
        nwdp_client=_FakeNwdpClient({"Shimoga": [_nwdp_row("Shimoga", "15-07-2024 08:00", 75.0)]}),
    )

    user_note = cache_dir / "catalog" / "user_notes.txt"
    user_note.parent.mkdir(parents=True, exist_ok=True)
    user_note.write_text("keep me", encoding="utf-8")
    (cache_dir / "catalog" / "discharge_catalog.parquet").write_bytes(b"cat")
    (cache_dir / "catalog" / "discharge_catalog.meta.json").write_text("{}", encoding="utf-8")
    (cache_dir / "catalog" / "nwdp_resources.json").write_text("{}", encoding="utf-8")
    gw_keep = cache_dir / "groundwater" / "station" / "gw1" / "2024.parquet"
    gw_keep.parent.mkdir(parents=True, exist_ok=True)
    gw_keep.write_bytes(b"keep")

    wrislib.configure(cache_dir=cache_dir)
    try:
        removed_dis = wrislib.cache.clear("discharge")
        assert removed_dis >= 1
        assert list((cache_dir / "river_discharge").rglob("*.parquet")) == []
        assert "river_discharge" not in wrislib.cache.info()["datasets"]
        assert gw_keep.is_file()
        assert user_note.is_file()

        removed_cat = wrislib.cache.clear("catalog")
        assert removed_cat == 3
        assert not (cache_dir / "catalog" / "discharge_catalog.parquet").exists()
        assert not (cache_dir / "catalog" / "discharge_catalog.meta.json").exists()
        assert not (cache_dir / "catalog" / "nwdp_resources.json").exists()
        assert user_note.is_file()
    finally:
        wrislib.reset_config()

    observed_threads: set[int] = set()

    class _FakeResp:
        def __init__(self, payload: Any) -> None:
            self.status_code = 200
            self._payload = payload
            self.text = json.dumps(payload)
            self.content = self.text.encode("utf-8")

        def json(self) -> Any:
            return self._payload

        def close(self) -> None:
            return None

    class _CustomSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.proxies: dict[str, str] = {}

        def get(self, url: str, *, params: Any = None, **kwargs: Any) -> _FakeResp:
            observed_threads.add(threading.get_ident())
            if "package_show" in url:
                return _FakeResp(
                    {
                        "success": True,
                        "result": {
                            "resources": [
                                {
                                    "id": "r1",
                                    "name": "Odisha (2001 - 2025)",
                                    "url": "https://nwdp.nwic.gov.in/od.csv",
                                    "format": "CSV",
                                    "datastore_active": True,
                                }
                            ]
                        },
                    }
                )
            stn = json.loads(params["filters"])["Station"]
            return _FakeResp(
                {"success": True, "result": {"records": [_nwdp_row(stn, "10-07-2024 08:00", 33.0)], "total": 1}}
            )

        def close(self) -> None:
            return None

    non_clonable = NwdpClient(cache_dir=cache_dir, session=_CustomSession())
    df_seq = wrislib.discharge(
        ["A-B", "A_B"],
        start="2024-07-01",
        end="2024-07-15",
        max_workers=4,
        catalog_url=cat_path,
        cache=False,
        progress=False,
        nwdp_client=non_clonable,
    )
    assert set(df_seq["station_code"]) == {"A-B", "A_B"}
    assert observed_threads == {threading.get_ident()}
