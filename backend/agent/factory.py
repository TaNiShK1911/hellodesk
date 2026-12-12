from backend.agent.base import Agent
from backend.agent.placeholder import PlaceholderAgent


def get_agent(call_id: int | None = None) -> Agent:
    return PlaceholderAgent()
