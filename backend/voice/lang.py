import re

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# Common romanised-Hindi words; enough to tag Hinglish typed input as Hindi for reply language.
_HINGLISH = {"mujhe", "kal", "aaj", "appointment", "chahiye", "karna", "kar", "hai", "hain", "kya", "nahi", "haan",
             "ji", "mera", "meri", "aap", "kab", "kitna", "kitne", "baje", "bukhar", "dard", "batao", "bataiye", "cancel"}


def detect_language(text: str) -> str:
    """Cheap script/keyword detection for typed text. Spoken language comes from the STT provider."""
    letters = [c for c in text if c.isalpha()]
    if letters and len(_DEVANAGARI.findall(text)) / len(letters) > 0.3:
        return "hi"
    words = re.findall(r"[a-z]+", text.lower())
    hits = sum(1 for w in words if w in _HINGLISH - {"appointment", "cancel"})
    return "hi" if hits >= 2 else "en"


def to_gnani_code(language: str) -> str:
    return {"hi": "hi-IN", "en": "en-IN"}.get(language, "en-IN")


def from_gnani_code(code: str | None) -> str | None:
    if not code:
        return None
    return "hi" if code.lower().startswith("hi") else "en" if code.lower().startswith("en") else None
