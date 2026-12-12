import logging

import httpx
import pytest

from backend.config import get_settings
from backend.db.models import Handoff
from backend.db.session import session_scope
from backend.notify.handoff import HandoffInfo, build_summary, configured_channels, notify_owner
from backend.tests.test_agent import play


def test_summary_is_three_lines_and_sanitised():
    text = build_summary(HandoffInfo("out_of_scope_medical", "Priya\nSingh\x07", "+919876543210", "book", "Cleaning"))
    lines = text.split("\n")
    assert len(lines) == 3
    assert lines[0] == "Who: Priya Singh (+919876543210)"
    assert lines[1] == "Wanted: book an appointment (Cleaning)"
    assert lines[2] == "Why handed off: the caller asked for medical advice"
    assert build_summary(HandoffInfo("caller_requested_human")).startswith("Who: unknown caller")


def configure(monkeypatch, **env):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_mock_notify_only_logs(monkeypatch):
    configure(monkeypatch, TELEGRAM_BOT_TOKEN="tok", TELEGRAM_CHAT_ID="1", MOCK_NOTIFY="1")

    def boom(request):
        raise AssertionError("no network call expected in mock mode")

    assert await notify_owner("Who: x", 1, client(boom)) == "log"


async def test_telegram_is_used_when_configured(monkeypatch):
    configure(monkeypatch, TELEGRAM_BOT_TOKEN="123:SECRET", TELEGRAM_CHAT_ID="42", MOCK_NOTIFY="0")
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["body"] = str(request.url), request.read()
        return httpx.Response(200, json={"ok": True})

    assert await notify_owner("Who: Priya\nWanted: x\nWhy handed off: y", 7, client(handler)) == "telegram"
    assert seen["url"] == "https://api.telegram.org/bot123:SECRET/sendMessage"
    assert b'"chat_id":"42"' in seen["body"].replace(b" ", b"") and b"handoff #7" in seen["body"]
    assert b"parse_mode" not in seen["body"]


async def test_twilio_first_then_telegram_then_log(monkeypatch, caplog):
    configure(monkeypatch, TELEGRAM_BOT_TOKEN="123:SECRET", TELEGRAM_CHAT_ID="42", MOCK_NOTIFY="0",
              TWILIO_ACCOUNT_SID="ACxx", TWILIO_AUTH_TOKEN="twilio-secret", TWILIO_FROM="whatsapp:+1", OWNER_NOTIFY_TO="whatsapp:+91")
    assert configured_channels() == {"twilio": True, "telegram": True, "log": True}
    hosts = []

    def twilio_down(request):
        hosts.append(request.url.host)
        return httpx.Response(500) if request.url.host == "api.twilio.com" else httpx.Response(200, json={"ok": True})

    assert await notify_owner("s", 1, client(twilio_down)) == "telegram"
    assert hosts == ["api.twilio.com", "api.telegram.org"]

    def all_down(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")  # the message contains the secret URL

    with caplog.at_level(logging.INFO):
        assert await notify_owner("s", 2, client(all_down)) == "log"
    logged = " ".join(r.getMessage() + str(getattr(r, "detail", "")) + str(getattr(r, "error", "")) for r in caplog.records)
    assert "SECRET" not in logged and "twilio-secret" not in logged


async def test_nothing_configured_falls_back_to_log(monkeypatch):
    configure(monkeypatch, MOCK_NOTIFY="0", TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="", TWILIO_ACCOUNT_SID="")
    assert await notify_owner("s", 3, client(lambda r: httpx.Response(500))) == "log"


async def test_handoff_in_a_call_is_stored_with_summary_and_channel(fixed_db):
    call_id, _, _ = await play(fixed_db, ["book a cleaning tomorrow at 11 am", "Priya Singh", "9876543210", "let me speak to a human"])
    with session_scope() as s:
        h = s.query(Handoff).filter_by(call_id=call_id).one()
        assert h.notified_via == "log" and h.status == "open"
        lines = h.summary.split("\n")
        assert lines[0] == "Who: Priya Singh (9876543210)"
        assert lines[1] == "Wanted: book an appointment (Cleaning)"
        assert "asked for a person" in lines[2]
