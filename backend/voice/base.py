"""Provider interfaces. Real and mock providers are interchangeable behind these."""
from abc import ABC, abstractmethod
from dataclasses import dataclass


class VoiceError(Exception):
    """Raised by providers; the message is safe to show to the caller UI (never contains secrets)."""


@dataclass
class STTResult:
    text: str
    language: str | None = None  # "en" | "hi" when known
    note: str | None = None


@dataclass
class TTSResult:
    audio: bytes
    mime: str
    mock: bool = False  # True: audio is a placeholder; the client may speak the text itself


class STTProvider(ABC):
    name = "stt"

    @abstractmethod
    async def transcribe(self, audio: bytes, mime: str, language: str) -> STTResult:
        """language: "en" | "hi" | "auto"."""


class TTSProvider(ABC):
    name = "tts"

    @abstractmethod
    async def synthesize(self, text: str, language: str) -> TTSResult:
        """language: "en" | "hi"."""
