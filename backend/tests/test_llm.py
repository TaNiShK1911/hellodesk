import json
from datetime import date

import httpx

from backend.agent.classifier import AdaptedClassifier, Classifier, get_classifier
from backend.agent.llm import FallbackLLM, FeatherlessLLM, GeminiLLM, LLMError, MockLLM, get_llm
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


def feather(handler, strict=True) -> FeatherlessLLM:
    return FeatherlessLLM("fk-test", "zai-org/GLM-5.2", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), strict=strict)


def chat_reply(payload) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(payload) + "\n```"}}],
                                     "usage": {"prompt_tokens": 7, "completion_tokens": 3}})


async def test_featherless_request_shape_and_merge():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["auth"], seen["body"] = str(request.url), request.headers["authorization"], json.loads(request.content)
        return chat_reply({"intent": "book", "confidence": 0.9, "slots": {"service": "Cleaning", "time": "11:00"}})

    llm = feather(handler)
    u = await llm.understand("kal 11 baje cleaning", today=TODAY, awaiting=None, language="hi")
    assert seen["url"] == "https://api.featherless.ai/v1/chat/completions" and seen["auth"] == "Bearer fk-test"
    assert seen["body"]["model"] == "zai-org/GLM-5.2" and seen["body"]["response_format"] == {"type": "json_object"}
    assert (u.intent, u.slots["service"], u.slots["time"]) == ("book", "Cleaning", "11:00")  # code fence stripped
    assert (llm.tokens_in, llm.tokens_out) == (7, 3)


async def test_featherless_failure_raises_when_strict():
    for handler in (lambda r: httpx.Response(503, text="cold model"), lambda r: httpx.Response(200, json={"choices": [{"message": {"content": ""}}]})):
        try:
            await feather(handler).understand("hi", today=TODAY, awaiting=None, language="en")
            raise AssertionError("expected LLMError")
        except LLMError:
            pass


async def test_fallback_uses_gemini_when_featherless_fails():
    calls = []

    def gemini_handler(request):
        calls.append("gemini")
        return reply({"intent": "cancel", "confidence": 0.9, "slots": {}})

    llm = FallbackLLM(feather(lambda r: httpx.Response(401, text="bad key")), gemini(gemini_handler))
    u = await llm.understand("cancel my appointment", today=TODAY, awaiting=None, language="en")
    assert u.intent == "cancel" and calls == ["gemini"] and llm.name == "featherless"
    ok = FallbackLLM(feather(lambda r: chat_reply({"answerable": True, "answer": "We open at ten."})), gemini(gemini_handler))
    assert await ok.answer_faq("hours?", ["Open 10-6"], "en", "fb") == "We open at ten."
    assert calls == ["gemini"]  # primary succeeded: backup not called again
    down = FallbackLLM(feather(lambda r: httpx.Response(500)), gemini(lambda r: reply({"answer": "Backup answer here."})))
    assert await down.answer_faq("hours?", ["Open 10-6"], "en", "fb") == "Backup answer here."


async def test_fallback_ends_in_rules_when_both_fail():
    llm = FallbackLLM(feather(lambda r: httpx.Response(500)), gemini(lambda r: httpx.Response(500)))
    u = await llm.understand("cancel my appointment", today=TODAY, awaiting=None, language="en")
    assert u.intent == "cancel"  # rule-based


def test_get_llm_featherless_with_gemini_backup(monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "0")
    monkeypatch.setenv("LLM_PROVIDER", "featherless")
    monkeypatch.setenv("FEATHERLESS_API_KEY", "fk")
    monkeypatch.setenv("LLM_API_KEY", "g")
    monkeypatch.setenv("LLM_MODEL", "m")
    get_settings.cache_clear()
    llm = get_llm()
    assert isinstance(llm, FallbackLLM) and isinstance(llm.primary, FeatherlessLLM) and isinstance(llm.backup, GeminiLLM)
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    assert isinstance(get_llm().backup, MockLLM)  # no Gemini configured: rules are the backup
    monkeypatch.setenv("FEATHERLESS_API_KEY", "")
    get_settings.cache_clear()
    assert isinstance(get_llm(), MockLLM)
    monkeypatch.setenv("LLM_API_KEY", "g")  # provider=featherless but its key is not set yet: Gemini alone
    get_settings.cache_clear()
    assert isinstance(get_llm(), GeminiLLM)
