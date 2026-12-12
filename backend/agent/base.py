"""The contract between the voice loop and the agent. The LangGraph agent (Task 3) implements it."""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class AgentReply:
    text: str
    language: str = "en"
    intent: str | None = None
    confidence: float | None = None
    predicted_handoff: bool | None = None
    done: bool = False  # the agent considers the call finished (goodbye or handoff)
    outcome: str | None = None  # booked | answered | handoff
    handoff_reason: str | None = None
    summary: str | None = None
    caller_name: str | None = None


class Agent(ABC):
    def attach(self, call_id: int, on_filler=None) -> None:
        """Called once the call row exists. on_filler(text) speaks a stalling phrase before slow work."""

    @abstractmethod
    async def greet(self, language: str) -> AgentReply: ...

    @abstractmethod
    async def respond(self, text: str, language: str) -> AgentReply: ...
