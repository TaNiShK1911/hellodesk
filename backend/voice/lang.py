import re

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# Common romanised-Hindi words; enough to tag Hinglish typed input as Hindi for reply language.
_HINGLISH = {"mujhe", "kal", "aaj", "appointment", "chahiye", "karna", "kar", "hai", "hain", "kya", "nahi", "haan",
             "ji", "mera", "meri", "aap", "kab", "kitna", "kitne", "baje", "bukhar", "dard", "batao", "bataiye", "cancel"}


def detect_language(text: str, current: str = "en") -> str:
    """Cheap script/keyword detection for typed text. Spoken language comes from the STT provider.

    Sticky: short answers with no evidence either way (a name, a number, "ok") keep `current`, so a Hindi call
    does not flip to English because the caller said their name in Latin letters."""
    letters = [c for c in text if c.isalpha()]
    if letters and len(_DEVANAGARI.findall(text)) / len(letters) > 0.3:
        return "hi"
    words = re.findall(r"[a-z]+", text.lower())
    hits = sum(1 for w in words if w in _HINGLISH - {"appointment", "cancel"})
    if hits >= 2:
        return "hi"
    return "en" if len(words) >= 3 and hits == 0 else current


def to_gnani_code(language: str) -> str:
    return {"hi": "hi-IN", "en": "en-IN"}.get(language, "en-IN")


def from_gnani_code(code: str | None) -> str | None:
    if not code:
        return None
    return "hi" if code.lower().startswith("hi") else "en" if code.lower().startswith("en") else None
