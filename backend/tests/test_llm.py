import json
from datetime import date

import httpx

from backend.agent.classifier import AdaptedClassifier, Classifier, get_classifier
from backend.agent.llm import GeminiLLM, MockLLM, get_llm
from backend.config import get_settings

TODAY = date(2026, 12, 14)


def gemini(handler) -> GeminiLLM:
    return GeminiLLM("test-key", "gemini-test", httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def reply(payload: dict) -> httpx.Response:
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]})


async def test_gemini_request_shape_and_merge():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["key"], seen["body"] = str(request.url), request.headers["x-goog-api-key"], json.loads(request.content)
        return reply({"intent": "book", "confidence": 0.97,
                      "slots": {"service": "Cleaning", "date": "2026-12-15", "time": "11:00", "phone": "0000000000"},
                      "affirm": None, "wants_human": False, "out_of_scope": None})

    u = await gemini(handler).understand("kal 11 baje cleaning", today=TODAY, awaiting=None, language="hi")
    assert seen["url"].endswith("/models/gemini-test:generateContent") and "key=" not in seen["url"]
    assert seen["key"] == "test-key"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert "2026-12-14" in seen["body"]["systemInstruction"]["parts"][0]["text"]
    assert (u.intent, u.confidence) == ("book", 0.97)
    assert u.slots == {"service": "Cleaning", "date": "2026-12-15", "time": "11:00"}  # model cannot invent a phone


async def test_gemini_rejects_malformed_slots_and_unknown_intent():
    llm = gemini(lambda r: reply({"intent": "teleport", "confidence": 5, "slots": {"date": "tomorrow", "time": "25:99"}}))
    u = await llm.understand("book a check-up tomorrow at 11 am", today=TODAY, awaiting=None, language="en")
    assert u.intent == "book" and u.slots["time"] == "11:00" and u.slots["date"] == "2026-12-15"  # rules kept


async def test_gemini_failure_falls_back_to_rules():
    for handler in (lambda r: httpx.Response(500, text="secret-key leaked?"),
                    lambda r: httpx.Response(200, json={"unexpected": True}),
                    lambda r: reply("not an object")):
        u = await gemini(handler).understand("cancel my appointment", today=TODAY, awaiting=None, language="en")
        assert u.intent == "cancel"


async def test_gemini_faq_guard():
    ok = gemini(lambda r: reply({"answer": "We open at ten and close at six."}))
    assert await ok.answer_faq("hours?", ["Open 10-6"], "en", "fallback") == "We open at ten and close at six."
    rambling = gemini(lambda r: reply({"answer": " ".join(["word"] * 60)}))
    assert await rambling.answer_faq("hours?", ["x"], "en", "fallback") == "fallback"
    assert await ok.answer_faq("hours?", [], "en", "fallback") == "fallback"  # nothing retrieved: do not improvise


def test_get_llm_selection(monkeypatch):
    assert isinstance(get_llm(), MockLLM)  # MOCK_LLM=1 (conftest)
    monkeypatch.setenv("MOCK_LLM", "0")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")
    get_settings.cache_clear()
    assert isinstance(get_llm(), GeminiLLM)
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    assert isinstance(get_llm(), MockLLM)  # misconfigured: safe fallback


async def test_classifier_switch_and_adapted_override(monkeypatch):
    from backend.agent import classifier
    monkeypatch.setattr(classifier, "load_adapted_predictor", lambda: None)  # independent of any model on disk
    assert type(get_classifier("adapted", MockLLM())) is Classifier  # no trained model: falls back to generic
    adapted = AdaptedClassifier(MockLLM(), predictor=lambda text: ("faq", 0.51, True))
    u = await adapted.classify("book a check-up tomorrow", today=TODAY, awaiting=None, language="en")
    assert (u.intent, u.confidence, u.model_handoff) == ("faq", 0.51, True)
    assert u.slots["service"] == "Check-up"  # slots still come from the generic path
    mid_flow = await adapted.classify("tomorrow", today=TODAY, awaiting="date", language="en")
    assert mid_flow.intent == "other"  # small model is not used for mid-flow answers
