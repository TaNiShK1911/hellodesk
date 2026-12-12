"""Agent tools. Every tool validates its inputs, uses parameterized ORM queries only, and owns its transaction.

Slot grid: business.slot_minutes steps between open_time and close_time on open_days. A service occupies
ceil(duration / slot) consecutive grid slots, so overlap is checked against durations, not just start times.
The DB additionally enforces one booked appointment per (business, start) with a partial unique index.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.models import Appointment, Business, Handoff, Service
from backend.db.session import session_scope

MAX_DAYS_AHEAD = 60
# \u0900-\u097F: Devanagari vowel signs are not \w in Python, so allow the block explicitly.
_NAME_RE = re.compile(r"^[^\W\d_][\w\u0900-\u097F .'\-]{1,59}$", re.UNICODE)


class ToolError(ValueError):
    """Invalid input. The message is safe to surface to the agent."""


# ---------- validation ----------
def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise ToolError("invalid_phone")
    return digits


def validate_name(raw: str) -> str:
    name = re.sub(r"\s+", " ", (raw or "").strip())
    if not _NAME_RE.match(name):
        raise ToolError("invalid_name")
    return name


def _hhmm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


# ---------- slot grid ----------
@dataclass
class Availability:
    ok: bool  # the exact requested start is bookable
    reason: str | None = None  # closed_day | past | outside_hours | off_grid | taken | too_far
    alternative: datetime | None = None  # nearest bookable start (same day first, then later days)


def _service(session: Session, business_id: int, name: str) -> Service:
    svc = session.scalar(select(Service).where(Service.business_id == business_id, Service.name == name))
    if not svc:
        raise ToolError("unknown_service")
    return svc


def _busy(session: Session, business_id: int, day: date, exclude_id: int | None) -> list[tuple[datetime, datetime]]:
    lo, hi = datetime.combine(day, time.min), datetime.combine(day, time.max)
    rows = session.execute(
        select(Appointment.id, Appointment.starts_at, Service.duration_min)
        .join(Service, Service.id == Appointment.service_id)
        .where(Appointment.business_id == business_id, Appointment.status == "booked",
               Appointment.starts_at >= lo, Appointment.starts_at <= hi)).all()
    return [(start, start + timedelta(minutes=dur)) for aid, start, dur in rows if aid != exclude_id]


def _day_slots(biz: Business, day: date) -> list[datetime]:
    if day.weekday() not in {int(d) for d in biz.open_days.split(",")}:
        return []
    cur, end = datetime.combine(day, _hhmm(biz.open_time)), datetime.combine(day, _hhmm(biz.close_time))
    out = []
    while cur < end:
        out.append(cur)
        cur += timedelta(minutes=biz.slot_minutes)
    return out


def _free_starts(session: Session, biz: Business, day: date, duration: int, now: datetime,
                 exclude_id: int | None) -> list[datetime]:
    busy = _busy(session, biz.id, day, exclude_id)
    close = datetime.combine(day, _hhmm(biz.close_time))
    out = []
    for start in _day_slots(biz, day):
        end = start + timedelta(minutes=duration)
        if start <= now or end > close:
            continue
        if any(start < b_end and b_start < end for b_start, b_end in busy):
            continue
        out.append(start)
    return out


def _nearest(starts: list[datetime], target: datetime) -> datetime | None:
    return min(starts, key=lambda s: abs((s - target).total_seconds())) if starts else None


def _find_alternative(session, biz, duration, target: datetime, now, exclude_id) -> datetime | None:
    same_day = _free_starts(session, biz, target.date(), duration, now, exclude_id)
    if same_day:
        return _nearest(same_day, target)
    for offset in range(1, MAX_DAYS_AHEAD + 1):
        later = _free_starts(session, biz, target.date() + timedelta(days=offset), duration, now, exclude_id)
        if later:
            return later[0]
    return None


def check_availability(business_id: int, service: str, day: date, at: time | None, now: datetime,
                       exclude_appointment_id: int | None = None) -> Availability:
    """Is `at` on `day` bookable for `service`? If not, say why and suggest the nearest alternative."""
    with session_scope() as s:
        biz = s.get(Business, business_id)
        duration = _service(s, business_id, service).duration_min
        if day > now.date() + timedelta(days=MAX_DAYS_AHEAD):
            return Availability(False, "too_far")
        target = datetime.combine(day, at or _hhmm(biz.open_time))
        free = _free_starts(s, biz, day, duration, now, exclude_appointment_id)
        if day.weekday() not in {int(d) for d in biz.open_days.split(",")}:
            reason = "closed_day"
        elif target.date() < now.date() or (at and target <= now):
            reason = "past"
        elif at and target in free:
            return Availability(True)
        elif at and not (_hhmm(biz.open_time) <= at < _hhmm(biz.close_time)):
            reason = "outside_hours"
        elif at and at.minute % biz.slot_minutes != 0:
            reason = "off_grid"
        else:
            reason = "taken"
        start_from = target if reason != "closed_day" else datetime.combine(day, _hhmm(biz.open_time))
        alt_target = start_from if reason != "outside_hours" else datetime.combine(day, _hhmm(biz.open_time))
        return Availability(False, reason, _find_alternative(s, biz, duration, alt_target, now, exclude_appointment_id))


@dataclass
class BookResult:
    ok: bool
    appointment_id: int | None = None
    conflict: bool = False
    next_slot: datetime | None = None


def book_slot(business_id: int, service: str, name: str, phone: str, start: datetime, call_id: int | None,
              now: datetime) -> BookResult:
    name, phone = validate_name(name), normalize_phone(phone)
    with session_scope() as s:
        biz = s.get(Business, business_id)
        svc = _service(s, business_id, service)
        if start not in _free_starts(s, biz, start.date(), svc.duration_min, now, None):
            return BookResult(False, conflict=True, next_slot=_find_alternative(s, biz, svc.duration_min, start, now, None))
        appt = Appointment(business_id=business_id, service_id=svc.id, customer_name=name, customer_phone=phone,
                           starts_at=start, source_call_id=call_id)
        s.add(appt)
        try:
            s.flush()
        except IntegrityError:  # lost a race on the unique (business, start) index
            s.rollback()
            return BookResult(False, conflict=True, next_slot=_find_alternative(s, biz, svc.duration_min, start, now, None))
        return BookResult(True, appointment_id=appt.id)


@dataclass
class FoundAppointment:
    id: int
    service: str
    starts_at: datetime
    name: str


def find_appointment(business_id: int, name: str, phone: str, now: datetime) -> FoundAppointment | None:
    """Earliest upcoming booked appointment for this phone whose name matches (tolerant of order/case)."""
    phone = normalize_phone(phone)
    name = validate_name(name)
    with session_scope() as s:
        rows = s.execute(
            select(Appointment, Service.name).join(Service, Service.id == Appointment.service_id)
            .where(Appointment.business_id == business_id, Appointment.status == "booked",
                   Appointment.starts_at >= now).order_by(Appointment.starts_at)).all()
        want = {t.lower() for t in name.split()}
        for appt, service_name in rows:
            if re.sub(r"\D", "", appt.customer_phone)[-10:] != phone:
                continue
            have = {t.lower() for t in appt.customer_name.split()}
            # Names in different scripts (Devanagari vs Latin) cannot be compared; the phone number decides then.
            if want & have or not (name.isascii() and appt.customer_name.isascii()):
                return FoundAppointment(appt.id, service_name, appt.starts_at, appt.customer_name)
    return None


def reschedule(business_id: int, appointment_id: int, new_start: datetime, now: datetime) -> BookResult:
    with session_scope() as s:
        biz = s.get(Business, business_id)
        appt = s.get(Appointment, appointment_id)
        if not appt or appt.status != "booked" or appt.business_id != business_id:
            raise ToolError("appointment_not_found")
        duration = s.get(Service, appt.service_id).duration_min
        if new_start not in _free_starts(s, biz, new_start.date(), duration, now, appointment_id):
            return BookResult(False, conflict=True,
                              next_slot=_find_alternative(s, biz, duration, new_start, now, appointment_id))
        appt.starts_at = new_start
        try:
            s.flush()
        except IntegrityError:
            s.rollback()
            return BookResult(False, conflict=True,
                              next_slot=_find_alternative(s, biz, duration, new_start, now, appointment_id))
        return BookResult(True, appointment_id=appt.id)


def cancel(business_id: int, appointment_id: int) -> None:
    with session_scope() as s:
        appt = s.get(Appointment, appointment_id)
        if not appt or appt.status != "booked" or appt.business_id != business_id:
            raise ToolError("appointment_not_found")
        appt.status = "cancelled"


def handoff_to_human(call_id: int, reason: str, summary: str) -> int:
    """Records the handoff so the dashboard shows it. The owner alert is sent by backend.notify.handoff."""
    with session_scope() as s:
        row = Handoff(call_id=call_id, reason=reason[:200], summary=summary)
        s.add(row)
        s.flush()
        return row.id


def mark_notified(handoff_id: int, channel: str) -> None:
    with session_scope() as s:
        row = s.get(Handoff, handoff_id)
        if row:
            row.notified_via = channel
