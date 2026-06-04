# AURORA PRISM

AURORA PRISM is a FastAPI + React + PostgreSQL MVP for podcast output discovery. It accepts video, audio, transcript, and guest/context data; recommends section-specific TikTok, Reels, YouTube Shorts, LinkedIn, and highlight outputs; supports approval; renders drafts; and exports editor/social handoff packs.

For complete setup and startup instructions, see [SETUP.md](SETUP.md).
For backend endpoint contracts, see [API_REFERENCE.md](API_REFERENCE.md).
For PostgreSQL table details, see [DATABASE_TABLES.md](DATABASE_TABLES.md).

## Run With Docker

```bash
docker compose up --build
```

Frontend: `http://localhost:6173`  
Backend health: `http://localhost:8100/api/health`  
Backend API docs: `http://localhost:8100/docs`  
Langfuse status: `http://localhost:8100/api/observability/langfuse`  
Local Langfuse dashboard: `http://localhost:3005`

Backend logs are written to Docker output and to `storage/logs/backend.log` by default:

```bash
docker compose logs -f backend
```

To start local Langfuse too:

```bash
docker compose --profile langfuse up --build
```

Seed the provided Dr. Seth demo after the backend is running:

```bash
docker compose exec backend python scripts/seed_demo.py
```

## Backend

- FastAPI API under `/api`
- SQLAlchemy 2.0 async ORM
- Alembic migrations
- PostgreSQL storage with 10 application tables documented in [DATABASE_TABLES.md](DATABASE_TABLES.md)
- FFmpeg rendering inside the backend container
- `uv` is used for Python dependency management from `backend/pyproject.toml`
- LangGraph + Azure OpenAI specialist analysis for TikTok, Reels, YouTube Shorts, LinkedIn, and Highlights
- Azure OpenAI is the default AI provider, with standard OpenAI available as the second option
- **WhisperX** local transcription (`TRANSCRIPTION_PROVIDER=whisperx`) produces sentence-level segments with speaker labels and word-level timestamps; falls back to OpenAI/Azure Whisper API when WhisperX is not configured
- Audio uploads (`asset_type=audio`) automatically trigger WhisperX transcription in the background with real-time SSE progress
- Optional Langfuse observability for analysis, render, and export traces

Local backend with `uv`:

```bash
docker compose up -d postgres
cd backend
uv sync
source .venv/bin/activate
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8100 --reload
```

Or without activating:

```bash
docker compose up -d postgres
cd backend
uv run alembic upgrade head
uv run uvicorn app.main:app --host 0.0.0.0 --port 8100 --reload
uv run pytest
```

The backend loads the project `.env` from either the repo root or `backend/`. For local runs, use `DATABASE_URL=postgresql+asyncpg://aurora:aurora@localhost:55433/aurora_prism`. If the Docker backend is already running, port `8100` is busy; stop that service with `docker compose stop backend` or run local Uvicorn on another port, such as `8101`.

The app supports database-backed sign up and login. If the `users` table is empty, the configured local admin credentials can bootstrap the first user; change `AUTH_PASSWORD` and `AUTH_SESSION_SECRET` in `.env` for any shared environment. Episode history is scoped per user, so each signed-in user only sees and operates on episodes they created. The account settings dialog lets users update display name, username, and password. The workspace sidebar can be collapsed to a compact new-episode rail, and episode titles can be edited manually or generated from episode context; untitled episodes are also auto-titled after analysis.

## AI Provider Settings

Azure OpenAI is the default provider. Set `AI_PROVIDER=azure_openai` for the normal Azure path, or set `AI_PROVIDER=openai` locally when you only have a standard OpenAI API key. If Azure chat settings are incomplete but `OPENAI_API_KEY` is configured, the backend can resolve analysis and auto-title calls to OpenAI instead of failing on a missing Azure chat deployment.

For Azure OpenAI, use:

```bash
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_API_KEY=
AZURE_OPENAI_API_VERSION=2025-03-01-preview
AZURE_OPENAI_CHAT_DEPLOYMENT=
AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT=
```

The backend also supports the existing aliases `AZURE_API_BASE`, `AZURE_API_KEY`, `AZURE_API_VERSION`, and `AZURE_DEPLOYMENT`.

For standard OpenAI, use:

```bash
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini
OPENAI_TRANSCRIPTION_MODEL=whisper-1
```

Transcription provider is set with `TRANSCRIPTION_PROVIDER`:

- `whisperx` (recommended) — local WhisperX engine; produces sentence-level segments with optional speaker labels (`WHISPERX_DIARIZE=true` + `HUGGINGFACE_TOKEN`) and word-level timestamps. Default language is English (`WHISPERX_LANGUAGE=en`). Requires `uv add whisperx` in the backend.
- `whisper_api` (default) — calls OpenAI Whisper API when `OPENAI_API_KEY` is set, or Azure transcription when `AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT` is configured. If neither is set, audio is saved and transcription is skipped.

When an audio asset is uploaded (`asset_type=audio`), transcription starts automatically in the background and streams progress via the `GET /episodes/{id}/analysis-events` SSE endpoint using `transcription.*` event types.

Analysis uses provider-backed section-specialist LLM agents. Each enabled section receives the transcript, context, supporting documents, and section settings, then selects clips directly from that material. Provider errors or unusable LLM output fail the analysis and surface through the API/event stream.

YouTube keyword suggestions use `YOUTUBE_API_KEY` when configured. If the key is blank, the backend returns deterministic mock suggestions so the UI can be reviewed before live API access is added. Optional settings are `YOUTUBE_REGION_CODE`, `YOUTUBE_RELEVANCE_LANGUAGE`, `YOUTUBE_SEARCH_DAYS`, and `YOUTUBE_REQUEST_TIMEOUT_SECONDS`.

Langfuse traces for analysis include generation records named `llm_section_analysis`. When `LANGFUSE_CAPTURE_LLM_IO=true`, the trace input contains the exact system/user chat messages and prompt payload, and the output contains the raw assistant JSON, token usage, retry metadata, model, provider, and prompt version. Set `LANGFUSE_CAPTURE_LLM_IO=false` in sensitive environments to store hashes, lengths, and summaries instead of raw transcript/prompt text.

## Frontend

```bash
cd frontend
npm install
npm run dev -- --port 6173
VITE_PROXY_TARGET=http://localhost:8101 npm run dev -- --port 6173
```

Open the app at `http://localhost:6173`. This is the configured Vite port for local and Docker runs.

The UI includes login/logout, episode intake, context setup, media/transcript uploads, output section controls, grouped output results, detail review, approval actions, render controls, and export generation.

## Output Modes

- Shorts: default 30-90 seconds for TikTok, YouTube Shorts, Instagram/Reels, and LinkedIn short posts.
- Highlights: default 3-6 minutes for deeper expert insight or story-based excerpts.
- Optional instructions can guide topic/style direction; each section has its own duration and output count controls.

## Demo Assets

The Docker compose file mounts `Podcast Automation Assets/` into the backend container as `/app/demo-assets`. The seed script uses the Dr. Seth transcript, video, audio, questionnaire, and content brief from that folder.
