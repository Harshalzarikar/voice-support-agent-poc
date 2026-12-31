"""The voice assistant: the system prompt plus the two tools it can call."""
from livekit.agents import Agent

from app.prompts import load_prompt
from app.tools.knowledge import search_knowledge_base
from app.tools.order_status import get_order_status


class Assistant(Agent):
    def __init__(self) -> None:
        instructions, _greeting = load_prompt()
        super().__init__(
            instructions=instructions,
            tools=[get_order_status, search_knowledge_base],
        )
