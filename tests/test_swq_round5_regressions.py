from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

import wrislib as wris
from _swq_fixtures import write_minimal_boundary_index
from wrislib.config import get_config
from wrislib.core import store as core_store
from wrislib.exceptions import (
    AmbiguousLocationError,
    DataNotAvailableError,
    LocationNotFoundError,
)
from wrislib.swq.constants import SWQ_ALL_PARAMETERS, SWQ_METADATA_COLUMNS
from wrislib.swq.engine import discover_swq_locations
from wrislib.swq.store import (
    SwqCatalogStore,
    SwqDataStore,
    SwqParametersStore,
    resolve_swq_url,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_EXPLORER_DIR = _REPO_ROOT / "docs" / "explorer"


def _make_alias_fixture_files(dest_dir: Path) -> dict[str, Path]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    base_params = {name: np.nan for name in SWQ_ALL_PARAMETERS}
    specs = [
        ("OD_001", "Cuttack Mahanadi", "Odisha", "Cuttack", "Mahanadi", "Mahanadi Lower", 20.4625, 85.8830, "2025-01-01 08:30:00", 900101, 9001, 7.5),
        ("UP_001", "Prayagraj Sangam", "Uttar Pradesh", "Prayagraj", "Ganga", "Yamuna Lower", 25.4358, 81.8463, "2025-01-01 09:00:00", 900102, 9002, 6.9),
    ]
    rows = []
    cat_rows = []
    for code, name, st, dist, bs, sb, lat, lon, dt, sid, oid, do_val in specs:
        rows.append({
            "station_code": code, "station_name": name, "state": st, "district": dist,
            "basin": bs, "sub_basin": sb, "agency": "CWC", "latitude": lat, "longitude": lon,
            "datetime": pd.Timestamp(dt), "sample_collection_id": sid, "objectid": oid,
            **base_params, "_do": do_val,
        })
        cat_rows.append({
            "station_code": code, "station_name": name, "state": st, "district": dist,
            "basin": bs, "sub_basin": sb, "agency": "CWC", "latitude": lat, "longitude": lon,
            "n_samples": 1, "date_min": "2025-01-01", "date_max": "2025-01-01",
            "n_parameters": 1, "parameters": "_do",
        })
    data_df = pd.DataFrame(rows, columns=[*SWQ_METADATA_COLUMNS, *SWQ_ALL_PARAMETERS])
    data_df["sample_collection_id"] = data_df["sample_collection_id"].astype("Int64")
    data_df["objectid"] = data_df["objectid"].astype("int64")
    data_path = dest_dir / "swq_data.parquet"
    data_df.to_parquet(data_path, index=False)
    cat_path = dest_dir / "swq_catalog.parquet"
    pd.DataFrame(cat_rows).to_parquet(cat_path, index=False)
    return {"data": data_path, "catalog": cat_path}


def test_c1_explorer_js_manifest_and_swq_json_parity() -> None:
    js_text = (_EXPLORER_DIR / "explorer.js").read_text(encoding="utf-8")
    html_text = (_EXPLORER_DIR / "app.html").read_text(encoding="utf-8")
    css_text = (_EXPLORER_DIR / "explorer.css").read_text(encoding="utf-8")
    manifest = json.loads((_EXPLORER_DIR / "data" / "manifest.json").read_text(encoding="utf-8"))
    swq_payload = json.loads((_EXPLORER_DIR / "data" / "swq.json").read_text(encoding="utf-8"))

    for stale in ("d.parameter", "d.parameter_label", "c.dmin", "c.dmax"):
        assert stale not in js_text
    for expected in (
        "dict_columnar_swq_v1",
        "dict_columnar_gwq_v1",
        "buildWqDatasetStore",
        "renderSwqMeasuredParamsHtml",
        "appendWqParametersArg",
        "raw.param_index",
        "c.d0",
        "c.d1",
        "row-parameter",
        "filter-parameter",
    ):
        assert expected in js_text
    assert 'id="row-parameter"' in html_text
    assert 'id="filter-parameter"' in html_text
    assert 'id="btn-dataset-picker"' in html_text
    assert 'id="dataset-popover"' in html_text
    assert "max-width: 980px" in css_text
    assert "max-width: 640px" in css_text

    assert [d["id"] for d in manifest["datasets"]] == [
        "discharge",
        "groundwater",
        "swq",
        "gwq",
        "reservoir",
        "reservoir_operations",
    ]
    swq_ds = manifest["datasets"][2]
    assert swq_ds["short_label"] == "Surface WQ"
    assert swq_ds["accent"] == "#059669"
    assert swq_ds["cluster"] is False
    assert swq_ds["has_parameter_filter"] is True
    assert swq_ds["id_kwarg"] == "station"
    assert swq_ds["count"] == swq_payload["count"]
    assert swq_payload["format"] == "dict_columnar_swq_v1"
    assert {"format", "count", "param_index", "dict", "cols", "meta"} <= set(swq_payload.keys())
    assert {"state", "district", "basin", "sub_basin", "agency"} == set(swq_payload["dict"].keys())
    assert {"code", "name", "lat", "lon", "s", "d", "b", "sb", "a", "n", "d0", "d1", "p"} == set(
        swq_payload["cols"].keys()
    )
    assert {"id", "label", "unit", "n_stations"} == set(swq_payload["param_index"][0].keys())

    gwq_payload = json.loads((_EXPLORER_DIR / "data" / "gwq.json").read_text(encoding="utf-8"))
    gwq_ds = manifest["datasets"][3]
    assert gwq_ds["short_label"] == "Groundwater WQ"
    assert gwq_ds["accent"] == "#0d9488"
    assert gwq_ds["cluster"] is True
    assert gwq_ds["has_parameter_filter"] is True
    assert gwq_ds["id_kwarg"] == "station"
    assert gwq_ds["count"] == gwq_payload["count"]
    assert gwq_payload["format"] == "dict_columnar_gwq_v1"
    assert {"format", "count", "param_index", "dict", "cols", "meta"} <= set(gwq_payload.keys())
    assert {"state", "district", "basin", "sub_basin", "agency", "well_type", "aquifer"} == set(
        gwq_payload["dict"].keys()
    )
    assert {
        "code", "name", "lat", "lon", "s", "d", "b", "sb", "a", "wt", "aq", "depth", "n", "d0", "d1", "p"
    } == set(gwq_payload["cols"].keys())


def test_c2_fresh_cache_always_uses_boundary_plugin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixtures = _make_alias_fixture_files(tmp_path / "data")
    index_bytes = write_minimal_boundary_index(tmp_path / "src_bdy")
    fresh_cache = tmp_path / "fresh_cache"
    get_calls: list[str] = []

    class _FakeResp:
        status_code = 200
        headers = {"ETag": '"bdy-2026"'}
        content = index_bytes

    def _fake_get(url: str, **kwargs: Any) -> _FakeResp:
        get_calls.append(url)
        return _FakeResp()

    monkeypatch.setattr(core_store.requests, "get", _fake_get)

    od = wris.swq(state="Orissa", parameters="_do", data_url=fixtures["data"], cache_dir=fresh_cache)
    assert len(get_calls) == 1
    assert (fresh_cache / "boundaries" / "2026" / "boundaries_2026_index.json").is_file()
    assert list(od["station_code"]) == ["OD_001"]

    up = wris.swq(district="Allahabad", parameters="_do", data_url=fixtures["data"], cache_dir=fresh_cache)
    assert list(up["station_code"]) == ["UP_001"]

    with pytest.raises(AmbiguousLocationError):
        wris.swq(district="Aurangabad", parameters="_do", data_url=fixtures["data"], cache_dir=fresh_cache)
    with pytest.raises(AmbiguousLocationError):
        wris.swq(
            station="OD_001", district="Aurangabad", parameters="_do", data_url=fixtures["data"], cache_dir=fresh_cache
        )
    with pytest.raises(LocationNotFoundError):
        wris.swq(state="Narnia", parameters="_do", data_url=fixtures["data"], cache_dir=fresh_cache)
    with pytest.raises(DataNotAvailableError):
        wris.swq(
            state="Orissa",
            parameters="_do",
            data_url=fixtures["data"],
            cache_dir=tmp_path / "empty_offline",
            offline=True,
        )


def test_h1_corrupt_remote_stores_no_cache_poison_and_m4_copy(
    swq_fixture_paths: dict[str, Path],
    tmp_path: Path,
) -> None:
    def _to_pq_bytes(df: pd.DataFrame) -> bytes:
        buf = BytesIO()
        df.to_parquet(buf, index=False)
        return buf.getvalue()

    bad_bytes = _to_pq_bytes(pd.DataFrame({"wrong_col": [1, 2]}))
    empty_cat_bytes = _to_pq_bytes(pd.read_parquet(swq_fixture_paths["catalog"]).iloc[0:0])
    empty_param_bytes = _to_pq_bytes(pd.read_parquet(swq_fixture_paths["parameters"]).iloc[0:0])

    def _session_returning(payload: bytes) -> Any:
        class _Resp:
            status_code = 200
            headers = {"ETag": '"test"'}
            content = payload

        class _Sess:
            def get(self, url: str, **kwargs: Any) -> _Resp:
                return _Resp()

        return _Sess()

    for label, payload in (("bad", bad_bytes), ("empty", empty_cat_bytes)):
        cat_store = SwqCatalogStore(
            cache_dir=tmp_path / f"cat_{label}", catalog_url="https://example.invalid/cat.parquet"
        )
        with pytest.raises(DataNotAvailableError):
            cat_store.load(session=_session_returning(payload))
        assert not cat_store.parquet_path.exists()
        assert not cat_store.meta_path.exists()

    for label, payload in (("bad", bad_bytes), ("empty", empty_param_bytes)):
        param_store = SwqParametersStore(
            cache_dir=tmp_path / f"par_{label}", parameters_url="https://example.invalid/par.parquet"
        )
        with pytest.raises(DataNotAvailableError):
            param_store.load(session=_session_returning(payload))
        assert not param_store.parquet_path.exists()
        assert not param_store.meta_path.exists()

    cat_local = SwqCatalogStore(catalog_url=swq_fixture_paths["catalog"])
    c1 = cat_local.load()
    orig_code = c1.loc[0, "station_code"]
    c1.loc[0, "station_code"] = "MUTATED"
    assert cat_local.load().loc[0, "station_code"] == orig_code

    param_local = SwqParametersStore(parameters_url=swq_fixture_paths["parameters"])
    p1 = param_local.load()
    orig_param = p1.loc[0, "parameter"]
    p1.loc[0, "parameter"] = "MUTATED"
    assert param_local.load().loc[0, "parameter"] == orig_param


def test_h2_store_url_config_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = get_config()
    monkeypatch.setenv("WRIS_SWQ_DATA_URL", "https://env.invalid/data.parquet")
    wris.configure(swq_data_url="https://cfg.invalid/data.parquet")
    assert SwqDataStore().data_url == "https://cfg.invalid/data.parquet"
    assert (
        SwqDataStore(data_url="https://override.invalid/data.parquet").data_url
        == "https://override.invalid/data.parquet"
    )

    monkeypatch.setattr(cfg, "swq_data_url", None)
    assert SwqDataStore().data_url == "https://env.invalid/data.parquet"

    wris.configure(
        swq_catalog_url="https://cfg.invalid/catalog.parquet",
        swq_parameters_url="https://cfg.invalid/params.parquet",
    )
    assert SwqCatalogStore().catalog_url == "https://cfg.invalid/catalog.parquet"
    assert SwqParametersStore().parameters_url == "https://cfg.invalid/params.parquet"
    assert (
        resolve_swq_url(
            None,
            config_attr="swq_catalog_url",
            env_var="WRIS_SWQ_CATALOG_URL",
            default_url="https://def.invalid/c.parquet",
        )
        == "https://cfg.invalid/catalog.parquet"
    )


def test_h3_locations_resolves_aliases_and_boundary_kwargs(tmp_path: Path) -> None:
    fixtures = _make_alias_fixture_files(tmp_path / "loc_data")
    bdy_dir = tmp_path / "loc_bdy"
    write_minimal_boundary_index(bdy_dir)
    fresh_cache = tmp_path / "loc_cache"

    od_districts = wris.locations(
        "swq",
        state="Orissa",
        boundary="2026",
        boundary_url=bdy_dir,
        cache_dir=fresh_cache,
        catalog_url=fixtures["catalog"],
    )
    assert list(od_districts["state"]) == ["Odisha"]
    assert list(od_districts["district"]) == ["Cuttack"]

    direct = discover_swq_locations(
        "district",
        state="Orissa",
        boundary="2026",
        boundary_url=bdy_dir,
        cache_dir=fresh_cache,
        catalog_url=fixtures["catalog"],
    )
    assert list(direct["district"]) == ["Cuttack"]

    with pytest.raises(LocationNotFoundError):
        wris.locations(
            "swq", state="Narnia", boundary_url=bdy_dir, cache_dir=fresh_cache, catalog_url=fixtures["catalog"]
        )
    with pytest.raises(LocationNotFoundError):
        wris.locations(
            "swq", basin="Narnia", boundary_url=bdy_dir, cache_dir=fresh_cache, catalog_url=fixtures["catalog"]
        )


def test_h4_stations_parameter_strict_validation(swq_fixture_paths: dict[str, Path]) -> None:
    c_url = swq_fixture_paths["catalog"]
    for bad in ("_DO", "DO", " _do ", ["_do", "_DO"]):
        with pytest.raises(ValueError, match=r"Did you mean: _do\?"):
            wris.stations("swq", parameter=bad, catalog_url=c_url)
    with pytest.raises(ValueError, match="Unknown SWQ parameter"):
        wris.stations("swq", parameter="NONEXISTENT", catalog_url=c_url)
    with pytest.raises(ValueError, match="Omit parameter="):
        wris.stations("swq", parameter="all", catalog_url=c_url)


def test_h5_invalid_parameters_fail_before_store_and_l2_all_hint(
    swq_fixture_paths: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _must_not_touch_store(self: SwqDataStore, **kwargs: Any) -> Any:
        raise AssertionError("SwqDataStore.resolve_source must not be called for invalid parameters=")

    monkeypatch.setattr(SwqDataStore, "resolve_source", _must_not_touch_store)

    for bad_val in (None, "", "   ", [], (), ["all"], ["ALL"], "_DO", "BAD_PARAM", ["_do", ""]):
        with pytest.raises(ValueError):
            wris.swq(parameters=bad_val, data_url="https://example.invalid/swq_data.parquet")
    for bad_type in (123, True, [123], {"_do": 1}):
        with pytest.raises(TypeError):
            wris.swq(parameters=bad_type, data_url="https://example.invalid/swq_data.parquet")
    with pytest.raises(ValueError, match=r"Did you mean: 'all'\?"):
        wris.swq(parameters="ALL", data_url="https://example.invalid/swq_data.parquet")

    monkeypatch.undo()
    gen_df = wris.swq(
        station="015-lgd3BEH",
        parameters=(p for p in ["_do", "fe"]),
        data_url=swq_fixture_paths["data"],
    )
    assert list(gen_df.columns) == [*SWQ_METADATA_COLUMNS, "_do", "fe"]
    assert len(gen_df) == 2


def test_m1_m2_m3_m4_l1_l2_contracts(
    swq_fixture_paths: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_url = swq_fixture_paths["data"]

    with pytest.raises(TypeError):
        wris.swq(parameters="_do", catalog_url="https://example.invalid/c.parquet", data_url=data_url)
    with pytest.raises(TypeError):
        wris.swq(parameters="_do", parameters_url="https://example.invalid/p.parquet", data_url=data_url)
    with pytest.raises(TypeError):
        wris.swq(stations="015-lgd3BEH", parameters="_do", data_url=data_url)
    with pytest.raises(TypeError):
        wris.stations("swq", stations="015-lgd3BEH", catalog_url=swq_fixture_paths["catalog"])

    with pytest.raises(ValueError, match="NaT"):
        wris.swq(start=pd.NaT, parameters="_do", data_url=data_url)
    with pytest.raises(ValueError, match="NaT"):
        wris.swq(end=pd.NaT, parameters="_do", data_url=data_url)

    with pytest.raises(ValueError) as exc_info:
        wris.swq(start="2025-01-01 15:00:00", end="2025-01-01 10:00:00", parameters="_do", data_url=data_url)
    assert "2025-01-01 15:00:00" in str(exc_info.value)
    assert "2025-01-01 10:00:00" in str(exc_info.value)

    recorded_filters: list[Any] = []
    orig_read_table = pq.read_table

    def _spy_read_table(source: Any, columns: Any = None, filters: Any = None, **kwargs: Any) -> Any:
        recorded_filters.append(filters)
        return orig_read_table(source, columns=columns, filters=filters, **kwargs)

    monkeypatch.setattr(pq, "read_table", _spy_read_table)
    window = wris.swq(
        station="015-lgd3BEH", parameters="_do", start="2023-01-01", end="2023-07-31", data_url=data_url
    )
    assert len(window) == 2
    assert recorded_filters[-1] is not None
    assert {"station_code", "datetime"} <= {clause[0] for clause in recorded_filters[-1]}

    for meta_col in ("station_name", "objectid", "sample_collection_id", "datetime"):
        with pytest.raises(ValueError, match="metadata column"):
            wris.to_wide(window, value_col=meta_col)
        with pytest.raises(ValueError, match="metadata column"):
            wris.seasonal_summary(window, value_col=meta_col)
