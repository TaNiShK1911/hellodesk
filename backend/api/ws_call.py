"""WebSocket /ws/call.

Client -> server (JSON text frames, plus binary frames for audio):
  {"type":"start","language":"en|hi|auto"}   begin a call (consent line + greeting follow)
  <binary frames>                            chunks of one utterance (16 kHz mono WAV, assembled by the client)
  {"type":"audio_end","mime":"audio/wav"}    the utterance is complete -> STT -> agent -> TTS
  {"type":"text","text":"..."}               typed fallback, same path minus STT
  {"type":"interrupt"}                       caller started talking over the agent (barge-in)
  {"type":"end"}                             hang up
Server -> client: ready, transcript, state, audio, latency, error, ended (see backend/voice/session.py).
"""
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.agent.factory import get_agent
from backend.config import get_settings
from backend.voice.factory import get_providers
from backend.voice.session import MAX_AUDIO_BYTES, CallSession

log = logging.getLogger("hellodesk.ws")
router = APIRouter()


@router.websocket("/ws/call")
async def ws_call(ws: WebSocket) -> None:
    await ws.accept()
    stt, tts = get_providers()

    async def send(payload: dict) -> None:
        await ws.send_text(json.dumps(payload))

    session = CallSession(send, stt, tts, get_agent(), get_settings().demo_business_id)
    buffer = bytearray()
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                if session.call_id is None:
                    continue
                buffer.extend(message["bytes"])
                if len(buffer) > MAX_AUDIO_BYTES:
                    buffer.clear()
                    await send({"type": "error", "message": "That recording was too long."})
                continue
            try:
                event = json.loads(message.get("text") or "")
            except json.JSONDecodeError:
                await send({"type": "error", "message": "Bad message."})
                continue
            kind = event.get("type")
            if kind == "start" and session.call_id is None:
                await session.start(str(event.get("language", "auto")))
            elif session.call_id is None or session.finished:
                continue
            elif kind == "audio_end":
                audio, buffer = bytes(buffer), bytearray()
                await session.handle_audio(audio, str(event.get("mime", "audio/wav")))
            elif kind == "text":
                await session.handle_text(str(event.get("text", "")))
            elif kind == "interrupt":
                buffer.clear()
                await send({"type": "state", "state": "listening"})
            elif kind == "end":
                await session.end("caller_hung_up")
                break
            if session.finished:
                break
    except WebSocketDisconnect:
        pass
    finally:
        await session.end("disconnected")  # no-op if already finished; otherwise outcome = dropped
        try:
            await ws.close()
        except RuntimeError:
            pass
