"""
test_api.py — API endpoint functions.

Calls the route functions directly (no HTTP client), which keeps the dev
dependencies to pytest + ruff. Also checks the app object wires them up.
"""

from __future__ import annotations

from pathlib import Path

from backend import __version__
from backend.api import profiles, system
from backend.app import app
from backend.db import db


def test_routes_registered() -> None:
    # The OpenAPI schema lists every API path FastAPI knows about.
    paths = set(app.openapi()["paths"])
    for path in ("/api/health", "/api/status", "/api/backup", "/api/profiles", "/api/settings"):
        assert path in paths


def test_health() -> None:
    assert system.health() == {"ok": True}


def test_status_before_and_after_backup(temp_data_dir: Path) -> None:
    db.init_db()
    status = system.status()
    assert status["app_version"] == __version__
    assert status["data_dir"] == str(temp_data_dir)
    assert status["schema_version"] == 3
    assert status["profile"]["name"] == "You"
    assert status["last_backup"] is None

    made = system.backup()
    assert Path(made["path"]).is_file()
    assert system.status()["last_backup"]["path"] == made["path"]


def test_profiles_and_settings() -> None:
    db.init_db()
    assert [p["name"] for p in profiles.list_profiles()] == ["You"]
    assert profiles.current_profile()["initials"] == "Y"
    assert profiles.settings()["intonation_tolerance_cents"] == 10
