"""Voice support agent entry point.

Run locally (dev mode):   python agent.py dev
Run locally (prod mode):  python agent.py start
Deploy to LiveKit Cloud:  lk agent deploy

This file only wires things together. The code lives in app/:
  app/assistant.py      the Agent: system prompt + tools
  app/prompts.py        reads prompt.md (instructions + greeting)
  app/tools/            get_order_status and search_knowledge_base
  app/rag/              documents -> chunks -> vectors -> search
  app/telemetry/        saves transcripts + latency to the database
  app/config.py         all settings in one place
"""
import asyncio
import logging

from livekit import agents
from livekit.agents import AgentSession, TurnHandlingOptions, inference

from app import config
from app.assistant import Assistant
from app.logging_setup import setup_logging
from app.prompts import load_prompt
from app.rag.index import get_index
from app.telemetry.call_logger import CallLogger
from app.telemetry.store import get_store
from app.tools.order_status import close_client, get_client

setup_logging()
logger = logging.getLogger("agent")

server = agents.AgentServer()


@server.rtc_session(agent_name="my-agent")
async def my_agent(ctx: agents.JobContext):
    logger.info("Session started | room=%s", ctx.room.name)

    # The store is Supabase when SUPABASE_SECRET_KEY is set, otherwise local SQLite.
    # Creating it can touch disk/network, so run it in a thread and keep the audio loop free.
    store = await asyncio.to_thread(get_store)
    get_client()  # create the shared HTTP client before the first tool call
    ctx.add_shutdown_callback(close_client)

    # Voice pipeline: speech-to-text -> LLM -> text-to-speech.
    # All three models are called through LiveKit Inference (no extra API keys).
    session = AgentSession(
        stt=config.STT_MODEL,   # hears other languages too, so the agent can refuse them
        llm=config.LLM_MODEL,
        tts=config.TTS_MODEL,
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),   # text-aware: knows when a sentence is finished
            endpointing={"min_delay": 0.5},            # wait 0.5 s of silence before ending a turn
        ),
        vad=inference.VAD(model="silero"),             # detects speech vs silence
    )

    # Save transcripts + per-turn latency for every call, and flush on shutdown.
    call_logger = CallLogger(session, room_name=ctx.room.name, store=store)
    ctx.add_shutdown_callback(call_logger.finish)

    await session.start(room=ctx.room, agent=Assistant())

    # The greeting comes from prompt.md too - no spoken words are hard-coded here.
    _instructions, greeting = load_prompt()
    await session.say(greeting)


# Load the prompt and the policy index before the first caller arrives,
# so the first answer is not slower than the rest.
load_prompt()
get_index()
logger.info("Prompt and policy index loaded")


if __name__ == "__main__":
    agents.cli.run_app(server)
