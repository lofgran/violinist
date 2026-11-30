"""
api/profiles.py — profiles and their settings (read-only in Phase 0).

Routes:
    GET /api/profiles          -> list of all profiles.
    GET /api/profiles/current  -> the default profile (used for the nav chip).
    GET /api/settings          -> settings of the default profile, {key: value}.

How it fits the app:
    Profiles exist from day one (project.md §3), but the switcher and
    settings editing come later (Phase 8 / Settings work). Writing routes
    will be added here then.
"""

from __future__ import annotations

from fastapi import APIRouter

from backend.db import db

router = APIRouter(prefix="/api", tags=["profiles"])


@router.get("/profiles")
def list_profiles() -> list[dict]:
    """Return every profile: [{id, name, initials, is_default, created_at}, ...]."""
    with db.open_db() as conn:
        rows = conn.execute(
            "SELECT id, name, initials, is_default, created_at FROM profiles ORDER BY id"
        )
        return [dict(row) for row in rows]


@router.get("/profiles/current")
def current_profile() -> dict:
    """Return the active profile. Until the switcher exists, that is the default one."""
    with db.open_db() as conn:
        return db.default_profile(conn)


@router.get("/settings")
def settings() -> dict:
    """Return the active profile's settings as {key: value} (units in key names)."""
    with db.open_db() as conn:
        profile = db.default_profile(conn)
        return db.get_settings(conn, profile["id"])
