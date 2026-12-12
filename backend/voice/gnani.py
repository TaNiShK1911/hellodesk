"""Gnani (Vachana) adapters, written against https://docs.gnani.ai (STT: Prisma, TTS: Timbre).

Only documented behaviour is used: REST STT (POST /stt/v3, multipart) for push-to-talk clips up to 30 s,
and REST TTS (POST /api/v1/tts/inference, JSON -> binary audio). Streaming (WS/SSE) is deliberately not
used because its message formats were not verified. See TODO_VERIFY.md. Never exercised against the live
API in this repo yet: tests use httpx.MockTransport to check the request shapes.
"""
import asyncio
import logging

import httpx

from backend.voice.base import STTProvider, STTResult, TTSProvider, TTSResult, VoiceError
from backend.voice.lang import from_gnani_code, to_gnani_code

log = logging.getLogger("hellodesk.voice.gnani")
TIMEOUT = httpx.Timeout(20.0, connect=5.0)


def _headers(api_key: str) -> dict[str, str]:
    return {"X-API-Key-ID": api_key}


def _raise_for(resp: httpx.Response, what: str) -> None:
    if resp.status_code == 401:
        raise VoiceError(f"{what}: the Gnani API key was rejected")
    if resp.status_code == 429:
        raise VoiceError(f"{what}: Gnani rate limit reached, try again")
    if resp.status_code >= 400:
        # Do not echo the body: it could contain request details.
        log.warning("gnani error", extra={"what": what, "status": resp.status_code})
        raise VoiceError(f"{what}: Gnani returned HTTP {resp.status_code}")


class GnaniSTT(STTProvider):
    name = "gnani-stt"

    def __init__(self, api_key: str, base_url: str, model: str, client: httpx.AsyncClient | None = None):
        self.api_key, self.base_url, self.model = api_key, base_url.rstrip("/"), model
        self._client = client

    async def transcribe(self, audio: bytes, mime: str, language: str) -> STTResult:
        # UNVERIFIED: accepted REST audio containers are not stated in the docs; the browser sends 16 kHz mono WAV.
        code = "indic-auto" if language == "auto" else to_gnani_code(language)
        data = {"language_code": code, "model": self.model, "format": "codemix"}
        files = {"audio_file": ("utterance.wav", audio, mime or "audio/wav")}
        try:
            async with (self._client or httpx.AsyncClient(timeout=TIMEOUT)) as client:
                resp = await client.post(f"{self.base_url}/stt/v3", headers=_headers(self.api_key), data=data,
                                         files=files)
        except httpx.HTTPError as exc:
            raise VoiceError("STT: could not reach Gnani") from exc
        _raise_for(resp, "STT")
        body = resp.json()
        detected = from_gnani_code(body.get("detected_language_code")) or (None if language == "auto" else language)
        return STTResult(text=(body.get("transcript") or "").strip(), language=detected)


class GnaniTTS(TTSProvider):
    name = "gnani-tts"

    def __init__(self, api_key: str, base_url: str, model: str, voice: str,
                 client: httpx.AsyncClient | None = None):
        self.api_key, self.base_url, self.model, self.voice = api_key, base_url.rstrip("/"), model, voice
        self._client = client
        # The docs' 429 example is "Only 1 active request is allowed at a time", so serialize requests.
        self._lock = asyncio.Lock()

    async def synthesize(self, text: str, language: str) -> TTSResult:
        body = {
            "text": text[:2048],  # documented max
            "voice": self.voice,
            "model": self.model,
            "language": to_gnani_code(language),
            "audio_config": {"sample_rate": 24000, "container": "wav"},
        }
        headers = {**_headers(self.api_key), "Content-Type": "application/json"}
        async with self._lock:
            try:
                async with (self._client or httpx.AsyncClient(timeout=TIMEOUT)) as client:
                    resp = await client.post(f"{self.base_url}/api/v1/tts/inference", headers=headers, json=body)
            except httpx.HTTPError as exc:
                raise VoiceError("TTS: could not reach Gnani") from exc
        _raise_for(resp, "TTS")
        return TTSResult(audio=resp.content, mime=resp.headers.get("content-type", "audio/wav"))
