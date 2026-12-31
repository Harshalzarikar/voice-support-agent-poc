"""Reads prompt.md.

prompt.md is the single source of truth for what the agent says and how it behaves:
the system instructions AND the greeting. Nothing is hard-coded in Python.
"""
from app import config

_GREETING_HEADING = "# Greeting"


def load_prompt() -> tuple[str, str]:
    """Return (instructions, greeting) from prompt.md.

    instructions: the whole prompt.md text, used as the agent's system prompt.
    greeting:     the single line under the '# Greeting' heading, spoken when a call starts.
    """
    raw = config.PROMPT_PATH.read_text(encoding="utf-8")

    marker = raw.find(_GREETING_HEADING)
    if marker == -1:
        raise ValueError(f"'# Greeting' heading missing in {config.PROMPT_PATH}")

    after_heading = raw[marker + len(_GREETING_HEADING):]
    # Greeting text runs until the next top-level heading ("# ...").
    next_heading = after_heading.find("\n# ")
    greeting_block = after_heading if next_heading == -1 else after_heading[:next_heading]
    greeting = greeting_block.strip()

    if not greeting:
        raise ValueError(f"Greeting is empty in {config.PROMPT_PATH}")

    return raw, greeting
