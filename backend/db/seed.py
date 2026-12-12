"""Seed / reset logic shared by scripts/seed_db.py and scripts/demo_reset.py and the tests.

Seeded appointments are marked is_seed=True. No calls, turns or metrics are seeded, so the
dashboard numbers only ever reflect real (or mock-mode) calls.
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import REPO_ROOT, get_settings
from backend.db.models import Appointment, Business, KnowledgeDoc, Service
from backend.db.session import drop_all, init_db, session_scope
from backend.rag.store import reindex_doc

SERVICES = [
    ("Check-up", 30, 500),
    ("Cleaning", 30, 800),
    ("Filling", 60, 1500),
    ("Whitening", 60, 4000),
]

# (working-day offset from today, HH:MM, service name, fictional customer, fictional phone)
SEED_APPOINTMENTS = [
    (1, "10:00", "Check-up", "Anita Rao", "+919000000001"),
    (1, "11:30", "Cleaning", "Rohit Das", "+919000000002"),
    (1, "15:00", "Filling", "Meera Nair", "+919000000003"),
    (2, "10:30", "Whitening", "Imran Sheikh", "+919000000004"),
    (2, "14:00", "Check-up", "Sunita Patel", "+919000000005"),
    (3, "12:00", "Cleaning", "Vikram Singh", "+919000000006"),
    (3, "16:30", "Check-up", "Priya Mishra", "+919000000007"),
    (4, "10:00", "Filling", "Arjun Behera", "+919000000008"),
    (5, "11:00", "Cleaning", "Kavita Joshi", "+919000000009"),
]

INFO_PATH = REPO_ROOT / "backend" / "rag" / "business_info.md"


def _working_day(offset: int, open_days: set[int], today: date) -> date:
    day, remaining = today, offset
    while remaining > 0:
        day += timedelta(days=1)
        if day.weekday() in open_days:
            remaining -= 1
    return day


def seed(session: Session, today: date | None = None) -> int:
    """Idempotent: creates the demo business if missing and returns its id."""
    today = today or date.today()
    business_id = get_settings().demo_business_id
    business = session.get(Business, business_id)
    if business:
        return business.id
    business = Business(id=business_id, name="Smile Dental", handoff_threshold=get_settings().handoff_threshold,
                        classifier=get_settings().classifier)
    session.add(business)
    session.flush()
    services = {}
    for name, duration, price in SERVICES:
        svc = Service(business_id=business.id, name=name, duration_min=duration, price_inr=price)
        session.add(svc)
        services[name] = svc
    session.flush()
    open_days = {int(d) for d in business.open_days.split(",")}
    for offset, hhmm, service_name, customer, phone in SEED_APPOINTMENTS:
        hour, minute = map(int, hhmm.split(":"))
        starts = datetime.combine(_working_day(offset, open_days, today), time(hour, minute))
        session.add(Appointment(business_id=business.id, service_id=services[service_name].id, customer_name=customer,
                                customer_phone=phone, starts_at=starts, is_seed=True))
    doc = KnowledgeDoc(business_id=business.id, slug="business-info", title="Smile Dental: clinic information",
                       content=INFO_PATH.read_text(encoding="utf-8"))
    session.add(doc)
    session.flush()
    reindex_doc(session, doc)
    return business.id


def seed_db(today: date | None = None) -> int:
    init_db()
    with session_scope() as session:
        return seed(session, today)


def reset_db() -> int:
    """Wipe every table and reseed. Used to restore a clean demo state."""
    drop_all()
    return seed_db()


def appointment_count(session: Session, business_id: int) -> int:
    return len(session.scalars(select(Appointment.id).where(Appointment.business_id == business_id)).all())
