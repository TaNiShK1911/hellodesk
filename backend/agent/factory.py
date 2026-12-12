from backend.agent.base import Agent
from backend.agent.runner import LangGraphAgent
from backend.config import get_settings


def get_agent() -> Agent:
    return LangGraphAgent(get_settings().demo_business_id)
