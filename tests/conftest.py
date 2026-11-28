import sys
from pathlib import Path

import pytest

import job_store
from search_config import load_search_config

EXAMPLE_CONFIG = Path(__file__).resolve().parent.parent / "search_config.example.toml"


@pytest.fixture(autouse=True)
def isolated_data(request, tmp_path, monkeypatch):
    """Tests without the live marker never touch the real jobs.db or search
    settings. They use an empty database with the current schema and
    search_config.example.toml."""
    if request.node.get_closest_marker("live"):
        yield
        return
    test_db = str(tmp_path / "jobs.db")
    monkeypatch.setattr(job_store, "DB_PATH", test_db)
    # pipeline keeps its own name for the path from "from job_store import DB_PATH"
    if "pipeline" in sys.modules:
        monkeypatch.setattr(sys.modules["pipeline"], "DB_PATH", test_db)
    monkeypatch.setenv("SEARCH_CONFIG_PATH", str(EXAMPLE_CONFIG))
    monkeypatch.delenv("NOTION_DATABASE_URL", raising=False)
    load_search_config.cache_clear()
    job_store.init_db()
    yield
    load_search_config.cache_clear()
