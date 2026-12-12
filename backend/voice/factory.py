import logging

from backend.config import get_settings
from backend.voice.base import STTProvider, TTSProvider
from backend.voice.gnani import GnaniSTT, GnaniTTS
from backend.voice.mock import MockSTT, MockTTS

log = logging.getLogger("hellodesk.voice")


def voice_mode() -> str:
    """'mock' unless MOCK_VOICE=0 and a Gnani key is configured."""
    s = get_settings()
    if s.mock_voice:
        return "mock"
    if not s.gnani_api_key:
        log.warning("MOCK_VOICE=0 but GNANI_API_KEY is empty; falling back to mock voice")
        return "mock"
    return "gnani"


def get_providers() -> tuple[STTProvider, TTSProvider]:
    s = get_settings()
    if voice_mode() == "gnani":
        return (GnaniSTT(s.gnani_api_key, s.gnani_base_url, s.gnani_stt_model),
                GnaniTTS(s.gnani_api_key, s.gnani_base_url, s.gnani_tts_model, s.gnani_voice))
    return MockSTT(), MockTTS()
