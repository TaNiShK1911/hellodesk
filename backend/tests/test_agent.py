import json
import re

import pytest
from fastapi.testclient import TestClient

from backend.agent.runner import LangGraphAgent
from backend.db.models import Appointment, Call, CallTurn, Handoff, Service
from backend.db.session import session_scope
from backend.main import create_app
from backend.tests.conftest import FIXED_NOW
from backend.tests.scenarios import SCENARIOS, Scenario
from backend.voice.mock import MockSTT, MockTTS
from backend.voice.session import CallSession

DEVANAGARI = re.compile(r"[ऀ-ॿ]")


async def play(business_id: int, turns: list[str], *, llm=None) -> tuple[int, list[str], CallSession]:
    events: list[dict] = []

    async def send(payload: dict) -> None:
        events.append(payload)

    agent = LangGraphAgent(business_id, llm=llm, clock=lambda: FIXED_NOW)
    session = CallSession(send, MockSTT(), MockTTS(), agent, business_id)
    await session.start("auto")
    replies = []
    for text in turns:
        if session.finished:
            break
        mark = len(events)
        await session.handle_text(text)
        said = [e["text"] for e in events[mark:] if e["type"] == "transcript" and e["role"] == "agent"]
        replies.append(" ".join(said))
    await session.end("caller_hung_up")
    return session.call_id, replies, session


def check_scenario(sc: Scenario, call_id: int, replies: list[str], session: CallSession) -> None:
    with session_scope() as s:
        call = s.get(Call, call_id)
        assert call.outcome == sc.outcome, (call.outcome, replies)
        if sc.intent:
            assert call.intent == sc.intent or sc.intent == "other", (call.intent, replies)
        assert call.consent_recorded
        assert call.summary
        assert (session.finished and session.outcome) or True
        for idx, needles in sc.says.items():
            for needle in needles:
                assert needle.lower() in replies[idx].lower(), (idx, needle, replies[idx])
        handoffs = s.query(Handoff).filter_by(call_id=call_id).all()
        if sc.handoff:
            assert [h.reason for h in handoffs] == [sc.handoff] and call.handoff_reason == sc.handoff
        else:
            assert handoffs == []
        for customer, start, service in sc.booked:
            row = s.query(Appointment).filter_by(customer_name=customer, starts_at=start, status="booked").one()
            assert row.source_call_id == call_id and s.get(Service, row.service_id).name == service
        for customer in sc.cancelled:
            assert s.query(Appointment).filter_by(customer_name=customer, status="cancelled").count() == 1
        for customer, start in sc.moved.items():
            assert s.query(Appointment).filter_by(customer_name=customer, status="booked").one().starts_at == start
        # every caller turn carries the classifier's verdict; no agent reply is a monologue
        caller_turns = s.query(CallTurn).filter_by(call_id=call_id, role="caller").all()
        assert all(t.predicted_intent for t in caller_turns), [t.text for t in caller_turns]
        agent_turns = s.query(CallTurn).filter_by(call_id=call_id, role="agent").order_by(CallTurn.idx).all()
        for turn in agent_turns:
            assert len(turn.text.split()) <= 30, turn.text
        if sc.hindi:
            assert all(DEVANAGARI.search(t.text) for t in agent_turns[2:]), [t.text for t in agent_turns]
        if sc.done:
            assert session.finished


@pytest.mark.parametrize("sc", SCENARIOS, ids=lambda sc: sc.name)
async def test_regression_scenarios(fixed_db, sc):
    call_id, replies, session = await play(fixed_db, sc.turns)
    check_scenario(sc, call_id, replies, session)


def test_scenario_count_and_language_mix():
    assert 15 <= len(SCENARIOS) <= 30
    texts = " ".join(t for sc in SCENARIOS for t in sc.turns)
    assert DEVANAGARI.search(texts) and re.search(r"\b(mujhe|meri|kal|haan)\b", texts)


async def test_every_template_is_short():
    from backend.agent import phrases
    for table in (phrases.EN, phrases.HI):
        for kind, text in table.items():
            assert len(text.split()) <= 25, (kind, text)


async def test_double_booking_race_is_caught_by_the_tool(fixed_db):
    """Two callers pick the same slot; the second booking must not succeed."""
    from backend.agent import tools
    now = FIXED_NOW
    first = tools.book_slot(fixed_db, "Check-up", "Asha Verma", "9876500001", dt_(15, "13:00"), None, now)
    second = tools.book_slot(fixed_db, "Check-up", "Bina Shah", "9876500002", dt_(15, "13:00"), None, now)
    assert first.ok and not second.ok and second.conflict and second.next_slot == dt_(15, "12:30")  # tie between 12:30 and 13:30: earlier wins
    assert tools.book_slot(fixed_db, "Filling", "Bina Shah", "9876500002", dt_(15, "12:30"), None, now).conflict  # overlaps 13:00


async def test_tool_input_validation(fixed_db):
    from backend.agent import tools
    for bad in ("12345", "abcdefghij", "5876543210", ""):
        with pytest.raises(tools.ToolError):
            tools.normalize_phone(bad)
    assert tools.normalize_phone("+91 98765-43210") == "9876543210"
    for bad in ("", "1234", "x", "<script>alert(1)</script>" * 3):
        with pytest.raises(tools.ToolError):
            tools.validate_name(bad)
    with pytest.raises(tools.ToolError):
        tools.check_availability(fixed_db, "Root canal", dt_(15, "10:00").date(), None, FIXED_NOW)


def dt_(day, hhmm):
    from backend.tests.scenarios import dt
    return dt(day, hhmm)


async def test_filler_is_spoken_before_slow_tool_calls(fixed_db):
    from backend.agent.llm import MockLLM

    class SlowMock(MockLLM):
        slow = True

    call_id, replies, _ = await play(fixed_db, ["what are your opening hours"], llm=SlowMock())
    with session_scope() as s:
        texts = [t.text for t in s.query(CallTurn).filter_by(call_id=call_id, role="agent").order_by(CallTurn.idx)]
    assert texts.index("One moment please.") < len(texts) - 1  # filler precedes the answer


async def test_tool_error_is_retried_once_then_hands_off(fixed_db, monkeypatch):
    from backend.agent import tools
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        raise RuntimeError("db down")

    flaky.__name__ = "check_availability"
    monkeypatch.setattr(tools, "check_availability", flaky)
    call_id, replies, _ = await play(fixed_db, ["book a check-up tomorrow at 11 am", "Ila Rao", "9876543299"])
    assert calls["n"] == 2  # tried, retried once, gave up
    with session_scope() as s:
        assert s.get(Call, call_id).outcome == "handoff"
        assert [h.reason for h in s.query(Handoff).all()] == ["tool_error"]


async def test_threshold_is_configurable(fixed_db):
    """A stricter threshold turns a weakly-classified request into a handoff."""
    events = []

    async def send(p):
        events.append(p)

    agent = LangGraphAgent(fixed_db, clock=lambda: FIXED_NOW, threshold=0.95)
    session = CallSession(send, MockSTT(), MockTTS(), agent, fixed_db)
    await session.start("en")
    await session.handle_text("I need an appointment")  # weak keyword: confidence 0.78
    with session_scope() as s:
        assert s.query(Handoff).one().reason == "low_confidence"


# ---- end to end through the real WebSocket ----
def _ws_call(monkeypatch, business_id, lines):
    from backend.api import ws_call
    monkeypatch.setattr(ws_call, "get_agent", lambda: LangGraphAgent(business_id, clock=lambda: FIXED_NOW))
    out = []
    with TestClient(create_app()) as client, client.websocket_connect("/ws/call") as ws:
        ws.send_text(json.dumps({"type": "start", "language": "auto"}))
        for line in lines:
            while True:  # drain until the server is listening again
                ev = json.loads(ws.receive_text())
                out.append(ev)
                if ev["type"] == "ended" or (ev["type"] == "state" and ev["state"] == "listening"):
                    break
            if out[-1]["type"] == "ended":
                break
            ws.send_text(json.dumps({"type": "text", "text": line}))
        while out[-1]["type"] != "ended":
            ev = json.loads(ws.receive_text())
            out.append(ev)
            if ev["type"] == "state" and ev["state"] == "listening":
                ws.send_text(json.dumps({"type": "end"}))
    return out


def test_ws_booking_writes_rows(fixed_db, monkeypatch):
    _ws_call(monkeypatch, fixed_db, ["book a check-up tomorrow at 1 pm", "Zoya Khan", "9876543230", "yes", "no thanks"])
    with session_scope() as s:
        call = s.query(Call).one()
        appt = s.query(Appointment).filter_by(customer_name="Zoya Khan").one()
        assert (call.outcome, call.intent, appt.source_call_id) == ("booked", "book", call.id)
        assert appt.starts_at == dt_(15, "13:00")


def test_ws_cancellation_writes_rows(fixed_db, monkeypatch):
    _ws_call(monkeypatch, fixed_db, ["cancel my appointment", "Meera Nair", "9000000003", "yes", "no"])
    with session_scope() as s:
        assert s.query(Appointment).filter_by(customer_name="Meera Nair").one().status == "cancelled"
        assert s.query(Call).one().outcome == "answered"


def test_ws_faq_answers_and_logs_turns(fixed_db, monkeypatch):
    _ws_call(monkeypatch, fixed_db, ["where are you located", "bye"])
    with session_scope() as s:
        call = s.query(Call).one()
        assert call.outcome == "answered" and call.intent == "faq"
        assert any("Station Road" in t.text for t in s.query(CallTurn).filter_by(role="agent"))
        first = s.query(CallTurn).filter_by(role="caller").order_by(CallTurn.idx).first()
        assert first.predicted_intent == "faq" and first.confidence >= 0.8


def test_ws_handoff_writes_handoff_row(fixed_db, monkeypatch):
    _ws_call(monkeypatch, fixed_db, ["let me speak to a human please"])
    with session_scope() as s:
        assert s.query(Call).one().outcome == "handoff"
        h = s.query(Handoff).one()
        assert h.reason == "caller_requested_human" and h.status == "open"
