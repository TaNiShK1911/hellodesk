import json

import pytest
from fastapi.testclient import TestClient

from backend.api import rest
from backend.db.models import Appointment, CallTurn
from backend.db.session import session_scope
from backend.main import create_app
from backend.rag.retrieve import retrieve
from backend.tests.test_agent import play


@pytest.fixture()
def client(fixed_db):
    with TestClient(create_app()) as c:
        yield c


async def three_calls(business_id):
    booked, _, _ = await play(business_id, ["book a check-up tomorrow at 1 pm", "Zoya Khan", "9876543230", "yes", "no thanks"])
    faq, _, _ = await play(business_id, ["what are your opening hours", "bye"])
    hand, _, _ = await play(business_id, ["मुझे रिफंड चाहिए"])
    return booked, faq, hand


async def test_empty_state_is_honest(client):
    o = client.get("/api/overview").json()
    assert (o["total_calls"], o["appointments_booked"], o["handoffs"], o["time_saved_minutes"]) == (0, 0, 0, 0)
    assert o["recent_calls"] == [] and [x["key"] for x in o["setup"]] == ["voice", "booking", "handoff"]
    assert client.get("/api/insights").json()["evaluation"] is None
    assert client.get("/api/insights").json()["handoff_rate"] is None


async def test_overview_and_lists_reflect_real_calls(client, fixed_db):
    booked, faq, hand = await three_calls(fixed_db)
    o = client.get("/api/overview").json()
    assert (o["total_calls"], o["appointments_booked"], o["handoffs"], o["open_handoffs"]) == (3, 1, 1, 1)
    assert o["time_saved_minutes"] == 8 and "4 minutes" in o["time_saved_formula"]
    assert o["recent_calls"][0]["id"] == hand and o["recent_calls"][-1]["caller"] == "Zoya Khan"
    assert client.get("/api/calls?outcome=booked").json()["total"] == 1
    assert client.get("/api/calls?language=hi").json()["items"][0]["id"] == hand
    assert client.get("/api/calls?intent=faq").json()["items"][0]["id"] == faq
    assert client.get("/api/calls?q=zoya").json()["total"] == 1
    assert client.get("/api/calls?language=fr").status_code == 422
    appts = client.get("/api/appointments?when=all").json()["items"]
    mine = [a for a in appts if a["customer_name"] == "Zoya Khan"]
    assert mine[0]["source_call_id"] == booked and mine[0]["service"] == "Check-up" and not mine[0]["is_seed"]
    assert any(a["is_seed"] for a in appts)


async def test_call_detail_has_turns_predictions_and_handoff(client, fixed_db):
    booked, faq, hand = await three_calls(fixed_db)
    d = client.get(f"/api/calls/{booked}").json()
    caller = [t for t in d["turns"] if t["role"] == "caller"]
    assert caller[0]["predicted_intent"] == "book" and caller[0]["confidence"] >= 0.9
    assert d["appointments"][0]["service"] == "Check-up" and d["consent_recorded"] is True
    h = client.get(f"/api/calls/{hand}").json()["handoff"]
    assert h["reason"] == "out_of_scope_billing" and h["status"] == "open" and h["summary"].count("\n") == 2
    assert client.get("/api/calls/9999").status_code == 404


async def test_corrections_flow(client, fixed_db):
    _, faq, _ = await three_calls(fixed_db)
    turn = [t for t in client.get(f"/api/calls/{faq}").json()["turns"] if t["role"] == "caller"][0]
    r = client.post("/api/corrections", json={"call_turn_id": turn["id"], "kind": "intent", "corrected_intent": "book"})
    assert r.status_code == 201
    client.post("/api/corrections", json={"call_turn_id": turn["id"], "kind": "intent", "corrected_intent": "cancel"})
    client.post("/api/corrections", json={"call_turn_id": turn["id"], "kind": "handoff", "should_handoff": True})
    fixes = client.get(f"/api/calls/{faq}").json()["turns"][2]["corrections"]
    assert sorted((f["kind"], f["corrected_intent"], f["should_handoff"]) for f in fixes) == [
        ("handoff", None, True), ("intent", "cancel", None)]  # latest intent correction replaced the first
    assert client.post("/api/corrections", json={"call_turn_id": turn["id"], "kind": "intent", "corrected_intent": "teleport"}).status_code == 422
    assert client.post("/api/corrections", json={"call_turn_id": turn["id"], "kind": "handoff"}).status_code == 422
    agent_turn = next(t for t in client.get(f"/api/calls/{faq}").json()["turns"] if t["role"] == "agent")
    assert client.post("/api/corrections", json={"call_turn_id": agent_turn["id"], "kind": "intent", "corrected_intent": "faq"}).status_code == 404
    assert client.get("/api/insights").json()["corrections_pending"] == 2
    assert client.delete(f"/api/corrections/{fixes[0]['id']}").status_code == 204


async def test_delete_call_removes_data_but_keeps_appointment(client, fixed_db):
    booked, _, hand = await three_calls(fixed_db)
    assert client.delete(f"/api/calls/{booked}").status_code == 204
    assert client.get(f"/api/calls/{booked}").status_code == 404
    with session_scope() as s:
        assert s.query(CallTurn).filter_by(call_id=booked).count() == 0
        assert s.query(Appointment).filter_by(customer_name="Zoya Khan").one().source_call_id is None
    assert client.delete(f"/api/calls/{hand}").status_code == 204
    assert client.get("/api/handoffs").json()["items"] == []


async def test_handoffs_queue_and_resolve(client, fixed_db):
    await play(fixed_db, ["I want to talk to a person"])
    await play(fixed_db, ["मुझे रिफंड चाहिए"])
    items = client.get("/api/handoffs").json()["items"]
    assert len(items) == 2 and {i["status"] for i in items} == {"open"}
    assert client.post(f"/api/handoffs/{items[0]['id']}/resolve").json()["status"] == "resolved"
    after = client.get("/api/handoffs").json()["items"]
    assert [i["status"] for i in after] == ["open", "resolved"]  # open first
    assert len(client.get("/api/handoffs?status=open").json()["items"]) == 1
    assert client.post("/api/handoffs/999/resolve").status_code == 404


async def test_knowledge_edit_reindexes_rag(client, fixed_db):
    k = client.get("/api/knowledge").json()
    assert len(k["services"]) == 4 and k["chunks"] >= 5
    assert not any("coffee" in c for _, c in retrieve(fixed_db, "free coffee waiting room"))
    new = k["doc"]["content"] + "\n\n## Waiting room\nWe serve free coffee in the waiting room.\n"
    assert client.put("/api/knowledge", json={"content": new}).json()["chunks"] == k["chunks"] + 1
    assert "free coffee" in retrieve(fixed_db, "free coffee waiting room")[0][1]
    assert client.put("/api/knowledge", json={"content": "short"}).status_code == 422
    svc = k["services"][0]
    assert client.put(f"/api/services/{svc['id']}", json={"price_inr": 650, "duration_min": 30}).json()["price_inr"] == 650
    assert client.put(f"/api/services/{svc['id']}", json={"price_inr": 650, "duration_min": 45}).status_code == 422
    assert client.put(f"/api/services/{svc['id']}", json={"price_inr": -1, "duration_min": 30}).status_code == 422
    # the agent now quotes the edited price
    _, replies, _ = await play(fixed_db, ["what is the price of a check-up"])
    assert "650" in replies[0]


async def test_insights_counts_and_evaluation_file(client, fixed_db, tmp_path, monkeypatch):
    await three_calls(fixed_db)
    i = client.get("/api/insights?days=7").json()
    assert i["total_calls"] == 3 and len(i["calls_per_day"]) == 7 and i["calls_per_day"][-1]["count"] == 3
    assert i["outcomes"] == {"booked": 1, "answered": 1, "handoff": 1} and i["languages"] == {"en": 2, "hi": 1}
    assert i["handoff_rate"] == pytest.approx(0.333, abs=1e-3) and i["evaluation"] is None
    (tmp_path / "latest.json").write_text(json.dumps({"models": {"generic": {"intent_accuracy": 0.9}}}))
    monkeypatch.setattr(rest, "RESULTS_DIR", tmp_path)
    assert client.get("/api/insights").json()["evaluation"]["models"]["generic"]["intent_accuracy"] == 0.9
    (tmp_path / "latest.json").write_text("not json")
    assert client.get("/api/insights").json()["evaluation"] is None


async def test_settings_roundtrip_and_threshold_takes_effect(client, fixed_db):
    s = client.get("/api/settings").json()
    assert s["business"]["name"] == "Smile Dental" and {i["key"] for i in s["integrations"]} >= {"voice", "llm", "notify", "database"}
    assert all(i["mode"] == "mock" for i in s["integrations"] if i["key"] in ("voice", "llm", "notify"))
    out = client.put("/api/settings", json={"name": "  Smile   Dental Pune ", "handoff_threshold": 0.95, "classifier": "generic"}).json()
    assert out["business"]["name"] == "Smile Dental Pune" and out["business"]["handoff_threshold"] == 0.95
    call_id, _, _ = await play(fixed_db, ["I need an appointment"])  # weak intent (0.78) < 0.95
    assert client.get(f"/api/calls/{call_id}").json()["handoff_reason"] == "low_confidence"
    for bad in ({"open_time": "18:00", "close_time": "10:00"}, {"open_time": "10:15"}, {"handoff_threshold": 1.5},
                {"classifier": "magic"}, {"open_time": "9am"}):
        assert client.put("/api/settings", json=bad).status_code == 422
    assert client.put("/api/settings", json={"open_time": "09:00", "close_time": "19:00"}).json()["business"]["open_time"] == "09:00"


async def test_retrain_endpoints(client, fixed_db, monkeypatch, tmp_path):
    monkeypatch.setattr(rest, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(rest, "RETRAIN_STATUS", tmp_path / "retrain_status.json")
    started = []

    class FakeProc:
        def poll(self):
            return None

    monkeypatch.setattr(rest.subprocess, "Popen", lambda *a, **k: started.append(a) or FakeProc())
    assert client.get("/api/retrain/status").json()["state"] == "idle"
    assert client.post("/api/retrain").status_code == 409  # nothing to learn from yet
    _, faq, _ = await three_calls(fixed_db)
    turn = [t for t in client.get(f"/api/calls/{faq}").json()["turns"] if t["role"] == "caller"][0]
    client.post("/api/corrections", json={"call_turn_id": turn["id"], "kind": "intent", "corrected_intent": "book"})
    assert client.get("/api/retrain/status").json()["pending_corrections"] == 1
    assert client.post("/api/retrain").status_code == 202 and len(started) == 1
    assert client.post("/api/retrain").status_code == 409  # already running
    (tmp_path / "retrain_status.json").write_text(json.dumps({"state": "finished", "message": "done", "changed": False}))
    assert client.get("/api/retrain/status").json()["state"] == "finished"
