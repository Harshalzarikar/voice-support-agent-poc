# Voice Support Agent POC

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![LiveKit Agents](https://img.shields.io/badge/LiveKit-Agents-00c2d1)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![License](https://img.shields.io/badge/License-MIT-green)

A proof-of-concept voice support agent for an online store (DemoKart), built with
[LiveKit Agents](https://docs.livekit.io/agents/), retrieval-augmented generation (RAG)
over store documents, and a call-monitoring dashboard with per-turn latency metrics.

The agent answers phone-style calls in English on three topics: **order status**,
**store policies** and **product information**.

## Features

- **Voice pipeline** via LiveKit Inference: Deepgram STT, GPT-4.1 mini LLM, Cartesia TTS,
  LiveKit TurnDetector and Silero VAD.
- **Prompt-driven behaviour**: every instruction and the greeting live in
  [`prompt.md`](prompt.md) — no spoken text is hard-coded in Python.
- **Tools**:
  - `get_order_status` — calls a Supabase Edge Function to look up an order.
  - `search_knowledge_base` — RAG search over `docs/` (PDF, DOCX, XLSX, images, text)
    using local embeddings (`BAAI/bge-small-en-v1.5`) and in-memory Qdrant.
- **Per-turn latency metrics**:
  - LiveKit SDK metrics (`item.metrics`): e2e latency, LLM TTFT, TTS TTFB, STT delay,
    end-of-turn delay.
  - Own-code metrics: tool execution time per tool, plus an independent e2e latency.
- **Non-blocking telemetry**: session events are queued and written by a background
  worker so database writes never slow down the call.
- **Persistence**: Supabase Postgres (via PostgREST) when configured, otherwise local
  SQLite (`calls.db`).
- **Dashboard**: FastAPI + React call monitor with transcripts, latency bars, a
  LiveKit SDK / Our code metrics toggle and tool-call breakdown.

## Architecture

```
Caller
  | audio
  v
LiveKit Cloud — WebRTC room + Inference (STT -> LLM -> TTS)
  | session events
  v
Agent worker (agent.py)
  +- Assistant (prompt.md + tools)
  |    +- get_order_status ------> Order service (Supabase Edge Function)
  |    +- search_knowledge_base -> RAG index (docs -> chunks -> embeddings -> Qdrant)
  +- CallLogger -> queue -> background worker -> Store (Supabase Postgres or SQLite)
                                                     |
                                                     v
                              FastAPI /api/calls -> React dashboard (poll every 5 s)
```

## Repository layout

```
agent.py                 Agent entry point (session, Assistant, CallLogger)
prompt.md                System instructions + greeting (edit behaviour here)
requirements.txt         Python dependencies
Dockerfile               LiveKit Cloud agent image (pre-builds the RAG index)
livekit.toml             LiveKit project / agent configuration
.env.example             Required environment variables
app/
  assistant.py           Agent class with the two tools
  config.py              All settings (models, RAG, env vars)
  prompts.py             Loads instructions + greeting from prompt.md
  api.py                 FastAPI endpoints + serves the built UI
  tools/
    order_status.py      Order-status lookup tool
    knowledge.py         RAG search tool
  rag/
    documents.py         Document extraction (PDF/DOCX/XLSX/images/text + OCR)
    index.py             Chunking, embeddings, Qdrant index build/load
    search.py            Async search wrapper
  telemetry/
    call_logger.py       Session event listeners + background writer
    own_metrics.py       Tool stopwatch (measure_tool / pop_tool_calls)
    store.py             SQLite store
    supabase_store.py    Supabase store (same interface)
    schema.sql           SQLite schema
  logging_setup.py       Logging configuration
docs/                    Sample knowledge base (policies, FAQ, catalog)
scripts/
  build_index.py         Build/refresh the RAG index manually
  show_own_metrics.py    Print own-code metrics from the database
supabase/schema.sql      Supabase tables (calls, turns) + RLS
ui/                      React dashboard (Vite)
```

## Prerequisites

- Python 3.11+ (3.13 is used in the Docker image)
- Node.js 18+ (for the dashboard)
- A [LiveKit Cloud](https://cloud.livekit.io/) project with a LiveKit Inference plan
  (or your own provider keys)
- Optional: a Supabase project for the order-status Edge Function and call storage

## Setup

1. Create a virtual environment and install dependencies:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Configure environment variables:

   ```powershell
   Copy-Item .env.example .env
   # then fill in LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET,
   # SUPABASE_EDGE_URL, SUPABASE_PUBLISHABLE_KEY
   ```

   `SUPABASE_SECRET_KEY` is optional. When it is empty, calls are stored in the local
   SQLite file `calls.db`.

3. (Optional) Build the RAG index now. It is also rebuilt automatically when `docs/`
   changes on the next start:

   ```powershell
   python scripts/build_index.py
   ```

4. Run the agent in development mode:

   ```powershell
   python agent.py dev
   ```

5. Run the dashboard (API + UI):

   ```powershell
   cd ui
   npm install
   npm run build
   cd ..
   uvicorn app.api:app --port 8000
   ```

   Open <http://localhost:8000>. For UI development use `npm run dev` instead of
   `npm run build`; the FastAPI CORS config allows `http://localhost:5173`.

## Configuration

All settings are in [`app/config.py`](app/config.py):

| Setting | Default |
|---|---|
| STT model | `deepgram/nova-3:multi` |
| LLM | `openai/gpt-4.1-mini` |
| TTS model | `cartesia/sonic-3` |
| Turn detection | LiveKit TurnDetector, endpointing `min_delay` 0.5 s |
| VAD | Silero |
| Embedding model | `BAAI/bge-small-en-v1.5` (384-dim, local) |
| Chunk size / overlap | 600 / 100 characters |
| Top-K chunks per search | 3 |
| Order tool timeout | 5 s |

## Latency metrics

Each message (turn) is stored with:

- **LiveKit SDK metrics** — read from `item.metrics` on `conversation_item_added`:
  `e2e_latency`, `llm_ttft`, `tts_ttfb`, `stt_delay`, `eou_delay` (plus the raw
  dictionary in `metrics_json`).
- **Own-code metrics** — stored in `metrics_json.own`:
  - `tool_latency_ms` and per-tool `tools: [{name, ms}]` from
    `measure_tool()` in `app/telemetry/own_metrics.py`.
  - `e2e_latency` from the caller-stopped-speaking -> agent-started-speaking
    timestamps (`app/telemetry/call_logger.py`).

At call close, `finish_call` aggregates the SDK values into the `calls` row:
`avg_e2e_latency`, `max_e2e_latency`, `p95_e2e_latency`, `avg_llm_ttft`,
`avg_tts_ttfb`, `duration_sec`, `turn_count`.

The dashboard's **LiveKit SDK / Our code** toggle switches between the two sets.

## Order service contract

`get_order_status` calls the `SUPABASE_EDGE_URL` endpoint with the publishable key:

```
POST {SUPABASE_EDGE_URL}
apikey: {SUPABASE_PUBLISHABLE_KEY}
Content-Type: application/json

{ "order_id": "105" }

-> 200 { "status": "Shipped" }
```

Any non-2xx response, timeout (5 s) or missing status key is handled by the agent
as "unable to check order status right now" — the tool never raises.

## Storage

Run [`supabase/schema.sql`](supabase/schema.sql) in the Supabase SQL editor to create
the `calls` and `turns` tables (RLS is enabled, so only a secret key can access them
through the PostgREST API).

Without `SUPABASE_SECRET_KEY`, the same data is stored in SQLite using
`app/telemetry/schema.sql`.

## Deploying the agent to LiveKit Cloud

```powershell
lk agent deploy
```

The [`Dockerfile`](Dockerfile) installs OCR system libraries and pre-builds the RAG index
into the image. Secrets for the deployed agent (`SUPABASE_URL`, `SUPABASE_SECRET_KEY`,
`SUPABASE_EDGE_URL`, `SUPABASE_PUBLISHABLE_KEY`) are configured in LiveKit Cloud agent
settings, not in the repository.

## Known limitations

- Only tools wrapped with `measure_tool()` are timed.
- Own e2e latency is not computed for the greeting and is measured once per reply.
- Call-level summary columns are derived from SDK values; own-code aggregates are
  calculated in the browser.
- The tool stopwatch list is process-wide, so concurrent sessions in one worker
  could mix tool timings.
- The dashboard polls every 5 seconds (no WebSocket).

## License

[MIT](LICENSE)
