from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from wrislib.exceptions import ApiError

_SCRIPTS_DIR: Path = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import build_agencies


class FakeAgencyWrisClient:
    def __init__(
        self,
        *,
        dataset_handler: Any = None,
        raw_handler: Any = None,
        master_handler: Any = None,
    ) -> None:
        self.dataset_calls: list[tuple[str, dict[str, Any]]] = []
        self.raw_calls: list[tuple[str, dict[str, Any] | None]] = []
        self.master_calls: list[tuple[str, dict[str, Any]]] = []
        self._dataset_handler = dataset_handler
        self._raw_handler = raw_handler
        self._master_handler = master_handler

    def post_dataset(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        self.dataset_calls.append((path, dict(params)))
        if self._dataset_handler is None:
            return []
        return self._dataset_handler(path, params)

    def post_raw_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        empty_on_500_markers: tuple[str, ...] = (),
    ) -> Any:
        self.raw_calls.append((path, json_body))
        if self._raw_handler is None:
            return []
        return self._raw_handler(path, json_body, empty_on_500_markers)

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        self.master_calls.append((path, dict(json_body)))
        if self._master_handler is None:
            return []
        return self._master_handler(path, json_body)

    def close(self) -> None:
        return None


def test_build_agencies_cli_offline_rebuild(tmp_path: Path) -> None:
    catalog_path = tmp_path / "station_catalog.parquet"
    pd.DataFrame(
        [
            {"dataset": "groundwater", "state": "Orissa", "agency": "Odisha GW"},
            {"dataset": "groundwater", "state": "Odisha", "agency": "CGWB"},
            {"dataset": "groundwater", "state": "Odisha", "agency": "CGWB"},
            {"dataset": "groundwater", "state": "Goa", "agency": "CGWB"},
            {"dataset": "reservoir", "state": "Goa", "agency": "IGNORED_NON_GW"},
        ]
    ).to_parquet(catalog_path, index=False)

    out_path = tmp_path / "agencies.json"
    exit_code = build_agencies.main(
        [
            "--catalog",
            str(catalog_path),
            "--out",
            str(out_path),
            "--skip-network",
        ]
    )
    assert exit_code == 0
    assert out_path.exists()

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["datasets"]["groundwater"] == [
        {"agency": "CGWB", "state": "Goa"},
        {"agency": "CGWB", "state": "Odisha"},
        {"agency": "Odisha GW", "state": "Odisha"},
    ]
    res_entries = payload["datasets"]["reservoir"]
    assert len(res_entries) == 24
    assert all(row["agency"] == "CWC" for row in res_entries)
    ops_entries = payload["datasets"]["reservoir_operations"]
    assert len(ops_entries) == 22
    assert all(row["agency"] == "CWC" for row in ops_entries)

    seeded_res = list(res_entries) + [{"agency": "APWRIMS", "state": "Andhra Pradesh"}]
    payload["datasets"]["reservoir"] = seeded_res
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    exit_code_2 = build_agencies.main(
        [
            "--catalog",
            str(catalog_path),
            "--out",
            str(out_path),
            "--skip-network",
        ]
    )
    assert exit_code_2 == 0
    payload_2 = json.loads(out_path.read_text(encoding="utf-8"))
    res_pairs_2 = {(r["state"], r["agency"]) for r in payload_2["datasets"]["reservoir"]}
    assert ("Andhra Pradesh", "APWRIMS") in res_pairs_2
    assert len(res_pairs_2) == 25


def test_build_agencies_live_probe_filters_broken_gw_and_verifies_reservoir(
    tmp_path: Path,
) -> None:
    catalog_path = tmp_path / "station_catalog.parquet"
    pd.DataFrame(
        [{"dataset": "groundwater", "state": "Bihar", "agency": "CGWB"}]
    ).to_parquet(catalog_path, index=False)

    cp_dir = tmp_path / "checkpoints"
    cp_dir.mkdir()
    (cp_dir / "bihar__araria__agencies.json").write_text(
        json.dumps(["CGWB", "Bihar GW"]),
        encoding="utf-8",
    )
    (cp_dir / "assam__goalpara__agencies.json").write_text(
        json.dumps(["Assam"]),
        encoding="utf-8",
    )

    def dataset_handler(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        if params.get("agencyName") == "Assam":
            raise ApiError('An error occurred: For input string: "GGZ"', status_code=500)
        if params.get("agencyName") == "Bihar GW":
            return [{"stationCode": "BHGW-0019"}]
        return []

    def raw_handler(
        path: str,
        json_body: dict[str, Any] | None,
        empty_markers: tuple[str, ...],
    ) -> list[dict[str, Any]]:
        stn = (json_body or {}).get("stnVal", {})
        ag = stn.get("Agencyname")
        parent = stn.get("Parent")
        if ag == "All":
            return [
                {"Parent": "Andhra Pradesh", "Agency Name": "APWRIMS"},
                {"Parent": "Orissa", "Agency Name": "APWRIMS"},
                {"Parent": "Jammu & Kashmir", "Agency Name": "CWC"},
                {"Parent": "Gujarat", "Agency Name": "BrokenAgency"},
            ]
        if ag == "APWRIMS" and parent in {"Andhra Pradesh", "Orissa"}:
            return [{"Parent": parent, "Agency Name": "APWRIMS"}]
        return []

    fake_client = FakeAgencyWrisClient(
        dataset_handler=dataset_handler,
        raw_handler=raw_handler,
    )
    payload = build_agencies.build_agencies_payload(
        catalog=catalog_path,
        checkpoints=cp_dir,
        skip_network=False,
        client=fake_client,
    )

    gw_pairs = {(r["state"], r["agency"]) for r in payload["datasets"]["groundwater"]}
    assert gw_pairs == {("Bihar", "Bihar GW"), ("Bihar", "CGWB")}

    res_pairs = {(r["state"], r["agency"]) for r in payload["datasets"]["reservoir"]}
    assert ("Andhra Pradesh", "APWRIMS") in res_pairs
    assert ("Odisha", "APWRIMS") in res_pairs
    assert ("Gujarat", "BrokenAgency") not in res_pairs
    assert ("Jammu & Kashmir", "CWC") not in res_pairs


def test_build_agencies_requires_and_joins_boundaries_stations(tmp_path: Path) -> None:
    catalog_path = tmp_path / "groundwater_catalog.parquet"
    pd.DataFrame(
        [
            {"station_code": "ST1", "agency": "CGWB"},
            {"station_code": "ST2", "agency": "Mizoram"},
            {"station_code": "ST3", "agency": "CGWB"},
        ]
    ).to_parquet(catalog_path, index=False)

    boundaries_path = tmp_path / "boundaries_2026_stations.parquet"
    pd.DataFrame(
        [
            {"station_code": "ST1", "state": "Ladakh", "district": "Leh", "basin": "Indus", "sub_basin": "Indus Upper"},
            {"station_code": "ST2", "state": "Mizoram", "district": "Aizawl", "basin": "Barak", "sub_basin": "Barak"},
            {
                "station_code": "ST3",
                "state": "The Dadra and Nagar Haveli and Daman and Diu",
                "district": "Dadra and Nagar Haveli",
                "basin": "West Flowing",
                "sub_basin": "West Flowing",
            },
        ]
    ).to_parquet(boundaries_path, index=False)

    out_path = tmp_path / "agencies.json"
    with pytest.raises(ValueError, match="boundaries-stations"):
        build_agencies.main(
            [
                "--catalog",
                str(catalog_path),
                "--out",
                str(out_path),
                "--skip-network",
            ]
        )

    rc = build_agencies.main(
        [
            "--catalog",
            str(catalog_path),
            "--boundaries-stations",
            str(boundaries_path),
            "--out",
            str(out_path),
            "--skip-network",
        ]
    )
    assert rc == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["datasets"]["groundwater"] == [
        {"agency": "CGWB", "state": "Ladakh"},
        {"agency": "Mizoram", "state": "Mizoram"},
        {"agency": "CGWB", "state": "The Dadra and Nagar Haveli and Daman and Diu"},
    ]


def test_build_agencies_discharge_catalog_and_preserve(tmp_path: Path) -> None:
    discharge_path = tmp_path / "discharge_catalog.parquet"
    pd.DataFrame(
        [
            {"station_code": "D1", "state": "Orissa", "agency": "Odisha SW"},
            {"station_code": "D2", "state": "Odisha", "agency": "CWC"},
            {"station_code": "D3", "state": "Jammu and Kashmir", "agency": "CWC"},
            {"station_code": "D4", "state": "Ladakh", "agency": "CWC"},
        ]
    ).to_parquet(discharge_path, index=False)

    out_path = tmp_path / "agencies.json"
    rc = build_agencies.main(
        [
            "--discharge-catalog",
            str(discharge_path),
            "--out",
            str(out_path),
            "--skip-network",
        ]
    )
    assert rc == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["datasets"]["river_discharge"] == [
        {"agency": "CWC", "state": "Jammu and Kashmir"},
        {"agency": "CWC", "state": "Ladakh"},
        {"agency": "CWC", "state": "Odisha"},
        {"agency": "Odisha SW", "state": "Odisha"},
    ]

    rc_2 = build_agencies.main(["--out", str(out_path), "--skip-network"])
    assert rc_2 == 0
    payload_2 = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload_2["datasets"]["river_discharge"] == payload["datasets"]["river_discharge"]

    bad_path = tmp_path / "bad_discharge.parquet"
    pd.DataFrame([{"station_code": "D1", "state": "Odisha"}]).to_parquet(bad_path, index=False)
    with pytest.raises(ValueError, match="missing required"):
        build_agencies.main(
            [
                "--discharge-catalog",
                str(bad_path),
                "--out",
                str(out_path),
                "--skip-network",
            ]
        )


def test_build_agencies_swq_catalog_and_preserve(tmp_path: Path) -> None:
    swq_path = tmp_path / "swq_catalog.parquet"
    pd.DataFrame(
        [
            {"station_code": "S1", "state": "Orissa", "agency": "CPCB"},
            {"station_code": "S2", "state": "Odisha", "agency": "CWC"},
            {"station_code": "S3", "state": "Maharashtra", "agency": "Maharashtra SW"},
        ]
    ).to_parquet(swq_path, index=False)

    out_path = tmp_path / "agencies.json"
    rc = build_agencies.main(
        [
            "--swq-catalog",
            str(swq_path),
            "--out",
            str(out_path),
            "--skip-network",
        ]
    )
    assert rc == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["datasets"]["swq"] == [
        {"agency": "Maharashtra SW", "state": "Maharashtra"},
        {"agency": "CPCB", "state": "Odisha"},
        {"agency": "CWC", "state": "Odisha"},
    ]

    rc_2 = build_agencies.main(["--out", str(out_path), "--skip-network"])
    assert rc_2 == 0
    payload_2 = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload_2["datasets"]["swq"] == payload["datasets"]["swq"]

    bad_path = tmp_path / "bad_swq.parquet"
    pd.DataFrame([{"station_code": "S1", "state": "Odisha"}]).to_parquet(bad_path, index=False)
    with pytest.raises(ValueError, match="missing required"):
        build_agencies.main(
            [
                "--swq-catalog",
                str(bad_path),
                "--out",
                str(out_path),
                "--skip-network",
            ]
        )


def test_build_agencies_gwq_catalog_and_preserve(tmp_path: Path) -> None:
    gwq_path = tmp_path / "gwq_catalog.parquet"
    pd.DataFrame(
        [
            {"station_code": "G1", "state": "Orissa", "agency": "CGWB"},
            {"station_code": "G2", "state": "Rajasthan", "agency": "Rajasthan GW"},
            {"station_code": "G3", "state": "Rajasthan", "agency": "CGWB"},
        ]
    ).to_parquet(gwq_path, index=False)

    out_path = tmp_path / "agencies.json"
    rc = build_agencies.main(
        [
            "--gwq-catalog",
            str(gwq_path),
            "--out",
            str(out_path),
            "--skip-network",
        ]
    )
    assert rc == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["datasets"]["gwq"] == [
        {"agency": "CGWB", "state": "Odisha"},
        {"agency": "CGWB", "state": "Rajasthan"},
        {"agency": "Rajasthan GW", "state": "Rajasthan"},
    ]

    rc_2 = build_agencies.main(["--out", str(out_path), "--skip-network"])
    assert rc_2 == 0
    payload_2 = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload_2["datasets"]["gwq"] == payload["datasets"]["gwq"]

    bad_path = tmp_path / "bad_gwq.parquet"
    pd.DataFrame([{"station_code": "G1", "state": "Odisha"}]).to_parquet(bad_path, index=False)
    with pytest.raises(ValueError, match="missing required"):
        build_agencies.main(
            [
                "--gwq-catalog",
                str(bad_path),
                "--out",
                str(out_path),
                "--skip-network",
            ]
        )
