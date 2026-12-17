from __future__ import annotations

import json
import warnings
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests
from shapely.geometry import Polygon

import wrislib
from wrislib.config import resolve_boundary_url, resolve_boundary_version
from wrislib.core.boundaries import (
    ADMIN_BOUNDARY_COLUMNS,
    BASIN_BOUNDARY_COLUMNS,
    BoundaryPlugin,
    normalize_boundary_name,
)
from wrislib.exceptions import (
    AmbiguousLocationError,
    DataNotAvailableError,
    LocationNotFoundError,
)
from wrislib.groundwater.adapter import GROUNDWATER_COLUMNS
from wrislib.groundwater.catalog import CATALOG_COLUMNS


def _sample_boundary_index(version: str = "2026") -> dict[str, Any]:
    return {
        "meta": {
            "version": version,
            "sources": {
                "soi": "Survey of India",
                "cwc": "Central Water Commission",
            },
            "counts": {
                "states": 8,
                "districts": 15,
                "basins": 4,
                "sub_basins": 5,
            },
        },
        "states": [
            "Bihar",
            "Chhattisgarh",
            "Haryana",
            "Himachal Pradesh",
            "Karnataka",
            "Maharashtra",
            "Odisha",
            "Puducherry",
            "Uttar Pradesh",
        ],
        "districts": [
            {"district": "Aurangabad", "state": "Bihar", "lgd_code": 189},
            {"district": "Bijapur", "state": "Chhattisgarh", "lgd_code": 636},
            {"district": "Bilaspur", "state": "Chhattisgarh", "lgd_code": 375},
            {"district": "Gurugram", "state": "Haryana", "lgd_code": 62},
            {"district": "Hisar", "state": "Haryana", "lgd_code": 63},
            {"district": "Bilaspur", "state": "Himachal Pradesh", "lgd_code": 15},
            {"district": "Bengaluru Rural", "state": "Karnataka", "lgd_code": 526},
            {"district": "Bengaluru South", "state": "Karnataka", "lgd_code": 631},
            {"district": "Bengaluru Urban", "state": "Karnataka", "lgd_code": 525},
            {"district": "Vijayapura", "state": "Karnataka", "lgd_code": 530},
            {"district": "Chhatrapati Sambhajinagar", "state": "Maharashtra", "lgd_code": 461},
            {"district": "Pune", "state": "Maharashtra", "lgd_code": 490},
            {"district": "Puducherry", "state": "Puducherry", "lgd_code": 600},
            {"district": "Kanpur Dehat", "state": "Uttar Pradesh", "lgd_code": 147},
            {"district": "Kanpur Nagar", "state": "Uttar Pradesh", "lgd_code": 148},
            {"district": "Prayagraj", "state": "Uttar Pradesh", "lgd_code": 118},
        ],
        "basins": [
            "Brahmaputra",
            "Cauvery",
            "Ganga",
            "Krishna",
            "Tapi",
        ],
        "sub_basins": [
            {"sub_basin": "Brahmaputra Lower", "basin": "Brahmaputra"},
            {"sub_basin": "Cauvery Upper", "basin": "Cauvery"},
            {"sub_basin": "Yamuna Upper", "basin": "Ganga"},
            {"sub_basin": "Bhima Upper", "basin": "Krishna"},
            {"sub_basin": "Tapi Upper", "basin": "Tapi"},
        ],
        "state_aliases": {
            "orissa": "Odisha",
            "pondicherry": "Puducherry",
        },
        "district_aliases": {
            "poona": [{"district": "Pune", "state": "Maharashtra"}],
            "allahabad": [{"district": "Prayagraj", "state": "Uttar Pradesh"}],
            "gurgaon": [{"district": "Gurugram", "state": "Haryana"}],
            "aurangabad": [{"district": "Chhatrapati Sambhajinagar", "state": "Maharashtra"}],
            "bijapur": [{"district": "Vijayapura", "state": "Karnataka"}],
        },
        "split_districts": {
            "bengaluru": {
                "state": "Karnataka",
                "districts": ["Bengaluru Rural", "Bengaluru South", "Bengaluru Urban"],
            },
            "bangalore": {
                "state": "Karnataka",
                "districts": ["Bengaluru Rural", "Bengaluru South", "Bengaluru Urban"],
            },
            "kanpur": {
                "state": "Uttar Pradesh",
                "districts": ["Kanpur Dehat", "Kanpur Nagar"],
            },
        },
        "newer_districts": {
            "hansi": {
                "name": "Hansi",
                "state": "Haryana",
                "parent_district": "Hisar",
            }
        },
        "not_districts": {
            "mahe": {
                "name": "Mahe",
                "state": "Puducherry",
                "parent_district": "Puducherry",
            }
        },
        "basin_aliases": {
            "brahamaputra": "Brahmaputra",
            "kaveri": "Cauvery",
            "tapti": "Tapi",
        },
        "sub_basin_aliases": {
            "kaveri upper": "Cauvery Upper",
            "tapti upper": "Tapi Upper",
        },
    }


def _sample_boundary_stations_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "station_code": "GW_PUNE_1",
                "state": "Maharashtra",
                "district": "Pune",
                "basin": "Krishna",
                "sub_basin": "Bhima Upper",
            },
            {
                "station_code": "GW_PUNE_2",
                "state": "Maharashtra",
                "district": "Pune",
                "basin": "Krishna",
                "sub_basin": "Bhima Upper",
            },
            {
                "station_code": "GW_CSN_1",
                "state": "Maharashtra",
                "district": "Chhatrapati Sambhajinagar",
                "basin": "Tapi",
                "sub_basin": "Tapi Upper",
            },
            {
                "station_code": "GW_AUR_BR",
                "state": "Bihar",
                "district": "Aurangabad",
                "basin": "Ganga",
                "sub_basin": "Yamuna Upper",
            },
            {
                "station_code": "GW_SLIVER_1",
                "state": "Karnataka",
                "district": "Bengaluru Urban",
                "basin": "Krishna",
                "sub_basin": "Cauvery Upper",
            },
        ]
    )


def _sample_catalog_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "station_code": "GW_PUNE_1",
                "station_name": "Pune Central PZ",
                "agency": "CGWB",
                "latitude": 18.5204,
                "longitude": 73.8567,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 60.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "GW_PUNE_2",
                "station_name": "Pune Rural DW",
                "agency": "Maharashtra GW",
                "latitude": 18.7000,
                "longitude": 74.1000,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 18.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "GW_CSN_1",
                "station_name": "Sambhajinagar PZ",
                "agency": "CGWB",
                "latitude": 19.8762,
                "longitude": 75.3433,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 55.0,
                "aquifer_type": "Basalt",
            },
            {
                "station_code": "GW_AUR_BR",
                "station_name": "Aurangabad Bihar DW",
                "agency": "CGWB",
                "latitude": 24.7520,
                "longitude": 84.3742,
                "mode": "Manual",
                "well_type": "Dug Well",
                "well_depth_m": 22.0,
                "aquifer_type": "Alluvium",
            },
            {
                "station_code": "GW_SLIVER_1",
                "station_name": "Bengaluru Border PZ",
                "agency": "CGWB",
                "latitude": 12.9716,
                "longitude": 77.5946,
                "mode": "Telemetric",
                "well_type": "Piezometer",
                "well_depth_m": 75.0,
                "aquifer_type": "Hard Rock",
            },
        ]
    )


def _write_boundary_dir(
    root: Path,
    *,
    version: str = "2026",
    index_payload: dict[str, Any] | None = None,
    stations_df: pd.DataFrame | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    idx = index_payload if index_payload is not None else _sample_boundary_index(version)
    df = stations_df if stations_df is not None else _sample_boundary_stations_df()
    (root / f"boundaries_{version}_index.json").write_text(
        json.dumps(idx, indent=2),
        encoding="utf-8",
    )
    df.to_parquet(root / f"boundaries_{version}_stations.parquet", index=False)
    return root


def _write_catalog(path: Path) -> Path:
    _sample_catalog_df().to_parquet(path, index=False)
    return path


def _parquet_bytes(df: pd.DataFrame) -> bytes:
    buf = BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue()


class _FakeHttpResponse:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code
        self.headers: dict[str, str] = {"ETag": '"bdy-v1"'}


class _FakeWrisClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
        self.calls.append(dict(json_body))
        return [
            {
                "dataTime": "2024-03-10T00:00:00",
                "dataValue": -6.5,
                "unitCode": "m",
                "datatypeCode": "GGZ",
                "datatypeDescription": "GPRS-Water Level",
            }
        ]

    def close(self) -> None:
        return None


def test_normalize_boundary_name_and_resolution_rules(tmp_path: Path) -> None:
    assert normalize_boundary_name("Jammu & Kashmir") == "jammu and kashmir"
    assert normalize_boundary_name("  Dr. B.R. Ambedkar (East)  ") == "dr b r ambedkar east"
    assert normalize_boundary_name("Vav-Tharad") == "vav tharad"

    bdir = _write_boundary_dir(tmp_path / "bdy")
    plugin = BoundaryPlugin(base_url=bdir, cache_dir=tmp_path / "cache")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        assert plugin.resolve_state("Orissa") == "Odisha"
        assert plugin.resolve_state("Maharashtra") == "Maharashtra"
        assert plugin.resolve_district("Pune") == ("Pune", "Maharashtra")
        assert plugin.resolve_district("Poona") == ("Pune", "Maharashtra")
        assert plugin.resolve_district("Allahabad") == ("Prayagraj", "Uttar Pradesh")
        assert plugin.resolve_district("Gurgaon") == ("Gurugram", "Haryana")
        assert plugin.resolve_basin("Brahamaputra") == "Brahmaputra"
        assert plugin.resolve_basin("Kaveri") == "Cauvery"
        assert plugin.resolve_sub_basin("Kaveri Upper") == ("Cauvery Upper", "Cauvery")
        assert plugin.resolve_sub_basin("Kaveri Upper", basins="Kaveri") == (
            "Cauvery Upper",
            "Cauvery",
        )

        with pytest.raises(AmbiguousLocationError) as exc_aur:
            plugin.resolve_district("Aurangabad")
        assert "Bihar" in str(exc_aur.value)
        assert "Maharashtra" in str(exc_aur.value)
        assert "Chhatrapati Sambhajinagar" in str(exc_aur.value)
        assert "state=" in str(exc_aur.value)

        assert plugin.resolve_district("Aurangabad", states="Maharashtra") == (
            "Chhatrapati Sambhajinagar",
            "Maharashtra",
        )
        assert plugin.resolve_district("Aurangabad", states="Bihar") == (
            "Aurangabad",
            "Bihar",
        )

        with pytest.raises(AmbiguousLocationError) as exc_bij:
            plugin.resolve_district("Bijapur")
        assert "Chhattisgarh" in str(exc_bij.value)
        assert "Karnataka" in str(exc_bij.value)
        assert plugin.resolve_district("Bijapur", states="Karnataka") == (
            "Vijayapura",
            "Karnataka",
        )

        with pytest.raises(AmbiguousLocationError) as exc_bil:
            plugin.resolve_district("Bilaspur")
        assert "Chhattisgarh" in str(exc_bil.value)
        assert "Himachal Pradesh" in str(exc_bil.value)

        with pytest.raises(AmbiguousLocationError) as exc_blr:
            plugin.resolve_district("Bengaluru")
        assert "Bengaluru Rural" in str(exc_blr.value)
        assert "Bengaluru South" in str(exc_blr.value)
        assert "Bengaluru Urban" in str(exc_blr.value)

        with pytest.raises(AmbiguousLocationError) as exc_knp:
            plugin.resolve_district("Kanpur")
        assert "Kanpur Dehat" in str(exc_knp.value)
        assert "Kanpur Nagar" in str(exc_knp.value)

        with pytest.raises(LocationNotFoundError) as exc_hansi:
            plugin.resolve_district("Hansi")
        assert "2026" in str(exc_hansi.value)
        assert "Hisar" in str(exc_hansi.value)

        with pytest.raises(LocationNotFoundError) as exc_mahe:
            plugin.resolve_district("Mahe")
        assert "Puducherry" in str(exc_mahe.value)

        with pytest.raises(LocationNotFoundError, match=r"Found: Pune \(Maharashtra\)"):
            plugin.resolve_district("Pune", states="Bihar")

        with pytest.raises(
            LocationNotFoundError, match=r"Found: Cauvery Upper \(Cauvery\)"
        ):
            plugin.resolve_sub_basin("Cauvery Upper", basins="Ganga")

        with pytest.raises(LocationNotFoundError, match=r"Did you mean: Pune\?"):
            plugin.resolve_district("Pume")

        with pytest.raises(LocationNotFoundError, match=r"Did you mean: Maharashtra\?"):
            plugin.resolve_state("Maharastra")

        with pytest.raises(LocationNotFoundError, match=r"Did you mean: Cauvery\?"):
            plugin.resolve_basin("Cauvry")

        meta = plugin.info()
        assert meta["version"] == "2026"

    assert caught == []


def test_column_attachment_contract_stations_groundwater_and_combinations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bdir = _write_boundary_dir(tmp_path / "bdy")
    cat_path = _write_catalog(tmp_path / "cat.parquet")
    client = _FakeWrisClient()

    def _forbid_boundary_load(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("BoundaryPlugin must not be loaded when no boundary filter is used")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        monkeypatch.setattr(BoundaryPlugin, "query_stations", _forbid_boundary_load)
        st_spatial = wrislib.stations(
            "groundwater",
            near=(18.5204, 73.8567, 10.0),
            catalog_url=cat_path,
        )
        assert list(st_spatial.columns) == CATALOG_COLUMNS
        assert len(st_spatial.columns) == 9
        assert list(st_spatial["station_code"]) == ["GW_PUNE_1"]

        gw_spatial = wrislib.groundwater(
            near=(18.5204, 73.8567, 10.0),
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            progress=False,
            client=client,
        )
        assert list(gw_spatial.columns) == GROUNDWATER_COLUMNS
        assert len(gw_spatial.columns) == 14
        assert "boundary_version" not in gw_spatial.attrs

    monkeypatch.undo()

    expected_st_admin = [
        "station_code",
        "station_name",
        "agency",
        *ADMIN_BOUNDARY_COLUMNS,
        *CATALOG_COLUMNS[3:],
    ]
    expected_st_basin = [
        "station_code",
        "station_name",
        "agency",
        *BASIN_BOUNDARY_COLUMNS,
        *CATALOG_COLUMNS[3:],
    ]
    expected_st_both = [
        "station_code",
        "station_name",
        "agency",
        *ADMIN_BOUNDARY_COLUMNS,
        *BASIN_BOUNDARY_COLUMNS,
        *CATALOG_COLUMNS[3:],
    ]
    expected_gw_admin = [
        "station_code",
        "station_name",
        "agency",
        *ADMIN_BOUNDARY_COLUMNS,
        *GROUNDWATER_COLUMNS[3:],
    ]
    expected_gw_basin = [
        "station_code",
        "station_name",
        "agency",
        *BASIN_BOUNDARY_COLUMNS,
        *GROUNDWATER_COLUMNS[3:],
    ]
    expected_gw_both = [
        "station_code",
        "station_name",
        "agency",
        *ADMIN_BOUNDARY_COLUMNS,
        *BASIN_BOUNDARY_COLUMNS,
        *GROUNDWATER_COLUMNS[3:],
    ]

    with warnings.catch_warnings(record=True) as caught_bdy:
        warnings.simplefilter("always")

        st_admin = wrislib.stations(
            "groundwater",
            district="Poona",
            catalog_url=cat_path,
            boundary_url=bdir,
        )
        assert list(st_admin.columns) == expected_st_admin
        assert len(st_admin.columns) == 11
        assert set(st_admin["station_code"]) == {"GW_PUNE_1", "GW_PUNE_2"}
        assert set(st_admin["state"]) == {"Maharashtra"}
        assert set(st_admin["district"]) == {"Pune"}

        st_basin = wrislib.stations(
            "groundwater",
            sub_basin="Kaveri Upper",
            catalog_url=cat_path,
            boundary_url=bdir,
        )
        assert list(st_basin.columns) == expected_st_basin
        assert len(st_basin.columns) == 11
        assert list(st_basin["station_code"]) == ["GW_SLIVER_1"]
        assert list(st_basin["sub_basin"]) == ["Cauvery Upper"]

        st_both = wrislib.stations(
            "groundwater",
            state="Maharashtra",
            basin="Krishna",
            catalog_url=cat_path,
            boundary_url=bdir,
        )
        assert list(st_both.columns) == expected_st_both
        assert len(st_both.columns) == 13
        assert set(st_both["station_code"]) == {"GW_PUNE_1", "GW_PUNE_2"}

        st_combo_mode = wrislib.stations(
            "groundwater",
            district="Pune",
            mode="telemetric",
            agency="CGWB",
            catalog_url=cat_path,
            boundary_url=bdir,
        )
        assert list(st_combo_mode["station_code"]) == ["GW_PUNE_1"]

        pune_poly = Polygon(
            [(73.7, 18.4), (74.0, 18.4), (74.0, 18.6), (73.7, 18.6), (73.7, 18.4)]
        )
        st_combo_geom = wrislib.stations(
            "groundwater",
            district="Pune",
            geometry=pune_poly,
            catalog_url=cat_path,
            boundary_url=bdir,
        )
        assert list(st_combo_geom["station_code"]) == ["GW_PUNE_1"]

        st_combo_near = wrislib.stations(
            "groundwater",
            district="Pune",
            near=(18.5204, 73.8567, 5.0),
            catalog_url=cat_path,
            boundary_url=bdir,
        )
        assert list(st_combo_near["station_code"]) == ["GW_PUNE_1"]

        gw_admin = wrislib.groundwater(
            district="Aurangabad",
            state="Maharashtra",
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            boundary_url=bdir,
            progress=False,
            client=client,
        )
        assert list(gw_admin.columns) == expected_gw_admin
        assert len(gw_admin.columns) == 16
        assert list(gw_admin["station_code"]) == ["GW_CSN_1"]
        assert list(gw_admin["district"]) == ["Chhatrapati Sambhajinagar"]
        assert gw_admin.attrs["boundary_version"] == "2026"

        summary_admin = wrislib.stations.from_dataframe(gw_admin)
        assert {"state", "district"}.issubset(summary_admin.columns)
        assert "basin" not in summary_admin.columns

        gw_basin = wrislib.groundwater(
            basin="Tapti",
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            boundary_url=bdir,
            progress=False,
            client=client,
        )
        assert list(gw_basin.columns) == expected_gw_basin
        assert len(gw_basin.columns) == 16
        assert list(gw_basin["basin"]) == ["Tapi"]

        gw_both = wrislib.groundwater(
            district="Pune",
            basin="Krishna",
            agency="CGWB",
            mode="telemetric",
            start="2024-01-01",
            end="2024-12-31",
            cache=False,
            catalog_url=cat_path,
            boundary_url=bdir,
            progress=False,
            client=client,
        )
        assert list(gw_both.columns) == expected_gw_both
        assert len(gw_both.columns) == 18
        assert list(gw_both["station_code"]) == ["GW_PUNE_1"]

        st_empty = wrislib.stations(
            "groundwater",
            state="Bihar",
            basin="Cauvery",
            catalog_url=cat_path,
            boundary_url=bdir,
        )
        assert st_empty.empty
        assert list(st_empty.columns) == expected_st_both

        with pytest.raises(DataNotAvailableError, match="No groundwater stations matched"):
            wrislib.groundwater(
                state="Bihar",
                basin="Cauvery",
                start="2024-01-01",
                end="2024-12-31",
                cache=False,
                catalog_url=cat_path,
                boundary_url=bdir,
                progress=False,
                client=client,
            )

    assert caught == []
    assert caught_bdy == []


def test_locations_groundwater_levels_inference_and_alias_search(tmp_path: Path) -> None:
    bdir = _write_boundary_dir(tmp_path / "bdy")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        states_df = wrislib.locations("groundwater", boundary_url=bdir)
        assert list(states_df.columns) == ["state", "district_count"]
        assert "Maharashtra" in set(states_df["state"])
        assert str(states_df["district_count"].dtype) == "int64"

        orissa_df = wrislib.locations("groundwater", "state", search="Orissa", boundary_url=bdir)
        assert list(orissa_df["state"]) == ["Odisha"]

        mh_districts = wrislib.locations("groundwater", state="Maharashtra", boundary_url=bdir)
        assert list(mh_districts.columns) == ["state", "district", "lgd_code"]
        assert set(mh_districts["district"]) == {"Chhatrapati Sambhajinagar", "Pune"}

        poona_df = wrislib.locations("groundwater", "district", search="Poona", boundary_url=bdir)
        assert list(poona_df["district"]) == ["Pune"]

        aur_df = wrislib.locations("groundwater", "district", search="Aurangabad", boundary_url=bdir)
        assert set(zip(aur_df["state"], aur_df["district"])) == {
            ("Bihar", "Aurangabad"),
            ("Maharashtra", "Chhatrapati Sambhajinagar"),
        }

        basins_df = wrislib.locations("groundwater", "basin", boundary_url=bdir)
        assert list(basins_df.columns) == ["basin", "sub_basin_count"]
        assert "Cauvery" in set(basins_df["basin"])

        kaveri_df = wrislib.locations("groundwater", "basin", search="Kaveri", boundary_url=bdir)
        assert list(kaveri_df["basin"]) == ["Cauvery"]

        subs_df = wrislib.locations("groundwater", basin="Kaveri", boundary_url=bdir)
        assert list(subs_df.columns) == ["basin", "sub_basin"]
        assert list(subs_df["sub_basin"]) == ["Cauvery Upper"]

        tapti_subs = wrislib.locations("groundwater", "sub_basin", search="Tapti", boundary_url=bdir)
        assert list(tapti_subs["sub_basin"]) == ["Tapi Upper"]

        with pytest.raises(ValueError, match="Invalid level"):
            wrislib.locations("groundwater", "tehsil", boundary_url=bdir)

    assert caught == []


def test_boundary_versioning_config_env_http_cache_offline_refresh_and_memo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for bad_ver in ("", "   ", "../2026", "2026/a", "20 26"):
        with pytest.raises(ValueError, match="boundary"):
            BoundaryPlugin(version=bad_ver)

    monkeypatch.setenv("WRIS_BOUNDARY_VERSION", "2030")
    monkeypatch.setenv("WRIS_BOUNDARY_URL", str(tmp_path / "env_bdy"))
    assert resolve_boundary_version() == "2030"
    assert resolve_boundary_url() == str(tmp_path / "env_bdy")

    wrislib.configure(boundary_version="2026", boundary_url="https://example.test/bdy")
    assert resolve_boundary_version() == "2026"
    assert resolve_boundary_url() == "https://example.test/bdy"
    wrislib.reset_config()

    idx_2030 = _sample_boundary_index("2030")
    idx_2030["districts"].append({"district": "Hansi", "state": "Haryana", "lgd_code": 999})
    idx_2030["newer_districts"] = {}
    bdir_2030 = _write_boundary_dir(tmp_path / "bdy_2030", version="2030", index_payload=idx_2030)
    plugin_2030 = BoundaryPlugin(version="2030", base_url=bdir_2030, cache_dir=tmp_path / "c2030")
    assert plugin_2030.resolve_district("Hansi") == ("Hansi", "Haryana")
    assert plugin_2030.info()["version"] == "2030"

    file_plugin = BoundaryPlugin(
        version="2030",
        base_url=bdir_2030.as_uri(),
        cache_dir=tmp_path / "cfile",
    )
    assert file_plugin.resolve_district("Hansi") == ("Hansi", "Haryana")

    idx_v1_bytes = json.dumps(_sample_boundary_index("2026")).encode("utf-8")
    idx_v2 = _sample_boundary_index("2026")
    idx_v2["meta"]["revision"] = 2
    idx_v2_bytes = json.dumps(idx_v2).encode("utf-8")
    st_bytes = _parquet_bytes(_sample_boundary_stations_df())

    state_payloads = {"index": idx_v1_bytes, "stations": st_bytes}
    http_calls: list[str] = []

    def fake_get(url: str, **kwargs: Any) -> _FakeHttpResponse:
        http_calls.append(url)
        if url.endswith("_index.json"):
            return _FakeHttpResponse(state_payloads["index"])
        if url.endswith("_stations.parquet"):
            return _FakeHttpResponse(state_payloads["stations"])
        return _FakeHttpResponse(b"", status_code=404)

    monkeypatch.setattr(requests, "get", fake_get)
    remote = BoundaryPlugin(
        version="2026",
        base_url="https://example.test/releases/boundaries",
        cache_dir=tmp_path / "http_cache",
    )

    with pytest.raises(DataNotAvailableError):
        remote.resolve_state("Orissa", offline=True)

    assert remote.resolve_state("Orissa", cache=False) == "Odisha"
    assert not remote.index_path.exists()
    assert len(http_calls) == 1

    st_df, cols = remote.query_stations(district="Poona", cache=True)
    assert cols == ["state", "district"]
    assert set(st_df["station_code"]) == {"GW_PUNE_1", "GW_PUNE_2"}
    assert remote.index_path.is_file()
    assert remote.stations_path.is_file()
    assert len(http_calls) == 3

    st_df_cached, _ = remote.query_stations(district="Poona", cache=True)
    assert len(st_df_cached) == 2
    assert len(http_calls) == 3

    st_df_offline, _ = remote.query_stations(district="Poona", offline=True)
    assert len(st_df_offline) == 2
    assert len(http_calls) == 3

    other_remote = BoundaryPlugin(
        version="2026",
        base_url="https://other.test/boundaries",
        cache_dir=tmp_path / "http_cache",
    )
    with pytest.raises(DataNotAvailableError, match="different source"):
        other_remote.resolve_state("Orissa", offline=True)

    state_payloads["index"] = idx_v2_bytes
    refreshed_meta = remote.info(refresh=True)
    assert refreshed_meta["revision"] == 2
    assert len(http_calls) == 4


def test_boundary_in_process_memoization_and_invalidation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bdir = _write_boundary_dir(tmp_path / "memo_bdy")
    read_calls = 0
    real_read_parquet = pd.read_parquet

    def tracked_read_parquet(*args: Any, **kwargs: Any) -> pd.DataFrame:
        nonlocal read_calls
        read_calls += 1
        return real_read_parquet(*args, **kwargs)

    monkeypatch.setattr(pd, "read_parquet", tracked_read_parquet)

    p1 = BoundaryPlugin(base_url=bdir, cache_dir=tmp_path / "memo_cache")
    p2 = BoundaryPlugin(base_url=bdir, cache_dir=tmp_path / "memo_cache")

    df1, _ = p1.query_stations(district="Pune")
    df2, _ = p2.query_stations(state="Maharashtra")
    assert len(df1) == 2
    assert len(df2) == 3
    assert read_calls == 1

    p1.query_stations(district="Pune", refresh=True)
    assert read_calls == 2

    p1.query_stations(district="Pune", cache=False)
    assert read_calls == 3

    updated = _sample_boundary_stations_df().iloc[:1].copy()
    updated.to_parquet(bdir / "boundaries_2026_stations.parquet", index=False)
    df3, _ = p2.query_stations(district="Pune")
    assert len(df3) == 1
    assert read_calls == 4


def test_real_2026_boundary_artifacts_integration_if_present() -> None:
    pub_dir = Path(__file__).resolve().parents[2] / "release_artifacts" / "public"
    idx_file = pub_dir / "boundaries_2026_index.json"
    st_file = pub_dir / "boundaries_2026_stations.parquet"
    if not (idx_file.is_file() and st_file.is_file()):
        pytest.skip("release_artifacts/public boundary files not present")

    plugin = BoundaryPlugin(version="2026", base_url=pub_dir)
    assert plugin.resolve_state("Orissa") == "Odisha"
    assert plugin.resolve_district("Poona") == ("Pune", "Maharashtra")
    assert plugin.resolve_district("Allahabad") == ("Prayagraj", "Uttar Pradesh")
    assert plugin.resolve_district("Gurgaon") == ("Gurugram", "Haryana")
    assert plugin.resolve_district("Aurangabad", states="Maharashtra") == (
        "Chhatrapati Sambhajinagar",
        "Maharashtra",
    )
    assert plugin.resolve_basin("Brahamaputra") == "Brahmaputra"
    assert plugin.resolve_basin("Kaveri") == "Cauvery"

    with pytest.raises(AmbiguousLocationError):
        plugin.resolve_district("Aurangabad")
    with pytest.raises(AmbiguousLocationError):
        plugin.resolve_district("Bijapur")
    with pytest.raises(AmbiguousLocationError):
        plugin.resolve_district("Bilaspur")
    with pytest.raises(AmbiguousLocationError):
        plugin.resolve_district("Bengaluru")
    with pytest.raises(LocationNotFoundError, match="Hisar"):
        plugin.resolve_district("Hansi")
    with pytest.raises(LocationNotFoundError, match="Puducherry"):
        plugin.resolve_district("Mahe")
    with pytest.raises(LocationNotFoundError, match=r"Did you mean: Pune\?"):
        plugin.resolve_district("Pume")

    states_df = plugin.locations_frame("state")
    assert len(states_df) == 36
    districts_df = plugin.locations_frame("district")
    assert len(districts_df) == 782
    basins_df = plugin.locations_frame("basin")
    assert len(basins_df) == 25
    subs_df = plugin.locations_frame("sub_basin")
    assert len(subs_df) == 99

    pune_df, cols = plugin.query_stations(district="Poona")
    assert cols == ["state", "district"]
    assert not pune_df.empty
    assert set(pune_df["district"]) == {"Pune"}


def test_stage2_review_regressions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bdir = _write_boundary_dir(tmp_path / "bdy")
    cat_path = _write_catalog(tmp_path / "cat.parquet")

    blr_df = wrislib.locations(
        "groundwater",
        "district",
        search="Bangalore",
        boundary_url=bdir,
    )
    assert set(blr_df["district"]) == {
        "Bengaluru Rural",
        "Bengaluru South",
        "Bengaluru Urban",
    }
    assert set(blr_df["state"]) == {"Karnataka"}

    plugin = BoundaryPlugin(base_url=bdir, cache_dir=tmp_path / "cache")
    sub_only, _ = plugin.query_stations(sub_basin="Cauvery Upper")
    assert list(sub_only["station_code"]) == ["GW_SLIVER_1"]
    both_basin, _ = plugin.query_stations(basin="Cauvery", sub_basin="Cauvery Upper")
    assert both_basin.empty

    with pytest.raises(ValueError, match="Cannot filter level='district' by basin="):
        wrislib.locations("groundwater", "district", basin="Cauvery", boundary_url=bdir)
    with pytest.raises(ValueError, match="Cannot filter level='state' by basin="):
        wrislib.locations("groundwater", "state", basin="Cauvery", boundary_url=bdir)
    with pytest.raises(ValueError, match="Cannot filter level='sub_basin' by state="):
        wrislib.locations("groundwater", "sub_basin", state="Maharashtra", boundary_url=bdir)
    with pytest.raises(ValueError, match="Cannot filter level='basin' by state="):
        wrislib.locations("groundwater", "basin", state="Maharashtra", boundary_url=bdir)

    with pytest.raises(TypeError, match="Unsupported search type"):
        wrislib.stations(
            "groundwater",
            state="Bihar",
            basin="Cauvery",
            search=123,
            catalog_url=cat_path,
            boundary_url=bdir,
        )

    with pytest.raises(ValueError, match="Invalid boundary version"):
        wrislib.configure(boundary_version="../bad")
    with pytest.raises(ValueError, match="Invalid boundary version"):
        wrislib.configure(boundary_version=123)
    with pytest.raises(ValueError, match="Invalid boundary version"):
        wrislib.stations(
            "groundwater",
            near=(18.5, 73.8, 10),
            boundary="../bad",
            catalog_url=cat_path,
        )
    with pytest.raises(ValueError, match="Invalid boundary version"):
        wrislib.groundwater(
            near=(18.5, 73.8, 10),
            start="2024-01-01",
            end="2024-12-31",
            boundary="../bad",
            catalog_url=cat_path,
        )

    wrislib.configure(boundary_url="https://custom.test/bdy")
    try:
        assert resolve_boundary_url("") == wrislib.config.DEFAULT_DATA_RELEASE_BASE_URL
    finally:
        wrislib.reset_config()

    def _forbid_boundary(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("BoundaryPlugin must not be loaded when station= is invalid")

    monkeypatch.setattr(BoundaryPlugin, "query_stations", _forbid_boundary)
    with pytest.raises(ValueError, match="station cannot be empty"):
        wrislib.stations(
            "groundwater",
            station=[],
            state="Maharashtra",
            catalog_url=cat_path,
            boundary_url=bdir,
        )
    with pytest.raises(ValueError, match="station cannot be empty"):
        wrislib.groundwater(
            station=[],
            state="Maharashtra",
            start="2024-01-01",
            end="2024-12-31",
            catalog_url=cat_path,
            boundary_url=bdir,
        )

    with pytest.raises(ValueError, match="refresh=True with offline=True"):
        wrislib.locations("reservoir", offline=True, refresh=True)


def test_district_query_mode_filters_after_retrieval_while_stations_uses_catalog_mode(
    tmp_path: Path,
) -> None:
    bdir = _write_boundary_dir(tmp_path / "bdy")
    cat_path = _write_catalog(tmp_path / "cat.parquet")

    payloads: dict[str, list[dict[str, Any]]] = {
        "GW_PUNE_1": [
            {
                "dataTime": "2024-01-10T00:00:00",
                "dataValue": -6.5,
                "unitCode": "m",
                "datatypeCode": "GGZ",
                "datatypeDescription": "GPRS-Water Level",
            },
            {
                "dataTime": "2024-05-15T00:00:00",
                "dataValue": -4.2,
                "unitCode": "m",
                "datatypeCode": "HGZ",
                "datatypeDescription": "Manual WL",
            },
        ],
        "GW_PUNE_2": [
            {
                "dataTime": "2024-02-12T00:00:00",
                "dataValue": 8.3,
                "unitCode": "m",
                "datatypeCode": "HGZ",
                "datatypeDescription": "Manual WL",
            },
            {
                "dataTime": "2024-06-18T00:00:00",
                "dataValue": -7.1,
                "unitCode": "m",
                "datatypeCode": "GGZ",
                "datatypeDescription": "GPRS-Water Level",
            },
        ],
    }

    class _MixedModeClient:
        def post_master(self, path: str, json_body: dict[str, Any]) -> list[dict[str, Any]]:
            return list(payloads.get(json_body["station_code"], []))

        def close(self) -> None:
            return None

    client = _MixedModeClient()

    st_manual = wrislib.stations(
        "groundwater",
        district="Pune",
        mode="manual",
        catalog_url=cat_path,
        boundary_url=bdir,
    )
    assert list(st_manual["station_code"]) == ["GW_PUNE_2"]

    st_tele = wrislib.stations(
        "groundwater",
        district="Pune",
        mode="telemetric",
        catalog_url=cat_path,
        boundary_url=bdir,
    )
    assert list(st_tele["station_code"]) == ["GW_PUNE_1"]

    gw_all = wrislib.groundwater(
        district="Pune",
        start="2024-01-01",
        end="2024-12-31",
        mode="all",
        cache=False,
        catalog_url=cat_path,
        boundary_url=bdir,
        progress=False,
        client=client,
    )
    gw_manual = wrislib.groundwater(
        district="Pune",
        start="2024-01-01",
        end="2024-12-31",
        mode="manual",
        cache=False,
        catalog_url=cat_path,
        boundary_url=bdir,
        progress=False,
        client=client,
    )
    gw_tele = wrislib.groundwater(
        district="Pune",
        start="2024-01-01",
        end="2024-12-31",
        mode="telemetric",
        cache=False,
        catalog_url=cat_path,
        boundary_url=bdir,
        progress=False,
        client=client,
    )

    assert set(gw_manual["station_code"]) == {"GW_PUNE_1", "GW_PUNE_2"}
    assert set(gw_manual["mode"]) == {"Manual"}
    pd.testing.assert_frame_equal(
        gw_manual.reset_index(drop=True),
        gw_all[gw_all["mode"] == "Manual"].reset_index(drop=True),
    )

    assert set(gw_tele["station_code"]) == {"GW_PUNE_1", "GW_PUNE_2"}
    assert set(gw_tele["mode"]) == {"Telemetric"}
    pd.testing.assert_frame_equal(
        gw_tele.reset_index(drop=True),
        gw_all[gw_all["mode"] == "Telemetric"].reset_index(drop=True),
    )


def test_boundary_rejects_non_string_inputs_and_pairs_basin_sub_basin(tmp_path: Path) -> None:
    bdir = _write_boundary_dir(tmp_path / "bdy")
    plugin = BoundaryPlugin(base_url=bdir, cache_dir=tmp_path / "cache")

    with pytest.raises(TypeError):
        normalize_boundary_name(["Maharashtra"])
    with pytest.raises(TypeError):
        plugin.resolve_state(["Maharashtra"])
    with pytest.raises(TypeError):
        plugin.resolve_district(["Pune"])
    with pytest.raises(TypeError):
        plugin.resolve_basin(["Ganga"])
    with pytest.raises(TypeError):
        plugin.resolve_sub_basin(["Yamuna Upper"])
    with pytest.raises(TypeError):
        wrislib.locations("groundwater", state=["Maharashtra"], boundary_url=bdir)
    with pytest.raises(TypeError):
        wrislib.locations("groundwater", basin=["Ganga"], boundary_url=bdir)

    idx = _sample_boundary_index("2026")
    idx["sub_basins"].append({"sub_basin": "Shared Sub", "basin": "Ganga"})
    idx["sub_basins"].append({"sub_basin": "Shared Sub", "basin": "Tapi"})
    stations = pd.DataFrame(
        [
            {
                "station_code": "S_GANGA",
                "state": "Bihar",
                "district": "Aurangabad",
                "basin": "Ganga",
                "sub_basin": "Shared Sub",
            },
            {
                "station_code": "S_TAPI",
                "state": "Maharashtra",
                "district": "Pune",
                "basin": "Tapi",
                "sub_basin": "Shared Sub",
            },
            {
                "station_code": "S_CROSS",
                "state": "Maharashtra",
                "district": "Pune",
                "basin": "Tapi",
                "sub_basin": "Yamuna Upper",
            },
        ]
    )
    bdir2 = _write_boundary_dir(tmp_path / "bdy2", index_payload=idx, stations_df=stations)
    plugin2 = BoundaryPlugin(base_url=bdir2, cache_dir=tmp_path / "cache2")
    matched, _ = plugin2.query_stations(
        basin=["Ganga", "Tapi"],
        sub_basin="Yamuna Upper",
    )
    assert list(matched["station_code"]) == []

    matched_ganga, _ = plugin2.query_stations(basin="Ganga", sub_basin="Shared Sub")
    assert list(matched_ganga["station_code"]) == ["S_GANGA"]

