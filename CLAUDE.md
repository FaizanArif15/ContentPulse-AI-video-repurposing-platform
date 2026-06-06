# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**AURORA PRISM** — a podcast content repurposing tool. Users upload podcast video/audio/transcripts, an LLM pipeline selects clips for multiple platforms (TikTok, Instagram Reels, YouTube Shorts, LinkedIn, Highlights), and FFmpeg renders the approved clips. A ZIP export bundles the finished package.

## Development Commands

### Docker (recommended — all services in one command)

```bash
docker compose up --build
# Frontend: http://localhost:6173
# Backend API docs: http://localhost:8100/docs
# Postgres: localhost:55433

# With Langfuse observability dashboard:
docker compose --profile langfuse up --build
# Langfuse: http://localhost:3005
```

### Local Backend (Postgres still via Docker)

```bash
docker compose up -d postgres

cd backend
uv sync                                        # install deps into .venv
source .venv/bin/activate
alembic upgrade head                           # run migrations
uvicorn app.main:app --host 0.0.0.0 --port 8101 --reload
```

### Local Frontend

```bash
cd frontend
npm install
npm run dev -- --port 6173
# Point to a different backend:
VITE_PROXY_TARGET=http://localhost:8101 npm run dev -- --port 6173
```

### Tests

```bash
# Backend (from backend/ dir or via Docker)
uv run pytest                        # all tests
uv run pytest tests/test_auth.py     # single test file
docker compose exec backend pytest   # inside running container

# Frontend
cd frontend && npm test
```

### Lint / Type-check

```bash
# Backend — Ruff (line length 100)
uv run ruff check .
uv run ruff format .

# Frontend — TypeScript (errors surface during build)
npm run build
```

### Database Migrations

```bash
cd backend
alembic revision --autogenerate -m "description"   # generate migration
alembic upgrade head                                # apply
alembic downgrade -1                               # roll back one
```

### Seed Demo Data

```bash
cd backend
python scripts/seed_demo.py   # seeds a Dr. Seth demo episode
```

## Architecture

### Backend (`backend/app/`)

| Layer | Path | Role |
|---|---|---|
| Entry | `main.py` | FastAPI app, CORS, lifespan startup (DB init, bootstrap admin) |
| Routes | `api/routes.py` | Auth, episodes, assets, transcripts, SSE events, analysis, clips, rendering, and exports |
| Services | `services/` | Business logic — one file per concern |
| Models | `models/entities.py` | 11 SQLAlchemy 2.0 ORM tables |
| Schemas | `schemas/api.py` | Pydantic v2 request/response models |
| DB | `db/session.py` | `AsyncSession` dependency injected into routes |
| Config | `core/config.py` | Pydantic `Settings` from env vars |

**Key service files:**

- `analysis.py` — orchestrates the full analysis pipeline (calls `analysis_graph.py`)
- `analysis_graph.py` — LangGraph workflow; one agent node per enabled platform section
- `analysis_events.py` — Server-Sent Events stream for real-time analysis progress
- `audio_transcription.py` / `whisperx_transcription.py` — WhisperX audio transcription, word alignment, and speaker diarization; models are cached in memory (transcription, alignment, diarization each cached separately by config key)
- `media_analysis.py` — FFmpeg silence detection and clip boundary refinement
- `llm.py` — LLM provider abstraction; provider is resolved from `.env` via `ai_clients.py` — never from the frontend request
- `rendering.py` — FFmpeg subprocess calls for clip extraction
- `exports.py` — ZIP bundle generation (clips, transcripts, metadata, PDF/DOCX manifests)
- `observability.py` — Langfuse span wrappers

### Frontend (`frontend/src/`)

- **`App.tsx`** (~1900 lines) — single monolithic React component. Manages auth state (localStorage), episode list, clip board, upload flow, SSE-based analysis progress, render controls, and export trigger.
- **`lib/api.ts`** — typed fetch wrappers for every backend endpoint.
- **`types.ts`** — TypeScript interfaces mirroring backend Pydantic schemas.
- Vite proxy: all `/api` requests → backend (port 8100 in Docker, `VITE_PROXY_TARGET` locally).

### Database (11 tables)

`users` → `episodes` (owner FK) → `episode_contexts`, `assets`, `transcript_segments`, `whisperx_segments`, `clip_candidates`, `export_packs`; `whisperx_segments` → `transcript_words`; `clip_candidates` → `clip_metadata`, `rendered_clips`.

All tables have `created_at` / `updated_at`. User ownership is enforced at the `episodes` level; downstream queries filter through episode ownership. Text transcript uploads populate `transcript_segments`; background WhisperX audio transcription populates `whisperx_segments` and `transcript_words`.

### Analysis Pipeline Flow

1. User configures sections and calls `POST /api/episodes/{id}/analyze`
2. LangGraph workflow runs one LLM agent per enabled section in parallel
3. Each agent receives transcript segments + episode context + uploaded documents
4. Agents emit `ClipCandidate` rows with `start_seconds`/`end_seconds` and reasoning; `ClipMetadata` rows with titles/captions/hashtags
5. Progress streamed via SSE at `GET /api/episodes/{id}/analysis-events`

### Rendering & Export Flow

1. User approves clips, selects render type (video/audio), calls `POST /api/clips/{id}/render`
2. Backend runs FFmpeg to extract the segment from the source asset; stores `RenderedClip`
3. `POST /api/episodes/{id}/export` generates a ZIP with all approved clips, Markdown/CSV/PDF manifests

## Configuration (`.env`)

Copy `.env.example` to `.env`. Key variables:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async Postgres URL (`postgresql+asyncpg://...`) |
| `AI_PROVIDER` | Authoritative provider (`azure_openai` or `openai`). Backend always reads from `.env` — frontend hint is ignored. Priority: (1) `AI_PROVIDER` if set and configured, (2) OpenAI if `OPENAI_API_KEY` present, (3) Azure OpenAI if fully configured, (4) default `azure_openai` |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | Required when `AI_PROVIDER=openai` or as auto-select fallback |
| `AZURE_OPENAI_*` | Azure endpoint, key, deployment names |
| `WHISPERX_*` | WhisperX model, device, compute type, language, and diarization settings |
| `WHISPERX_DIARIZE_MODEL` | pyannote diarization model (default `pyannote/speaker-diarization-3.1`) |
| `HUGGINGFACE_TOKEN` | Required when `WHISPERX_DIARIZE=true`; accept gated model licenses first |
| `AUTH_USERNAME` / `AUTH_PASSWORD` | Bootstrap admin credentials |
| `AUTH_SESSION_SECRET` | JWT signing key |
| `LANGFUSE_*` | Observability — public/secret key + host |
| `STORAGE_ROOT` | File upload directory (default `./storage`) |

## Ports

| Service | Docker | Local dev |
|---|---|---|
| Frontend (Vite) | 6173 | 6173 |
| Backend (Uvicorn) | 8100 | 8101 |
| PostgreSQL | 55433 | 55433 |
| Langfuse | 3005 | — |

## Testing Notes

- Backend uses `pytest-asyncio` with `asyncio_mode = auto` — all async tests work without decoration.
- Test files live in `backend/tests/`; covers auth, LLM service, transcript parsing, rendering, observability, and analysis flows.
- `tests/test_diarization.py` — 10 offline unit tests for speaker diarization: `_build_output()` speaker storage, `_run_whisperx()` diarization branching, and a regression test confirming `whisperx.diarize` submodule is used (not top-level attribute).
- `tests/test_azure_json_file_support.py` — two live integration tests that verify Azure and PDF file acceptance for the Responses API. Skipped automatically if Azure is not configured.
- Frontend test runner is Vitest with jsdom (`frontend/src/test/setup.ts`).
