from __future__ import annotations

import ast
import tokenize
import warnings
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as pq
import pytest
from shapely.geometry import Polygon

import wrislib as wris
from wrislib.exceptions import (
    AmbiguousLocationError,
    DataNotAvailableError,
    LocationNotFoundError,
)
from wrislib.gwq import (
    GWQ_ALL_PARAMETERS,
    GWQ_CATALOG_OPTIONAL_COLUMNS,
    GWQ_CATALOG_REQUIRED_COLUMNS,
    GWQ_DATASET_ALIASES,
    GWQ_DATASET_NAME,
    GWQ_METADATA_COLUMNS,
    GWQ_PARAMETER_COLUMNS,
    GWQ_POPULATED_PARAMETERS,
    GwqCatalog,
    GwqCatalogStore,
    GwqDataStore,
    GwqParametersStore,
    discover_gwq_locations,
    discover_gwq_stations,
    fetch_gwq,
    fetch_parameters,
    is_gwq_frame,
    resolve_parameters,
    validate_gwq_value_col,
)


def test_constants_and_aliases() -> None:
    assert GWQ_DATASET_NAME == "gwq"
    assert GWQ_DATASET_ALIASES == frozenset(
        {
            "gwq",
            "groundwater_quality",
            "groundwater quality",
            "ground_water_quality",
            "ground water quality",
        }
    )
    assert len(GWQ_METADATA_COLUMNS) == 12
    assert GWQ_METADATA_COLUMNS[-2:] == ("sample_collection_id", "objectid")
    assert len(GWQ_CATALOG_REQUIRED_COLUMNS) == 9
    assert {"well_type", "aquifer_type", "well_depth_m"} <= set(GWQ_CATALOG_OPTIONAL_COLUMNS)
    assert len(GWQ_PARAMETER_COLUMNS) == 9
    assert len(GWQ_ALL_PARAMETERS) == 97
    assert len(set(GWQ_ALL_PARAMETERS)) == 97
    assert len(GWQ_POPULATED_PARAMETERS) == 52
    assert "uranium" in GWQ_ALL_PARAMETERS
    assert "uranium" in GWQ_POPULATED_PARAMETERS


def test_parameter_validation_and_fetch_parameters(
    gwq_fixture_paths: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p_url = gwq_fixture_paths["parameters"]
    data_url = gwq_fixture_paths["data"]

    populated = fetch_parameters(parameters_url=p_url)
    assert (populated["n_rows"] > 0).all()
    assert "uranium" in set(populated["parameter"])
    assert (
        populated.loc[populated["parameter"] == "uranium", "category"].iloc[0]
        == "Trace Metals & Elements"
    )

    all_params = fetch_parameters(include_empty=True, parameters_url=p_url)
    assert len(all_params) == 97
    assert list(all_params.columns) == list(GWQ_PARAMETER_COLUMNS)

    with pytest.raises(TypeError, match="include_empty"):
        fetch_parameters(include_empty="yes", parameters_url=p_url)

    ec_ascii = fetch_parameters(search="uS/cm", parameters_url=p_url)
    ec_micro = fetch_parameters(search="\u00b5S/cm", parameters_url=p_url)
    ec_greek = fetch_parameters(search="\u03bcS/cm", parameters_url=p_url)
    assert list(ec_ascii["parameter"]) == ["ec_gen"]
    assert list(ec_micro["parameter"]) == ["ec_gen"]
    assert list(ec_greek["parameter"]) == ["ec_gen"]

    metals = fetch_parameters(category="Trace Metals & Elements", parameters_url=p_url)
    assert {"uranium", "_as", "fe"} <= set(metals["parameter"])

    def _must_not_touch_store(self: GwqDataStore, **kwargs: Any) -> Any:
        raise AssertionError("GwqDataStore.resolve_source must not run on invalid parameters=")

    monkeypatch.setattr(GwqDataStore, "resolve_source", _must_not_touch_store)

    for bad_val in (None, "", "   ", [], (), ["all"], ["ALL"], "NO3", "BAD_PARAM", ["no3", ""]):
        with pytest.raises(ValueError):
            fetch_gwq(parameters=bad_val, data_url=data_url)
    for bad_type in (123, True, [123], {"no3": 1}):
        with pytest.raises(TypeError):
            fetch_gwq(parameters=bad_type, data_url=data_url)
    with pytest.raises(ValueError, match=r"Did you mean: no3\?"):
        resolve_parameters("NO3", GWQ_ALL_PARAMETERS)
    with pytest.raises(ValueError, match=r"Did you mean: _as\?"):
        resolve_parameters("as", GWQ_ALL_PARAMETERS)
    with pytest.raises(ValueError, match=r"Did you mean: 'all'\?"):
        resolve_parameters("ALL", GWQ_ALL_PARAMETERS)
    with pytest.raises(TypeError):
        fetch_gwq(parameter="no3", data_url=data_url)


def test_catalog_well_metadata_filters_and_locations(
    gwq_fixture_paths: dict[str, Path],
) -> None:
    c_url = gwq_fixture_paths["catalog"]
    b_url = gwq_fixture_paths["boundary_dir"]

    st_all = discover_gwq_stations(catalog_url=c_url)
    assert len(st_all) == 8
    assert {"well_type", "aquifer_type", "well_depth_m"} <= set(st_all.columns)
    assert st_all["well_depth_m"].dtype == "float64"
    rj_row = st_all.loc[st_all["station_code"] == "RJGW_0001"].iloc[0]
    assert rj_row["well_type"] == "Dug Well"
    assert rj_row["aquifer_type"] == "Unconfined"
    assert rj_row["well_depth_m"] == pytest.approx(18.5)
    assert pd.isna(st_all.loc[st_all["station_code"] == "CG_NWDP_01", "well_depth_m"].iloc[0])

    assert list(discover_gwq_stations(station="049-gwcase", catalog_url=c_url)["station_code"]) == [
        "049-gwcase"
    ]
    assert list(discover_gwq_stations(station="049-GWCASE", catalog_url=c_url)["station_code"]) == [
        "049-GWCASE"
    ]
    assert list(discover_gwq_stations(station="BR_AUR_01 ", catalog_url=c_url)["station_code"]) == [
        "BR_AUR_01 "
    ]

    assert list(discover_gwq_stations(parameter="uranium", catalog_url=c_url)["station_code"]) == [
        "PB_CGWB_01"
    ]
    assert list(discover_gwq_stations(agency="Kerala GW", catalog_url=c_url)["station_code"]) == [
        "KL_NWDP_01"
    ]
    assert list(discover_gwq_stations(search="almas", catalog_url=c_url)["station_code"]) == [
        "RJGW_0001"
    ]

    st_orissa = discover_gwq_stations(state="Orissa", catalog_url=c_url, boundary_url=b_url)
    assert set(st_orissa["station_code"]) == {"049-gwcase", "049-GWCASE"}

    st_bihar = discover_gwq_stations(
        state="Bihar", district="Aurangabad", catalog_url=c_url, boundary_url=b_url
    )
    assert list(st_bihar["station_code"]) == ["BR_AUR_01 "]

    with pytest.raises(AmbiguousLocationError):
        discover_gwq_stations(district="Aurangabad", catalog_url=c_url, boundary_url=b_url)
    with pytest.raises(LocationNotFoundError):
        discover_gwq_stations(state="Narnia", catalog_url=c_url, boundary_url=b_url)
    with pytest.raises(ValueError, match="Omit parameter="):
        discover_gwq_stations(parameter="all", catalog_url=c_url)

    st_bbox = discover_gwq_stations(bbox=(74.0, 26.0, 75.5, 27.0), catalog_url=c_url)
    assert list(st_bbox["station_code"]) == ["RJGW_0001"]

    st_near = discover_gwq_stations(near=(9.93, 76.27, 25.0), catalog_url=c_url)
    assert list(st_near["station_code"]) == ["KL_NWDP_01"]

    loc_states = discover_gwq_locations("state", catalog_url=c_url)
    assert set(loc_states.columns) == {"state", "station_count"}
    assert "Rajasthan" in set(loc_states["state"])

    loc_dist = discover_gwq_locations("district", state="Orissa", catalog_url=c_url, boundary_url=b_url)
    assert list(loc_dist["state"]) == ["Odisha"]
    assert list(loc_dist["district"]) == ["Cuttack"]
    assert int(loc_dist["station_count"].iloc[0]) == 2

    loc_sb = discover_gwq_locations("sub_basin", basin="Ganga", search="chambal", catalog_url=c_url, boundary_url=b_url)
    assert list(loc_sb["sub_basin"]) == ["Chambal Upper"]


def test_fetch_gwq_projection_nwdp_dates_spatial_and_export(
    gwq_fixture_paths: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_url = gwq_fixture_paths["data"]
    b_url = gwq_fixture_paths["boundary_dir"]
    recorded_columns: list[list[str] | None] = []
    recorded_filters: list[Any] = []
    orig_read_table = pq.read_table

    def _spy_read_table(source: Any, columns: Any = None, filters: Any = None, **kwargs: Any) -> Any:
        recorded_columns.append(list(columns) if columns is not None else None)
        recorded_filters.append(filters)
        return orig_read_table(source, columns=columns, filters=filters, **kwargs)

    monkeypatch.setattr(pq, "read_table", _spy_read_table)

    df_rj = fetch_gwq(
        parameters=["no3", "f", "no3"],
        state="Rajasthan",
        start="2021-01-01",
        end="2022-12-31",
        data_url=data_url,
        boundary_url=b_url,
    )
    assert list(df_rj.columns) == [*GWQ_METADATA_COLUMNS, "no3", "f"]
    assert recorded_columns[-1] == [*GWQ_METADATA_COLUMNS, "no3", "f"]
    assert recorded_filters[-1] is not None
    assert len(df_rj) == 2
    assert str(df_rj["objectid"].dtype) == "Int64"
    assert str(df_rj["sample_collection_id"].dtype) == "Int64"
    assert df_rj.attrs["dataset"] == "gwq"

    df_kept = fetch_gwq(
        station="RJGW_0001",
        parameters="no3",
        drop_empty=False,
        data_url=data_url,
    )
    assert len(df_kept) == 3
    assert df_kept["no3"].isna().sum() == 1

    df_unpop_drop = fetch_gwq(parameters="ag", data_url=data_url)
    assert df_unpop_drop.empty
    assert list(df_unpop_drop.columns) == [*GWQ_METADATA_COLUMNS, "ag"]
    assert str(df_unpop_drop["objectid"].dtype) == "Int64"

    df_unpop_keep = fetch_gwq(
        station="RJGW_0001",
        parameters=["no3", "ag"],
        drop_empty=True,
        data_url=data_url,
    )
    assert len(df_unpop_keep) == 2
    assert df_unpop_keep["ag"].isna().all()

    df_all = fetch_gwq(parameters="all", data_url=data_url)
    assert len(df_all.columns) == 12 + 52
    assert len(df_all) == 11

    df_kl = fetch_gwq(parameters="ec_gen", agency="Kerala GW", data_url=data_url)
    assert len(df_kl) == 2
    assert str(df_kl["objectid"].dtype) == "Int64"
    assert str(df_kl["sample_collection_id"].dtype) == "Int64"
    assert df_kl["objectid"].isna().all()
    assert df_kl["sample_collection_id"].isna().all()

    df_search = fetch_gwq(parameters="_as", search="nadia", data_url=data_url)
    assert list(df_search["station_code"]) == ["WBGW_0001"]
    assert df_search.loc[0, "_as"] == pytest.approx(0.085)

    poly = Polygon([(75.0, 30.0), (77.0, 30.0), (77.0, 31.5), (75.0, 31.5)])
    df_geom = fetch_gwq(parameters="uranium", geometry=poly, data_url=data_url)
    assert list(df_geom["station_code"]) == ["PB_CGWB_01"]

    df_near_2 = fetch_gwq(parameters="ec_gen", near=(26.45, 74.64), radius_km=10.0, data_url=data_url)
    assert set(df_near_2["station_code"]) == {"RJGW_0001"}

    with pytest.raises(TypeError):
        fetch_gwq(parameters="no3", mode="manual", data_url=data_url)
    with pytest.raises(ValueError, match="start date"):
        fetch_gwq(parameters="no3", start="2024-01-01", end="2023-01-01", data_url=data_url)
    with pytest.raises(ValueError, match="NaT"):
        fetch_gwq(parameters="no3", start=pd.NaT, data_url=data_url)
    with pytest.raises(ValueError, match="format="):
        fetch_gwq(parameters="no3", format="csv", data_url=data_url)

    out_csv = tmp_path / "gwq_out.csv"
    out_pq = tmp_path / "gwq_out.parquet"
    fetch_gwq(parameters="ec_gen", agency="Kerala GW", data_url=data_url, out=out_csv)
    fetch_gwq(parameters="ec_gen", agency="Kerala GW", data_url=data_url, out=out_pq, format="parquet")
    assert out_csv.is_file()
    assert out_pq.is_file()
    assert len(pd.read_parquet(out_pq)) == 2


def test_store_caching_offline_env_and_corrupt_rejection(
    gwq_fixture_paths: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_path = gwq_fixture_paths["data"]
    raw_bytes = data_path.read_bytes()

    monkeypatch.setenv("WRIS_GWQ_DATA_URL", "https://env.invalid/gwq_data.parquet")
    monkeypatch.setenv("WRIS_GWQ_CATALOG_URL", "https://env.invalid/gwq_catalog.parquet")
    monkeypatch.setenv("WRIS_GWQ_PARAMETERS_URL", "https://env.invalid/gwq_parameters.parquet")
    assert GwqDataStore().data_url == "https://env.invalid/gwq_data.parquet"
    assert GwqCatalogStore().catalog_url == "https://env.invalid/gwq_catalog.parquet"
    assert GwqParametersStore().parameters_url == "https://env.invalid/gwq_parameters.parquet"

    class _FakeResp:
        status_code = 200
        headers = {"ETag": '"gwq-1"'}
        content = raw_bytes

    class _FakeSession:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, url: str, **kwargs: Any) -> _FakeResp:
            self.calls += 1
            return _FakeResp()

    sess = _FakeSession()
    remote_url = "https://example.invalid/gwq_data.parquet"
    cache_dir = tmp_path / "gwq_cache"

    df_online = fetch_gwq(
        station="KL_NWDP_01",
        parameters="ec_gen",
        data_url=remote_url,
        cache_dir=cache_dir,
        session=sess,
    )
    assert sess.calls == 1
    assert len(df_online) == 2

    df_offline = fetch_gwq(
        station="KL_NWDP_01",
        parameters="ec_gen",
        data_url=remote_url,
        cache_dir=cache_dir,
        offline=True,
    )
    assert len(df_offline) == 2

    with pytest.raises(DataNotAvailableError):
        fetch_gwq(
            parameters="ec_gen",
            data_url="https://example.invalid/other.parquet",
            cache_dir=cache_dir,
            offline=True,
        )

    bad_buf = BytesIO()
    pd.DataFrame({"wrong": [1]}).to_parquet(bad_buf, index=False)

    class _BadResp:
        status_code = 200
        headers = {}
        content = bad_buf.getvalue()

    class _BadSession:
        def get(self, url: str, **kwargs: Any) -> _BadResp:
            return _BadResp()

    bad_store = GwqCatalogStore(
        cache_dir=tmp_path / "bad_cat", catalog_url="https://example.invalid/bad.parquet"
    )
    with pytest.raises(DataNotAvailableError):
        bad_store.load(session=_BadSession())
    assert not bad_store.parquet_path.exists()

    cat_local = GwqCatalogStore(catalog_url=gwq_fixture_paths["catalog"])
    c1 = cat_local.load()
    orig = c1.loc[0, "station_code"]
    c1.loc[0, "station_code"] = "MUTATED"
    assert cat_local.load().loc[0, "station_code"] == orig


def test_transforms_validation_and_to_wide(gwq_fixture_paths: dict[str, Path]) -> None:
    df = fetch_gwq(
        station=["RJGW_0001", "KL_NWDP_01"],
        parameters=["ec_gen", "no3"],
        data_url=gwq_fixture_paths["data"],
    )
    assert is_gwq_frame(df) is True
    assert validate_gwq_value_col(df, "ec_gen", fn_name="to_wide") == "ec_gen"

    with pytest.raises(ValueError, match="value_col="):
        validate_gwq_value_col(df, None, fn_name="to_wide")
    with pytest.raises(ValueError, match="value_col="):
        validate_gwq_value_col(df, ["ec_gen", "no3"], fn_name="to_wide")
    for meta_col in (
        "station_name",
        "objectid",
        "sample_collection_id",
        "datetime",
        "well_type",
        "aquifer_type",
        "well_depth_m",
    ):
        with pytest.raises(ValueError, match="metadata column"):
            validate_gwq_value_col(df, meta_col, fn_name="to_wide")

    gw_lvl_df = pd.DataFrame(
        {
            "station_code": ["W1"],
            "datetime": [pd.Timestamp("2023-01-01")],
            "depth_m": [5.0],
        }
    )
    assert is_gwq_frame(gw_lvl_df) is False
    assert validate_gwq_value_col(gw_lvl_df, None, fn_name="to_wide") is None

    swq_df = pd.DataFrame(
        {
            "station_code": ["SWQ1"],
            "datetime": [pd.Timestamp("2023-01-01")],
            "sample_collection_id": [1],
            "objectid": [1],
            "_do": [7.2],
        }
    )
    swq_df.attrs["dataset"] = "swq"
    assert is_gwq_frame(swq_df) is False
    assert validate_gwq_value_col(swq_df, None, fn_name="to_wide") is None

    with pytest.raises(ValueError, match="value_col="):
        wris.to_wide(df)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        wide = wris.to_wide(df, value_col="ec_gen", freq="YE")
    assert caught == []
    assert {"RJGW_0001", "KL_NWDP_01"} <= set(wide.columns)


def test_gwq_code_hygiene_and_no_internal_endpoints() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    gwq_pkg = repo_root / "wrislib" / "gwq"
    tests_dir = repo_root / "tests"
    py_files = sorted(gwq_pkg.rglob("*.py")) + [
        tests_dir / "_gwq_fixtures.py",
        tests_dir / "test_gwq_unit.py",
        tests_dir / "test_gwq_integration.py",
    ]
    assert len(py_files) == 11

    forbidden_tokens = (
        "vercel.app",
        "CWC_RELAY_TOKEN",
        "wris-gwq",
        "postgres",
        "psycopg",
        "SELECT ",
        "indiawris.gov.in/wdo",
        "waterquality_gwq",
        "getGWWater",
        "master_station",
    )

    for py_path in py_files:
        text = py_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) < 500, f"{py_path.name} has {len(lines)} lines (>= 500)"

        with py_path.open("rb") as fh:
            comments = [
                tok for tok in tokenize.tokenize(fh.readline) if tok.type == tokenize.COMMENT
            ]
        assert comments == [], f"{py_path.name} contains # comments: {comments}"

        tree = ast.parse(text, filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(
                node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                assert ast.get_docstring(node) is None, f"{py_path.name} contains a docstring"

        if py_path.parent.name == "gwq":
            for token in forbidden_tokens:
                assert token not in text, f"{py_path.name} leaked forbidden token {token!r}"
