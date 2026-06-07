# AURORA PRISM

AURORA PRISM is a FastAPI + React + PostgreSQL MVP for podcast output discovery. It accepts video, audio, transcript, and guest/context data; recommends section-specific TikTok, Reels, YouTube Shorts, LinkedIn, and highlight outputs; supports approval; renders drafts; and exports editor/social handoff packs.

For complete setup and startup instructions, see [SETUP.md](SETUP.md).
For backend endpoint contracts, see [API_REFERENCE.md](API_REFERENCE.md).
For PostgreSQL table details, see [DATABASE_TABLES.md](DATABASE_TABLES.md).
For a visual schema diagram, see [DATABASE_ERD.html](DATABASE_ERD.html).

## Local Development Prerequisites

Before running the backend or frontend locally (without Docker), install the following tools.

### Python 3.12 + uv

The backend requires **Python 3.12** exactly (`>=3.12,<3.13`). `uv` manages the virtualenv and dependencies.

**macOS / Linux:**
```bash
# Install uv (installs Python automatically if needed)
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env   # or restart your shell

# uv will download and pin Python 3.12 automatically on first `uv sync`
```

**Windows (PowerShell):**
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### Node.js 18+ and npm

The frontend requires Node.js 18 or later.

**macOS (Homebrew):**
```bash
brew install node
```

**Linux:**
```bash
# Using NodeSource (replace 20 with your preferred LTS version)
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt-get install -y nodejs
```

**Windows:** Download the LTS installer from https://nodejs.org

Verify:
```bash
node --version   # should be v18+
npm --version
```

### FFmpeg

FFmpeg is required for clip rendering and silence detection.

**macOS:**
```bash
brew install ffmpeg
```

**Linux (Debian/Ubuntu):**
```bash
sudo apt-get update && sudo apt-get install -y ffmpeg
```

**Windows:** Download a build from https://ffmpeg.org/download.html and add the `bin/` folder to your `PATH`.

Verify:
```bash
ffmpeg -version
```

### PostgreSQL (via Docker — easiest option)

The local workflow keeps Postgres in Docker so you don't need a native install:

```bash
docker compose up -d postgres
# Postgres is now available at localhost:55433
```

If you prefer a native Postgres 15+ install, create a database and user matching the `DATABASE_URL` in your `.env`.

---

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
- PostgreSQL storage with 11 application tables documented in [DATABASE_TABLES.md](DATABASE_TABLES.md)
- FFmpeg rendering inside the backend container
- `uv` is used for Python dependency management from `backend/pyproject.toml`
- LangGraph specialist analysis for TikTok, Reels, YouTube Shorts, LinkedIn, and Highlights
- **`.env`-driven provider**: `AI_PROVIDER` in `.env` is the authoritative source — backend ignores the frontend's provider hint. Priority: if `AI_PROVIDER` is set and that provider is configured, use it; else OpenAI if `OPENAI_API_KEY` is present; else Azure OpenAI if endpoint + key + deployment are set
- **WhisperX** is the only audio transcription engine — audio uploads write dedicated `whisperx_segments` and `transcript_words` rows; text transcript uploads write `transcript_segments`
- Audio uploads (`asset_type=audio`) automatically trigger WhisperX transcription in the background with real-time SSE progress
- FFmpeg silence detection refines generated clip boundaries before render; status is tracked on each episode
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

Set `AI_PROVIDER=azure_openai` or `AI_PROVIDER=openai` in `.env`. The backend always resolves the provider from `.env` — the frontend UI selector is informational only. If `AI_PROVIDER` is omitted, the backend auto-selects: OpenAI if `OPENAI_API_KEY` is set, otherwise Azure OpenAI.

For Azure OpenAI, use:

```bash
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_API_KEY=
AZURE_OPENAI_API_VERSION=2025-03-01-preview
AZURE_OPENAI_CHAT_DEPLOYMENT=
```

The backend also supports the existing aliases `AZURE_API_BASE`, `AZURE_API_KEY`, `AZURE_API_VERSION`, and `AZURE_DEPLOYMENT`.

**Audio transcription** uses WhisperX exclusively — the cloud Whisper API is no longer used. Configure it with:

```bash
WHISPERX_MODEL=base          # tiny | base | small | medium | large-v2
WHISPERX_DEVICE=cpu          # cpu | cuda
WHISPERX_LANGUAGE=en
WHISPERX_DIARIZE=false       # true requires HUGGINGFACE_TOKEN
WHISPERX_DIARIZE_MODEL=pyannote/speaker-diarization-3.1
HUGGINGFACE_TOKEN=           # required when WHISPERX_DIARIZE=true
```

Speaker diarization assigns `SPEAKER_00`, `SPEAKER_01`, etc. labels stored in `whisperx_segments.speaker`. Before first use, accept the license for each gated model:

- https://huggingface.co/pyannote/speaker-diarization-3.1
- https://huggingface.co/pyannote/segmentation-3.0
- https://huggingface.co/pyannote/speaker-diarization-community-1

Generate a HuggingFace access token at https://huggingface.co/settings/tokens and set it as `HUGGINGFACE_TOKEN` in `.env`. All WhisperX models (transcription, alignment, diarization) are cached in memory after the first load.

WhisperX is declared in `backend/pyproject.toml`; run `uv sync` after pulling dependency changes. When an audio asset is uploaded (`asset_type=audio`), WhisperX transcription starts automatically in the background. Progress and errors are streamed via `GET /episodes/{id}/analysis-events` using `transcription.*` SSE event types. WhisperX audio output is stored in `whisperx_segments`; pasted or uploaded text transcripts are stored in `transcript_segments`.

Analysis uses provider-backed section-specialist LLM agents. Each enabled section receives the transcript, context, supporting documents, and section settings, then selects clips directly from that material. Provider errors or unusable LLM output fail the analysis and surface through the API/event stream.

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
