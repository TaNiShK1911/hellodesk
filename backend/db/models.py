"""ORM models. Mirrors supabase/migrations/0001_init.sql (a test keeps them in sync).

All appointment datetimes are naive *clinic-local* wall-clock times (businesses.timezone),
because the product is one clinic in one timezone.
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.utcnow()


class Base(DeclarativeBase):
    pass


class Business(Base):
    __tablename__ = "businesses"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    open_time: Mapped[str] = mapped_column(String(5), default="10:00")
    close_time: Mapped[str] = mapped_column(String(5), default="18:00")
    open_days: Mapped[str] = mapped_column(String(20), default="0,1,2,3,4,5")  # Mon=0 .. Sun=6
    slot_minutes: Mapped[int] = mapped_column(Integer, default=30)
    handoff_threshold: Mapped[float] = mapped_column(Float, default=0.6)
    classifier: Mapped[str] = mapped_column(String(16), default="generic")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Service(Base):
    __tablename__ = "services"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"))
    name: Mapped[str] = mapped_column(String(80))
    duration_min: Mapped[int] = mapped_column(Integer)
    price_inr: Mapped[int] = mapped_column(Integer)


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    channel: Mapped[str] = mapped_column(String(16), default="browser")
    language: Mapped[str] = mapped_column(String(8), default="en")
    consent_recorded: Mapped[bool] = mapped_column(Boolean, default=False)
    caller_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    intent: Mapped[str | None] = mapped_column(String(32), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(16), nullable=True)  # booked|answered|handoff|dropped
    handoff_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    turns: Mapped[list["CallTurn"]] = relationship(back_populates="call", cascade="all, delete-orphan",
                                                    order_by="CallTurn.idx")


class CallTurn(Base):
    __tablename__ = "call_turns"
    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"))
    idx: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(10))  # caller | agent
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(8), nullable=True)
    predicted_intent: Mapped[str | None] = mapped_column(String(32), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_handoff: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    stt_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    agent_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tts_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    call: Mapped[Call] = relationship(back_populates="turns")
    __table_args__ = (UniqueConstraint("call_id", "idx", name="uq_turn_call_idx"),)


class Appointment(Base):
    __tablename__ = "appointments"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"))
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    customer_name: Mapped[str] = mapped_column(String(80))
    customer_phone: Mapped[str] = mapped_column(String(20))
    starts_at: Mapped[datetime] = mapped_column(DateTime)  # clinic-local
    status: Mapped[str] = mapped_column(String(12), default="booked")  # booked|cancelled|completed
    source_call_id: Mapped[int | None] = mapped_column(ForeignKey("calls.id", ondelete="SET NULL"), nullable=True)
    is_seed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    __table_args__ = (
        # No double booking; cancelled rows free the slot, hence partial.
        Index("uq_appt_business_slot", "business_id", "starts_at", unique=True,
              sqlite_where=text("status = 'booked'"), postgresql_where=text("status = 'booked'")),
    )


class Handoff(Base):
    __tablename__ = "handoffs"
    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open|resolved
    notified_via: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Correction(Base):
    __tablename__ = "corrections"
    id: Mapped[int] = mapped_column(primary_key=True)
    call_turn_id: Mapped[int] = mapped_column(ForeignKey("call_turns.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # intent | handoff
    corrected_intent: Mapped[str | None] = mapped_column(String(32), nullable=True)
    should_handoff: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    used_in_training_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class KnowledgeDoc(Base):
    __tablename__ = "knowledge_docs"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"))
    slug: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(120))
    content: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    __table_args__ = (UniqueConstraint("business_id", "slug", name="uq_doc_business_slug"),)


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("knowledge_docs.id", ondelete="CASCADE"))
    idx: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
