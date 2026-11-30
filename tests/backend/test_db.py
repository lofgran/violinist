"""
test_db.py — database creation, migrations, default profile, settings.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from backend import storage
from backend.db import db

# Every table schema.sql must create (project.md §3 + song_activity).
EXPECTED_TABLES = {
    "profiles",
    "settings",
    "songs",
    "score_versions",
    "annotations",
    "highlights",
    "recordings",
    "analyses",
    "lesson_notes",
    "goals",
    "log_entries",
    "exercise_results",
    "song_activity",
}


def table_names(conn: sqlite3.Connection) -> set[str]:
    """Return names of all user tables in the database."""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {row["name"] for row in rows}


def test_init_creates_folder_db_and_tables(temp_data_dir: Path) -> None:
    version = db.init_db()
    assert version == db.latest_version() == 1
    for name in storage.SUBFOLDERS:
        assert (temp_data_dir / name).is_dir()
    assert storage.db_path().is_file()
    with db.open_db() as conn:
        assert EXPECTED_TABLES <= table_names(conn)


def test_default_profile_and_settings() -> None:
    db.init_db()
    with db.open_db() as conn:
        profile = db.default_profile(conn)
        assert profile["name"] == "You"
        assert profile["initials"] == "Y"
        settings = db.get_settings(conn, profile["id"])
    assert settings == db.DEFAULT_SETTINGS


def test_init_twice_is_safe_and_keeps_edits() -> None:
    db.init_db()
    with db.open_db() as conn:
        conn.execute("UPDATE settings SET value = '442' WHERE key = 'a4_hz'")
    db.init_db()  # second start must not reset settings or add profiles
    with db.open_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] == 1
        profile = db.default_profile(conn)
        assert db.get_settings(conn, profile["id"])["a4_hz"] == 442


def test_missing_setting_is_added_on_start() -> None:
    db.init_db()
    with db.open_db() as conn:
        conn.execute("DELETE FROM settings WHERE key = 'timing_window_ms'")
    db.init_db()
    with db.open_db() as conn:
        profile = db.default_profile(conn)
        assert db.get_settings(conn, profile["id"])["timing_window_ms"] == 30


def test_foreign_keys_enforced() -> None:
    db.init_db()
    with db.open_db() as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO highlights (song_id, profile_id, measure_start, measure_end, created_at)"
            " VALUES (999, 1, 1, 2, 'x')"
        )


def test_teacher_layer_has_no_profile() -> None:
    """A 'teacher' annotation with a profile_id breaks the CHECK rule."""
    db.init_db()
    with db.open_db() as conn:
        conn.execute("INSERT INTO songs (title, created_at, updated_at) VALUES ('Etude', 'x', 'x')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO annotations (song_id, profile_id, layer, measure, type,"
                " created_at, updated_at) VALUES (1, 1, 'teacher', 3, 'text', 'x', 'x')"
            )


def test_migration_upgrades_old_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An existing v1 database gets migration 002 applied; a new one is created at v2."""
    db.init_db()  # existing database at version 1

    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "002_add_song_tags.sql").write_text("ALTER TABLE songs ADD COLUMN tags TEXT;")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", migrations)

    assert db.init_db() == 2
    with db.open_db() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(songs)")}
    assert "tags" in columns


def test_bad_migration_name_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "2-oops.sql").write_text("")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", migrations)
    with pytest.raises(ValueError):
        db.list_migrations()
