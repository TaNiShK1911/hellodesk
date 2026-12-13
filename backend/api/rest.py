"""REST endpoints behind the dashboard. Demo mode: no auth, one business (settings.demo_business_id).

Everything is read through parameterized ORM queries. Inputs are validated by Pydantic models.
Call datetimes are stored as naive UTC and returned with a `Z`; appointment datetimes are naive clinic-local
wall-clock times and returned without a zone.
"""
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend import security
from backend.agent.llm import llm_mode
from backend.agent.nlu import INTENTS
from backend.config import REPO_ROOT, get_settings
from backend.db.models import (Appointment, Business, Call, CallTurn, Correction, Handoff, KnowledgeDoc,
                               Service)
from backend.db.session import get_session
from backend.notify.handoff import configured_channels
from backend.rag.store import chunk_count, reindex_doc
from backend.voice.factory import voice_mode

router = APIRouter(prefix="/api")
MINUTES_SAVED_PER_CALL = 4
TIME_SAVED_FORMULA = (f"Calls finished without a human handoff (booked or answered) x {MINUTES_SAVED_PER_CALL} minutes "
                      "of front-desk time each. An estimate, not a measurement.")
RESULTS_DIR = REPO_ROOT / "ml" / "results"


def _bid() -> int:
    return get_settings().demo_business_id


def _utc(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def _call_row(c: Call, turn_count: int | None = None) -> dict:
    return {"id": c.id, "started_at": _utc(c.started_at), "ended_at": _utc(c.ended_at),
            "duration_s": round((c.ended_at - c.started_at).total_seconds()) if c.ended_at else None,
            "caller": c.caller_label or f"Call #{c.id}", "language": c.language, "intent": c.intent, "outcome": c.outcome,
            "summary": c.summary, "handoff_reason": c.handoff_reason, "consent_recorded": c.consent_recorded,
            "channel": c.channel, "turn_count": turn_count}


# ---------------- overview ----------------
@router.get("/overview")
def overview(s: Session = Depends(get_session)):
    bid = _bid()
    counts = Counter(o for (o,) in s.execute(select(Call.outcome).where(Call.business_id == bid)))
    total = sum(counts.values())
    finished = counts["booked"] + counts["answered"]
    handoffs = s.scalar(select(func.count(Handoff.id)).join(Call, Call.id == Handoff.call_id).where(Call.business_id == bid)) or 0
    open_handoffs = s.scalar(select(func.count(Handoff.id)).join(Call, Call.id == Handoff.call_id)
                             .where(Call.business_id == bid, Handoff.status == "open")) or 0
    recent = s.scalars(select(Call).where(Call.business_id == bid).order_by(Call.started_at.desc()).limit(6)).all()
    services = s.scalar(select(func.count(Service.id)).where(Service.business_id == bid)) or 0
    channels = configured_channels()
    settings = get_settings()
    notify = "twilio" if channels["twilio"] and not settings.mock_notify else "telegram" if channels["telegram"] and not settings.mock_notify else "log"
    return {
        "total_calls": total, "appointments_booked": counts["booked"], "handoffs": handoffs, "open_handoffs": open_handoffs,
        "time_saved_minutes": finished * MINUTES_SAVED_PER_CALL, "time_saved_formula": TIME_SAVED_FORMULA,
        "recent_calls": [_call_row(c) for c in recent],
        "setup": [
            {"key": "voice", "label": "Voice & language", "state": "live" if voice_mode() == "gnani" else "mock",
             "detail": "Gnani speech (English and Hindi)" if voice_mode() == "gnani" else "Mock voice: typed demo"},
            {"key": "booking", "label": "Appointment booking", "state": "live" if services else "off",
             "detail": f"{services} services on a 30-minute grid" if services else "No services configured"},
            {"key": "handoff", "label": "Human handoff", "state": "live" if notify != "log" else "mock",
             "detail": {"twilio": "Alerts via Twilio", "telegram": "Alerts via Telegram", "log": "Recorded here, no alert channel"}[notify]},
        ],
    }


# ---------------- calls ----------------
@router.get("/calls")
def list_calls(outcome: str | None = None, language: str | None = Query(None, pattern="^(en|hi)$"),
               intent: str | None = None, q: str | None = Query(None, max_length=80),
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), s: Session = Depends(get_session)):
    query = select(Call).where(Call.business_id == _bid())
    if outcome:
        query = query.where(Call.outcome == outcome)
    if language:
        query = query.where(Call.language == language)
    if intent:
        query = query.where(Call.intent == intent)
    if q:
        like = f"%{q}%"
        query = query.where(Call.summary.ilike(like) | Call.caller_label.ilike(like))
    total = s.scalar(select(func.count()).select_from(query.subquery()))
    rows = s.scalars(query.order_by(Call.started_at.desc()).limit(limit).offset(offset)).all()
    counts = dict(s.execute(select(CallTurn.call_id, func.count(CallTurn.id)).where(CallTurn.call_id.in_([c.id for c in rows]))
                            .group_by(CallTurn.call_id)).all()) if rows else {}
    return {"total": total, "items": [_call_row(c, counts.get(c.id, 0)) for c in rows]}


@router.get("/calls/{call_id}")
def get_call(call_id: int, s: Session = Depends(get_session)):
    call = s.get(Call, call_id)
    if not call or call.business_id != _bid():
        raise HTTPException(404, "Call not found")
    fixes = {}
    for c in s.scalars(select(Correction).join(CallTurn, CallTurn.id == Correction.call_turn_id).where(CallTurn.call_id == call_id)):
        fixes.setdefault(c.call_turn_id, []).append({"id": c.id, "kind": c.kind, "corrected_intent": c.corrected_intent,
                                                      "should_handoff": c.should_handoff, "created_at": _utc(c.created_at)})
    handoff = s.scalar(select(Handoff).where(Handoff.call_id == call_id))
    appts = s.execute(select(Appointment, Service.name).join(Service, Service.id == Appointment.service_id)
                      .where(Appointment.source_call_id == call_id)).all()
    return {**_call_row(call, len(call.turns)),
            "turns": [{"id": t.id, "idx": t.idx, "role": t.role, "text": t.text, "language": t.language,
                       "predicted_intent": t.predicted_intent, "confidence": t.confidence,
                       "predicted_handoff": t.predicted_handoff, "stt_ms": t.stt_ms, "agent_ms": t.agent_ms,
                       "tts_ms": t.tts_ms, "corrections": fixes.get(t.id, [])} for t in call.turns],
            "handoff": {"id": handoff.id, "reason": handoff.reason, "summary": handoff.summary, "status": handoff.status,
                        "notified_via": handoff.notified_via} if handoff else None,
            "appointments": [{"id": a.id, "service": name, "starts_at": a.starts_at.isoformat(), "status": a.status}
                             for a, name in appts]}


@router.delete("/calls/{call_id}", status_code=204)
def delete_call(call_id: int, s: Session = Depends(get_session)):
    call = s.get(Call, call_id)
    if not call or call.business_id != _bid():
        raise HTTPException(404, "Call not found")
    s.delete(call)  # turns, corrections and handoff cascade; appointments keep their row but lose the call link


# ---------------- corrections ----------------
class CorrectionIn(BaseModel):
    call_turn_id: int
    kind: str = Field(pattern="^(intent|handoff)$")
    corrected_intent: str | None = None
    should_handoff: bool | None = None


@router.post("/corrections", status_code=201)
def add_correction(body: CorrectionIn, s: Session = Depends(get_session)):
    turn = s.get(CallTurn, body.call_turn_id)
    if not turn or turn.role != "caller" or s.get(Call, turn.call_id).business_id != _bid():
        raise HTTPException(404, "Only a caller turn can be corrected")
    if body.kind == "intent":
        if body.corrected_intent not in INTENTS:
            raise HTTPException(422, f"corrected_intent must be one of {', '.join(INTENTS)}")
        body.should_handoff = None
    else:
        if body.should_handoff is None:
            raise HTTPException(422, "should_handoff is required")
        body.corrected_intent = None
    for old in s.scalars(select(Correction).where(Correction.call_turn_id == turn.id, Correction.kind == body.kind)):
        s.delete(old)  # one live correction per turn and kind; the latest wins
    row = Correction(call_turn_id=turn.id, kind=body.kind, corrected_intent=body.corrected_intent,
                     should_handoff=body.should_handoff)
    s.add(row)
    s.flush()
    return {"id": row.id, "kind": row.kind, "corrected_intent": row.corrected_intent, "should_handoff": row.should_handoff}


@router.delete("/corrections/{correction_id}", status_code=204)
def delete_correction(correction_id: int, s: Session = Depends(get_session)):
    row = s.get(Correction, correction_id)
    if not row:
        raise HTTPException(404, "Correction not found")
    s.delete(row)


# ---------------- appointments ----------------
@router.get("/appointments")
def list_appointments(when: str = Query("upcoming", pattern="^(upcoming|past|all)$"),
                      status: str | None = Query(None, pattern="^(booked|cancelled|completed)$"),
                      s: Session = Depends(get_session)):
    from backend.agent.llm import today_in_clinic
    now = today_in_clinic()
    query = (select(Appointment, Service.name, Service.duration_min).join(Service, Service.id == Appointment.service_id)
             .where(Appointment.business_id == _bid()))
    if when == "upcoming":
        query = query.where(Appointment.starts_at >= now).order_by(Appointment.starts_at)
    elif when == "past":
        query = query.where(Appointment.starts_at < now).order_by(Appointment.starts_at.desc())
    else:
        query = query.order_by(Appointment.starts_at.desc())
    if status:
        query = query.where(Appointment.status == status)
    return {"items": [{"id": a.id, "customer_name": a.customer_name, "customer_phone": a.customer_phone, "service": name,
                       "starts_at": a.starts_at.isoformat(), "ends_at": (a.starts_at + timedelta(minutes=dur)).isoformat(),
                       "status": a.status, "source_call_id": a.source_call_id, "is_seed": a.is_seed}
                      for a, name, dur in s.execute(query.limit(200)).all()]}


# ---------------- handoffs ----------------
@router.get("/handoffs")
def list_handoffs(status: str | None = Query(None, pattern="^(open|resolved)$"), s: Session = Depends(get_session)):
    query = (select(Handoff, Call).join(Call, Call.id == Handoff.call_id).where(Call.business_id == _bid())
             .order_by(Handoff.status.asc(), Handoff.created_at.desc()))  # "open" sorts before "resolved"
    if status:
        query = query.where(Handoff.status == status)
    return {"items": [{"id": h.id, "call_id": c.id, "caller": c.caller_label or f"Call #{c.id}", "language": c.language,
                       "reason": h.reason, "summary": h.summary, "status": h.status, "notified_via": h.notified_via,
                       "created_at": _utc(h.created_at), "resolved_at": _utc(h.resolved_at)}
                      for h, c in s.execute(query.limit(200)).all()]}


@router.post("/handoffs/{handoff_id}/resolve")
def resolve_handoff(handoff_id: int, s: Session = Depends(get_session)):
    h = s.get(Handoff, handoff_id)
    if not h or s.get(Call, h.call_id).business_id != _bid():
        raise HTTPException(404, "Handoff not found")
    h.status, h.resolved_at = "resolved", datetime.utcnow()
    return {"id": h.id, "status": h.status, "resolved_at": _utc(h.resolved_at)}


# ---------------- knowledge base ----------------
class KnowledgeIn(BaseModel):
    content: str = Field(min_length=20, max_length=20000)


class ServiceIn(BaseModel):
    price_inr: int = Field(ge=0, le=1_000_000)
    duration_min: int = Field(ge=30, le=240)


def _doc(s: Session) -> KnowledgeDoc:
    doc = s.scalar(select(KnowledgeDoc).where(KnowledgeDoc.business_id == _bid(), KnowledgeDoc.slug == "business-info"))
    if not doc:
        raise HTTPException(404, "No knowledge document yet")
    return doc


@router.get("/knowledge")
def get_knowledge(s: Session = Depends(get_session)):
    doc = _doc(s)
    services = s.scalars(select(Service).where(Service.business_id == _bid()).order_by(Service.id)).all()
    return {"doc": {"id": doc.id, "title": doc.title, "content": doc.content, "updated_at": _utc(doc.updated_at)},
            "chunks": chunk_count(s, _bid()),
            "services": [{"id": v.id, "name": v.name, "duration_min": v.duration_min, "price_inr": v.price_inr} for v in services]}


@router.put("/knowledge")
def put_knowledge(body: KnowledgeIn, s: Session = Depends(get_session)):
    doc = _doc(s)
    doc.content, doc.updated_at = body.content, datetime.utcnow()
    return {"chunks": reindex_doc(s, doc), "updated_at": _utc(doc.updated_at)}


@router.put("/services/{service_id}")
def put_service(service_id: int, body: ServiceIn, s: Session = Depends(get_session)):
    svc = s.get(Service, service_id)
    biz = s.get(Business, _bid())
    if not svc or svc.business_id != _bid():
        raise HTTPException(404, "Service not found")
    if body.duration_min % biz.slot_minutes:
        raise HTTPException(422, f"Duration must be a multiple of {biz.slot_minutes} minutes")
    svc.price_inr, svc.duration_min = body.price_inr, body.duration_min
    return {"id": svc.id, "name": svc.name, "price_inr": svc.price_inr, "duration_min": svc.duration_min}


# ---------------- insights ----------------
def load_eval_results() -> dict | None:
    """The only source of model-comparison numbers shown in the UI: ml/results/latest.json written by ml/evaluate.py."""
    path = RESULTS_DIR / "latest.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    data.pop("errors", None)  # per-example error lists are for the demo scripts, not the dashboard
    return data


@router.get("/insights")
def insights(days: int = Query(14, ge=7, le=90), s: Session = Depends(get_session)):
    bid = _bid()
    calls = s.scalars(select(Call).where(Call.business_id == bid)).all()
    today = datetime.utcnow().date()
    per_day = Counter(c.started_at.date() for c in calls)
    total = len(calls)
    handoffs = sum(1 for c in calls if c.outcome == "handoff")
    pending = s.scalar(select(func.count(Correction.id)).where(Correction.used_in_training_at.is_(None))) or 0
    return {
        "total_calls": total,
        "calls_per_day": [{"date": (today - timedelta(days=i)).isoformat(), "count": per_day.get(today - timedelta(days=i), 0)}
                          for i in range(days - 1, -1, -1)],
        "outcomes": dict(Counter(c.outcome or "unknown" for c in calls)),
        "intents": dict(Counter(c.intent or "unknown" for c in calls)),
        "languages": dict(Counter(c.language for c in calls)),
        "handoff_rate": round(handoffs / total, 3) if total else None,
        "corrections_pending": pending,
        "evaluation": load_eval_results(),
    }


# ---------------- retraining (continuous learning) ----------------
RETRAIN_STATUS = RESULTS_DIR / "retrain_status.json"
_retrain_proc: subprocess.Popen | None = None
_reloaded_for: str | None = None


def _read_json(path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _pending_corrections(s: Session) -> int:
    return s.scalar(select(func.count(Correction.id)).where(Correction.used_in_training_at.is_(None))) or 0


@router.post("/retrain", status_code=202)
def start_retrain(request: Request, s: Session = Depends(get_session)):
    """Runs ml/retrain.py as a separate process (it trains on the GPU/CPU for a minute or two)."""
    global _retrain_proc
    if security.retrains.hit(security.client_ip(request.client, request.headers), 3, 600) is not None:
        raise HTTPException(429, "Retraining is limited to 3 starts per 10 minutes.")
    if _retrain_proc is not None and _retrain_proc.poll() is None:
        raise HTTPException(409, "A retrain is already running")
    if not _pending_corrections(s):
        raise HTTPException(409, "No new corrections to learn from yet. Mark a wrong intent in a call transcript first.")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    RETRAIN_STATUS.write_text(json.dumps({"state": "running", "message": "Starting", "updated_at": datetime.utcnow().isoformat() + "Z"}), encoding="utf-8")
    log = open(RESULTS_DIR / "retrain.log", "wb")
    _retrain_proc = subprocess.Popen([sys.executable, str(REPO_ROOT / "ml" / "retrain.py")], cwd=REPO_ROOT, stdout=log, stderr=subprocess.STDOUT)
    return {"state": "running"}


@router.get("/retrain/status")
def retrain_status(s: Session = Depends(get_session)):
    global _reloaded_for
    status = _read_json(RETRAIN_STATUS) or {"state": "idle", "message": "No retrain has run yet."}
    if status["state"] == "running" and (_retrain_proc is None or _retrain_proc.poll() is not None) and _retrain_proc is not None:
        status = _read_json(RETRAIN_STATUS) or status  # the process ended: re-read what it wrote
        if status["state"] == "running":
            status = {"state": "failed", "message": "The retrain process stopped unexpectedly.", "updated_at": status.get("updated_at")}
    if status["state"] == "finished" and status.get("changed") and _reloaded_for != status.get("updated_at"):
        _reloaded_for = status.get("updated_at")
        if "ml.predict" in sys.modules:  # a promoted model replaces the one cached in this process
            sys.modules["ml.predict"].reload()
    return {**status, "pending_corrections": _pending_corrections(s), "last": _read_json(RESULTS_DIR / "retrain_latest.json")}


# ---------------- settings ----------------
class SettingsIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    open_time: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    close_time: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    handoff_threshold: float | None = Field(None, ge=0, le=1)
    classifier: str | None = Field(None, pattern="^(generic|adapted)$")


def _settings_payload(s: Session) -> dict:
    biz = s.get(Business, _bid())
    st = get_settings()
    channels = configured_channels()
    from backend.agent.classifier import adapted_model_available
    return {
        "business": {"name": biz.name, "timezone": biz.timezone, "open_time": biz.open_time, "close_time": biz.close_time,
                     "open_days": biz.open_days, "slot_minutes": biz.slot_minutes, "handoff_threshold": biz.handoff_threshold,
                     "classifier": biz.classifier},
        "integrations": [
            {"key": "voice", "label": "Voice (speech to text and back)", "mode": voice_mode(),
             "detail": "Gnani Prisma + Timbre" if voice_mode() == "gnani" else "Mock: typed conversations only. Set MOCK_VOICE=0 and GNANI_API_KEY"},
            {"key": "llm", "label": "Language model", "mode": "live" if llm_mode() != "mock-llm" else "mock",
             "detail": (f"Featherless / {st.featherless_model}" + (f", backup Gemini / {st.llm_model}" if st.llm_api_key and st.llm_model else "") if llm_mode() == "featherless" else f"{st.llm_provider} / {st.llm_model}") if llm_mode() != "mock-llm" else "Mock: rule-based understanding. Set MOCK_LLM=0 and the LLM_* keys"},
            {"key": "notify", "label": "Owner alerts", "mode": "live" if not st.mock_notify and (channels["twilio"] or channels["telegram"]) else "mock",
             "detail": ", ".join(k for k, v in channels.items() if v and k != "log") or "Log only" if not st.mock_notify else "Mock: log only. Set MOCK_NOTIFY=0"},
            {"key": "database", "label": "Database", "mode": "live",
             "detail": "SQLite (local file)" if st.database_url.startswith("sqlite") else "Postgres"},
            {"key": "adapted_model", "label": "Adapted classifier", "mode": "live" if adapted_model_available() else "off",
             "detail": "Trained model available (ml/models/adapted)" if adapted_model_available() else "No trained model yet (see ml/)"},
        ],
    }


@router.get("/settings")
def get_business_settings(s: Session = Depends(get_session)):
    return _settings_payload(s)


@router.put("/settings")
def put_business_settings(body: SettingsIn, s: Session = Depends(get_session)):
    biz = s.get(Business, _bid())
    open_time, close_time = body.open_time or biz.open_time, body.close_time or biz.close_time
    to_min = lambda v: int(v[:2]) * 60 + int(v[3:])  # noqa: E731
    if to_min(close_time) - to_min(open_time) < biz.slot_minutes or any(to_min(v) % biz.slot_minutes for v in (open_time, close_time)):
        raise HTTPException(422, f"Opening hours must be on the {biz.slot_minutes}-minute grid with close after open")
    biz.open_time, biz.close_time = open_time, close_time
    if body.name is not None:
        biz.name = re.sub(r"\s+", " ", body.name).strip()
    if body.handoff_threshold is not None:
        biz.handoff_threshold = body.handoff_threshold
    if body.classifier is not None:
        biz.classifier = body.classifier
    s.flush()
    return _settings_payload(s)
