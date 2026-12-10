from __future__ import annotations

import inspect
import json
from pathlib import Path

import pandas as pd
import pytest

import wrislib
from wrislib.core import BasinRecord, BasinRegistry, get_basin_registry
from wrislib.exceptions import (
    AmbiguousLocationError,
    DataNotAvailableError,
    LocationNotFoundError,
)

_BASINS_JSON_PATH = (
    Path(__file__).resolve().parent.parent / "wrislib" / "data" / "basins.json"
)


def test_basins_json_counts_and_structure() -> None:
    payload = json.loads(_BASINS_JSON_PATH.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["source"] == "indiawris_adminboundaries"
    assert payload["basin_count"] == 25
    assert payload["sub_basin_count"] == 99

    basins = payload["basins"]
    assert len(basins) == 25
    assert sum(len(entry["sub_basins"]) for entry in basins) == 99

    basin_names = [entry["basin"] for entry in basins]
    assert basin_names == sorted(basin_names)

    by_name = {entry["basin"]: entry for entry in basins}
    assert by_name["Brahmaputra"]["basin_wris"] == "Brahamaputra Basin"
    assert "Brahamaputra" in by_name["Brahmaputra"]["aliases"]
    assert by_name["Subarnarekha"]["basin_wris"] == "Subernarekha Basin"
    assert "Subernarekha" in by_name["Subarnarekha"]["aliases"]
    assert "Drainage area of Andaman & Nicobar Islands" in by_name
    assert "Drainage area of Lakshadweep Islands" in by_name


def test_basin_registry_resolve_basin() -> None:
    registry = get_basin_registry()
    basins = registry.list_basins()
    assert len(basins) == 25
    assert all(isinstance(rec, BasinRecord) for rec in basins)

    assert registry.resolve_basin("Kaveri").basin == "Cauvery"
    assert registry.resolve_basin("Cauvery Basin").basin == "Cauvery"
    assert registry.resolve_basin("05").basin == "Cauvery"
    assert registry.resolve_basin("Brahamaputra").basin == "Brahmaputra"
    assert registry.resolve_basin("Brahamaputra Basin").basin == "Brahmaputra"
    assert registry.resolve_basin("2b").basin == "Brahmaputra"
    assert registry.resolve_basin("Tapti").basin == "Tapi"
    assert registry.resolve_basin("Indus").basin == "Indus (Up to border)"
    assert registry.resolve_basin("Indus Up to border").basin == "Indus (Up to border)"
    assert registry.resolve_basin("Penna").basin == "Pennar"
    assert registry.resolve_basin("Penner").basin == "Pennar"
    assert registry.resolve_basin("Subernarekha").basin == "Subarnarekha"
    assert registry.resolve_basin("Barak").basin == "Barak and Others"
    assert registry.resolve_basin("Brahmani and Baitarani").basin == "Brahmani and Baitarni"
    assert (
        registry.resolve_basin("Luni").basin
        == "West flowing rivers of Kutch and Saurashtra including Luni"
    )

    with pytest.raises(LocationNotFoundError, match="Did you mean:.*Cauvery"):
        registry.resolve_basin("Cauvry")

    with pytest.raises(LocationNotFoundError, match="Unknown basin"):
        registry.resolve_basin("")

    with pytest.raises(LocationNotFoundError, match="Unknown basin"):
        registry.resolve_basin("zzzz_no_such_basin")


def test_basin_registry_resolve_sub_basin() -> None:
    registry = BasinRegistry()

    basin_rec, sub = registry.resolve_sub_basin("Cauvery Upper")
    assert basin_rec.basin == "Cauvery"
    assert sub == "Cauvery Upper"

    basin_rec, sub = registry.resolve_sub_basin("cauvery upper", basin="Kaveri")
    assert basin_rec.basin == "Cauvery"
    assert sub == "Cauvery Upper"

    basin_rec, sub = registry.resolve_sub_basin("Chambal U")
    assert basin_rec.basin == "Ganga"
    assert sub == "Chambal Upper"

    basin_rec, sub = registry.resolve_sub_basin("Ganga Lower")
    assert basin_rec.basin == "Ganga"
    assert sub == "Bhagirathi and others (Ganga Lower)"

    with pytest.raises(AmbiguousLocationError, match="ambiguous"):
        registry.resolve_sub_basin("Cauvery")

    with pytest.raises(AmbiguousLocationError, match="ambiguous"):
        registry.resolve_sub_basin("Yamuna", basin="Ganga")

    with pytest.raises(LocationNotFoundError, match="Did you mean:.*Cauvery Upper"):
        registry.resolve_sub_basin("Cauvry Upper")

    with pytest.raises(LocationNotFoundError, match="in basin 'Cauvery'"):
        registry.resolve_sub_basin("Wardha", basin="Cauvery")

    with pytest.raises(LocationNotFoundError, match="Unknown sub-basin"):
        registry.resolve_sub_basin("")


def test_basin_registry_locations_frame() -> None:
    registry = get_basin_registry()

    basins_df = registry.locations_frame("basin")
    assert list(basins_df.columns) == ["basin", "basin_code", "basin_wris", "sub_basin_count"]
    assert len(basins_df) == 25
    assert int(basins_df["sub_basin_count"].sum()) == 99
    assert str(basins_df["sub_basin_count"].dtype) == "int64"
    assert basins_df["basin"].is_monotonic_increasing

    kaveri_df = registry.locations_frame("basin", search="Kaveri")
    assert list(kaveri_df["basin"]) == ["Cauvery"]

    code_df = registry.locations_frame("basin", search="05")
    assert list(code_df["basin"]) == ["Cauvery"]

    ganga_basin_df = registry.locations_frame("basin", basin="Ganga")
    assert list(ganga_basin_df["basin"]) == ["Ganga"]
    assert int(ganga_basin_df["sub_basin_count"].iloc[0]) == 19

    empty_basin_df = registry.locations_frame("basin", search="zzzz_no_match")
    assert empty_basin_df.empty
    assert list(empty_basin_df.columns) == [
        "basin",
        "basin_code",
        "basin_wris",
        "sub_basin_count",
    ]
    assert str(empty_basin_df["sub_basin_count"].dtype) == "int64"

    all_subs = registry.locations_frame("sub_basin")
    assert list(all_subs.columns) == ["basin", "basin_code", "sub_basin"]
    assert len(all_subs) == 99

    ganga_subs = registry.locations_frame("sub_basin", basin="Ganga")
    assert list(ganga_subs.columns) == ["basin", "basin_code", "sub_basin"]
    assert len(ganga_subs) == 19
    assert set(ganga_subs["basin"]) == {"Ganga"}
    assert "Yamuna Upper" in set(ganga_subs["sub_basin"])

    yamuna_subs = registry.locations_frame("sub_basin", search="Yamuna")
    assert list(yamuna_subs["sub_basin"]) == [
        "Yamuna Lower",
        "Yamuna Middle",
        "Yamuna Upper",
    ]

    empty_subs = registry.locations_frame("sub_basin", search="zzzz_no_match")
    assert empty_subs.empty
    assert list(empty_subs.columns) == ["basin", "basin_code", "sub_basin"]

    with pytest.raises(ValueError, match="Choose one of: basin, sub_basin"):
        registry.locations_frame("district")


def test_api_locations_basins_and_sub_basins() -> None:
    gw_basins = wrislib.locations("groundwater", "basin")
    assert list(gw_basins.columns) == ["basin", "basin_code", "basin_wris", "sub_basin_count"]
    assert len(gw_basins) == 25
    assert int(gw_basins["sub_basin_count"].sum()) == 99

    gw_cauvery_subs = wrislib.locations("groundwater", "sub_basin", basin="Cauvery")
    assert list(gw_cauvery_subs.columns) == ["basin", "basin_code", "sub_basin"]
    assert len(gw_cauvery_subs) == 3
    assert list(gw_cauvery_subs["sub_basin"]) == [
        "Cauvery Lower",
        "Cauvery Middle",
        "Cauvery Upper",
    ]

    res_subs_all = wrislib.locations("reservoir", "sub_basin")
    assert list(res_subs_all.columns) == ["basin", "sub_basin", "reservoir_count"]
    assert not res_subs_all.empty
    assert str(res_subs_all["reservoir_count"].dtype) == "int64"

    res_krishna_subs = wrislib.locations("reservoir", "sub_basin", basin="Krishna")
    assert list(res_krishna_subs.columns) == ["basin", "sub_basin", "reservoir_count"]
    assert len(res_krishna_subs) == 6
    assert set(res_krishna_subs["basin"]) == {"Krishna"}
    assert "Bhima Upper" in set(res_krishna_subs["sub_basin"])
    assert res_krishna_subs["sub_basin"].is_monotonic_increasing
    assert str(res_krishna_subs["reservoir_count"].dtype) == "int64"

    res_kaveri_basin = wrislib.locations("reservoir", "basin", basin="Kaveri")
    assert list(res_kaveri_basin["basin"]) == ["Cauvery"]

    res_subs_empty = wrislib.locations("reservoir", "sub_basin", search="zzzz_no_match")
    assert res_subs_empty.empty
    assert list(res_subs_empty.columns) == ["basin", "sub_basin", "reservoir_count"]
    assert str(res_subs_empty["reservoir_count"].dtype) == "int64"

    ops_ganga_rivers = wrislib.locations("reservoir_operations", "river", basin="Ganga")
    assert list(ops_ganga_rivers.columns) == ["river", "station_count"]
    assert "Bhagirathi" in set(ops_ganga_rivers["river"])

    pd.testing.assert_frame_equal(
        wrislib.locations("groundwater", basin="Cauvery"),
        gw_cauvery_subs,
    )
    pd.testing.assert_frame_equal(
        wrislib.locations("reservoir", basin="Krishna"),
        res_krishna_subs,
    )
    pd.testing.assert_frame_equal(
        wrislib.locations("reservoir_operations", basin="Ganga"),
        ops_ganga_rivers,
    )


def test_fetch_sub_basin_parameter_and_validation() -> None:
    params = inspect.signature(wrislib.fetch).parameters
    assert "sub_basin" in params
    assert "tributary" not in params

    with pytest.raises(DataNotAvailableError):
        wrislib.fetch(
            "groundwater",
            basin="Godavari",
            sub_basin="Wardha",
            start="2024-01-01",
            end="2024-01-05",
            offline=True,
            progress=False,
        )

    with pytest.raises(DataNotAvailableError):
        wrislib.fetch(
            "groundwater",
            sub_basin="Wardha",
            start="2024-01-01",
            end="2024-01-05",
            offline=True,
            progress=False,
        )

    with pytest.raises(ValueError, match="sub_basin"):
        wrislib.fetch(
            "groundwater",
            start="2024-01-01",
            end="2024-01-05",
            progress=False,
        )

    with pytest.raises(ValueError, match="sub_basin"):
        wrislib.fetch(
            "river_level",
            state="Maharashtra",
            sub_basin="Wardha",
            start="2024-01-01",
            end="2024-01-05",
            progress=False,
        )
