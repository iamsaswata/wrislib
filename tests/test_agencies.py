from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import wrislib
import wrislib.api as wris_api
import wrislib.core as wris_core
from wrislib.core.agencies import (
    AGENCY_COLUMNS,
    AgencyRegistry,
    get_agency_registry,
)
from wrislib.exceptions import ApiError, DataNotAvailableError, LocationNotFoundError

_SCRIPTS_DIR: Path = Path(__file__).resolve().parent.parent / "scripts"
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


def test_public_exports_and_singleton() -> None:
    assert "agencies" in wrislib.__all__
    assert "agencies" in wris_api.__all__
    assert "AgencyRegistry" in wris_core.__all__
    assert "get_agency_registry" in wris_core.__all__
    assert wrislib.agencies is wris_api.agencies
    assert get_agency_registry() is get_agency_registry()


@pytest.mark.parametrize(
    ("dataset", "alias"),
    [
        ("groundwater", "gw"),
        ("reservoir", "res"),
        ("reservoir_operations", "ffs"),
    ],
)
def test_agencies_all_three_datasets_and_aliases(dataset: str, alias: str) -> None:
    df = wrislib.agencies(dataset)
    alias_df = wrislib.agencies(alias)

    assert list(df.columns) == AGENCY_COLUMNS
    assert not df.empty
    assert df.equals(alias_df)
    assert df.equals(df.sort_values(["state", "agency"]).reset_index(drop=True))
    assert not df.duplicated(subset=["agency", "state"]).any()


def test_groundwater_bundled_agencies_contents() -> None:
    df = wrislib.agencies("groundwater")
    pairs = set(zip(df["state"], df["agency"]))

    assert ("Maharashtra", "CGWB") in pairs
    assert ("Maharashtra", "Maharashtra GW") in pairs
    assert ("Bihar", "CGWB") in pairs
    assert ("Bihar", "Bihar GW") in pairs
    assert ("Dadra & Nagar Haveli", "CGWB") in pairs
    assert ("Manipur", "CGWB") in pairs
    assert ("Manipur", "Manipur") in pairs
    assert ("West Bengal", "DWRID, Govt. of West Bengal") in pairs
    assert ("Haryana", "Irrigation & Water Resources Department, Haryana") in pairs
    assert ("Uttar Pradesh", "UPGW") in pairs

    for broken_pair in (
        ("Assam", "Assam"),
        ("Karnataka", "Karnataka"),
        ("Nagaland", "Nagaland"),
        ("Odisha", "Odisha"),
        ("Punjab", "Punjab SW"),
    ):
        assert broken_pair not in pairs


def test_reservoir_and_operations_bundled_agencies() -> None:
    res_df = wrislib.agencies("reservoir")
    res_pairs = set(zip(res_df["state"], res_df["agency"]))

    cwc_states = {state for state, agency in res_pairs if agency == "CWC"}
    assert len(cwc_states) == 24
    assert "Mizoram" in cwc_states
    assert "Goa" in cwc_states
    assert ("Andhra Pradesh", "APWRIMS") in res_pairs
    assert ("Gujarat", "Gujarat") in res_pairs
    assert ("Odisha", "APWRIMS") in res_pairs
    assert ("Telangana", "APWRIMS") in res_pairs

    ops_df = wrislib.agencies("reservoir_operations")
    assert set(ops_df["agency"]) == {"CWC"}
    assert len(ops_df) == 22
    assert "Mizoram" in set(ops_df["state"])
    assert "Sikkim" in set(ops_df["state"])


@pytest.mark.parametrize(
    ("alias", "expected_state"),
    [
        ("Orissa", "Odisha"),
        ("Uttaranchal", "Uttarakhand"),
        ("Pondicherry", "Puducherry"),
        ("NCT of Delhi", "Delhi"),
        ("J & K", "Jammu & Kashmir"),
        ("05", "Goa"),
    ],
)
def test_state_alias_resolution(alias: str, expected_state: str) -> None:
    df = wrislib.agencies("groundwater", state=alias)
    assert not df.empty
    assert set(df["state"]) == {expected_state}


def test_non_gw_registry_states_and_zero_match_valid_state() -> None:
    mz_res = wrislib.agencies("reservoir", state="Mizoram")
    assert list(zip(mz_res["state"], mz_res["agency"])) == [("Mizoram", "CWC")]

    sk_ops = wrislib.agencies("reservoir_operations", state="Sikkim")
    assert list(zip(sk_ops["state"], sk_ops["agency"])) == [("Sikkim", "CWC")]

    delhi_res = wrislib.agencies("reservoir", state="Delhi")
    assert list(delhi_res.columns) == AGENCY_COLUMNS
    assert delhi_res.empty


def test_multi_state_list_and_series() -> None:
    from_list = wrislib.agencies("groundwater", state=["Orissa", "Goa"])
    assert set(from_list["state"]) == {"Goa", "Odisha"}
    assert from_list.equals(from_list.sort_values(["state", "agency"]).reset_index(drop=True))

    deduped = wrislib.agencies("groundwater", state=["Orissa", "Odisha"])
    single = wrislib.agencies("groundwater", state="Odisha")
    assert deduped.equals(single)

    from_series = wrislib.agencies(
        "reservoir",
        state=pd.Series(["Andhra Pradesh", "Gujarat"]),
    )
    pairs = set(zip(from_series["state"], from_series["agency"]))
    assert pairs == {
        ("Andhra Pradesh", "APWRIMS"),
        ("Andhra Pradesh", "CWC"),
        ("Gujarat", "CWC"),
        ("Gujarat", "Gujarat"),
    }


def test_search_filtering_case_insensitive_agency_and_state() -> None:
    by_agency = wrislib.agencies("reservoir", search="apwrims")
    assert set(by_agency["agency"]) == {"APWRIMS"}
    assert set(by_agency["state"]) == {"Andhra Pradesh", "Odisha", "Telangana"}

    by_state = wrislib.agencies("groundwater", search="BENGAL")
    assert set(by_state["state"]) == {"West Bengal"}
    assert set(by_state["agency"]) == {"CGWB", "DWRID, Govt. of West Bengal"}

    by_alias = wrislib.agencies("groundwater", search="orissa")
    assert set(by_alias["state"]) == {"Odisha"}

    combined = wrislib.agencies("groundwater", state="Haryana", search="irrigation")
    assert list(combined["agency"]) == ["Irrigation & Water Resources Department, Haryana"]

    whitespace = wrislib.agencies("reservoir_operations", search="   ")
    assert whitespace.equals(wrislib.agencies("reservoir_operations"))

    no_match = wrislib.agencies("groundwater", search="nonexistent_agency_xyz")
    assert list(no_match.columns) == AGENCY_COLUMNS
    assert no_match.empty


def test_error_conditions() -> None:
    with pytest.raises(DataNotAvailableError):
        wrislib.agencies("snowfall")

    with pytest.raises(DataNotAvailableError):
        wrislib.agencies("rainfall")

    with pytest.raises(ValueError):
        wrislib.agencies("totally_unknown_dataset")

    with pytest.raises(LocationNotFoundError):
        wrislib.agencies("groundwater", state="Atlantis")

    with pytest.raises(LocationNotFoundError, match="Maharashtra"):
        wrislib.agencies("groundwater", state="Maharastra")

    with pytest.raises(ValueError):
        wrislib.agencies("groundwater", state="")

    with pytest.raises(ValueError):
        wrislib.agencies("groundwater", state=[])

    with pytest.raises(TypeError):
        wrislib.agencies("groundwater", state=123)

    with pytest.raises(TypeError):
        wrislib.agencies("groundwater", search=123)


def test_custom_agency_registry_deduplicates_and_sorts(tmp_path: Path) -> None:
    custom_path = tmp_path / "agencies.json"
    custom_path.write_text(
        json.dumps(
            {
                "version": 1,
                "datasets": {
                    "groundwater": [
                        {"agency": "UPGW", "state": "Uttar Pradesh"},
                        {"agency": "CGWB", "state": "Bihar"},
                        {"agency": "CGWB", "state": "Bihar"},
                        {"agency": " ", "state": "Bihar"},
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    reg = AgencyRegistry(custom_path)
    assert reg.supported_datasets() == ["groundwater"]
    df = reg.agencies_frame("groundwater")
    assert list(zip(df["state"], df["agency"])) == [
        ("Bihar", "CGWB"),
        ("Uttar Pradesh", "UPGW"),
    ]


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
