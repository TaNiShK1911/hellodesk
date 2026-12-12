"""One phone-style conversation. Transport-agnostic: the WebSocket endpoint just feeds it events.

Turn-taking is push-to-talk: the browser sends one complete utterance (or typed text) at a time.
Barge-in: the client stops playback itself when the caller starts talking and sends `interrupt`.
"""
import base64
import logging
import time
from datetime import datetime
from typing import Awaitable, Callable

from backend.agent.base import Agent, AgentReply
from backend.config import get_settings
from backend.db.models import Call, CallTurn
from backend.db.session import session_scope
from backend.voice.base import STTProvider, TTSProvider, VoiceError
from backend.voice.lang import detect_language

log = logging.getLogger("hellodesk.call")

CONSENT = {
    "en": "This call may be recorded to improve service.",
    "hi": "सेवा बेहतर बनाने के लिए इस कॉल को रिकॉर्ड किया जा सकता है।",
}
MAX_AUDIO_BYTES = 2_000_000  # ~60 s of 16 kHz mono 16-bit WAV

Send = Callable[[dict], Awaitable[None]]


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


class CallSession:
    def __init__(self, send: Send, stt: STTProvider, tts: TTSProvider, agent: Agent, business_id: int):
        self.send, self.stt, self.tts, self.agent, self.business_id = send, stt, tts, agent, business_id
        self.call_id: int | None = None
        self.language = "en"
        self.requested_language = "auto"
        self.idx = 0
        self.started = time.monotonic()
        self.finished = False
        self.outcome: str | None = None
        self.call_intent: str | None = None
        self.caller_label: str | None = None
        self.summary: str | None = None
        self.handoff_reason: str | None = None
        self.settings = get_settings()

    # ---- lifecycle ----
    async def start(self, language: str = "auto") -> None:
        self.requested_language = language if language in ("en", "hi", "auto") else "auto"
        self.language = "hi" if self.requested_language == "hi" else "en"
        with session_scope() as s:
            call = Call(business_id=self.business_id, language=self.language, consent_recorded=False)
            s.add(call)
            s.flush()
            self.call_id = call.id
        self.agent.attach(self.call_id, self._filler)
        await self.send({"type": "ready", "call_id": self.call_id, "language": self.language,
                         "voice_mode": "mock" if self.tts.name.startswith("mock") else "gnani",
                         "max_seconds": self.settings.max_call_seconds})
        await self._say(CONSENT[self.language], self.language)
        with session_scope() as s:
            s.get(Call, self.call_id).consent_recorded = True
        await self._reply(await self.agent.greet(self.language))
        await self.send({"type": "state", "state": "listening"})

    async def end(self, reason: str = "caller_hung_up") -> None:
        if self.finished or self.call_id is None:
            return
        self.finished = True
        with session_scope() as s:
            call = s.get(Call, self.call_id)
            call.ended_at = datetime.utcnow()
            call.language = self.language
            call.outcome = self.outcome or "dropped"
            call.intent, call.handoff_reason = self.call_intent, self.handoff_reason
            call.caller_label = self.caller_label
            call.summary = self.summary or ("Call ended at the maximum duration." if reason == "time_limit" else
                                            "Caller hung up before finishing." if not self.outcome else
                                            f"Call finished: {self.outcome}.")
        try:
            await self.send({"type": "ended", "outcome": self.outcome or "dropped", "reason": reason})
        except Exception:  # socket may already be gone
            pass

    # ---- inputs ----
    async def handle_text(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if len(text) > self.settings.max_message_chars:
            await self.send({"type": "error", "message": "That message is too long."})
            return
        lang = detect_language(text, self.language) if self.requested_language == "auto" else self.requested_language
        await self._turn(text, lang, stt_ms=None)

    async def handle_audio(self, audio: bytes, mime: str) -> None:
        if len(audio) > MAX_AUDIO_BYTES:
            await self.send({"type": "error", "message": "That recording was too long."})
            await self.send({"type": "state", "state": "listening"})
            return
        await self.send({"type": "state", "state": "thinking"})
        started = time.perf_counter()
        try:
            result = await self.stt.transcribe(audio, mime, self.requested_language)
        except VoiceError as exc:
            await self.send({"type": "error", "message": str(exc)})
            await self.send({"type": "state", "state": "listening"})
            return
        stt_ms = _ms(started)
        if not result.text:
            await self.send({"type": "error", "message": result.note or "I did not catch that. Please try again."})
            await self.send({"type": "state", "state": "listening"})
            return
        await self._turn(result.text, result.language or self.language, stt_ms=stt_ms)

    # ---- internals ----
    async def _turn(self, text: str, language: str, stt_ms: int | None) -> None:
        if time.monotonic() - self.started > self.settings.max_call_seconds:
            await self.send({"type": "error", "message": "This call has reached its time limit."})
            await self.end("time_limit")
            return
        self.language = language
        caller_turn_id = self._save_turn("caller", text, language, stt_ms=stt_ms)
        await self.send({"type": "transcript", "role": "caller", "text": text, "language": language})
        await self.send({"type": "state", "state": "thinking"})
        started = time.perf_counter()
        reply = await self.agent.respond(text, language)
        agent_ms = _ms(started)
        self._record_prediction(caller_turn_id, reply)
        await self._reply(reply, agent_ms=agent_ms, stt_ms=stt_ms)
        if reply.done:
            await self.end("agent_done")
        else:
            await self.send({"type": "state", "state": "listening"})

    async def _reply(self, reply: AgentReply, agent_ms: int | None = None, stt_ms: int | None = None) -> None:
        self.language = reply.language
        self.outcome = reply.outcome or self.outcome
        self.summary = reply.summary or self.summary
        self.caller_label = reply.caller_name or self.caller_label
        self.handoff_reason = reply.handoff_reason or self.handoff_reason
        tts_ms = await self._say(reply.text, reply.language, persist=False)
        self._save_turn("agent", reply.text, reply.language, agent_ms=agent_ms, tts_ms=tts_ms)
        if agent_ms is not None:
            await self.send({"type": "latency", "stt_ms": stt_ms, "agent_ms": agent_ms, "tts_ms": tts_ms})

    async def _say(self, text: str, language: str, persist: bool = True) -> int | None:
        """Send the agent's words as a transcript line plus audio. Returns TTS latency in ms."""
        await self.send({"type": "transcript", "role": "agent", "text": text, "language": language})
        await self.send({"type": "state", "state": "speaking"})
        started = time.perf_counter()
        try:
            result = await self.tts.synthesize(text, language)
            tts_ms = _ms(started)
            await self.send({"type": "audio", "mime": result.mime, "mock": result.mock,
                             "data": base64.b64encode(result.audio).decode()})
        except VoiceError as exc:
            tts_ms = None
            await self.send({"type": "error", "message": f"{exc}. Showing text only."})
        if persist:
            self._save_turn("agent", text, language, tts_ms=tts_ms)
        return tts_ms

    def _save_turn(self, role: str, text: str, language: str, *, stt_ms=None, agent_ms=None, tts_ms=None) -> int:
        with session_scope() as s:
            turn = CallTurn(call_id=self.call_id, idx=self.idx, role=role, text=text, language=language,
                            stt_ms=stt_ms, agent_ms=agent_ms, tts_ms=tts_ms)
            s.add(turn)
            s.flush()
            turn_id = turn.id
        self.idx += 1
        return turn_id

    def _record_prediction(self, caller_turn_id: int, reply: AgentReply) -> None:
        """The classifier's verdict belongs to the caller's turn: that is what an owner corrects."""
        if reply.intent and not self.call_intent and reply.intent != "other":
            self.call_intent = reply.intent
        with session_scope() as s:
            turn = s.get(CallTurn, caller_turn_id)
            turn.predicted_intent, turn.confidence, turn.predicted_handoff = reply.intent, reply.confidence, reply.predicted_handoff

    async def _filler(self, text: str) -> None:
        """Spoken before a slow tool call so the line is never silent."""
        await self._say(text, self.language)
