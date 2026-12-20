from __future__ import annotations

import ast
import tokenize
import warnings
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest
from shapely.geometry import Polygon

import wrislib as wris
from wrislib.core.dates import _parse_date
from wrislib.exceptions import AmbiguousLocationError, DataNotAvailableError
from wrislib.swq.constants import SWQ_ALL_PARAMETERS, SWQ_METADATA_COLUMNS


def test_parameters_required_and_validation(swq_fixture_paths: dict[str, Path]) -> None:
    data_url = swq_fixture_paths["data"]

    with pytest.raises(ValueError, match="parameters="):
        wris.swq(data_url=data_url)
    with pytest.raises(ValueError, match="parameters="):
        wris.swq(data_url=data_url, parameters=None)
    with pytest.raises(ValueError, match="parameters="):
        wris.swq(data_url=data_url, parameters="")
    with pytest.raises(ValueError, match="parameters="):
        wris.swq(data_url=data_url, parameters="   ")
    with pytest.raises(ValueError, match="parameters="):
        wris.swq(data_url=data_url, parameters=[])
    with pytest.raises(ValueError, match="single string"):
        wris.swq(data_url=data_url, parameters=["all"])

    with pytest.raises(ValueError, match=r"Did you mean: _do\?") as exc_info:
        wris.swq(data_url=data_url, parameters="DO")
    assert 'wris.parameters("swq")' in str(exc_info.value) or "wris.parameters('swq')" in str(
        exc_info.value
    )

    with pytest.raises(ValueError, match="Unknown SWQ parameter"):
        wris.swq(data_url=data_url, parameters="_DO")

    with pytest.raises(TypeError):
        wris.swq(data_url=data_url, parameters=123)


def test_parameters_single_list_all_and_projection(
    swq_fixture_paths: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_url = swq_fixture_paths["data"]
    recorded_columns: list[list[str] | None] = []
    orig_read_table = pq.read_table

    def spy_read_table(source, columns=None, filters=None, **kwargs):
        recorded_columns.append(list(columns) if columns is not None else None)
        return orig_read_table(source, columns=columns, filters=filters, **kwargs)

    monkeypatch.setattr(pq, "read_table", spy_read_table)

    df_single = wris.swq(data_url=data_url, parameters="_do")
    assert list(df_single.columns) == [*SWQ_METADATA_COLUMNS, "_do"]
    assert recorded_columns[-1] == [*SWQ_METADATA_COLUMNS, "_do"]
    assert df_single["objectid"].dtype == "int64"
    assert str(df_single["sample_collection_id"].dtype) == "Int64"

    df_multi = wris.swq(data_url=data_url, parameters=["na", "na_", "_as", "_24d", "na"])
    assert list(df_multi.columns) == [*SWQ_METADATA_COLUMNS, "na", "na_", "_as", "_24d"]
    assert len(df_multi) == 1
    assert df_multi.loc[0, "na"] == pytest.approx(42.5)
    assert df_multi.loc[0, "na_"] == pytest.approx(31.2)
    assert df_multi.loc[0, "_as"] == pytest.approx(0.004)
    assert df_multi.loc[0, "_24d"] == pytest.approx(0.01)

    df_all = wris.swq(data_url=data_url, parameters="all")
    assert list(df_all.columns) == [*SWQ_METADATA_COLUMNS, *SWQ_ALL_PARAMETERS]
    assert len(df_all.columns) == 12 + 97
    assert len(df_all) == 12


def test_drop_empty_semantics(swq_fixture_paths: dict[str, Path]) -> None:
    data_url = swq_fixture_paths["data"]

    dropped = wris.swq(station="015-lgd3BEH", parameters="_do", data_url=data_url)
    assert len(dropped) == 2
    assert dropped["_do"].notna().all()

    kept = wris.swq(
        station="015-lgd3BEH",
        parameters="_do",
        drop_empty=False,
        data_url=data_url,
    )
    assert len(kept) == 3
    assert kept["_do"].isna().sum() == 1

    all_panel = wris.swq(
        station="015-lgd3BEH",
        parameters="all",
        drop_empty=True,
        data_url=data_url,
    )
    assert len(all_panel) == 3
    assert all_panel.loc[all_panel["objectid"] == 1003, list(SWQ_ALL_PARAMETERS)].isna().all().all()

    partial_any = wris.swq(
        station="CPCB_1035",
        parameters=["_do", "bod3_27"],
        drop_empty=True,
        data_url=data_url,
    )
    assert len(partial_any) == 1
    assert pd.isna(partial_any.loc[0, "bod3_27"])

    all_missing = wris.swq(
        station="CPCB_1035",
        parameters="uranium",
        drop_empty=True,
        data_url=data_url,
    )
    assert all_missing.empty
    assert list(all_missing.columns) == [*SWQ_METADATA_COLUMNS, "uranium"]


def test_opaque_station_codes_and_conflicting_timestamps(
    swq_fixture_paths: dict[str, Path],
) -> None:
    data_url = swq_fixture_paths["data"]

    low = wris.swq(station="049-cdbng", parameters="_do", data_url=data_url)
    assert list(low["station_code"]) == ["049-cdbng"]
    assert list(low["station_name"]) == ["Balehonnur"]
    assert low.loc[0, "_do"] == pytest.approx(8.1)

    high = wris.swq(station="049-CDBNG", parameters="_do", data_url=data_url)
    assert list(high["station_code"]) == ["049-CDBNG"]
    assert list(high["station_name"]) == ["LAKKAVALLI"]
    assert high.loc[0, "_do"] == pytest.approx(5.5)

    clean = wris.swq(station="028-MAHGAND", parameters="_do", data_url=data_url)
    assert list(clean["station_code"]) == ["028-MAHGAND"]
    assert clean.loc[0, "_do"] == pytest.approx(6.4)

    trailing = wris.swq(station="028-MAHGAND ", parameters="_do", data_url=data_url)
    assert list(trailing["station_code"]) == ["028-MAHGAND "]
    assert trailing.loc[0, "_do"] == pytest.approx(4.2)

    df_in = pd.DataFrame({"station_code": ["028-MAHGAND "]})
    from_df = wris.swq(station=df_in, parameters="_do", data_url=data_url)
    assert list(from_df["station_code"]) == ["028-MAHGAND "]

    wgd = wris.swq(station="008-WGDNGP", parameters=["_do", "bod3_27"], data_url=data_url)
    assert len(wgd) == 2
    assert list(wgd["objectid"]) == [4001, 4002]
    assert list(wgd["_do"]) == pytest.approx([7.1, 6.3])

    lbd = wris.swq(station="025-LBDJPG", parameters=["_do", "ph_gen"], data_url=data_url)
    assert len(lbd) == 2
    assert list(lbd["objectid"]) == [5001, 5002]


def test_transforms_require_value_col_and_zero_warnings(
    swq_fixture_paths: dict[str, Path],
) -> None:
    data_url = swq_fixture_paths["data"]
    df = wris.swq(
        station=["015-lgd3BEH", "008-WGDNGP"],
        parameters=["_do", "fe"],
        data_url=data_url,
    )

    with pytest.raises(ValueError, match="value_col="):
        wris.to_wide(df)
    with pytest.raises(ValueError, match="value_col="):
        wris.seasonal_summary(df)
    with pytest.raises(ValueError, match="value_col="):
        wris.to_wide(df, value_col=["_do", "fe"])

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        wide_exact = wris.to_wide(df, value_col="_do")
        wide_monthly = wris.to_wide(df, value_col="fe", freq="ME")
        seas_tidy = wris.seasonal_summary(df, value_col="_do")
        seas_pivot = wris.seasonal_summary(df, value_col="fe", pivot=True)

    assert caught == []
    assert "015-lgd3BEH" in wide_exact.columns
    assert "008-WGDNGP" in wide_exact.columns
    assert wide_exact.loc[pd.Timestamp("2018-04-02 08:00:00"), "008-WGDNGP"] == pytest.approx(6.7)
    assert wide_monthly["015-lgd3BEH"].dropna().tolist() == pytest.approx([0.45, 450.0])
    assert {"year", "season", "value", "count"}.issubset(seas_tidy.columns)
    assert "2023_winter" in seas_pivot.columns
    assert "2023_monsoon" in seas_pivot.columns


def test_parameters_stations_and_locations_discovery(
    swq_fixture_paths: dict[str, Path],
) -> None:
    p_url = swq_fixture_paths["parameters"]
    c_url = swq_fixture_paths["catalog"]
    b_url = swq_fixture_paths["boundary_dir"]

    all_p = wris.parameters("swq", parameters_url=p_url)
    assert len(all_p) == 97
    assert "reported_unit" in all_p.columns
    assert pd.isna(all_p.loc[all_p["parameter"] == "ph_gen", "reported_unit"].iloc[0])
    assert all_p.loc[all_p["parameter"] == "_do", "reported_unit"].iloc[0] == "mg/L"

    alias_p = wris.parameters("surface_water_quality", search="dissolved oxygen", parameters_url=p_url)
    assert list(alias_p["parameter"]) == ["_do"]

    metals = wris.parameters("swq", category="Trace Metals & Metalloids", parameters_url=p_url)
    assert {"fe", "_as"}.issubset(set(metals["parameter"]))

    ec_ascii = wris.parameters("swq", search="uS/cm", parameters_url=p_url)
    ec_micro = wris.parameters("swq", search="\u00b5S/cm", parameters_url=p_url)
    ec_greek = wris.parameters("swq", search="\u03bcS/cm", parameters_url=p_url)
    assert list(ec_ascii["parameter"]) == ["ec_gen"]
    assert list(ec_micro["parameter"]) == ["ec_gen"]
    assert list(ec_greek["parameter"]) == ["ec_gen"]
    assert ec_ascii["reported_unit"].iloc[0] == "\u00b5S/cm at 25\u00b0C"

    ug_ascii = wris.parameters("swq", search="ug/L", parameters_url=p_url)
    ug_micro = wris.parameters("swq", search="\u00b5g/L", parameters_url=p_url)
    ug_greek = wris.parameters("swq", search="\u03bcg/L", parameters_url=p_url)
    assert set(ug_ascii["parameter"]) == {"fe", "_as"}
    assert list(ug_ascii["parameter"]) == list(ug_micro["parameter"]) == list(ug_greek["parameter"])

    with pytest.raises(ValueError):
        wris.parameters("groundwater", parameters_url=p_url)

    st_all = wris.stations("surface_water_quality", catalog_url=c_url)
    assert len(st_all) == 8
    assert "028-MAHGAND " in set(st_all["station_code"])
    assert {"049-cdbng", "049-CDBNG"}.issubset(set(st_all["station_code"]))

    st_search = wris.stations("swq", search="katwa", catalog_url=c_url)
    assert list(st_search["station_code"]) == ["015-lgd3BEH"]

    st_bbox = wris.stations("swq", bbox=(75.0, 13.0, 76.0, 14.0), catalog_url=c_url)
    assert set(st_bbox["station_code"]) == {"049-cdbng", "049-CDBNG"}

    st_24d = wris.stations("swq", parameter="_24d", catalog_url=c_url)
    assert list(st_24d["station_code"]) == ["015-lgd3BEH"]

    st_bihar = wris.stations(
        "swq", state="Bihar", district="Aurangabad", catalog_url=c_url, boundary_url=b_url
    )
    assert list(st_bihar["station_code"]) == ["CPCB_1035"]

    with pytest.raises(AmbiguousLocationError):
        wris.stations("swq", district="Aurangabad", catalog_url=c_url, boundary_url=b_url)

    with pytest.raises(ValueError, match="parameter"):
        wris.stations("groundwater", parameter="_do")
    with pytest.raises(ValueError, match="parameter"):
        wris.stations("discharge", parameter="_do")
    with pytest.raises(ValueError, match="parameter"):
        wris.stations("reservoir", parameter="_do")
    with pytest.raises(ValueError, match="river"):
        wris.stations("swq", river="Ganga", catalog_url=c_url)
    with pytest.raises(ValueError, match="mode"):
        wris.stations("swq", mode="manual", catalog_url=c_url)
    with pytest.raises(ValueError, match="start or end"):
        wris.stations("swq", start=2023, catalog_url=c_url)

    loc_states = wris.locations("swq", catalog_url=c_url)
    assert set(loc_states.columns) == {"state", "station_count"}
    assert "West Bengal" in set(loc_states["state"])

    loc_dist = wris.locations(
        "surface_water_quality", state="West Bengal", catalog_url=c_url, boundary_url=b_url
    )
    assert set(loc_dist["district"]) == {"Purba Bardhaman", "Jalpaiguri"}

    loc_basins = wris.locations("swq", level="basin", catalog_url=c_url)
    assert "Ganga" in set(loc_basins["basin"])

    loc_sub = wris.locations("swq", basin="Ganga", search="bhag", catalog_url=c_url, boundary_url=b_url)
    assert list(loc_sub["sub_basin"]) == ["Bhagirathi"]


def test_spatial_temporal_export_and_offline(
    swq_fixture_paths: dict[str, Path],
    tmp_path: Path,
) -> None:
    data_url = swq_fixture_paths["data"]
    b_url = swq_fixture_paths["boundary_dir"]

    by_basin = wris.swq(
        basin="Ganga", parameters="_do", start=2023, end="2023-07-31", data_url=data_url, boundary_url=b_url
    )
    assert len(by_basin) == 2
    assert set(by_basin["station_code"]) == {"015-lgd3BEH"}

    by_near_3 = wris.swq(near=(23.65, 88.14, 20.0), parameters="_do", data_url=data_url)
    assert set(by_near_3["station_code"]) == {"015-lgd3BEH"}

    by_near_2 = wris.swq(near=(23.65, 88.14), radius_km=20.0, parameters="_do", data_url=data_url)
    assert len(by_near_2) == len(by_near_3)

    by_bbox = wris.swq(bbox=(75.0, 13.0, 76.0, 14.0), parameters="_do", data_url=data_url)
    assert set(by_bbox["station_code"]) == {"049-cdbng", "049-CDBNG"}

    poly = Polygon([(84.5, 25.0), (86.0, 25.0), (86.0, 26.2), (84.5, 26.2)])
    by_geom = wris.swq(geometry=poly, parameters="_do", data_url=data_url)
    assert list(by_geom["station_code"]) == ["CPCB_1035"]

    with pytest.raises(ValueError, match="start date"):
        wris.swq(parameters="_do", start="2024-01-01", end="2023-01-01", data_url=data_url)
    with pytest.raises(ValueError, match="radius_km"):
        wris.swq(parameters="_do", near=(23.65, 88.14), data_url=data_url)
    with pytest.raises(ValueError, match="not both"):
        wris.swq(parameters="_do", near=(23.65, 88.14, 10.0), radius_km=10.0, data_url=data_url)
    with pytest.raises(ValueError, match="format="):
        wris.swq(parameters="_do", format="csv", data_url=data_url)
    with pytest.raises(ValueError, match="NaT"):
        _parse_date(pd.NaT)

    cwc_only = wris.swq(agency="CWC", parameters="_do", data_url=data_url)
    assert set(cwc_only["agency"]) == {"CWC"}
    all_ag = wris.swq(agency="all", parameters="_do", data_url=data_url)
    assert len(all_ag) > len(cwc_only)

    out_csv = tmp_path / "export_swq.csv"
    out_pq = tmp_path / "export_swq.parquet"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        exported = wris.swq(
            basin="Ganga", parameters="_do", data_url=data_url, boundary_url=b_url, out=out_csv
        )
        wris.swq(
            basin="Ganga", parameters="_do", data_url=data_url, boundary_url=b_url, out=out_pq, format="parquet"
        )
    assert caught == []
    assert out_csv.is_file()
    assert out_pq.is_file()
    assert len(pd.read_parquet(out_pq)) == len(exported)

    empty_cache = tmp_path / "empty_cache"
    with pytest.raises(DataNotAvailableError):
        wris.swq(
            parameters="_do",
            offline=True,
            cache_dir=empty_cache,
            data_url="https://example.invalid/swq_data.parquet",
        )

    raw_bytes = data_url.read_bytes()

    class _FakeResponse:
        status_code = 200
        headers = {"ETag": '"swq-test-1"'}
        content = raw_bytes

    class _FakeSession:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, url: str, **kwargs: object) -> _FakeResponse:
            self.calls += 1
            return _FakeResponse()

    fake_session = _FakeSession()
    remote_url = "https://example.invalid/releases/swq_data.parquet"
    remote_cache = tmp_path / "remote_cache"
    df_online = wris.swq(
        station="015-lgd3BEH",
        parameters="_do",
        data_url=remote_url,
        cache_dir=remote_cache,
        session=fake_session,
    )
    assert fake_session.calls == 1
    assert len(df_online) == 2

    df_offline = wris.swq(
        station="015-lgd3BEH",
        parameters="_do",
        data_url=remote_url,
        cache_dir=remote_cache,
        offline=True,
    )
    assert len(df_offline) == 2

    wris.configure(cache_dir=remote_cache)
    info_before = wris.cache.info()
    assert "swq" in info_before["datasets"]
    assert info_before["file_count"] == 2
    assert info_before["total_bytes"] > 0

    removed = wris.cache.clear("surface_water_quality")
    assert removed == 2
    info_after = wris.cache.info()
    assert "swq" not in info_after["datasets"]
    assert info_after["file_count"] == 0


def test_configure_urls_and_bundled_swq_agencies(swq_fixture_paths: dict[str, Path]) -> None:
    wris.configure(
        swq_data_url=swq_fixture_paths["data"],
        swq_catalog_url=swq_fixture_paths["catalog"],
        swq_parameters_url=swq_fixture_paths["parameters"],
        boundary_url=swq_fixture_paths["boundary_dir"],
    )
    assert len(wris.parameters("swq")) == 97
    assert len(wris.stations("swq")) == 8
    assert len(wris.swq(station="015-lgd3BEH", parameters="_do")) == 2

    swq_ag = wris.agencies("swq")
    assert not swq_ag.empty
    assert {"CWC", "CPCB"}.issubset(set(swq_ag["agency"]))
    mh_ag = wris.agencies("surface_water_quality", state="Maharashtra")
    assert "CWC" in set(mh_ag["agency"])


def test_non_swq_transforms_passthrough() -> None:
    gw_df = pd.DataFrame(
        {
            "station_code": ["W1", "W1"],
            "datetime": [pd.Timestamp("2023-01-10"), pd.Timestamp("2023-07-10")],
            "depth_m": [4.0, 2.0],
        }
    )
    wide = wris.to_wide(gw_df)
    assert wide.loc[pd.Timestamp("2023-01-10"), "W1"] == pytest.approx(4.0)
    seas = wris.seasonal_summary(gw_df, pivot=True)
    assert seas.loc[0, "2023_winter"] == pytest.approx(4.0)


def test_swq_code_hygiene_and_no_internal_endpoints() -> None:
    swq_pkg = Path(__file__).resolve().parents[1] / "wrislib" / "swq"
    py_files = sorted(swq_pkg.rglob("*.py"))
    assert len(py_files) >= 7

    forbidden_tokens = (
        "vercel.app",
        "CWC_RELAY_TOKEN",
        "wris-swq",
        "postgres",
        "psycopg",
        "SELECT ",
        "indiawris.gov.in/wdo",
        "waterquality_swq",
        "getSWWater",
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

        for token in forbidden_tokens:
            assert token not in text, f"{py_path.name} leaked forbidden token {token!r}"
