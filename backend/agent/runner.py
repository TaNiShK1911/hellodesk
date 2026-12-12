"""LangGraphAgent: the Agent the voice session talks to. Holds one call's CallState between turns."""
import logging
from datetime import datetime
from typing import Awaitable, Callable

from backend.agent import phrases
from backend.agent.base import Agent, AgentReply
from backend.agent.classifier import get_classifier
from backend.agent.graph import CallState, Ctx, build_graph
from backend.agent.llm import LLM, get_llm, today_in_clinic
from backend.agent.tools import handoff_to_human
from backend.config import get_settings
from backend.db.models import Business
from backend.db.session import session_scope

log = logging.getLogger("hellodesk.agent")
Clock = Callable[[], datetime]


class LangGraphAgent(Agent):
    def __init__(self, business_id: int, llm: LLM | None = None, clock: Clock | None = None,
                 classifier_name: str | None = None, threshold: float | None = None):
        self.business_id = business_id
        self.llm = llm or get_llm()
        self.clock = clock or today_in_clinic
        self._classifier_name, self._threshold = classifier_name, threshold
        self.state: CallState = {"language": "en", "slots": {}, "stage": "idle", "fail_count": 0, "messages": [],
                                 "turn_count": 0, "intent": None}
        self.ctx: Ctx | None = None
        self.graph = None

    def attach(self, call_id: int, on_filler: Callable[[str], Awaitable[None]] | None = None) -> None:
        settings = get_settings()
        with session_scope() as s:
            biz = s.get(Business, self.business_id)
            threshold = self._threshold if self._threshold is not None else (biz.handoff_threshold if biz else settings.handoff_threshold)
            classifier = self._classifier_name or (biz.classifier if biz else settings.classifier)
        self.ctx = Ctx(self.business_id, self.llm, get_classifier(classifier, self.llm), self.clock, threshold, on_filler)
        self.graph = build_graph(self.ctx)
        self.state["call_id"] = call_id

    async def greet(self, language: str) -> AgentReply:
        self.state["language"] = language
        return await self._run({"entry": "greet"})

    async def respond(self, text: str, language: str) -> AgentReply:
        self.state["language"] = language
        self.state["messages"] = [*self.state["messages"], {"role": "caller", "text": text}]
        return await self._run({"entry": "turn", "last_text": text})

    async def _run(self, inputs: dict) -> AgentReply:
        assert self.graph is not None, "attach() must be called first"
        state = {**self.state, **inputs, "reply": "", "next": "", "done": False}
        try:
            out = await self.graph.ainvoke(state)
        except Exception as exc:  # never let the call die on an agent bug: hand off instead
            log.error("agent error", extra={"error": type(exc).__name__, "detail": str(exc)[:120]})
            lang = self.state["language"]
            try:
                handoff_to_human(self.state["call_id"], "agent_error", "The assistant hit an error; please call back the caller.")
            except Exception:
                pass
            return AgentReply(phrases.render("handoff", lang), lang, done=True, outcome="handoff",
                              handoff_reason="agent_error", summary="The assistant hit an error.")
        out["messages"] = [*out.get("messages", []), {"role": "agent", "text": out["reply"]}]
        out.pop("und", None)  # per-turn only
        self.state = out
        return AgentReply(
            text=out["reply"], language=out["language"], intent=out.get("label_intent") if inputs["entry"] == "turn" else None,
            confidence=out.get("label_conf") if inputs["entry"] == "turn" else None,
            predicted_handoff=out.get("handoff_flag") if inputs["entry"] == "turn" else None,
            done=out.get("done", False), outcome=out.get("outcome"), handoff_reason=out.get("handoff_reason") if out.get("done") else None,
            summary=out.get("summary"), caller_name=(out.get("slots") or {}).get("name"))
