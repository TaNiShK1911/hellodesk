import pytest

from backend.db.seed import seed_db
from backend.db.session import configure_engine, drop_all


@pytest.fixture()
def db(tmp_path):
    """A fresh, seeded SQLite database per test."""
    configure_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    business_id = seed_db()
    yield business_id
    drop_all()
