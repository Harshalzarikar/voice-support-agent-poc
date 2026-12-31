"""Logging: INFO and above to the terminal and to agent.log (rotated, max 5 MB)."""
import logging
from logging.handlers import RotatingFileHandler

from app import config


def setup_logging() -> None:
    root = logging.getLogger()
    if root.handlers:  # already set up (e.g. during tests)
        return
    root.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    handlers = [
        logging.StreamHandler(),
        RotatingFileHandler(config.LOG_PATH, maxBytes=5_000_000, backupCount=2, encoding="utf-8"),
    ]
    for handler in handlers:
        handler.setFormatter(formatter)
        root.addHandler(handler)
    # These libraries log every HTTP request at INFO; keep our log readable.
    for noisy in ("httpx", "httpx2", "httpcore", "livekit.agents"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
