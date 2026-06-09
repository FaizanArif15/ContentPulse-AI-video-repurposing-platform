# AURORA PRISM

AURORA PRISM is a FastAPI + React + PostgreSQL MVP for podcast output discovery. It accepts media, transcripts, and context; recommends platform-specific podcast clips; supports review, rendering, and handoff exports.

## Quick Start

```bash
docker compose up --build
```

- Frontend: `http://localhost:6173`
- Backend health: `http://localhost:8100/api/health`
- Backend API docs: `http://localhost:8100/docs`

For full setup details, see [SETUP.md](SETUP.md).

## Main Commands

```bash
# Backend
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --host 0.0.0.0 --port 8100 --reload
uv run pytest

# Frontend
cd frontend
npm install
npm run dev -- --port 6173
npm test
npm run build
```

## Project Knowledge Map

- [Interactive project map](docs/project-map/index.html)
- [Machine-readable JSON map](docs/project-map/project-map.json)
- [Agent guide](AGENTS.md)

The interactive project map is a visual architecture/data-flow view of the repository. It supplements this README with searchable nodes, relationship highlighting, flow walkthroughs, and coding-agent context.

## Reference Docs

- [API reference](API_REFERENCE.md)
- [Database tables](DATABASE_TABLES.md)
- [Database ERD](DATABASE_ERD.html)
