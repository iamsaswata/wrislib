from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import wrislib as wris
from wrislib.gwq._transforms import is_gwq_frame
from wrislib.gwq.constants import GWQ_METADATA_COLUMNS
from wrislib.swq._transforms import is_swq_frame


def test_top_level_gwq_api_discovery_and_configure(
    gwq_fixture_paths: dict[str, Path],
) -> None:
    wris.configure(
        gwq_data_url=gwq_fixture_paths["data"],
        gwq_catalog_url=gwq_fixture_paths["catalog"],
        gwq_parameters_url=gwq_fixture_paths["parameters"],
        boundary_url=gwq_fixture_paths["boundary_dir"],
    )

    pop_params = wris.parameters("gwq")
    assert len(pop_params) > 0
    assert (pop_params["n_rows"] > 0).all()
    assert "uranium" in set(pop_params["parameter"])

    all_params = wris.parameters("groundwater_quality", include_empty=True)
    assert len(all_params) == 97

    for alias in (
        "gwq",
        "groundwater_quality",
        "groundwater quality",
        "ground_water_quality",
        "ground water quality",
    ):
        assert len(wris.parameters(alias)) == len(pop_params)

    with pytest.raises(TypeError, match="include_empty"):
        wris.parameters("gwq", include_empty="yes")

    with pytest.raises(ValueError, match="gwq"):
        wris.parameters("groundwater")

    st_all = wris.stations("gwq")
    assert len(st_all) == 8
    assert {"well_type", "aquifer_type", "well_depth_m"} <= set(st_all.columns)

    st_u = wris.stations("groundwater_quality", parameter="uranium")
    assert list(st_u["station_code"]) == ["PB_CGWB_01"]

    with pytest.raises(ValueError, match="river"):
        wris.stations("gwq", river="Ganga")
    with pytest.raises(ValueError, match="mode"):
        wris.stations("gwq", mode="manual")
    with pytest.raises(ValueError, match="start or end"):
        wris.stations("gwq", start=2022)

    loc_states = wris.locations("gwq")
    assert list(loc_states.columns) == ["state", "station_count"]
    assert "Rajasthan" in set(loc_states["state"])

    loc_dist = wris.locations("groundwater_quality", state="Orissa")
    assert list(loc_dist["state"]) == ["Odisha"]
    assert list(loc_dist["district"]) == ["Cuttack"]

    loc_sub = wris.locations("gwq", basin="Ganga", search="chambal")
    assert list(loc_sub["sub_basin"]) == ["Chambal Upper"]

    df_rj = wris.gwq(
        state="Rajasthan",
        parameters=["ec_gen", "f", "no3"],
        start=2021,
        end=2022,
    )
    assert list(df_rj.columns) == [*GWQ_METADATA_COLUMNS, "ec_gen", "f", "no3"]
    assert len(df_rj) == 2
    assert df_rj.attrs["dataset"] == "gwq"

    with pytest.raises(TypeError):
        wris.gwq(parameters="f", mode="manual")

    assert "gwq" in wris.list_datasets()
    assert wris.GwqCatalog is not None


def test_bundled_gwq_agencies_all_twelve_and_aliases() -> None:
    expected_agencies = {
        "CGWB",
        "CPCB",
        "Chhattisgarh GW",
        "Kerala GW",
        "Meghalaya",
        "Mizoram",
        "Nagaland",
        "Rajasthan GW",
        "Tamil Nadu SW GW",
        "Telangana GW",
        "Uttarakhand",
        "West Bengal GW",
    }
    gwq_ag = wris.agencies("gwq")
    alias_ag = wris.agencies("groundwater_quality")
    assert gwq_ag.equals(alias_ag)
    assert set(gwq_ag["agency"]) == expected_agencies
    assert gwq_ag["state"].nunique() == 34

    rj_ag = wris.agencies("gwq", state="Rajasthan")
    assert {"CGWB", "Rajasthan GW"} <= set(rj_ag["agency"])


def test_gwq_cache_info_clear_and_swq_include_empty(
    gwq_fixture_paths: dict[str, Path],
    swq_fixture_paths: dict[str, Path],
    tmp_path: Path,
) -> None:
    swq_all = wris.parameters("swq", parameters_url=swq_fixture_paths["parameters"])
    assert len(swq_all) == 97
    swq_pop = wris.parameters(
        "swq", include_empty=False, parameters_url=swq_fixture_paths["parameters"]
    )
    assert (swq_pop["n_rows"] > 0).all()
    assert len(swq_pop) < len(swq_all)
    with pytest.raises(TypeError, match="include_empty"):
        wris.parameters("swq", include_empty=1, parameters_url=swq_fixture_paths["parameters"])

    raw_bytes = gwq_fixture_paths["data"].read_bytes()

    class _FakeResp:
        status_code = 200
        headers = {"ETag": '"gwq-cache-1"'}
        content = raw_bytes

    class _FakeSession:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, url: str, **kwargs: Any) -> _FakeResp:
            self.calls += 1
            return _FakeResp()

    sess = _FakeSession()
    remote_cache = tmp_path / "gwq_cache_mgr"
    wris.configure(cache_dir=remote_cache)
    df = wris.gwq(
        station="KL_NWDP_01",
        parameters="ec_gen",
        data_url="https://example.invalid/gwq_data.parquet",
        session=sess,
    )
    assert sess.calls == 1
    assert len(df) == 2

    info_before = wris.cache.info()
    assert "gwq" in info_before["datasets"]
    assert info_before["file_count"] == 2

    removed = wris.cache.clear("groundwater_quality")
    assert removed == 2
    info_after = wris.cache.info()
    assert "gwq" not in info_after["datasets"]
    assert info_after["file_count"] == 0


def test_transforms_swq_and_gwq_zero_cross_contamination(
    gwq_fixture_paths: dict[str, Path],
    swq_fixture_paths: dict[str, Path],
) -> None:
    gwq_df = wris.gwq(
        station=["RJGW_0001", "KL_NWDP_01"],
        parameters=["ec_gen", "no3"],
        data_url=gwq_fixture_paths["data"],
    )
    swq_df = wris.swq(
        station=["015-lgd3BEH", "008-WGDNGP"],
        parameters=["_do", "fe"],
        data_url=swq_fixture_paths["data"],
    )

    assert is_gwq_frame(gwq_df) is True
    assert is_swq_frame(gwq_df) is False
    assert is_swq_frame(swq_df) is True
    assert is_gwq_frame(swq_df) is False

    with pytest.raises(ValueError, match="groundwater quality"):
        wris.to_wide(gwq_df)
    with pytest.raises(ValueError, match="groundwater quality"):
        wris.seasonal_summary(gwq_df)
    with pytest.raises(ValueError, match="GWQ metadata column"):
        wris.to_wide(gwq_df, value_col="objectid")
    with pytest.raises(ValueError, match="GWQ metadata column"):
        wris.seasonal_summary(gwq_df, value_col="sample_collection_id")

    gwq_with_well = gwq_df.copy()
    gwq_with_well.attrs = {}
    gwq_with_well["well_type"] = "Dug Well"
    gwq_with_well["aquifer_type"] = "Unconfined"
    gwq_with_well["well_depth_m"] = 18.5
    for meta_col in ("well_type", "aquifer_type", "well_depth_m"):
        with pytest.raises(ValueError, match="GWQ metadata column"):
            wris.to_wide(gwq_with_well, value_col=meta_col)
        with pytest.raises(ValueError, match="GWQ metadata column"):
            wris.seasonal_summary(gwq_with_well, value_col=meta_col)

    swq_untagged = swq_df.copy()
    swq_untagged.attrs = {}
    with pytest.raises(ValueError, match="surface water quality"):
        wris.to_wide(swq_untagged)
    with pytest.raises(ValueError, match="surface water quality"):
        wris.seasonal_summary(swq_untagged)
    with pytest.raises(ValueError, match="SWQ metadata column"):
        wris.to_wide(swq_untagged, value_col="objectid")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        gwq_wide = wris.to_wide(gwq_df, value_col="ec_gen", freq="YE")
        gwq_seas = wris.seasonal_summary(gwq_df, value_col="ec_gen", pivot=True)
        swq_wide = wris.to_wide(swq_df, value_col="_do")
        swq_seas = wris.seasonal_summary(swq_df, value_col="_do", pivot=True)

    assert caught == []
    assert {"RJGW_0001", "KL_NWDP_01"} <= set(gwq_wide.columns)
    assert "2021_pre_monsoon" in gwq_seas.columns
    assert {"015-lgd3BEH", "008-WGDNGP"} <= set(swq_wide.columns)
    assert "2023_winter" in swq_seas.columns
