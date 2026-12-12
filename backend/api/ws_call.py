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
import asyncio
import json
import logging
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend import security
from backend.agent.factory import get_agent
from backend.config import get_settings
from backend.voice.factory import get_providers
from backend.voice.session import MAX_AUDIO_BYTES, CallSession

log = logging.getLogger("hellodesk.ws")
router = APIRouter()


@router.websocket("/ws/call")
async def ws_call(ws: WebSocket) -> None:
    settings = get_settings()
    ip = security.client_ip(ws.client, ws.headers)
    origin = ws.headers.get("origin")
    # CORS does not apply to WebSockets: without this check any website could place calls through the visitor's browser.
    # Non-browser clients send no Origin and are allowed.
    if origin and origin not in settings.cors_origin_list:
        log.warning("ws rejected: origin not allowed")
        await ws.close(code=1008)
        return
    if security.ws_connects.hit(ip, settings.ws_connections_per_minute, 60) is not None or security.ws_open[ip] >= settings.ws_max_concurrent_per_ip:
        log.warning("ws rejected: rate limit")
        await ws.close(code=1008)
        return
    await ws.accept()
    security.ws_open[ip] += 1
    stt, tts = get_providers()

    async def send(payload: dict) -> None:
        await ws.send_text(json.dumps(payload))

    session = CallSession(send, stt, tts, get_agent(), get_settings().demo_business_id)
    buffer = bytearray()
    try:
        while True:
            remaining = settings.max_call_seconds - (time.monotonic() - session.started)
            try:
                message = await asyncio.wait_for(ws.receive(), timeout=max(1, min(settings.max_idle_seconds, remaining)))
            except asyncio.TimeoutError:
                reason = "time_limit" if remaining <= settings.max_idle_seconds else "idle_timeout"
                await send({"type": "error", "message": "This call has ended because it was idle or reached its time limit."})
                await session.end(reason)
                break
            if message["type"] == "websocket.disconnect":
                break
            if security.ws_messages.hit(ip, settings.ws_messages_per_10s, 10) is not None:
                await send({"type": "error", "message": "You are sending messages too quickly."})
                await session.end("rate_limited")
                break
            if message.get("bytes") is not None:
                if session.call_id is None:
                    continue
                buffer.extend(message["bytes"])
                if len(buffer) > MAX_AUDIO_BYTES:
                    buffer.clear()
                    await send({"type": "error", "message": "That recording was too long."})
                continue
            if len((message.get("text") or "").encode()) > settings.max_ws_frame_bytes:
                await send({"type": "error", "message": "That message is too large."})
                continue
            try:
                event = json.loads(message.get("text") or "")
                if not isinstance(event, dict):
                    raise ValueError
            except ValueError:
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
        security.ws_open[ip] = max(0, security.ws_open[ip] - 1)
        await session.end("disconnected")  # no-op if already finished; otherwise outcome = dropped
        try:
            await ws.close()
        except RuntimeError:
            pass
