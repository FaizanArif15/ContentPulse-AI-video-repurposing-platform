<div align="center">

# AURORA PRISM

**Turn any podcast into a multi-platform content engine — in minutes.**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.8-3178C6?style=for-the-badge&logo=typescript&logoColor=white)](https://typescriptlang.org)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://postgresql.org)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://docker.com)

</div>

---

## What is Aurora Prism?

**Aurora Prism** is an AI-powered podcast content repurposing tool. Upload your podcast video, audio, or transcript — and an LLM pipeline automatically identifies the best clips for every major platform. Review, approve, render, and export a production-ready content package in a single workflow.

```
Upload Episode  ──►  AI Analysis  ──►  Review Clips  ──►  Render  ──►  Export ZIP
  (video/audio/        (LangGraph          (approve /         (FFmpeg       (clips +
   transcript)          multi-agent)        reject)           extract)      manifests)
```

---

## Key Features

| Feature | Description |
|---|---|
| **Multi-Platform Clips** | AI selects clips for TikTok, Instagram Reels, YouTube Shorts, LinkedIn & Highlights |
| **WhisperX Transcription** | Automatic audio transcription with word-level alignment and speaker diarization |
| **LangGraph Pipeline** | Parallel LLM agents — one per platform — run simultaneously for fast analysis |
| **Real-Time Progress** | Server-Sent Events stream live analysis updates to the browser |
| **FFmpeg Rendering** | Lossless clip extraction with configurable video/audio output modes |
| **ZIP Export** | Bundles rendered clips + Markdown, CSV, PDF, and DOCX manifests |
| **Langfuse Observability** | Optional tracing dashboard for every LLM call and pipeline run |
| **Azure & OpenAI Support** | Pluggable LLM backend — swap providers via a single `.env` variable |

---

## Quick Start

> **Requires:** Docker & Docker Compose

```bash
# 1. Clone the repo
git clone https://github.com/your-org/aurora-prism.git
cd aurora-prism

# 2. Configure environment
cp .env.example .env
# Edit .env — set AI_PROVIDER, API keys, and AUTH credentials

# 3. Launch everything
docker compose up --build
```

| Service | URL |
|---|---|
| Frontend | http://localhost:6173 |
| Backend API | http://localhost:8100/docs |
| PostgreSQL | localhost:55433 |

**With Langfuse observability dashboard:**
```bash
docker compose --profile langfuse up --build
# Langfuse: http://localhost:3005
```

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                        FRONTEND                             │
│   React 19 + TypeScript + Vite  ──  SSE progress stream    │
└────────────────────────┬────────────────────────────────────┘
                         │  /api  (Vite proxy)
┌────────────────────────▼────────────────────────────────────┐
│                        BACKEND                              │
│   FastAPI  ──  LangGraph pipeline  ──  WhisperX             │
│   FFmpeg rendering  ──  ZIP export  ──  Langfuse tracing    │
└────────────────────────┬────────────────────────────────────┘
                         │  asyncpg
┌────────────────────────▼────────────────────────────────────┐
│                      POSTGRESQL                             │
│   11 tables: users → episodes → clips → rendered_clips      │
└─────────────────────────────────────────────────────────────┘
```

### Backend (`backend/app/`)

| Layer | Path | Role |
|---|---|---|
| Entry | `main.py` | FastAPI app, CORS, lifespan startup |
| Routes | `api/routes.py` | Auth, episodes, assets, clips, rendering, exports |
| Analysis | `services/analysis_graph.py` | LangGraph multi-agent workflow |
| Transcription | `services/whisperx_transcription.py` | WhisperX + speaker diarization |
| Rendering | `services/rendering.py` | FFmpeg clip extraction |
| Exports | `services/exports.py` | ZIP bundle generation |
| LLM | `services/llm.py` | Provider abstraction (Azure / OpenAI) |

### Frontend (`frontend/src/`)

- **`App.tsx`** — single-component app: auth, upload, SSE progress, clip board, render controls, export
- **`lib/api.ts`** — typed fetch wrappers for every endpoint
- **`types.ts`** — TypeScript interfaces mirroring backend schemas

---

## Local Development

### Backend

```bash
# Start only the database
docker compose up -d postgres

cd backend
uv sync                          # install into .venv
source .venv/bin/activate
alembic upgrade head             # run migrations
uvicorn app.main:app --host 0.0.0.0 --port 8101 --reload
```

### Frontend

```bash
cd frontend
npm install
VITE_PROXY_TARGET=http://localhost:8101 npm run dev -- --port 6173
```

### Seed Demo Data

```bash
cd backend
python scripts/seed_demo.py      # seeds a Dr. Seth demo episode
```

---

## Configuration

Copy `.env.example` → `.env` and fill in the required variables:

| Variable | Purpose |
|---|---|
| `AI_PROVIDER` | `openai` or `azure_openai` |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | Required for OpenAI provider |
| `AZURE_OPENAI_*` | Endpoint, key, and deployment names for Azure |
| `AUTH_USERNAME` / `AUTH_PASSWORD` | Bootstrap admin credentials |
| `AUTH_SESSION_SECRET` | JWT signing secret |
| `WHISPERX_*` | Model, device, compute type, language |
| `HUGGINGFACE_TOKEN` | Required when `WHISPERX_DIARIZE=true` |
| `LANGFUSE_*` | Public key, secret key, host (optional) |
| `STORAGE_ROOT` | Upload directory (default: `./storage`) |

---

## Testing

```bash
# Backend — all tests
cd backend && uv run pytest

# Backend — single file
uv run pytest tests/test_auth.py

# Backend — inside running container
docker compose exec backend pytest

# Frontend
cd frontend && npm test
```

### Lint & Type-check

```bash
# Backend (Ruff, line length 100)
uv run ruff check . && uv run ruff format .

# Frontend (TypeScript)
cd frontend && npm run build
```

---

## Database Migrations

```bash
cd backend
alembic revision --autogenerate -m "your description"   # generate
alembic upgrade head                                     # apply
alembic downgrade -1                                     # roll back one
```

---

## Reference Docs

| Document | Description |
|---|---|
| [SETUP.md](SETUP.md) | Full environment setup guide |
| [API_REFERENCE.md](API_REFERENCE.md) | All REST endpoints documented |
| [DATABASE_TABLES.md](DATABASE_TABLES.md) | Table schemas & relationships |
| [DATABASE_ERD.html](DATABASE_ERD.html) | Interactive entity-relationship diagram |
| [AGENTS.md](AGENTS.md) | AI agent & LangGraph workflow guide |
| [docs/project-map/](docs/project-map/index.html) | Interactive visual architecture map |

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2.0 (async), Alembic, Pydantic v2 |
| **AI / ML** | LangGraph, LangChain, OpenAI / Azure OpenAI, WhisperX, PyTorch |
| **Media** | FFmpeg, WhisperX word alignment, pyannote speaker diarization |
| **Frontend** | React 19, TypeScript 5.8, Vite 5, Lucide Icons |
| **Database** | PostgreSQL 15, asyncpg |
| **Observability** | Langfuse, Loguru |
| **Infrastructure** | Docker Compose, uv (Python package manager) |

---

<div align="center">

Built with FastAPI · LangGraph · WhisperX · React · FFmpeg

</div>
