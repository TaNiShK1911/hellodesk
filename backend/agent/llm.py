"""LLM provider interface. MockLLM is deterministic (rules + templates); FeatherlessLLM is the primary real
provider (OpenAI-compatible API) and GeminiLLM is the backup behind it (see FallbackLLM / get_llm).

Design: the dialog logic (slot filling, availability, booking) lives in the LangGraph nodes and is
deterministic. The LLM is used for (1) understanding the caller's utterance and (2) phrasing grounded FAQ
answers. Everything else uses vetted templates, so facts (date, time, service, price) can never be garbled.
Any provider failure falls back (Featherless -> Gemini -> rules), so a live demo does not die on an API hiccup.
A Gemini-only failure falls back to the rule-based path, so a live demo does not die on an API hiccup.
"""
import json
import logging
import re
from abc import ABC, abstractmethod
from datetime import date, datetime

import httpx

from backend.agent import nlu
from backend.agent.nlu import INTENTS, Understanding
from backend.config import get_settings

log = logging.getLogger("hellodesk.llm")


class LLMError(Exception):
    pass


class LLM(ABC):
    name = "llm"
    slow = False  # True when calls take real time, so the agent speaks a filler phrase first

    @abstractmethod
    async def understand(self, text: str, *, today: date, awaiting: str | None, language: str) -> Understanding: ...

    @abstractmethod
    async def answer_faq(self, question: str, chunks: list[str], language: str, fallback: str) -> str:
        """Answer from clinic info only. Must return `fallback` when it cannot do better."""


class MockLLM(LLM):
    name = "mock-llm"

    async def understand(self, text, *, today, awaiting, language) -> Understanding:
        return nlu.understand(text, today, awaiting)

    async def answer_faq(self, question, chunks, language, fallback) -> str:
        return fallback


_SYSTEM = """You are the phone receptionist of Smile Dental, a dental clinic. Analyse ONE caller utterance.
Today is {today} ({weekday}). The agent just asked for: {awaiting}.
Return JSON only, with keys:
 intent: one of book, reschedule, cancel, faq, handoff, other
   handoff = asks for a person, wants medical advice, makes a complaint, disputes a bill, or is frustrated with the assistant
   other = an answer inside an ongoing flow (day, time, name, phone, yes/no), a greeting, thanks, goodbye
 confidence: 0..1 for the intent
 slots: object with any of service (Check-up|Cleaning|Filling|Whitening), date (YYYY-MM-DD, resolve 'kal'/'tomorrow'/weekdays from today), time (HH:MM 24h; the clinic is open 10:00-18:00 so '3' means 15:00), name, phone (digits only)
 affirm: true/false/null (yes/no to a confirmation question)
 wants_human: true if they ask for a person; frustrated: true if angry or annoyed
 out_of_scope: "medical" (asks for medical advice or medicine), "complaint", "billing" (refund/bill dispute), or null
 goodbye: true if ending the call; greeting: true if only a greeting
 faq_topic: hours|price|address|parking|policy|services|null
The caller speaks English, Hindi (Devanagari) or Hinglish. Never invent slots the caller did not say."""


class GeminiLLM(LLM):
    name = "gemini"
    slow = True

    def __init__(self, api_key: str, model: str, client: httpx.AsyncClient | None = None, strict: bool = False):
        self.api_key, self.model, self._client, self.strict = api_key, model, client, strict  # strict: raise instead of falling back (evaluation)
        self.failures = 0
        self._fallback = MockLLM()
        self.tokens_in = self.tokens_out = 0  # running totals, used by ml/evaluate.py for cost per classification

    async def _generate(self, system: str, user: str) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}
        try:
            async with (self._client or httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0))) as client:
                resp = await client.post(url, headers={"x-goog-api-key": self.api_key}, json=body)
        except httpx.HTTPError as exc:
            raise LLMError("gemini unreachable") from exc
        if resp.status_code != 200:
            raise LLMError(f"gemini http {resp.status_code}")  # never include the body or URL (may echo secrets)
        try:
            usage = resp.json().get("usageMetadata", {})
            self.tokens_in += usage.get("promptTokenCount", 0)
            self.tokens_out += usage.get("candidatesTokenCount", 0)
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError("gemini bad response") from exc

    async def understand(self, text, *, today, awaiting, language) -> Understanding:
        rules = nlu.understand(text, today, awaiting)  # always computed: deterministic slots + fallback
        try:
            raw = await self._generate(_SYSTEM.format(today=today.isoformat(), weekday=today.strftime("%A"),
                                                      awaiting=awaiting or "nothing"), json.dumps({"utterance": text}))
            data = json.loads(raw)
            return self._merge(rules, data)
        except (LLMError, ValueError, TypeError, AttributeError) as exc:
            self.failures += 1
            if self.strict:
                raise LLMError(str(exc)) from exc
            log.warning("%s understand failed, using rules", self.name, extra={"error": str(exc)[:80]})
            return rules

    @staticmethod
    def _merge(rules: Understanding, data: dict) -> Understanding:
        u = Understanding(**{k: getattr(rules, k) for k in Understanding.__dataclass_fields__})
        intent = data.get("intent")
        if intent in INTENTS:
            u.intent = intent
            u.confidence = max(0.0, min(1.0, float(data.get("confidence", 0.5))))
        slots = dict(rules.slots)  # rules win for phone; the model overlays the rest when well formed
        got = data.get("slots") or {}
        if got.get("service") in nlu.SERVICES:
            slots["service"] = got["service"]
        if isinstance(got.get("date"), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", got["date"]):
            slots["date"] = got["date"]
        if isinstance(got.get("time"), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", got["time"]):
            slots["time"] = got["time"]
        if isinstance(got.get("name"), str) and 1 < len(got["name"]) < 60 and "name" not in slots:
            slots["name"] = got["name"].strip().title() if got["name"].isascii() else got["name"].strip()
        u.slots = slots
        for key in ("affirm", "wants_human", "frustrated", "goodbye", "greeting"):
            if key in data and (data[key] is None or isinstance(data[key], bool)):
                setattr(u, key, data[key])
        if data.get("out_of_scope") in ("medical", "complaint", "billing", None):
            u.out_of_scope = data.get("out_of_scope")
        if data.get("faq_topic") in nlu.FAQ_TOPICS:
            u.faq_topic = data["faq_topic"]
        return u

    async def answer_faq(self, question, chunks, language, fallback) -> str:
        if not chunks:
            return fallback
        system = ("You are a receptionist. Answer the caller's question using ONLY the clinic information given. "
                  f"Reply in {'Hindi (Devanagari)' if language == 'hi' else 'English'}, at most 25 words, one or two short "
                  'sentences, no medical advice. If the information does not contain the answer, set answerable to false and '
                  'leave answer empty; do not guess. Return JSON: {"answerable": true|false, "answer": "..."}')
        try:
            raw = await self._generate(system, json.dumps({"question": question, "clinic_info": chunks}))
            data = json.loads(raw)
            if data.get("answerable") is False:
                return fallback  # empty fallback means the agent hands off instead of improvising
            answer = str(data.get("answer", "")).strip()
        except (LLMError, ValueError, TypeError, AttributeError) as exc:
            if self.strict:
                raise LLMError(str(exc)) from exc
            log.warning("%s faq failed, using template", self.name, extra={"error": str(exc)[:80]})
            return fallback
        return answer if 0 < len(answer.split()) <= 32 else fallback


def _strip_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", t)
    return t


class FeatherlessLLM(GeminiLLM):
    """Featherless.ai (OpenAI-compatible chat completions). Same prompts and validation as GeminiLLM; only transport differs."""
    name = "featherless"

    def __init__(self, api_key: str, model: str, base_url: str = "https://api.featherless.ai/v1",
                 client: httpx.AsyncClient | None = None, strict: bool = False):
        super().__init__(api_key, model, client, strict)
        self.base_url = base_url.rstrip("/")

    async def _generate(self, system: str, user: str) -> str:
        body = {"model": self.model, "temperature": 0, "max_tokens": 1500,  # headroom: reasoning models think before answering
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        try:
            async with (self._client or httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=4.0))) as client:
                resp = await client.post(f"{self.base_url}/chat/completions", headers={"Authorization": f"Bearer {self.api_key}"}, json=body)
        except httpx.HTTPError as exc:
            raise LLMError("featherless unreachable") from exc
        if resp.status_code != 200:
            raise LLMError(f"featherless http {resp.status_code}")  # never include the body or URL (may echo secrets)
        try:
            data = resp.json()
            usage = data.get("usage") or {}
            self.tokens_in += usage.get("prompt_tokens", 0)
            self.tokens_out += usage.get("completion_tokens", 0)
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise LLMError("featherless empty response")
            return _strip_fence(content)
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise LLMError("featherless bad response") from exc


class FallbackLLM(LLM):
    """Primary (strict, so errors surface) with a backup provider; the backup itself falls back to rules."""
    slow = True

    def __init__(self, primary: LLM, backup: LLM):
        self.primary, self.backup = primary, backup
        self.name = primary.name

    async def understand(self, text, *, today, awaiting, language) -> Understanding:
        try:
            return await self.primary.understand(text, today=today, awaiting=awaiting, language=language)
        except LLMError as exc:
            log.warning("%s failed, using backup %s", self.primary.name, self.backup.name, extra={"error": str(exc)[:80]})
            return await self.backup.understand(text, today=today, awaiting=awaiting, language=language)

    async def answer_faq(self, question, chunks, language, fallback) -> str:
        try:
            return await self.primary.answer_faq(question, chunks, language, fallback)
        except LLMError as exc:
            log.warning("%s failed, using backup %s", self.primary.name, self.backup.name, extra={"error": str(exc)[:80]})
            return await self.backup.answer_faq(question, chunks, language, fallback)


def get_llm() -> LLM:
    s = get_settings()
    if s.mock_llm:
        return MockLLM()
    gemini = GeminiLLM(s.llm_api_key, s.llm_model) if s.llm_api_key and s.llm_model else None
    if s.llm_provider == "featherless" and s.featherless_api_key:
        primary = FeatherlessLLM(s.featherless_api_key, s.featherless_model, s.featherless_base_url, strict=True)
        return FallbackLLM(primary, gemini or MockLLM())  # Gemini is the backup when configured, else the rules
    if s.llm_provider in ("gemini", "featherless") and gemini:  # featherless without its key yet: Gemini alone, not the mock
        return gemini
    log.warning("MOCK_LLM=0 but the LLM provider is not fully configured; using the mock LLM")
    return MockLLM()


def llm_mode() -> str:
    return get_llm().name


def today_in_clinic() -> datetime:
    """Naive clinic-local 'now'. The clinic is in Asia/Kolkata."""
    from zoneinfo import ZoneInfo
    try:
        return datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None, microsecond=0)
    except Exception:  # tzdata missing (some Windows installs)
        return datetime.utcnow().replace(microsecond=0)
