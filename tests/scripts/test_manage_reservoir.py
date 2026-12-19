from __future__ import annotations

import ast
import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_SCRIPTS_DIR: Path = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import manage_reservoir

_SAMPLE_PARQUET_SCRIPT = """from __future__ import annotations

HEADER_CONST = 1

NAME_ALIAS_MAP: dict[str, str] = {
    "PANCHAT": "PANCHET HILL",
    "BHIMA": "BHIMA UJJAINI",
}

FOOTER_CONST = 2
"""


def _write_cwc_fixture(path: Path) -> Path:
    payload = {
        "version": 1,
        "source": "cwc_rsms_wris_ffs",
        "compiled_at": "2026-12-08",
        "reservoir_count": 2,
        "reservoirs": [
            {
                "reservoir_id": "D00390", "rsms_id": 146, "name": "Aliyar", "rsms_name": "ALIYAR",
                "wris_name": "Aliyar Reservoir", "ffs_station_code_raw": None,
                "ffs_station_code": None, "ffs_type": None, "state": "Tamil Nadu",
                "district": "Coimbatore", "basin": "West flowing rivers from Tadri to Kanyakumari",
                "basin_wris": "West flowing rivers from Tadri to Kanyakumari Basin",
                "sub_basin": "Varrar and others", "latitude": 10.480842, "longitude": 76.966908,
                "frl_m": 320.04, "dsl_m": 200.0, "live_cap_bcm": 0.095, "gross_cap_bcm": 0.109,
                "dead_cap_bcm": 0.014, "wris_min_date": "2000-01-01",
                "wris_max_date": "2024-05-26", "storage_curve_step": False, "aliases": [],
            },
            {
                "reservoir_id": "D04310", "rsms_id": 59, "name": "Almatti", "rsms_name": "ALMATTI",
                "wris_name": "Almatti Reservoir", "ffs_station_code_raw": "001-LKDHYD",
                "ffs_station_code": "001-LKDHYD", "ffs_type": "Inflow", "state": "Karnataka",
                "district": "Bagalkot", "basin": "Krishna", "basin_wris": "Krishna Basin",
                "sub_basin": "Krishna Upper", "latitude": 16.3314, "longitude": 75.887,
                "frl_m": 519.6, "dsl_m": None, "live_cap_bcm": 3.105, "gross_cap_bcm": 3.105,
                "dead_cap_bcm": 0.0, "wris_min_date": "2002-04-01",
                "wris_max_date": "2025-07-10", "storage_curve_step": False, "aliases": [],
            },
        ],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def _write_ffs_fixture(path: Path) -> Path:
    payload = {
        "version": 1,
        "source": "cwc_ffs_inflow",
        "station_count": 2,
        "stations": [
            {
                "station_code_raw": "001-LKDHYD", "station_code": "001-LKDHYD",
                "reservoir_id": "D04310", "name": "Almatti", "ffs_name": "Almatti Reservoir",
                "state": "Karnataka", "district": "Bagalkot", "basin": "Krishna",
                "river": "Krishna", "latitude": 16.33, "longitude": 75.88,
                "frl_m": 519.6, "mwl_m": 519.6, "ffs_type": "Inflow",
                "aliases": ["Almatti Reservoir"],
            },
            {
                "station_code_raw": "005-DDASL\t", "station_code": "005-DDASL",
                "reservoir_id": None, "name": "Bansagar", "ffs_name": "Bansagar Dam",
                "state": "Madhya Pradesh", "district": "Shahdol", "basin": "Ganga",
                "river": "Sone", "latitude": 24.19, "longitude": 81.28,
                "frl_m": 341.64, "mwl_m": None, "ffs_type": "Inflow",
                "aliases": ["Bansagar Dam"],
            },
        ],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


class _FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        return self._payload


class _FakeSession:
    def __init__(self, pages: dict[int, Any]) -> None:
        self.pages = pages
        self.calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def get(
        self, url: str, *, headers: dict[str, str], params: dict[str, Any], timeout: int
    ) -> _FakeResponse:
        self.calls.append((url, dict(headers), dict(params)))
        return _FakeResponse(self.pages.get(int(params["page"]), {"ok": True, "rows": []}))

    def close(self) -> None:
        return None


def test_add_alias_happy_path_idempotency_and_errors(tmp_path: Path) -> None:
    cwc_path = _write_cwc_fixture(tmp_path / "reservoirs_cwc.json")
    script_path = tmp_path / "build_cwc_weekly_parquet.py"
    script_path.write_text(_SAMPLE_PARQUET_SCRIPT, encoding="utf-8")

    res = manage_reservoir.add_alias(
        "Aliyar (Dam)!", "aliyar", cwc_path=cwc_path, parquet_script_path=script_path
    )
    assert res["action"] == "add_alias"
    assert res["changed"] is True
    assert res["alias"] == "ALIYARDAM"
    assert res["target"] == "ALIYAR"
    assert '"ALIYARDAM": "ALIYAR",' in res["sync_note"]

    updated = script_path.read_text(encoding="utf-8")
    ast.parse(updated)
    assert "HEADER_CONST = 1" in updated and "FOOTER_CONST = 2" in updated
    assert (
        updated.index('"ALIYARDAM": "ALIYAR",')
        < updated.index('"BHIMA": "BHIMA UJJAINI",')
        < updated.index('"PANCHAT": "PANCHET HILL",')
    )

    res_dup = manage_reservoir.add_alias(
        "aliyar dam", "D00390", cwc_path=cwc_path, parquet_script_path=script_path
    )
    assert res_dup["changed"] is False
    assert script_path.read_text(encoding="utf-8") == updated

    with pytest.raises(ValueError, match="already maps"):
        manage_reservoir.add_alias(
            "ALIYARDAM", "Almatti", cwc_path=cwc_path, parquet_script_path=script_path
        )
    with pytest.raises(ValueError, match="not found"):
        manage_reservoir.add_alias(
            "NEWALIAS", "Nonexistent Dam", cwc_path=cwc_path, parquet_script_path=script_path
        )
    with pytest.raises(ValueError, match="alphanumeric"):
        manage_reservoir.add_alias(
            "---", "Aliyar", cwc_path=cwc_path, parquet_script_path=script_path
        )


def test_add_reservoir_happy_path_and_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cwc_path = _write_cwc_fixture(tmp_path / "reservoirs_cwc.json")
    rebuild_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        manage_reservoir, "_rebuild_downstream", lambda **kw: rebuild_calls.append(kw)
    )

    res = manage_reservoir.add_reservoir(
        name="Alpha Dam", state="Karnataka", basin="Krishna", reservoir_id="D99999",
        district="Mysuru", sub_basin="Krishna Upper", frl_m=410.5, live_cap_bcm=0.75,
        lat=12.42, lon=76.57, cwc_path=cwc_path,
    )
    assert res["action"] == "add_reservoir"
    assert res["changed"] is True
    assert res["reservoir_count"] == 3
    assert len(rebuild_calls) == 1

    saved = json.loads(cwc_path.read_text(encoding="utf-8"))
    assert saved["reservoir_count"] == 3
    assert [r["name"] for r in saved["reservoirs"]] == ["Aliyar", "Almatti", "Alpha Dam"]
    added = saved["reservoirs"][2]
    assert added["reservoir_id"] == "D99999"
    assert added["rsms_name"] == "ALPHA DAM"
    assert added["basin"] == "Krishna"
    assert added["basin_wris"] == "Krishna Basin"
    assert added["frl_m"] == pytest.approx(410.5)
    assert added["live_cap_bcm"] == pytest.approx(0.75)
    assert added["latitude"] == pytest.approx(12.42)
    assert added["longitude"] == pytest.approx(76.57)

    with pytest.raises(ValueError, match="Duplicate reservoir_id"):
        manage_reservoir.add_reservoir(
            name="Other Dam", state="Goa", basin="Krishna", reservoir_id="d99999",
            cwc_path=cwc_path, skip_rebuild=True,
        )
    with pytest.raises(ValueError, match="Duplicate reservoir"):
        manage_reservoir.add_reservoir(
            name="  alpha   dam ", state="karnataka", basin="Krishna", reservoir_id="D88888",
            cwc_path=cwc_path, skip_rebuild=True,
        )


def test_check_ffs_and_sync_ffs_paginated_filtering_and_idempotency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cwc_path = _write_cwc_fixture(tmp_path / "reservoirs_cwc.json")
    ffs_path = _write_ffs_fixture(tmp_path / "reservoirs_ffs.json")
    original_stations = copy.deepcopy(json.loads(ffs_path.read_text(encoding="utf-8"))["stations"])

    pages = {
        0: {
            "ok": True,
            "rows": [
                {"stationCode": "001-LKDHYD", "name": "Almatti", "stationType": "Inflow", "reservoir": True, "floodForecast": True},
                {"stationCode": "005-DDASL ", "name": "Bansagar", "stationType": "Inflow", "reservoir": True, "floodForecast": True},
                {"stationCode": "RIV-001", "name": "River Gauge", "stationType": "Level", "reservoir": False, "floodForecast": True},
                {"stationCode": "BASE-001", "name": "Base Dam", "stationType": "Base", "reservoir": True, "floodForecast": False},
                {"stationCode": "004-ALMA", "name": "DuplicateAlmattiDam", "reservoir": True, "floodForecastStaticStationCode": None},
                {"stationCode": "5635", "name": "65664", "reservoir": False, "floodForecastStaticStationCode": {"type": "Inflow"}},
            ],
        },
        1: {
            "ok": True,
            "rows": [
                {
                    "stationCode": "NEW-901 ", "stationName": "Narmada Sagar Reservoir",
                    "name": "Narmada Sagar", "reservoir": True,
                    "floodForecastStaticStationCode": {"type": "Inflow", "frl": 262.13, "mwl": 264.0},
                    "stateCode": {"name": "Madhya Pradesh"},
                    "districtId": {"name": "Khandwa"}, "basin": {"name": "Narmada"},
                    "localRiver": {"name": "Narmada"}, "lat": 22.28, "lon": 76.47,
                },
                {"stationCode": "NEW-901", "name": "Narmada Sagar Dup", "stationType": "Inflow", "reservoir": True, "floodForecast": True},
            ],
        },
        2: {"ok": True, "rows": []},
    }

    check_session = _FakeSession(pages)
    checked = manage_reservoir.check_ffs(
        "https://relay.example.com/", "secret-token",
        ffs_path=ffs_path, cwc_path=cwc_path, session=check_session,
    )
    assert checked["action"] == "check_ffs"
    assert checked["existing_count"] == 2
    assert checked["new_count"] == 1
    assert len(check_session.calls) == 3
    assert check_session.calls[0][0] == "https://relay.example.com/ffs-stations"
    assert check_session.calls[0][1]["Authorization"] == "Bearer secret-token"
    assert check_session.calls[0][2]["type"] == "Inflow"
    new_entry = checked["new_stations"][0]
    assert new_entry["station_code_raw"] == "NEW-901 "
    assert new_entry["station_code"] == "NEW-901"
    assert new_entry["name"] == "Narmada Sagar"
    assert new_entry["state"] == "Madhya Pradesh"
    assert new_entry["basin"] == "Narmada"
    assert new_entry["frl_m"] == pytest.approx(262.13)
    assert new_entry["mwl_m"] == pytest.approx(264.0)
    assert new_entry["aliases"] == ["Narmada Sagar Reservoir"]

    rebuild_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        manage_reservoir, "_rebuild_downstream", lambda **kw: rebuild_calls.append(kw)
    )
    synced = manage_reservoir.sync_ffs(
        "https://relay.example.com", "secret-token",
        ffs_path=ffs_path, cwc_path=cwc_path, session=_FakeSession(pages),
    )
    assert synced["action"] == "sync_ffs"
    assert synced["changed"] is True
    assert synced["station_count"] == 3
    assert len(rebuild_calls) == 1

    saved = json.loads(ffs_path.read_text(encoding="utf-8"))
    assert saved["station_count"] == 3
    assert [s["name"] for s in saved["stations"]] == ["Almatti", "Bansagar", "Narmada Sagar"]
    assert saved["stations"][0] == original_stations[0]
    assert saved["stations"][1] == original_stations[1]

    synced_again = manage_reservoir.sync_ffs(
        "https://relay.example.com", "secret-token",
        ffs_path=ffs_path, cwc_path=cwc_path, session=_FakeSession(pages),
    )
    assert synced_again["changed"] is False
    assert synced_again["new_count"] == 0
    assert len(rebuild_calls) == 1

    with pytest.raises(RuntimeError, match="Relay /ffs-stations error"):
        manage_reservoir.check_ffs(
            "https://relay.example.com", "secret-token",
            ffs_path=ffs_path, cwc_path=cwc_path,
            session=_FakeSession({0: {"ok": False, "error": "boom"}}),
        )
    with pytest.raises(ValueError, match="required"):
        manage_reservoir.check_ffs("", "", ffs_path=ffs_path, cwc_path=cwc_path)


def test_cli_main_json_output_and_error_exit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cwc_path = _write_cwc_fixture(tmp_path / "reservoirs_cwc.json")
    argv = [
        "--action", "add_reservoir", "--name", "Beta Dam", "--state", "Kerala",
        "--basin", "Cauvery", "--reservoir-id", "D77777",
        "--cwc-json", str(cwc_path), "--skip-rebuild",
    ]
    assert manage_reservoir.main(argv) == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["changed"] is True and parsed["reservoir_id"] == "D77777"

    assert manage_reservoir.main(argv) == 1
    assert "ERROR:" in capsys.readouterr().err
