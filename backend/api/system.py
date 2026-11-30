"""
api/system.py — app health, status, and backup endpoints.

Routes:
    GET  /api/health  -> {"ok": true}. Frontend pings this to show "server OK".
    GET  /api/status  -> data folder, database, schema version, profile,
                         last backup. Shown in the Settings status pill.
    POST /api/backup  -> makes a backup zip now, returns its info.

How it fits the app:
    Included by ``backend/app.py``. Uses ``storage`` (paths, backup) and
    ``db`` (schema version, default profile).

Endpoints are plain ``def`` (not ``async def``): FastAPI runs them in a
worker thread, which is right for blocking work like SQLite and zipping.
"""

from __future__ import annotations

from fastapi import APIRouter

from backend import __version__, storage
from backend.db import db

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health() -> dict:
    """Return ``{"ok": True}`` if the server is running. No side effects."""
    return {"ok": True}


@router.get("/status")
def status() -> dict:
    """Return facts about this install for the Settings status pill.

    Returns:
        dict with keys:
            app_version     (str)  e.g. "0.1.0"
            data_dir        (str)  full path of the data folder
            db_path         (str)  full path of violinist.db
            schema_version  (int)  database schema version
            profile         (dict) default profile {id, name, initials, created_at}
            last_backup     (dict|None) {path, created_at, size_bytes} or None
    """
    with db.open_db() as conn:
        version = db.schema_version(conn)
        profile = db.default_profile(conn)
    last = storage.latest_backup()
    return {
        "app_version": __version__,
        "data_dir": str(storage.data_dir()),
        "db_path": str(storage.db_path()),
        "schema_version": version,
        "profile": profile,
        "last_backup": last.to_dict() if last else None,
    }


@router.post("/backup")
def backup() -> dict:
    """Make a backup zip of the data folder now.

    Returns:
        {path, created_at, size_bytes} of the new zip.

    Side effects:
        Writes a zip into ``~/Violinist/backups/``.
    """
    return storage.make_backup().to_dict()
