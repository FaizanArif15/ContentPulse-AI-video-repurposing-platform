# AGENTS.md

## Project Overview

AURORA PRISM is a full-stack podcast output discovery MVP. It uses a FastAPI backend, React/Vite frontend, PostgreSQL storage, WhisperX transcription, LangGraph/LLM-driven clip analysis, FFmpeg rendering, and export-pack generation.

Use [docs/project-map/project-map.json](docs/project-map/project-map.json) as the machine-readable architecture map and [docs/project-map/index.html](docs/project-map/index.html) as the visual version.

## Tech Stack

- Backend: Python 3.12, FastAPI, SQLAlchemy async ORM, Alembic, Pydantic, uv.
- Frontend: React 19, TypeScript, Vite, Vitest, lucide-react.
- Data/runtime: PostgreSQL, Docker Compose.
- AI/media: OpenAI/Azure OpenAI/Ollama, LangGraph, WhisperX, optional pyannote diarization, FFmpeg.
- Observability: optional Langfuse.

## Repository Map

- `backend/app/main.py` - FastAPI app setup, middleware, startup/shutdown.
- `backend/app/api/routes.py` - API endpoints under `/api`.
- `backend/app/core/config.py` - environment-backed settings.
- `backend/app/models/entities.py` - SQLAlchemy models.
- `backend/app/db/session.py` - async database engine/session dependency.
- `backend/app/schemas/api.py` - Pydantic API contracts.
- `backend/app/services/` - auth, assets, transcripts, transcription, analysis, LLM, rendering, exports, observability, keywords.
- `backend/alembic/` - migrations.
- `frontend/src/App.tsx` - main workflow state/controller.
- `frontend/src/lib/api.ts` - frontend API client.
- `frontend/src/types.ts` - TypeScript API/domain types.
- `frontend/src/components/` - workspace, dashboard, dropdown UI.
- `frontend/src/lib/workspaceConfig.ts` - output section defaults and UI helpers.
- `docker-compose.yml` - local Postgres/backend/frontend/Langfuse stack.

## Commands

- Install: `cd backend && uv sync; cd ../frontend && npm install`
- Full local stack: `docker compose up --build`
- Backend local: `cd backend && uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port 8100 --reload`
- Frontend local: `cd frontend && npm run dev -- --port 6173`
- Backend tests: `cd backend && uv run pytest`
- Frontend tests: `cd frontend && npm test`
- Frontend build/type check: `cd frontend && npm run build`

No configured frontend lint or formatter command was detected. Backend has Ruff config in `backend/pyproject.toml`, but no repo script was detected.

## Conventions

- Keep API behavior in `backend/app/api/routes.py` and schemas in `backend/app/schemas/api.py` aligned with `frontend/src/lib/api.ts` and `frontend/src/types.ts`.
- Keep database model changes paired with Alembic migrations and database docs.
- `AI_PROVIDER` in `.env` is authoritative for backend analysis provider selection.
- WhisperX is the active transcription path. Audio/video uploads can start background transcription and SSE progress.
- Use owner-scoped helpers and checks for user-owned episode/clip/render/export resources.
- Prefer focused service changes over broad rewrites.

## Security And Environment

- Never commit real `.env` secrets, provider API keys, HuggingFace tokens, Langfuse secrets, or private transcript/media data.
- Update `.env.example` when adding or changing settings.
- Change `AUTH_PASSWORD` and `AUTH_SESSION_SECRET` in shared environments.
- Be careful with `LANGFUSE_CAPTURE_LLM_IO`; raw prompts/transcripts may be sensitive.
- FFmpeg commands should remain argument lists, not shell strings.

## Testing Guidance

- Backend API/auth/ownership/model/service changes: run focused backend tests, then `cd backend && uv run pytest`.
- Frontend workflow/API contract changes: run `cd frontend && npm test` and usually `npm run build`.
- Database changes: verify migrations against a disposable database.
- Media/WhisperX changes may require local FFmpeg/model dependencies and can be slower than unit tests.

## Project Map Usage

- Start with [docs/project-map/project-map.json](docs/project-map/project-map.json) for architecture, flows, node responsibilities, risks, and common tasks.
- Use [docs/project-map/index.html](docs/project-map/index.html) for visual exploration, search, hover relationships, and flow highlighting.
- After structural or architecture changes, update `project-map.json` first and mirror the same information in `project-map.yaml`.
- Keep stable node IDs when possible.
- Mark uncertain claims as `unknown` or `needs verification`.

Do not invent architecture details. Verify against source files before changing code or updating the map.
