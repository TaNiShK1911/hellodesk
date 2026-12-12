import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.db.models import Call, CallTurn
from backend.db.session import session_scope
from backend.main import create_app
from backend.voice.base import VoiceError
from backend.voice.gnani import GnaniSTT, GnaniTTS
from backend.voice.lang import detect_language
from backend.voice.mock import MockSTT, MockTTS


def drain(ws, until="state", state="listening"):
    """Collect server events until a matching state event."""
    events = []
    while True:
        event = json.loads(ws.receive_text())
        events.append(event)
        if event["type"] == "ended" or (event["type"] == until and event.get("state") == state):
            return events


def test_typed_call_round_trip_persists_turns_and_consent(db):
    with TestClient(create_app()) as client, client.websocket_connect("/ws/call") as ws:
        ws.send_text(json.dumps({"type": "start", "language": "en"}))
        start = drain(ws)
        assert start[0]["type"] == "ready"
        assert any(e["type"] == "audio" and e["mock"] for e in start)
        consent = [e for e in start if e["type"] == "transcript"][0]
        assert "recorded" in consent["text"]

        ws.send_text(json.dumps({"type": "text", "text": "I need an appointment"}))
        events = drain(ws)
        latency = [e for e in events if e["type"] == "latency"][0]
        assert latency["agent_ms"] is not None and latency["tts_ms"] is not None
        ws.send_text(json.dumps({"type": "end"}))
    with session_scope() as s:
        call = s.query(Call).one()
        assert call.consent_recorded is True
        assert call.outcome == "dropped"  # placeholder agent never reaches an outcome; hang-up before that = dropped
        roles = [t.role for t in s.query(CallTurn).order_by(CallTurn.idx)]
        assert roles == ["agent", "agent", "caller", "agent"]  # consent, greeting, caller, reply


def test_audio_utterance_goes_through_stt(db):
    with TestClient(create_app()) as client, client.websocket_connect("/ws/call") as ws:
        ws.send_text(json.dumps({"type": "start", "language": "auto"}))
        drain(ws)
        ws.send_bytes("मुझे कल अपॉइंटमेंट चाहिए".encode())  # mock STT treats the bytes as the transcript
        ws.send_text(json.dumps({"type": "audio_end", "mime": "audio/wav"}))
        events = drain(ws)
        heard = [e for e in events if e["type"] == "transcript" and e["role"] == "caller"][0]
        assert heard["language"] == "hi"
        assert [e for e in events if e["type"] == "latency"][0]["stt_ms"] is not None


def test_mic_audio_in_mock_mode_gives_honest_error(db):
    with TestClient(create_app()) as client, client.websocket_connect("/ws/call") as ws:
        ws.send_text(json.dumps({"type": "start", "language": "en"}))
        drain(ws)
        ws.send_bytes(b"\xff\xfe\x00real-audio")
        ws.send_text(json.dumps({"type": "audio_end"}))
        events = drain(ws)
        assert any(e["type"] == "error" and "cannot transcribe" in e["message"] for e in events)


def test_oversized_text_rejected_and_disconnect_marks_dropped(db):
    with TestClient(create_app()) as client:
        with client.websocket_connect("/ws/call") as ws:
            ws.send_text(json.dumps({"type": "start", "language": "en"}))
            drain(ws)
            ws.send_text(json.dumps({"type": "text", "text": "x" * 5000}))
            assert json.loads(ws.receive_text())["type"] == "error"
        # socket closed without {"type":"end"}
    with session_scope() as s:
        call = s.query(Call).one()
        assert call.outcome == "dropped" and call.ended_at is not None


def test_detect_language():
    assert detect_language("मुझे अपॉइंटमेंट चाहिए") == "hi"
    assert detect_language("mujhe kal appointment chahiye") == "hi"
    assert detect_language("I want to book an appointment") == "en"


async def test_mock_providers():
    assert (await MockSTT().transcribe(b"hello", "audio/wav", "en")).text == "hello"
    assert (await MockTTS().synthesize("hi", "en")).audio[:4] == b"RIFF"


async def test_gnani_stt_request_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["key"] = str(request.url), request.headers["x-api-key-id"]
        seen["body"] = request.content
        return httpx.Response(200, json={"success": True, "transcript": "नमस्ते", "detected_language_code": "hi-IN"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = await GnaniSTT("k", "https://api.vachana.ai/", "prisma-v3.0", client).transcribe(b"RIFF", "audio/wav", "auto")
    assert seen["url"] == "https://api.vachana.ai/stt/v3" and seen["key"] == "k"
    assert b'name="language_code"' in seen["body"] and b"indic-auto" in seen["body"]
    assert b'name="audio_file"' in seen["body"]
    assert (result.text, result.language) == ("नमस्ते", "hi")


async def test_gnani_tts_request_shape_and_errors():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["json"] = str(request.url), json.loads(request.content)
        return httpx.Response(200, content=b"RIFFxxxx", headers={"content-type": "audio/wav"})

    tts = GnaniTTS("k", "https://api.vachana.ai", "timbre-v3.0", "Shivani",
                   httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    out = await tts.synthesize("Hello", "en")
    assert seen["url"] == "https://api.vachana.ai/api/v1/tts/inference"
    assert seen["json"]["language"] == "en-IN" and seen["json"]["audio_config"]["container"] == "wav"
    assert out.audio == b"RIFFxxxx" and out.mime == "audio/wav"

    bad = GnaniTTS("secret-key", "https://api.vachana.ai", "timbre-v3.0", "Shivani",
                   httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401, text="secret-key"))))
    with pytest.raises(VoiceError) as err:
        await bad.synthesize("Hello", "en")
    assert "secret-key" not in str(err.value)
