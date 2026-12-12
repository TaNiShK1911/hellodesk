from datetime import date, datetime

import pytest

from backend.config import get_settings
from backend.db.seed import seed_db
from backend.db.session import configure_engine, drop_all

# A fixed Monday, so slot arithmetic in regression conversations never depends on the real date.
FIXED_NOW = datetime(2026, 12, 14, 9, 0)


@pytest.fixture(autouse=True)
def mock_providers(monkeypatch):
    """Tests never touch real providers, whatever the developer's .env says."""
    for key, value in {"MOCK_VOICE": "1", "MOCK_LLM": "1", "MOCK_NOTIFY": "1", "CLASSIFIER": "generic",
                       "HANDOFF_THRESHOLD": "0.6"}.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    from backend import security
    for limiter in (security.rest_reads, security.rest_writes, security.ws_connects, security.ws_messages, security.retrains):
        limiter.events.clear()
    security.ws_open.clear()


@pytest.fixture(autouse=True)
def isolated_results(tmp_path_factory, monkeypatch):
    """The API reads ml/results/*.json; tests must never see (or write) the real evaluation files."""
    from backend.api import rest
    results = tmp_path_factory.mktemp("results")
    monkeypatch.setattr(rest, "RESULTS_DIR", results)
    monkeypatch.setattr(rest, "RETRAIN_STATUS", results / "retrain_status.json")


@pytest.fixture()
def db(tmp_path):
    """A fresh, seeded SQLite database per test (seed appointments relative to the real today)."""
    configure_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    business_id = seed_db()
    yield business_id
    drop_all()


@pytest.fixture()
def fixed_db(tmp_path):
    """Seeded relative to FIXED_NOW (Mon 2026-12-14). Seed schedule: see backend/db/seed.py."""
    configure_engine(f"sqlite:///{(tmp_path / 'fixed.db').as_posix()}")
    business_id = seed_db(today=date(2026, 12, 14))
    yield business_id
    drop_all()
