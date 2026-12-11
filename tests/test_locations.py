from __future__ import annotations

import pandas as pd
import pytest

import wrislib
from wrislib.exceptions import (
    AmbiguousLocationError,
    DataNotAvailableError,
    LocationNotFoundError,
)
from wrislib.core.locations import (
    DISTRICT_ALIASES,
    _SCOPED_DISTRICT_ALIASES,
    LocationRegistry,
    get_registry,
    normalize_name,
)


def test_registry_loads_bundled_states_and_districts() -> None:
    registry = get_registry()
    states = registry.list_states()
    assert len(states) == 32
    state_names = {rec.state for rec in states}
    assert {"Maharashtra", "Goa", "Bihar", "Odisha", "Karnataka"}.issubset(state_names)

    mh = registry.resolve_state("Maharashtra")
    assert mh.state == "Maharashtra"
    assert mh.state_code == "13"
    assert len(mh.districts) > 30

    assert registry.resolve_state("  maharashtra ").state == "Maharashtra"
    assert registry.resolve_state("05").state == "Goa"

    goa_districts = registry.list_districts("Goa")
    assert [d.name for d in goa_districts] == ["NORTH GOA", "SOUTH GOA"]
    assert len(registry.list_districts()) > 500


@pytest.mark.parametrize(
    ("alias", "expected_state"),
    [
        ("Orissa", "Odisha"),
        ("Uttaranchal", "Uttarakhand"),
        ("Pondicherry", "Puducherry"),
        ("NCT of Delhi", "Delhi"),
        ("J & K", "Jammu & Kashmir"),
        ("Chattisgarh", "Chhattisgarh"),
    ],
)
def test_state_aliases_resolve(alias: str, expected_state: str) -> None:
    registry = LocationRegistry()
    resolved = registry.resolve_state(alias)
    assert resolved.state == expected_state


@pytest.mark.parametrize(
    ("alias", "state", "expected_district"),
    [
        ("Poona", "Maharashtra", "Pune"),
        ("Dharashiv", "Maharashtra", "Osmanabad"),
        ("Baroda", "Gujarat", "Vadodara"),
        ("Kutch", "Gujarat", "Kachchh"),
        ("Trivandrum", "Kerala", "THIRUVANANTHAPURAM"),
        ("Bengaluru Urban", "Karnataka", "Bangalore Urban"),
        ("Prayagraj", "Uttar Pradesh", "PRAYGRAJ"),
    ],
)
def test_district_aliases_resolve(alias: str, state: str, expected_district: str) -> None:
    registry = get_registry()
    resolved = registry.resolve_district(alias, state=state)
    assert resolved.name == expected_district
    assert resolved.state == state


def test_scoped_sambhajinagar_resolves_to_maharashtra_only() -> None:
    registry = get_registry()

    direct_full = registry.resolve_district("Chhatrapati Sambhajinagar")
    assert direct_full.state == "Maharashtra"
    assert direct_full.name == "Aurangabad"
    assert direct_full.ids == (127136,)

    direct_short = registry.resolve_district("Sambhajinagar")
    assert direct_short.state == "Maharashtra"
    assert direct_short.name == "Aurangabad"

    scoped_mh = registry.resolve_district("Sambhajinagar", state="Maharashtra")
    assert scoped_mh.state == "Maharashtra"
    assert scoped_mh.name == "Aurangabad"

    with pytest.raises(LocationNotFoundError):
        registry.resolve_district("Sambhajinagar", state="Bihar")


def test_district_alias_table_integrity() -> None:
    registry = get_registry()
    districts = registry.list_districts()

    by_norm: dict[str, set[str]] = {}
    by_state_norm: set[tuple[str, str]] = set()
    for rec in districts:
        state_norm = normalize_name(rec.state)
        dist_norm = normalize_name(rec.name)
        by_norm.setdefault(dist_norm, set()).add(state_norm)
        by_state_norm.add((state_norm, dist_norm))

    assert list(DISTRICT_ALIASES.keys()) == sorted(DISTRICT_ALIASES.keys())
    assert list(_SCOPED_DISTRICT_ALIASES.keys()) == sorted(_SCOPED_DISTRICT_ALIASES.keys())

    for alias, target in DISTRICT_ALIASES.items():
        assert normalize_name(alias) == alias
        assert normalize_name(target) == target
        assert alias not in by_norm
        assert target in by_norm

    for alias, (state_norm, dist_norm) in _SCOPED_DISTRICT_ALIASES.items():
        assert normalize_name(alias) == alias
        assert normalize_name(state_norm) == state_norm
        assert normalize_name(dist_norm) == dist_norm
        assert alias not in by_norm
        assert (state_norm, dist_norm) in by_state_norm
        assert DISTRICT_ALIASES.get(alias) == dist_norm

    for alias, target in DISTRICT_ALIASES.items():
        if alias in _SCOPED_DISTRICT_ALIASES:
            expected_state, expected_dist = _SCOPED_DISTRICT_ALIASES[alias]
            resolved = registry.resolve_district(alias)
            assert normalize_name(resolved.state) == expected_state
            assert normalize_name(resolved.name) == expected_dist
            assert registry.resolve_district(alias, state=resolved.state) == resolved
            continue

        states = sorted(by_norm[target])
        if len(states) == 1:
            resolved = registry.resolve_district(alias)
            assert normalize_name(resolved.name) == target
            assert normalize_name(resolved.state) == states[0]
        else:
            with pytest.raises(AmbiguousLocationError):
                registry.resolve_district(alias)
            for state_norm in states:
                resolved = registry.resolve_district(alias, state=state_norm)
                assert normalize_name(resolved.name) == target
                assert normalize_name(resolved.state) == state_norm


@pytest.mark.parametrize(
    ("alias", "expected_state", "expected_district"),
    [
        ("Burdwan", "West Bengal", "BARDDHAMAN"),
        ("Bardhaman", "West Bengal", "BARDDHAMAN"),
        ("Balrampur Ramanujganj", "Chhattisgarh", "BALRAMPUR"),
        ("Chhatrapati Sambhaji Nagar", "Maharashtra", "Aurangabad"),
        ("Vijayapura", "Karnataka", "vijayapur"),
        ("Tanjore", "Tamil Nadu", "Thanjavur"),
        ("Broach", "Gujarat", "Bharuch"),
        ("Mangalore", "Karnataka", "Dakshin Kannada"),
        ("Bhilsa", "Madhya Pradesh", "VIDISHA"),
        ("Jahanabad", "Bihar", "JEHANABAD"),
        ("Sarguja", "Chhattisgarh", "Surguja"),
    ],
)
def test_expanded_district_aliases_resolve(
    alias: str,
    expected_state: str,
    expected_district: str,
) -> None:
    registry = get_registry()
    direct = registry.resolve_district(alias)
    assert direct.state == expected_state
    assert direct.name == expected_district

    scoped = registry.resolve_district(alias, state=expected_state)
    assert scoped == direct


def test_scoped_and_ambiguous_new_district_aliases() -> None:
    registry = get_registry()

    with pytest.raises(LocationNotFoundError):
        registry.resolve_district("Balrampur Ramanujganj", state="Uttar Pradesh")

    with pytest.raises(LocationNotFoundError):
        registry.resolve_district("Chhatrapati Sambhaji Nagar", state="Bihar")

    with pytest.raises(LocationNotFoundError):
        registry.resolve_district("Vijayapura", state="Chhattisgarh")

    vijayapura_variants = registry.resolve_district_variants("Vijayapura")
    assert {rec.state for rec in vijayapura_variants} == {"Karnataka"}
    assert {rec.name for rec in vijayapura_variants} == {"vijayapur", "Bijapur"}

    with pytest.raises(AmbiguousLocationError) as exc_info:
        registry.resolve_district("Partabgarh")
    message = str(exc_info.value)
    assert "Rajasthan" in message
    assert "Uttar Pradesh" in message

    rj = registry.resolve_district("Partabgarh", state="Rajasthan")
    assert rj.state == "Rajasthan"
    assert rj.name == "Pratapgarh"

    up = registry.resolve_district("Partabgarh", state="Uttar Pradesh")
    assert up.state == "Uttar Pradesh"
    assert up.name == "Pratapgarh"


def test_variant_groups_expand_both_spellings() -> None:
    registry = get_registry()

    amravati_variants = registry.resolve_district_variants("Amravati", state="Maharashtra")
    assert [rec.name for rec in amravati_variants] == ["Amravati", "Amaravati"]
    assert {did for rec in amravati_variants for did in rec.ids} == {127107, 611}

    amaravati_variants = registry.resolve_district_variants("Amaravati", state="Maharashtra")
    assert [rec.name for rec in amaravati_variants] == ["Amaravati", "Amravati"]

    gurugram_variants = registry.resolve_district_variants("Gurugram", state="Haryana")
    assert {rec.name.lower() for rec in gurugram_variants} == {"gurugram", "gurgaon"}

    belagavi_variants = registry.resolve_district_variants("Belagavi", state="Karnataka")
    assert {rec.name for rec in belagavi_variants} == {"Belagavi", "Belgaum"}


def test_fuzzy_location_not_found_suggestions() -> None:
    registry = get_registry()

    with pytest.raises(LocationNotFoundError) as state_exc:
        registry.resolve_state("Maharastra")
    assert "Did you mean" in str(state_exc.value)
    assert "Maharashtra" in str(state_exc.value)

    with pytest.raises(LocationNotFoundError) as dist_exc:
        registry.resolve_district("Nagpr", state="Maharashtra")
    assert "Did you mean" in str(dist_exc.value)
    assert "Nagpur" in str(dist_exc.value)

    with pytest.raises(LocationNotFoundError) as global_exc:
        registry.resolve_district("Nagpr")
    assert "Nagpur" in str(global_exc.value)

    with pytest.raises(LocationNotFoundError):
        registry.resolve_district("NonexistentPlace999")


def test_ambiguous_district_requires_state() -> None:
    registry = get_registry()

    with pytest.raises(AmbiguousLocationError) as exc_info:
        registry.resolve_district("Aurangabad")
    message = str(exc_info.value)
    assert "Bihar" in message
    assert "Maharashtra" in message

    bihar = registry.resolve_district("Aurangabad", state="Bihar")
    assert bihar.state == "Bihar"
    assert bihar.name == "AURANGABAD"

    mh = registry.resolve_district("Aurangabad", state="Maharashtra")
    assert mh.state == "Maharashtra"
    assert mh.name == "Aurangabad"


def test_locations_dataframe_api_and_search() -> None:
    states_df = wrislib.locations("groundwater")
    assert list(states_df.columns) == ["state", "state_code", "district_count"]
    assert len(states_df) == 32
    assert (states_df["district_count"] > 0).all()

    orissa_df = wrislib.locations("groundwater", "state", search="Orissa")
    assert list(orissa_df["state"]) == ["Odisha"]

    goa_districts = wrislib.locations("gw", "district", state="Goa")
    assert list(goa_districts["district"]) == ["NORTH GOA", "SOUTH GOA"]

    mh_districts = wrislib.locations("groundwater", "district", state="Maharashtra")
    assert list(mh_districts.columns) == ["district", "state", "state_code", "district_ids"]
    assert set(mh_districts["state"]) == {"Maharashtra"}
    assert "Nagpur" in set(mh_districts["district"])

    nagpur_df = wrislib.locations("groundwater", "district", state="Maharashtra", search="nag")
    assert "Nagpur" in set(nagpur_df["district"])

    poona_df = wrislib.locations("groundwater", "district", search="Poona")
    assert list(poona_df["district"]) == ["Pune"]

    with pytest.raises(ValueError, match="Invalid level"):
        wrislib.locations("groundwater", "tehsil")

    search_df = get_registry().search("Nagpur", level="district", state="Maharashtra")
    assert list(search_df["name"]) == ["Nagpur"]
    assert normalize_name("Jammu & Kashmir") == "jammu and kashmir"


def test_locations_reservoir_and_operations_directories() -> None:
    res_states = wrislib.locations("reservoir")
    assert list(res_states.columns) == ["state", "reservoir_count"]
    assert len(res_states) == 24
    assert int(res_states["reservoir_count"].sum()) == 178
    assert res_states["state"].is_monotonic_increasing
    assert str(res_states["reservoir_count"].dtype) == "int64"

    res_basins = wrislib.locations("reservoir", "basin")
    assert list(res_basins.columns) == ["basin", "reservoir_count"]
    assert len(res_basins) == 20
    assert int(res_basins["reservoir_count"].sum()) == 178
    assert res_basins["basin"].is_monotonic_increasing

    res_mh_districts = wrislib.locations("reservoir", "district", state="Maharashtra")
    assert list(res_mh_districts.columns) == ["state", "district", "reservoir_count"]
    assert set(res_mh_districts["state"]) == {"Maharashtra"}
    assert "Pune" in set(res_mh_districts["district"])
    assert res_mh_districts["district"].is_monotonic_increasing

    res_search_basin = wrislib.locations("reservoir", "basin", search="goda")
    assert list(res_search_basin["basin"]) == ["Godavari"]

    res_search_empty = wrislib.locations("reservoir", "state", search="zzzz_no_match")
    assert res_search_empty.empty
    assert list(res_search_empty.columns) == ["state", "reservoir_count"]
    assert str(res_search_empty["state"].dtype) == "object"
    assert str(res_search_empty["reservoir_count"].dtype) == "int64"

    with pytest.raises(ValueError, match="Invalid level"):
        wrislib.locations("reservoir", "river")

    ops_states = wrislib.locations("reservoir_operations")
    assert list(ops_states.columns) == ["state", "station_count"]
    assert len(ops_states) == 22
    assert int(ops_states["station_count"].sum()) == 145
    assert ops_states["state"].is_monotonic_increasing
    assert str(ops_states["station_count"].dtype) == "int64"

    ops_basins = wrislib.locations("reservoir operations", "basin")
    assert list(ops_basins.columns) == ["basin", "station_count"]
    assert len(ops_basins) == 19
    assert int(ops_basins["station_count"].sum()) == 145
    assert ops_basins["basin"].is_monotonic_increasing

    ops_rivers = wrislib.locations("operations", "river")
    assert list(ops_rivers.columns) == ["river", "station_count"]
    assert len(ops_rivers) == 95
    assert "Bhagirathi" in set(ops_rivers["river"])
    assert ops_rivers["river"].is_monotonic_increasing

    ops_districts = wrislib.locations("reservoir_operations", "district", state="Uttarakhand")
    assert list(ops_districts.columns) == ["state", "district", "station_count"]
    assert set(ops_districts["state"]) == {"Uttarakhand"}
    assert int(ops_districts["station_count"].sum()) == 5

    ops_search_river = wrislib.locations("reservoir_operations", "river", search="bhagir")
    assert list(ops_search_river["river"]) == ["Bhagirathi"]

    ops_empty = wrislib.locations("reservoir_operations", "river", search="zzzz_no_match")
    assert ops_empty.empty
    assert list(ops_empty.columns) == ["river", "station_count"]
    assert str(ops_empty["river"].dtype) == "object"
    assert str(ops_empty["station_count"].dtype) == "int64"

    with pytest.raises(ValueError, match="Invalid level"):
        wrislib.locations("reservoir_operations", "tehsil")

    with pytest.raises(DataNotAvailableError, match="snowfall"):
        wrislib.locations("snowfall")

    with pytest.raises(ValueError, match="Unknown WRIS dataset"):
        wrislib.locations("state")

    with pytest.raises(ValueError, match="non-empty string"):
        wrislib.locations("")


def test_locations_auto_level_inference() -> None:
    pd.testing.assert_frame_equal(
        wrislib.locations("groundwater", state="Maharashtra"),
        wrislib.locations("groundwater", "district", state="Maharashtra"),
    )
    pd.testing.assert_frame_equal(
        wrislib.locations("reservoir", state="Maharashtra"),
        wrislib.locations("reservoir", "district", state="Maharashtra"),
    )
    pd.testing.assert_frame_equal(
        wrislib.locations("reservoir_operations", state="Uttarakhand"),
        wrislib.locations("reservoir_operations", "district", state="Uttarakhand"),
    )

    for dataset in ("groundwater", "reservoir", "reservoir_operations"):
        with pytest.raises(ValueError, match="Specify level="):
            wrislib.locations(dataset, state="Maharashtra", basin="Krishna")

    res_both_district = wrislib.locations(
        "reservoir",
        "district",
        state="Maharashtra",
        basin="Krishna",
    )
    assert list(res_both_district.columns) == ["state", "district", "reservoir_count"]
    assert set(res_both_district["state"]) == {"Maharashtra"}
    assert not res_both_district.empty

    res_both_basin = wrislib.locations(
        "reservoir",
        "basin",
        state="Maharashtra",
        basin="Krishna",
    )
    assert list(res_both_basin["basin"]) == ["Krishna"]

    ops_both_district = wrislib.locations(
        "reservoir_operations",
        "district",
        state="Uttarakhand",
        basin="Ganga",
    )
    assert list(ops_both_district.columns) == ["state", "district", "station_count"]
    assert set(ops_both_district["state"]) == {"Uttarakhand"}
    assert not ops_both_district.empty

    ops_both_basin = wrislib.locations(
        "reservoir_operations",
        "basin",
        state="Uttarakhand",
        basin="Ganga",
    )
    assert list(ops_both_basin["basin"]) == ["Ganga"]

    gw_both_district = wrislib.locations(
        "groundwater",
        "district",
        state="Maharashtra",
        basin="Krishna",
    )
    assert set(gw_both_district["state"]) == {"Maharashtra"}

    gw_both_basin = wrislib.locations(
        "groundwater",
        "basin",
        state="Maharashtra",
        basin="Krishna",
    )
    assert list(gw_both_basin["basin"]) == ["Krishna"]


def test_locations_district_search_prefix_alias_and_scoped_alias() -> None:
    bengaluru_df = wrislib.locations("groundwater", "district", search="Bengaluru")
    assert {"Bangalore Rural", "Bangalore Urban"}.issubset(set(bengaluru_df["district"]))
    assert set(bengaluru_df["state"]) == {"Karnataka"}

    sambhaji_df = wrislib.locations("groundwater", "district", search="Chhatrapati Sambhajinagar")
    assert list(sambhaji_df["state"]) == ["Maharashtra"]
    assert list(sambhaji_df["district"]) == ["Aurangabad"]

    sambhaji_short = wrislib.locations("groundwater", "district", search="Sambhajinagar")
    assert list(sambhaji_short["state"]) == ["Maharashtra"]
    assert list(sambhaji_short["district"]) == ["Aurangabad"]

    sambhaji_bihar = wrislib.locations(
        "groundwater",
        "district",
        state="Bihar",
        search="Chhatrapati Sambhajinagar",
    )
    assert sambhaji_bihar.empty

    balrampur_cg = wrislib.locations("groundwater", "district", search="Balrampur Ramanujganj")
    assert list(balrampur_cg["state"]) == ["Chhattisgarh"]
    assert list(balrampur_cg["district"]) == ["BALRAMPUR"]

    vijayapura_df = wrislib.locations("groundwater", "district", search="Vijayapura")
    assert list(vijayapura_df["state"]) == ["Karnataka"]
    assert list(vijayapura_df["district"]) == ["vijayapur"]
