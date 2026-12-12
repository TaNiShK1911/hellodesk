"""Deterministic rule-based understanding for English, Hindi (Devanagari) and Hinglish (romanised Hindi).

Used by MockLLM (tests, offline demo, and the fallback when a real LLM call fails). The real LLM returns the
same `Understanding` shape. Nothing here talks to the network.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

INTENTS = ("book", "reschedule", "cancel", "faq", "handoff", "other")
SERVICES = {
    "Check-up": ["check-up", "checkup", "check up", "चेकअप", "चेक-अप", "चेक अप", "जांच", "जाँच", "consultation", "exam"],
    "Cleaning": ["cleaning", "scaling", "क्लीनिंग", "सफाई", "सफ़ाई", "safai"],
    "Filling": ["filling", "cavity", "फिलिंग", "कैविटी", "cavities"],
    "Whitening": ["whitening", "whiten", "व्हाइटनिंग", "वाइटनिंग", "सफेदी", "सफ़ेदी", "safedi"],
}

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_WORDNUM = {
    "ek": 1, "एक": 1, "one": 1, "do": 2, "दो": 2, "two": 2, "teen": 3, "तीन": 3, "three": 3,
    "char": 4, "chaar": 4, "चार": 4, "four": 4, "paanch": 5, "panch": 5, "पांच": 5, "पाँच": 5, "five": 5,
    "chhe": 6, "che": 6, "chhah": 6, "छह": 6, "छः": 6, "छे": 6, "six": 6, "saat": 7, "सात": 7, "seven": 7,
    "aath": 8, "आठ": 8, "eight": 8, "nau": 9, "नौ": 9, "nine": 9, "das": 10, "दस": 10, "ten": 10,
    "gyarah": 11, "ग्यारह": 11, "eleven": 11, "barah": 12, "बारह": 12, "twelve": 12,
}
_WEEKDAYS = {
    0: ["monday", "mon", "somvar", "somwar", "सोमवार"], 1: ["tuesday", "tue", "tues", "mangalvar", "mangalwar", "मंगलवार"],
    2: ["wednesday", "wed", "budhvar", "budhwar", "बुधवार"], 3: ["thursday", "thu", "thurs", "guruvar", "veervar", "गुरुवार", "बृहस्पतिवार", "वीरवार"],
    4: ["friday", "fri", "shukravar", "shukrawar", "शुक्रवार"], 5: ["saturday", "sat", "shanivar", "shaniwar", "शनिवार"],
    6: ["sunday", "sun", "ravivar", "raviwar", "रविवार", "इतवार"],
}
_MONTHS = {
    1: ["january", "jan", "जनवरी"], 2: ["february", "feb", "फरवरी"], 3: ["march", "mar", "मार्च"], 4: ["april", "apr", "अप्रैल"],
    5: ["may", "मई"], 6: ["june", "jun", "जून"], 7: ["july", "jul", "जुलाई"], 8: ["august", "aug", "अगस्त"],
    9: ["september", "sep", "sept", "सितंबर", "सितम्बर"], 10: ["october", "oct", "अक्टूबर", "अक्तूबर"],
    11: ["november", "nov", "नवंबर", "नवम्बर"], 12: ["december", "dec", "दिसंबर", "दिसम्बर"],
}
_PM_HINT = ["pm", "p.m", "evening", "afternoon", "night", "शाम", "दोपहर", "रात", "shaam", "dopahar", "raat"]
_AM_HINT = ["am", "a.m", "morning", "सुबह", "subah", "subha"]
_STOP_NAMES = {"yes", "no", "ok", "okay", "hello", "hi", "haan", "nahi", "नहीं", "हाँ", "हां", "the", "my", "name",
               "please", "thanks", "thank", "you", "sure", "ji", "जी", "hai", "है", "mera", "naam", "मेरा", "नाम"}

HUMAN = ["talk to a person", "talk to a human", "talk to someone", "speak to a person", "speak to a human",
         "speak to someone", "speak with a person", "real person", "human being", "a human", "the receptionist",
         "the doctor", "talk to the dentist", "connect me", "transfer me", "insaan se", "kisi se baat", "kisi insaan",
         "इंसान से", "किसी से बात", "किसी इंसान", "असली इंसान", "डॉक्टर से बात", "रिसेप्शनिस्ट से", "human agent", "manager se"]
FRUSTRATION = ["ridiculous", "useless", "stupid", "waste of time", "not helping", "this is annoying", "you are not understanding",
               "not understanding me", "so frustrating", "terrible", "worst", "bakwas", "bekar", "faltu", "pagal",
               "बकवास", "बेकार", "फालतू", "पागल", "तंग आ गया", "तंग आ गई", "गुस्सा", "angry", "hopeless"]
COMPLAINT = ["complaint", "complain", "rude", "bad service", "शिकायत", "shikayat", "unprofessional"]
BILLING = ["refund", "overcharged", "overcharge", "charged twice", "wrong bill", "billing", "bill is wrong", "invoice",
           "बिल गलत", "पैसे वापस", "paise wapas", "रिफंड", "extra charge", "dispute"]
MEDICAL_TOPIC = ["medicine", "medication", "tablet", "painkiller", "antibiotic", "ibuprofen", "paracetamol", "dawai",
                 "dawa ", "दवा", "दवाई", "गोली", "swelling", "bleeding", "infection", "fever", "pus", "सूजन", "खून", "बुखार",
                 "toothache", "tooth pain", "pain", "dard", "दर्द"]
MEDICAL_ADVICE = ["should i", "can i take", "is it safe", "what to do", "what should", "home remedy", "is it normal",
                  "kya karun", "kya karu", "kya lun", "kaun si", "kaunsi", "क्या करूं", "क्या करूँ", "क्या लूं", "इलाज",
                  "ilaj", "safe hai", "ok to", "dose", "how much should", "which medicine", "kya khaun", "कौन सी", "कौनसी"]
BOOK_STRONG = ["book", "booking", "make an appointment", "need an appointment", "want an appointment", "get an appointment",
               "schedule", "बुक", "बुकिंग", "अपॉइंटमेंट चाहिए", "अपॉइंटमेंट लेना", "appointment chahiye", "appointment lena",
               "appointment fix", "appointment book", "slot chahiye", "मिलना है", "दिखाना है", "dikhana hai", "milna hai"]
BOOK_WEAK = ["appointment", "अपॉइंटमेंट", "अपॉइन्टमेंट", "visit", "see the dentist", "see a dentist", "come in", "slot"]
RESCHEDULE = ["reschedule", "re-schedule", "change my appointment", "move my appointment", "postpone", "prepone", "pre-pone",
              "different time", "another time", "change the time", "change my time", "shift my appointment", "badalna",
              "badalni", "badalne", "badal", "samay badal", "tareekh badal", "समय बदल", "तारीख बदल", "बदलना", "बदल दो", "आगे बढ़ा", "टाइम बदल"]
CANCEL = ["cancel", "call off", "रद्द", "कैंसिल", "cancel kar", "रद्द कर", "nahi aa paunga", "nahi aa paungi", "नहीं आ पाऊंगा"]
FAQ_TOPICS = {
    "hours": ["hours", "open", "close", "closing", "opening", "timing", "timings", "kab khul", "kab tak", "khula", "खुला",
              "खुलता", "खुलते", "बंद", "समय क्या", "टाइमिंग", "what time do you", "sunday", "holiday"],
    "price": ["price", "prices", "cost", "how much", "fee", "fees", "charges", "charge", "rate", "kitna", "kitne", "kimat",
              "keemat", "दाम", "कीमत", "कितना", "कितने", "खर्च", "फीस", "paisa", "paise", "rs", "rupees", "रुपये"],
    "address": ["address", "where are you", "where is", "located", "location", "directions", "kahan", "kahaan", "pata",
                "कहाँ", "कहां", "पता", "landmark", "how to reach", "kaise pahunch"],
    "parking": ["parking", "park my", "पार्किंग", "gaadi", "गाड़ी"],
    "policy": ["policy", "late fee", "no-show", "no show", "cancellation fee", "cancellation policy", "penalty", "नीति", "पॉलिसी"],
    "services": ["services", "what do you offer", "what treatments", "what do you do", "kya kya", "क्या क्या", "treatments"],
}
YES = ["yes", "yeah", "yep", "yup", "sure", "ok", "okay", "correct", "right", "confirm", "go ahead", "please do", "that works",
       "sounds good", "haan", "han", "haanji", "ha ji", "theek hai", "thik hai", "sahi", "bilkul", "kar do", "हाँ", "हां", "जी हाँ",
       "जी हां", "ठीक है", "सही", "बिल्कुल", "कर दो", "हाँ जी", "हां जी"]
NO = ["no", "nope", "nah", "not that", "different", "wrong", "nahi", "nahin", "naa", "galat", "mat", "नहीं", "नही", "गलत", "मत"]
GOODBYE = ["bye", "goodbye", "that's all", "thats all", "that is all", "no thanks", "nothing else", "dhanyavad", "dhanyawad",
           "shukriya", "alvida", "धन्यवाद", "शुक्रिया", "अलविदा", "बस इतना", "बस यही", "thank you", "thanks"]
GREETING = ["hello", "hi", "hey", "namaste", "namaskar", "good morning", "good afternoon", "नमस्ते", "नमस्कार", "हेलो", "हैलो"]


@dataclass
class Understanding:
    intent: str = "other"
    confidence: float = 0.3
    slots: dict = field(default_factory=dict)  # service, date (ISO), time (HH:MM), name, phone (10 digits)
    affirm: bool | None = None
    wants_human: bool = False
    frustrated: bool = False
    out_of_scope: str | None = None  # medical | complaint | billing
    goodbye: bool = False
    greeting: bool = False
    faq_topic: str | None = None
    model_handoff: bool = False  # set by the adapted classifier's handoff head


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(_DIGITS).lower()
    return re.sub(r"\s+", " ", text).strip()


def _has(text: str, words: list[str]) -> bool:
    """Whole-word match for latin keywords, substring match for Devanagari / multi-word phrases."""
    for w in words:
        if re.search(r"[ऀ-ॿ]", w) or " " in w or "-" in w or w.endswith(" "):
            if w in text:
                return True
        elif re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text):
            return True
    return False


def parse_service(text: str) -> str | None:
    for name, aliases in SERVICES.items():
        if _has(text, aliases):
            return name
    return None


def _next_weekday(today: date, weekday: int) -> date:
    delta = (weekday - today.weekday()) % 7
    return today + timedelta(days=delta or 7)


def parse_date(text: str, today: date) -> tuple[date | None, str]:
    """Returns (date, text with the matched date words removed)."""
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3])), text.replace(m[0], " ")
        except ValueError:
            return None, text
    for phrase, offset in (("day after tomorrow", 2), ("parso", 2), ("parson", 2), ("परसों", 2), ("परसो", 2),
                           ("tomorrow", 1), ("tommorow", 1), ("kal", 1), ("कल", 1), ("today", 0), ("aaj", 0), ("आज", 0)):
        if _has(text, [phrase]):
            return today + timedelta(days=offset), re.sub(re.escape(phrase), " ", text, count=1)
    month_alt = "|".join(sorted((w for ws in _MONTHS.values() for w in ws), key=len, reverse=True))
    month_of = lambda w: next(k for k, ws in _MONTHS.items() if w in ws)  # noqa: E731
    patterns = [
        (rf"(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?({month_alt})\b", lambda m: (int(m[2] and month_of(m[2])), int(m[1]))),
        (rf"\b({month_alt})\s*(\d{{1,2}})(?:st|nd|rd|th)?\b", lambda m: (month_of(m[1]), int(m[2]))),
        (r"\b(\d{1,2})/(\d{1,2})\b", lambda m: (int(m[2]), int(m[1]))),
    ]
    for pattern, extract in patterns:
        m = re.search(pattern, text)
        if m:
            month, day = extract(m)
            try:
                d = date(today.year, month, day)
                if d < today:
                    d = date(today.year + 1, month, day)
                return d, text.replace(m[0], " ", 1)
            except ValueError:
                return None, text
    for wd, names in _WEEKDAYS.items():
        for n in names:
            if _has(text, [n]):
                return _next_weekday(today, wd), re.sub(re.escape(n), " ", text, count=1)
    return None, text


def _resolve_hour(hour: int, minute: int, text: str, meridiem: str | None) -> str | None:
    if meridiem is None:
        if _has(text, _PM_HINT):
            meridiem = "pm"
        elif _has(text, _AM_HINT):
            meridiem = "am"
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    elif meridiem is None and 1 <= hour <= 9:  # the clinic opens at 10:00, so "3" means 15:00
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def parse_time(text: str, awaiting_time: bool = False) -> str | None:
    words = "|".join(sorted(map(re.escape, _WORDNUM), key=len, reverse=True))
    m = re.search(rf"(?:saadhe|sadhe|साढ़े|साढे)\s*({words}|\d{{1,2}})", text)
    if m:
        hour = _WORDNUM.get(m[1]) or int(m[1])
        return _resolve_hour(hour, 30, text, None)
    m = re.search(r"\b(\d{1,2}):(\d{2})\s*(a\.?m\.?|p\.?m\.?)?", text)
    if m:
        mer = m[3].replace(".", "") if m[3] else None
        return _resolve_hour(int(m[1]), int(m[2]), text, mer)
    m = re.search(r"\b(\d{1,2})\s*(a\.?m\.?|p\.?m\.?)(?![a-z])", text)
    if m:
        return _resolve_hour(int(m[1]), 0, text, m[2].replace(".", ""))
    m = re.search(rf"\b(\d{{1,2}}|{words})\s*(?:baje|बजे|o'clock|oclock)", text) or \
        re.search(rf"(\d{{1,2}}|{words})\s*(?:बजे)", text)
    if m:
        hour = int(m[1]) if m[1].isdigit() else _WORDNUM[m[1]]
        return _resolve_hour(hour, 0, text, None)
    if awaiting_time:
        m = re.fullmatch(r"\D*?(\d{1,2})\D*", text)
        if m:
            return _resolve_hour(int(m[1]), 0, text, None)
        m = re.fullmatch(rf"\D*?\b({words})\b\D*", text)
        if m:
            return _resolve_hour(_WORDNUM[m[1]], 0, text, None)
    return None


def parse_phone(text: str) -> str | None:
    m = re.search(r"(?:\+?91[\s\-]*)?((?:\d[\s\-]*){10})(?!\d)", text)
    if not m:
        return None
    digits = re.sub(r"\D", "", m[1])
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else digits  # validity is checked by the tool


def parse_name(raw: str, awaiting_name: bool) -> str | None:
    text = raw.strip()
    explicit = r"(?:my name is|my name's|mera naam|mera name|मेरा नाम)"
    loose = r"(?:this is|i am|i'm|naam|नाम)"  # only trusted right after the agent asked for a name
    m = re.search(rf"{explicit}\s+(.+)", text, re.I) or (awaiting_name and re.search(rf"{loose}\s+(.+)", text, re.I))
    if m:
        text = m[1]
    elif not awaiting_name:
        return None
    text = re.sub(r"\b(hai|ji|please|here|speaking)\b|है|जी", " ", text, flags=re.I)
    tokens = re.findall(r"[A-Za-zऀ-ॿ]+", text)
    if not 1 <= len(tokens) <= 3 or any(t.lower() in _STOP_NAMES for t in tokens) or any(len(t) < 2 for t in tokens):
        return None
    return " ".join(t.capitalize() if t.isascii() else t for t in tokens)


def understand(raw: str, today: date, awaiting: str | None = None) -> Understanding:
    text = normalize(raw)
    u = Understanding()
    if not text:
        return u
    u.wants_human = _has(text, HUMAN)
    u.frustrated = _has(text, FRUSTRATION)
    if _has(text, COMPLAINT):
        u.out_of_scope = "complaint"
    elif _has(text, BILLING):
        u.out_of_scope = "billing"
    elif _has(text, MEDICAL_ADVICE) and _has(text, MEDICAL_TOPIC) or _has(text, ["medicine", "medication", "dawai", "दवा", "दवाई", "painkiller", "antibiotic"]):
        u.out_of_scope = "medical"

    d, rest = parse_date(text, today)
    if d:
        u.slots["date"] = d.isoformat()
    t = parse_time(rest, awaiting_time=awaiting == "time" and not d)
    if t:
        u.slots["time"] = t
    if svc := parse_service(text):
        u.slots["service"] = svc
    phone = parse_phone(text)
    if phone:
        u.slots["phone"] = phone
    elif awaiting == "phone" and re.search(r"\d", text):
        u.slots["phone"] = re.sub(r"\D", "", text)  # malformed number, will fail validation and be re-asked
    if not phone and (name := parse_name(raw, awaiting == "name")):
        u.slots["name"] = name

    topic = next((k for k, words in FAQ_TOPICS.items() if _has(text, words)), None)
    cancel, resched = _has(text, CANCEL), _has(text, RESCHEDULE)
    book_strong, book_weak = _has(text, BOOK_STRONG), _has(text, BOOK_WEAK)
    if u.wants_human:
        u.intent, u.confidence = "handoff", 0.95
    elif u.out_of_scope:
        u.intent, u.confidence = "handoff", 0.9
    elif cancel:
        u.intent, u.confidence = "cancel", 0.92
    elif resched:
        u.intent, u.confidence = "reschedule", 0.9
    elif topic and not book_strong:
        u.intent, u.confidence, u.faq_topic = "faq", 0.88, topic
    elif book_strong:
        u.intent, u.confidence = "book", 0.92
    elif book_weak:
        u.intent, u.confidence = "book", 0.78
    elif u.slots.get("service") and not awaiting:
        u.intent, u.confidence = "book", 0.65
    if topic and u.faq_topic is None and u.intent == "faq":
        u.faq_topic = topic

    stripped = re.sub(r"[^\wऀ-ॿ' ]", " ", text).strip()
    if _has(stripped, YES) and not _has(stripped, NO):
        u.affirm = True
    elif _has(stripped, NO):
        u.affirm = False
    u.goodbye = _has(stripped, GOODBYE)
    u.greeting = bool(stripped) and _has(stripped, GREETING) and len(stripped.split()) <= 3
    if u.intent == "other":
        # In-flow answers (slots, yes/no, goodbye, greetings) are understood, just not a new intent.
        if u.slots or u.affirm is not None or u.goodbye or u.greeting:
            u.confidence = 0.9
    return u
