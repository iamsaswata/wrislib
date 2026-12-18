from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import wrislib
from wrislib.core.client import WrisClient
from wrislib.discharge.nwdp import NwdpClient, clear_nwdp_memory_cache
from wrislib.exceptions import ApiError, DataNotAvailableError, GeoBlockError

_CAT_KEYS = (
    "station_code", "station_name", "agency", "state", "district",
    "basin", "sub_basin", "river", "latitude", "longitude", "mode", "source",
    "nwdp_package", "nwdp_station", "nwdp_filter_field", "nwdp_state_hint", "wris_station_code",
)


def _cat_row(*values: Any) -> dict[str, Any]:
    return dict(zip(_CAT_KEYS, values))


def _nwdp_row(station: str, dt: str, value: float) -> dict[str, Any]:
    return {
        "Station": station,
        "Data Acquisition Time": dt,
        "Manual Daily River Water Discharge (m3/sec)": str(value),
    }


def _wris_row(dt: str, value: float, dt_code: str = "QOB") -> dict[str, Any]:
    return {"dataTime": dt, "dataValue": value, "unitCode": "m3/sec", "datatypeCode": dt_code}


class _FakeNwdp:
    def __init__(self, rows_by_stn: dict[str, Any]) -> None:
        self.rows_by_stn = rows_by_stn
        self.fetch_calls: list[str] = []

    def select_resources(self, package_id: str, **kwargs: Any) -> list[dict[str, Any]]:
        return [{"id": f"{package_id}-r1", "url": "https://nwdp.nwic.gov.in/r1.csv"}]

    def fetch_station_records(self, res: dict[str, Any], **kwargs: Any) -> list[dict[str, Any]]:
        stn = str(kwargs["filter_value"])
        self.fetch_calls.append(stn)
        entry = self.rows_by_stn.get(stn, [])
        if isinstance(entry, Exception):
            raise entry
        return list(entry)


class _FakeWris:
    def __init__(self, handler: Any) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._handler = handler

    def post_master(self, path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        self.calls.append((path, dict(body)))
        return self._handler(path, body)

    def close(self) -> None:
        return None


def test_partial_year_nwdp_falls_back_per_missing_year_with_client_and_no_cache_poisoning(
    tmp_path: Path,
) -> None:
    cat = tmp_path / "cat.parquet"
    pd.DataFrame(
        [
            _cat_row(
                "016-ukdpune", "Daund", "CWC", "Maharashtra", "Pune",
                "Krishna", "Bhima Upper", "Bhima", 18.46, 74.58,
                "Manual", "nwdp", "cwc-manual", "Daund", "Station", "Maharashtra", "016-ukdpune",
            )
        ]
    ).to_parquet(cat, index=False)
    cache_dir = tmp_path / "cache"
    nwdp = _FakeNwdp(
        {
            "Daund": [
                _nwdp_row("Daund", "15-06-2024 08:00", 50.0),
                _nwdp_row("Daund", "15-06-2025 08:00", 60.0),
            ]
        }
    )
    wris = _FakeWris(
        lambda p, b: [
            _wris_row("2024-06-15T08:00:00", 50.0),
            _wris_row("2025-06-15T08:00:00", 60.0),
            _wris_row("2026-06-15T08:00:00", 70.0),
        ]
    )
    df = wrislib.discharge(
        "016-ukdpune",
        start="2024-01-01",
        end="2026-12-31",
        catalog_url=cat,
        cache_dir=cache_dir,
        progress=False,
        nwdp_client=nwdp,
        client=wris,
    )
    assert sorted(df["datetime"].dt.year.unique().tolist()) == [2024, 2025, 2026]
    assert len(wris.calls) == 1
    assert wris.calls[0][1]["starttime"] == "2026-01-01"
    assert df.loc[df["datetime"].dt.year == 2026, "source"].tolist() == ["wris"]
    assert df.loc[df["datetime"].dt.year == 2024, "source"].tolist() == ["nwdp"]

    df_2026 = wrislib.discharge(
        "016-ukdpune",
        start="2026-01-01",
        end="2026-12-31",
        offline=True,
        catalog_url=cat,
        cache_dir=cache_dir,
        progress=False,
    )
    assert len(df_2026) == 1
    assert df_2026.loc[0, "discharge_cumecs"] == pytest.approx(70.0)


def test_global_no_proxy_skips_wris_fallback_after_clean_nwdp_and_geoblock_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat = tmp_path / "cat.parquet"
    pd.DataFrame(
        [
            _cat_row(
                "OD-INACTIVE", "OldGauge", "Odisha SW", "Odisha", "Cuttack",
                "Brahmani", "Lower", "Brahmani", 20.8, 86.2,
                "Manual", "nwdp", "od-manual", "OldGauge", "Station", "Odisha", "OD-INACTIVE",
            ),
            _cat_row(
                "OD-ACTIVE", "LiveGauge", "CWC", "Odisha", "Cuttack",
                "Brahmani", "Lower", "Brahmani", 20.9, 86.3,
                "Manual", "nwdp", "cwc-manual", "LiveGauge", "Station", "Odisha", "OD-ACTIVE",
            ),
            _cat_row(
                "WRIS-ONLY", "WrisOnly", "CWC", "Odisha", "Cuttack",
                "Brahmani", "Lower", "Brahmani", 21.0, 86.4,
                "Telemetric", "wris", None, None, None, None, "WRIS-ONLY",
            ),
        ]
    ).to_parquet(cat, index=False)

    monkeypatch.delenv("WRIS_PROXY", raising=False)
    wrislib.reset_config()

    def _forbid_wris(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("WrisClient must not be called without proxy/client on clean NWDP")

    monkeypatch.setattr(WrisClient, "__init__", _forbid_wris)
    nwdp = _FakeNwdp(
        {
            "OldGauge": [],
            "LiveGauge": [_nwdp_row("LiveGauge", "10-07-2026 08:00", 88.0)],
        }
    )
    df = wrislib.discharge(
        ["OD-INACTIVE", "OD-ACTIVE"],
        start="2026-07-01",
        end="2026-07-15",
        catalog_url=cat,
        cache=False,
        progress=False,
        nwdp_client=nwdp,
    )
    assert list(df["station_code"]) == ["OD-ACTIVE"]
    assert df.loc[0, "discharge_cumecs"] == pytest.approx(88.0)

    geoblocked_wris = _FakeWris(lambda p, b: (_ for _ in ()).throw(GeoBlockError("blocked")))
    cache_geo = tmp_path / "cache_geo"
    nwdp_partial = _FakeNwdp(
        {"LiveGauge": [_nwdp_row("LiveGauge", "10-07-2025 08:00", 44.0)]}
    )
    df_geo = wrislib.discharge(
        "OD-ACTIVE",
        start="2025-07-01",
        end="2026-07-15",
        catalog_url=cat,
        cache_dir=cache_geo,
        progress=False,
        nwdp_client=nwdp_partial,
        client=geoblocked_wris,
    )
    assert len(df_geo) == 1
    assert df_geo.loc[0, "datetime"].year == 2025
    manifest = json.loads((cache_geo / "manifest.json").read_text(encoding="utf-8"))
    assert not any("2026.parquet" in k for k in manifest["entries"])

    with pytest.raises(GeoBlockError, match="blocked"):
        wrislib.discharge(
            "WRIS-ONLY",
            start="2026-07-01",
            end="2026-07-15",
            catalog_url=cat,
            cache=False,
            progress=False,
            client=geoblocked_wris,
        )

    with pytest.raises(GeoBlockError, match="blocked"):
        wrislib.discharge(
            "OD-ACTIVE",
            start="2026-07-01",
            end="2026-07-15",
            catalog_url=cat,
            cache=False,
            progress=False,
            nwdp_client=_FakeNwdp({"LiveGauge": ApiError("NWDP 503", status_code=503)}),
            client=geoblocked_wris,
        )


def test_mode_filter_on_area_query_skips_mismatched_nwdp_keeps_wris(tmp_path: Path) -> None:
    cat = tmp_path / "cat_mode.parquet"
    pd.DataFrame(
        [
            _cat_row(
                "MAN-1", "ManStn", "CWC", "Karnataka", "Shivamogga",
                "Krishna", "SB1", "Tunga", 13.9, 75.5,
                "Manual", "nwdp", "cwc-man", "ManStn", "Station", "Karnataka", None,
            ),
            _cat_row(
                "TEL-1", "TelStn", "CWC", "Karnataka", "Shivamogga",
                "Krishna", "SB1", "Tunga", 13.9, 75.5,
                "Telemetric", "nwdp", "cwc-tel", "TelStn", "Station", "Karnataka", None,
            ),
            _cat_row(
                "WRIS-MIX", "MixStn", "CWC", "Karnataka", "Shivamogga",
                "Krishna", "SB1", "Tunga", 13.9, 75.5,
                "Manual", "wris", None, None, None, None, "WRIS-MIX",
            ),
        ]
    ).to_parquet(cat, index=False)
    cache_dir = tmp_path / "cache_mode"
    nwdp = _FakeNwdp(
        {
            "ManStn": [_nwdp_row("ManStn", "10-07-2024 08:00", 50.0)],
            "TelStn": [_nwdp_row("TelStn", "10-07-2024 08:00", 60.0)],
        }
    )
    wris = _FakeWris(lambda p, b: [_wris_row("2024-07-10T09:00:00", 70.0, "IQ0")])
    df_tel = wrislib.discharge(
        river="Tunga",
        mode="telemetric",
        start="2024-07-01",
        end="2024-07-31",
        catalog_url=cat,
        cache_dir=cache_dir,
        progress=False,
        nwdp_client=nwdp,
        client=wris,
    )
    assert nwdp.fetch_calls == ["TelStn"]
    assert df_tel.attrs["stations_requested"] == 2
    assert set(df_tel["station_code"]) == {"TEL-1", "WRIS-MIX"}

    df_off = wrislib.discharge(
        river="Tunga",
        mode="telemetric",
        start="2024-07-01",
        end="2024-07-31",
        offline=True,
        catalog_url=cat,
        cache_dir=cache_dir,
        progress=False,
    )
    assert set(df_off["station_code"]) == {"TEL-1", "WRIS-MIX"}


def test_nwdp_code_never_routed_to_wris_on_missing_or_incomplete_catalog(tmp_path: Path) -> None:
    wris = _FakeWris(lambda p, b: [])
    with pytest.raises(DataNotAvailableError):
        wrislib.discharge(
            "NWDP-MH-3289EBCD",
            start="2024-07-01",
            end="2024-07-15",
            catalog_url=tmp_path / "missing_catalog.parquet",
            cache_dir=tmp_path / "c1",
            progress=False,
            client=wris,
        )
    assert wris.calls == []
    assert not (tmp_path / "c1" / "manifest.json").exists()

    cat = tmp_path / "cat.parquet"
    pd.DataFrame(
        [
            _cat_row(
                "001-CDBNG", "Shimoga", "CWC", "Karnataka", "Shivamogga",
                "Krishna", "SB1", "Krishna", 13.9, 75.5,
                "Manual", "nwdp", "cwc-man", "Shimoga", "Station", "Karnataka", "001-CDBNG",
            )
        ]
    ).to_parquet(cat, index=False)
    with pytest.raises(DataNotAvailableError, match="cannot be queried on WRIS"):
        wrislib.discharge(
            "NWDP-UNKNOWN-999",
            start="2024-07-01",
            end="2024-07-15",
            catalog_url=cat,
            cache=False,
            progress=False,
            client=wris,
        )
    assert wris.calls == []


def test_refresh_true_pre_refreshes_distinct_packages_once(tmp_path: Path) -> None:
    clear_nwdp_memory_cache()
    cat = tmp_path / "cat_ref.parquet"
    pd.DataFrame(
        [
            _cat_row(
                "S1", "Stn1", "CWC", "Maharashtra", "Pune",
                "Krishna", "SB1", "Bhima", 18.5, 73.8,
                "Manual", "nwdp", "pkg-shared", "Stn1", "Station", "Maharashtra", None,
            ),
            _cat_row(
                "S2", "Stn2", "CWC", "Maharashtra", "Pune",
                "Krishna", "SB1", "Bhima", 18.6, 73.9,
                "Manual", "nwdp", "pkg-shared", "Stn2", "Station", "Maharashtra", None,
            ),
        ]
    ).to_parquet(cat, index=False)

    pkg_show_calls = {"n": 0}

    class _Resp:
        def __init__(self, payload: Any) -> None:
            self.status_code = 200
            self._payload = payload
            self.text = json.dumps(payload)
            self.content = self.text.encode("utf-8")

        def json(self) -> Any:
            return self._payload

        def close(self) -> None:
            return None

    class _Sess:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.proxies: dict[str, str] = {}

        def get(self, url: str, *, params: Any = None, **kwargs: Any) -> _Resp:
            if "package_show" in url:
                pkg_show_calls["n"] += 1
                return _Resp(
                    {
                        "success": True,
                        "result": {
                            "resources": [
                                {
                                    "id": "r1",
                                    "name": "Maharashtra (2001 - 2025)",
                                    "url": "https://x/mh.csv",
                                    "format": "CSV",
                                    "datastore_active": True,
                                }
                            ]
                        },
                    }
                )
            stn = json.loads(params["filters"])["Station"]
            return _Resp(
                {
                    "success": True,
                    "result": {"records": [_nwdp_row(stn, "10-07-2024 08:00", 10.0)], "total": 1},
                }
            )

        def close(self) -> None:
            return None

    nwdp = NwdpClient(cache_dir=tmp_path / "cache", session=_Sess())
    df = wrislib.discharge(
        ["S1", "S2"],
        start="2024-07-01",
        end="2024-07-15",
        refresh=True,
        max_workers=2,
        catalog_url=cat,
        cache_dir=tmp_path / "cache",
        progress=False,
        nwdp_client=nwdp,
    )
    assert set(df["station_code"]) == {"S1", "S2"}
    assert pkg_show_calls["n"] == 1
