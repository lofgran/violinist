"""
app.py — FastAPI entry point for Violinist.

What it does:
    - On start: creates ``~/Violinist/`` and the database (``db.init_db``).
    - Serves the JSON API under ``/api/...`` (routes in ``backend/api/``).
    - Serves the built frontend (``frontend/dist``) at ``/``, so normal use
      is just one address: http://localhost:8000

How to run (from the repo root):
    scripts/run.sh          normal use (builds frontend if needed)
    scripts/run.sh dev      live editing (Vite dev server + auto-reload)
    uv run uvicorn backend.app:app --port 8000     server only

Key dependencies: fastapi, uvicorn, python-multipart (uploads), homr (PDF/photo
import, run in a worker process); see pyproject.toml.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from backend import __version__
from backend.api import imports, lesson_notes, profiles, songs, system, tags
from backend.db import db
from backend.omr import jobs

# Repo root = the folder above backend/.
REPO_ROOT = Path(__file__).resolve().parent.parent

# Where `npm run build` puts the finished frontend.
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Run once when the server starts (before the first request).

    Side effects: creates the data folder + database, adds default profile;
    marks PDF/photo imports that were mid-read when the app closed as stopped.
    """
    db.init_db()
    jobs.recover_jobs()
    yield


app = FastAPI(title="Violinist", version=__version__, lifespan=lifespan)

# API routes. Add new routers here as features arrive (songs, recordings, ...).
app.include_router(system.router)
app.include_router(profiles.router)
app.include_router(songs.router)  # Library: songs, import/export, archive (Phase 1)
app.include_router(tags.router)  # tags for grouping/filtering (Phase 1)
app.include_router(lesson_notes.router)  # lesson notes on the Song screen (Phase 1)
app.include_router(imports.router)  # PDF / photo import with homr (Phase 2a)


# Frontend. Must be added AFTER the API routes: a mount at "/" catches
# every path, so anything registered later would be hidden behind it.
if FRONTEND_DIST.is_dir():
    # html=True serves index.html for "/". The app uses hash routes
    # (#/library, #/settings ...), so the server only ever needs "/".
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
else:

    @app.get("/", response_class=HTMLResponse)
    def frontend_missing() -> str:
        """Shown when the frontend has not been built yet."""
        return (
            "<h1>Violinist server is running</h1>"
            "<p>The frontend is not built yet. Run <code>scripts/run.sh</code> "
            "(builds it), or <code>scripts/run.sh dev</code> and open "
            "<a href='http://localhost:5173'>localhost:5173</a>.</p>"
        )
