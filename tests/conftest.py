from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = Path(__file__).resolve().parent / "fixtures"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import wrislib


_SAMPLE_TEXT_CACHE: dict[str, str] = {}


def load_sample(filename: str) -> dict[str, Any]:
    text = _SAMPLE_TEXT_CACHE.get(filename)
    if text is None:
        text = (SAMPLES_DIR / filename).read_text(encoding="utf-8")
        _SAMPLE_TEXT_CACHE[filename] = text
    return json.loads(text)


@pytest.fixture(autouse=True)
def isolate_offline_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Any:
    def _block_network(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("Live network access is blocked in offline unit tests")

    monkeypatch.setattr(requests.Session, "send", _block_network)
    for env_var in (
        "WRIS_PROXY",
        "WRIS_CACHE_DIR",
        "WRIS_BULLETIN_URL",
        "WRIS_CATALOG_URL",
        "WRIS_DISCHARGE_CATALOG_URL",
        "WRIS_SWQ_DATA_URL",
        "WRIS_SWQ_CATALOG_URL",
        "WRIS_SWQ_PARAMETERS_URL",
        "WRIS_GWQ_DATA_URL",
        "WRIS_GWQ_CATALOG_URL",
        "WRIS_GWQ_PARAMETERS_URL",
        "WRIS_BOUNDARY_VERSION",
        "WRIS_BOUNDARY_URL",
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "ALL_PROXY",
        "all_proxy",
    ):
        monkeypatch.delenv(env_var, raising=False)
    monkeypatch.setenv("WRIS_CACHE_DIR", str(tmp_path / "cache"))
    wrislib.reset_config()
    yield
    wrislib.reset_config()


@pytest.fixture(scope="session")
def samples_dir() -> Path:
    return SAMPLES_DIR


@pytest.fixture(scope="session")
def sample_loader() -> Any:
    return load_sample


@pytest.fixture(scope="session")
def swq_fixture_paths(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    from _swq_fixtures import build_swq_fixtures

    return build_swq_fixtures(tmp_path_factory.mktemp("swq_fixtures"))


@pytest.fixture(scope="session")
def gwq_fixture_paths(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    from _gwq_fixtures import build_gwq_fixtures

    return build_gwq_fixtures(tmp_path_factory.mktemp("gwq_fixtures"))
