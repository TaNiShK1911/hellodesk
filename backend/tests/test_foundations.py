import re
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from backend.config import REPO_ROOT
from backend.db.models import Appointment, Base, Call, CallTurn, KnowledgeChunk, Service
from backend.db.seed import reset_db, seed_db
from backend.db.session import session_scope
from backend.logging_config import redact
from backend.main import create_app


def test_health(db):
    with TestClient(create_app()) as client:
        body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["mock_voice"] is True


def test_seed_is_idempotent_and_has_no_calls(db):
    assert seed_db() == db
    with session_scope() as s:
        assert len(s.query(Service).all()) == 4
        assert s.query(Appointment).count() == 9
        assert s.query(Call).count() == 0  # never seed metrics
        assert s.query(KnowledgeChunk).count() >= 5


def test_reset_restores_clean_state(db):
    with session_scope() as s:
        s.add(Call(business_id=db))
    reset_db()
    with session_scope() as s:
        assert s.query(Call).count() == 0
        assert s.query(Appointment).count() == 9


def test_double_booking_is_rejected_but_cancelled_slot_is_reusable(db):
    with session_scope() as s:
        seeded = s.query(Appointment).first()
        slot, svc = seeded.starts_at, seeded.service_id
    with pytest.raises(IntegrityError):
        with session_scope() as s:
            s.add(Appointment(business_id=db, service_id=svc, customer_name="X", customer_phone="+910000000000",
                              starts_at=slot))
    with session_scope() as s:
        s.query(Appointment).filter_by(starts_at=slot).one().status = "cancelled"
    with session_scope() as s:
        s.add(Appointment(business_id=db, service_id=svc, customer_name="X", customer_phone="+910000000000",
                          starts_at=slot))


def test_deleting_call_cascades_to_turns(db):
    with session_scope() as s:
        call = Call(business_id=db)
        call.turns.append(CallTurn(idx=0, role="caller", text="hi"))
        s.add(call)
    with session_scope() as s:
        s.delete(s.query(Call).one())
    with session_scope() as s:
        assert s.query(CallTurn).count() == 0


def test_sql_migration_matches_models():
    sql = (REPO_ROOT / "supabase" / "migrations" / "0001_init.sql").read_text()
    sql_tables = {}
    for name, body in re.findall(r"create table (\w+) \((.*?)\n\);", sql, flags=re.S):
        cols = {m.group(1) for line in body.splitlines()
                if (m := re.match(r"\s+(\w+)\s+(?!unique|constraint)", line)) and m.group(1) != "constraint"}
        sql_tables[name] = cols
    model_tables = {t.name: {c.name for c in t.columns} for t in Base.metadata.sorted_tables}
    assert sql_tables == model_tables


def test_redaction_masks_phones_and_secrets(monkeypatch):
    assert "[phone]" in redact("caller +91 98765 43210 asked")
    assert "9876543210" not in redact("call 9876543210")


def test_env_example_lists_every_setting():
    env = (REPO_ROOT / ".env.example").read_text().upper()
    from backend.config import Settings
    for field in Settings.model_fields:
        assert field.upper() in env, f"{field} missing from .env.example"


def test_postgres_url_is_normalised_and_schema_compiles_for_postgres(monkeypatch):
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateIndex, CreateTable
    from backend.config import Settings

    for given in ("postgresql://u:p@h:5432/db", "postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"):
        assert Settings(database_url=given).database_url == "postgresql+psycopg://u:p@h:5432/db"
    assert Settings(database_url="").database_url.startswith("sqlite:///")
    ddl = "; ".join(str(CreateTable(t).compile(dialect=postgresql.dialect())) for t in Base.metadata.sorted_tables)
    assert "CREATE TABLE appointments" in ddl and ("SERIAL" in ddl or "GENERATED" in ddl)
    index = next(i for t in Base.metadata.sorted_tables for i in t.indexes if i.name == "uq_appt_business_slot")
    assert "WHERE status = 'booked'" in str(CreateIndex(index).compile(dialect=postgresql.dialect()))
