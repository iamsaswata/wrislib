from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

import wrislib
from wrislib.core.agencies import AGENCY_COLUMNS, AgencyRegistry
from wrislib.exceptions import DataNotAvailableError, LocationNotFoundError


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

    assert len(pairs) > 20
    assert ("Maharashtra", "CGWB") in pairs
    assert ("Maharashtra", "Maharashtra GW") in pairs
    assert ("West Bengal", "DWRID, Govt. of West Bengal") in pairs

    for broken_pair in (("Assam", "Assam"), ("Punjab", "Punjab SW")):
        assert broken_pair not in pairs


def test_reservoir_and_operations_bundled_agencies() -> None:
    res_df = wrislib.agencies("reservoir")
    res_pairs = set(zip(res_df["state"], res_df["agency"]))

    cwc_states = {state for state, agency in res_pairs if agency == "CWC"}
    assert len(cwc_states) >= 20
    assert "Mizoram" in cwc_states
    assert ("Andhra Pradesh", "APWRIMS") in res_pairs
    assert ("Gujarat", "Gujarat") in res_pairs

    ops_df = wrislib.agencies("reservoir_operations")
    assert set(ops_df["agency"]) == {"CWC"}
    assert len(ops_df) >= 20
    assert "Sikkim" in set(ops_df["state"])


def test_state_alias_resolution() -> None:
    for alias, expected_state in (("Orissa", "Odisha"), ("05", "Goa")):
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


def test_groundwater_agencies_soi_2026_states_legacy_aliases_and_live_agencies() -> None:
    gw = wrislib.agencies("groundwater")
    unique_agencies = set(gw["agency"])
    assert len(unique_agencies) == 29
    assert "Mizoram" in unique_agencies
    assert "Nagaland" in unique_agencies

    soi_states = (
        "Andaman and Nicobar Islands",
        "Andhra Pradesh",
        "Arunachal Pradesh",
        "Assam",
        "Bihar",
        "Chandigarh",
        "Chhattisgarh",
        "Delhi",
        "Goa",
        "Gujarat",
        "Haryana",
        "Himachal Pradesh",
        "Jammu and Kashmir",
        "Jharkhand",
        "Karnataka",
        "Kerala",
        "Ladakh",
        "Lakshadweep",
        "Madhya Pradesh",
        "Maharashtra",
        "Manipur",
        "Meghalaya",
        "Mizoram",
        "Nagaland",
        "Odisha",
        "Puducherry",
        "Punjab",
        "Rajasthan",
        "Sikkim",
        "Tamil Nadu",
        "Telangana",
        "The Dadra and Nagar Haveli and Daman and Diu",
        "Tripura",
        "Uttar Pradesh",
        "Uttarakhand",
        "West Bengal",
    )
    for st in soi_states:
        st_df = wrislib.agencies("groundwater", state=st)
        assert list(st_df.columns) == AGENCY_COLUMNS

    assert not wrislib.agencies("groundwater", state="Ladakh").empty
    assert wrislib.agencies("groundwater", state="Lakshadweep").empty
    assert not wrislib.agencies(
        "groundwater", state="The Dadra and Nagar Haveli and Daman and Diu"
    ).empty

    for alias, canonical in (
        ("Andaman & Nicobar", "Andaman and Nicobar Islands"),
        ("Dadra & Nagar Haveli", "The Dadra and Nagar Haveli and Daman and Diu"),
        ("Daman & Diu", "The Dadra and Nagar Haveli and Daman and Diu"),
        ("Jammu & Kashmir", "Jammu and Kashmir"),
        ("Orissa", "Odisha"),
        ("Pondicherry", "Puducherry"),
        ("Uttaranchal", "Uttarakhand"),
    ):
        alias_df = wrislib.agencies("groundwater", state=alias)
        assert not alias_df.empty
        assert set(alias_df["state"]) == {canonical}
