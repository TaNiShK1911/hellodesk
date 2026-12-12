"""Temporary agent so the voice loop is testable on its own. Replaced by the LangGraph agent in Task 3."""
from backend.agent.base import Agent, AgentReply


class PlaceholderAgent(Agent):
    async def greet(self, language: str) -> AgentReply:
        text = ("Namaste, Smile Dental mein aapka swagat hai. Main aapki kaise madad kar sakti hoon?"
                if language == "hi" else "Hello, this is Smile Dental. How can I help you today?")
        return AgentReply(text, language)

    async def respond(self, text: str, language: str) -> AgentReply:
        reply = "मैंने सुना: " + text if language == "hi" else "I heard: " + text
        return AgentReply(reply, language, intent="other", confidence=0.0)
