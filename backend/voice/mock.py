"""Mock voice providers: zero keys, deterministic. Used by tests and offline demos."""
import io
import math
import struct
import wave

from backend.voice.base import STTProvider, STTResult, TTSProvider, TTSResult
from backend.voice.lang import detect_language


class MockSTT(STTProvider):
    """Cannot transcribe real audio. If the 'audio' is UTF-8 text (tests / typed input), returns it."""
    name = "mock-stt"

    async def transcribe(self, audio: bytes, mime: str, language: str) -> STTResult:
        try:
            text = audio.decode("utf-8").strip()
        except UnicodeDecodeError:
            text = ""
        if not text:
            return STTResult("", None, note="Mock voice mode cannot transcribe microphone audio. Type instead.")
        return STTResult(text, detect_language(text) if language == "auto" else language)


def _beep(ms: int = 120, freq: int = 660, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        n = rate * ms // 1000
        w.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * freq * i / rate)
                                                       * min(1, (n - i) / 400))) for i in range(n)))
    return buf.getvalue()


class MockTTS(TTSProvider):
    name = "mock-tts"

    async def synthesize(self, text: str, language: str) -> TTSResult:
        return TTSResult(_beep(), "audio/wav", mock=True)
