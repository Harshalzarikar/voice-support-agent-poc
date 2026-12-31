# Container image for the LiveKit Cloud agent (generated from the LiveKit pip template,
# with two additions: OCR system libraries and building the RAG index at image build time).
# syntax=docker/dockerfile:1

ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim AS base

# Keeps Python from buffering stdout and stderr.
ENV PYTHONUNBUFFERED=1
# Disable pip version check to speed up builds.
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

# OCR (RapidOCR) uses OpenCV, which needs these system libraries on slim Debian.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
  && rm -rf /var/lib/apt/lists/*

# --- Build stage ---
FROM base AS build

# Build tools for Python packages with native extensions.
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    python3-dev \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies first so this layer is cached when only code changes.
COPY requirements.txt ./
RUN python -m venv .venv
ENV PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download any ML models the agents framework needs.
RUN python -m livekit.agents download-files

# Copy the application (see .dockerignore for what is skipped).
COPY . .

# Build the policy search index inside the image:
# downloads the embedding model into .fastembed_cache and writes index/.
# Both folders are then copied into the production image below.
RUN python scripts/build_index.py

# --- Production stage ---
FROM base

ARG UID=10001
RUN adduser \
    --disabled-password \
    --gecos "" \
    --home "/app" \
    --shell "/sbin/nologin" \
    --uid "${UID}" \
    appuser

WORKDIR /app

COPY --from=build --chown=appuser:appuser /app /app

ENV PATH="/app/.venv/bin:$PATH"
USER appuser

# "start" makes the worker connect to LiveKit Cloud and wait for calls.
CMD ["python", "agent.py", "start"]
