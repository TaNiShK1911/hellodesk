import json
import logging
import re

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.agent import tools
from backend.config import REPO_ROOT, get_settings
from backend.db.models import Appointment, Call
from backend.db.session import session_scope
from backend.logging_config import JsonFormatter
from backend.main import create_app


def settings(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    get_settings.cache_clear()


@pytest.fixture()
def client(db):
    with TestClient(create_app()) as c:
        yield c


def test_rest_read_rate_limit_and_retry_after(client, monkeypatch):
    settings(monkeypatch, RATE_LIMIT_PER_MINUTE=5)
    codes = [client.get("/api/overview").status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
    blocked = client.get("/api/overview")
    assert int(blocked.headers["retry-after"]) >= 1 and "Too many requests" in blocked.json()["detail"]
    assert client.get("/health").status_code == 200  # only /api is limited


def test_rest_write_limit_is_stricter(client, monkeypatch):
    settings(monkeypatch, RATE_LIMIT_WRITE_PER_MINUTE=3)
    codes = [client.post("/api/handoffs/999/resolve").status_code for _ in range(5)]
    assert codes == [404, 404, 404, 429, 429]


def test_security_headers_and_cors_lockdown(client):
    r = client.get("/api/settings", headers={"Origin": "http://localhost:3000"})
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store" and r.headers["access-control-allow-origin"] == "http://localhost:3000"
    evil = client.get("/api/settings", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in evil.headers
    pre = client.options("/api/settings", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "PUT"})
    assert "access-control-allow-origin" not in pre.headers


def test_sql_injection_is_inert(client, db):
    for payload in ("' OR 1=1 --", "x'; DROP TABLE appointments; --", "%", "_" * 50):
        assert client.get("/api/calls", params={"q": payload}).status_code == 200
    assert client.get("/api/calls", params={"outcome": "booked' OR '1'='1"}).json()["total"] == 0
    with session_scope() as s:
        assert s.query(Appointment).count() == 9  # tables intact
    with pytest.raises(tools.ToolError):
        tools.validate_name("Robert'); DROP TABLE appointments;--")
    with pytest.raises(tools.ToolError):
        tools.validate_name("<script>alert(1)</script>")


def test_oversized_and_malformed_bodies_are_rejected(client):
    assert client.put("/api/knowledge", json={"content": "x" * 20001}).status_code == 422
    assert client.put("/api/settings", json={"name": "x" * 500}).status_code == 422
    assert client.post("/api/corrections", content=b"not json", headers={"content-type": "application/json"}).status_code == 422
    assert client.get("/api/calls", params={"limit": 100000}).status_code == 422


def test_ws_rejects_foreign_origin_but_allows_the_dashboard(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/call", headers={"origin": "http://evil.example"}):
            pass
    with client.websocket_connect("/ws/call", headers={"origin": "http://localhost:3000"}) as ws:
        ws.send_text(json.dumps({"type": "end"}))


def test_ws_concurrency_cap(client, monkeypatch):
    settings(monkeypatch, WS_MAX_CONCURRENT_PER_IP=2)
    with client.websocket_connect("/ws/call"), client.websocket_connect("/ws/call"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/call"):
                pass


def test_ws_connection_rate_limit(client, monkeypatch):
    settings(monkeypatch, WS_CONNECTIONS_PER_MINUTE=2)
    for _ in range(2):
        with client.websocket_connect("/ws/call") as ws:
            ws.send_text(json.dumps({"type": "end"}))
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/call"):
            pass


def test_ws_frame_size_and_garbage(client, monkeypatch):
    settings(monkeypatch, MAX_WS_FRAME_BYTES=200)
    with client.websocket_connect("/ws/call") as ws:
        ws.send_text("x" * 1000)
        assert "too large" in json.loads(ws.receive_text())["message"]
        ws.send_text("not json")
        assert json.loads(ws.receive_text())["message"] == "Bad message."
        ws.send_text("[1,2,3]")  # valid JSON but not an object
        assert json.loads(ws.receive_text())["message"] == "Bad message."


def test_ws_message_flood_ends_the_call_as_dropped(client, monkeypatch):
    settings(monkeypatch, WS_MESSAGES_PER_10S=5)
    with client.websocket_connect("/ws/call") as ws:
        ws.send_text(json.dumps({"type": "start", "language": "en"}))
        for _ in range(10):
            try:
                ws.send_text(json.dumps({"type": "interrupt"}))
            except Exception:
                break
        seen = []
        try:
            while True:
                seen.append(json.loads(ws.receive_text()))
        except Exception:
            pass
    assert any(e.get("type") == "error" and "too quickly" in e.get("message", "") for e in seen)
    with session_scope() as s:
        assert s.query(Call).one().outcome == "dropped"


def test_ws_idle_call_is_hung_up(client, monkeypatch):
    settings(monkeypatch, MAX_IDLE_SECONDS=1)
    with client.websocket_connect("/ws/call") as ws:
        ws.send_text(json.dumps({"type": "start", "language": "en"}))
        events = []
        try:
            while True:
                events.append(json.loads(ws.receive_text()))
        except Exception:
            pass
    assert any(e["type"] == "ended" and e["reason"] == "idle_timeout" for e in events)
    with session_scope() as s:
        call = s.query(Call).one()
        assert call.outcome == "dropped" and call.ended_at is not None


def test_logs_never_contain_secrets_or_phone_numbers(monkeypatch):
    settings(monkeypatch, GNANI_API_KEY="gnani-secret-123", TELEGRAM_BOT_TOKEN="999:TELEGRAM-SECRET", ADAPTION_API_KEY="pt_live_zzz")
    record = logging.LogRecord("t", logging.INFO, "f", 1, "key=%s phone +91 98765 43210 token=%s", ("gnani-secret-123", "999:TELEGRAM-SECRET"), None)
    record.extra_field = "pt_live_zzz and 9876543210"
    out = JsonFormatter().format(record)
    for secret in ("gnani-secret-123", "TELEGRAM-SECRET", "pt_live_zzz", "98765 43210", "9876543210"):
        assert secret not in out


def test_frontend_never_renders_raw_html_and_sends_security_headers():
    offenders = [str(p) for p in list((REPO_ROOT / "components").rglob("*.tsx")) + list((REPO_ROOT / "app").rglob("*.tsx"))
                 if re.search(r"dangerouslySetInnerHTML|innerHTML\s*=", p.read_text(encoding="utf-8"))]
    assert offenders == []
    config = (REPO_ROOT / "next.config.mjs").read_text(encoding="utf-8")
    for header in ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy", "Permissions-Policy"):
        assert header in config


def test_purge_old_calls(db):
    from datetime import datetime, timedelta
    import importlib.util
    spec = importlib.util.spec_from_file_location("purge", REPO_ROOT / "scripts" / "purge_old_calls.py")
    purge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(purge)
    with session_scope() as s:
        s.add_all([Call(business_id=db, started_at=datetime.utcnow() - timedelta(days=45)), Call(business_id=db)])
    assert purge.purge(30, dry_run=True) == 1
    with session_scope() as s:
        assert s.query(Call).count() == 2  # dry run deleted nothing
    assert purge.purge(30, dry_run=False) == 1
    with session_scope() as s:
        assert s.query(Call).count() == 1
