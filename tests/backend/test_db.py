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
    "tags",
    "song_tags",
}

# Old (version 1) schema, kept only for upgrade tests.
SCHEMA_V1 = Path(__file__).resolve().parent.parent / "fixtures" / "schema_v1.sql"


def make_v1_db() -> None:
    """Create a version-1 database (as Phase 0 left it) at storage.db_path()."""
    storage.ensure_data_folder()
    conn = sqlite3.connect(storage.db_path())
    conn.executescript(SCHEMA_V1.read_text(encoding="utf-8") + "\nPRAGMA user_version = 1;")
    conn.close()


def table_names(conn: sqlite3.Connection) -> set[str]:
    """Return names of all user tables in the database."""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {row["name"] for row in rows}


def test_init_creates_folder_db_and_tables(temp_data_dir: Path) -> None:
    version = db.init_db()
    assert version == db.latest_version() == 3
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


def test_v1_database_upgrades_to_newest_and_keeps_data() -> None:
    """Your Phase 0 database gets tags, archive and my-part columns; existing rows stay."""
    make_v1_db()
    with db.open_db() as conn:
        conn.execute(
            "INSERT INTO songs (title, created_at, updated_at) VALUES ('Gavotte', 'x', 'x')"
        )

    assert db.init_db() == 3
    with db.open_db() as conn:
        assert EXPECTED_TABLES <= table_names(conn)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(songs)")}
        assert {"archived_at", "content_hash", "my_part_id"} <= columns
        assert conn.execute("SELECT title FROM songs").fetchone()["title"] == "Gavotte"
        names = [r["name"] for r in conn.execute("SELECT name FROM tags ORDER BY sort_order")]
    assert names[:2] == ["Lessons", "Performance"]
    assert len(names) == 7


def test_new_and_upgraded_databases_match() -> None:
    """schema.sql (new installs) and v1 + migrations (upgrades) give the same tables and tags."""
    db.init_db()
    with db.open_db() as conn:
        fresh_cols = {t: _columns(conn, t) for t in EXPECTED_TABLES}
        fresh_tags = [r["name"] for r in conn.execute("SELECT name FROM tags ORDER BY sort_order")]
    storage.db_path().unlink()

    make_v1_db()
    db.init_db()
    with db.open_db() as conn:
        upgraded_cols = {t: _columns(conn, t) for t in EXPECTED_TABLES}
        upgraded_tags = [
            r["name"] for r in conn.execute("SELECT name FROM tags ORDER BY sort_order")
        ]
    assert fresh_cols == upgraded_cols
    assert fresh_tags == upgraded_tags


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    """Return the column names of a table."""
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_migration_upgrades_old_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A later migration (004) is applied to an existing v3 database."""
    db.init_db()  # existing database at version 3

    migrations = tmp_path / "migrations"
    migrations.mkdir()
    for real in sorted(db.MIGRATIONS_DIR.glob("00*.sql")):
        (migrations / real.name).write_text(real.read_text(encoding="utf-8"))
    (migrations / "004_add_song_mood.sql").write_text("ALTER TABLE songs ADD COLUMN mood TEXT;")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", migrations)

    assert db.init_db() == 4
    with db.open_db() as conn:
        assert "mood" in _columns(conn, "songs")


def test_bad_migration_name_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "2-oops.sql").write_text("")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", migrations)
    with pytest.raises(ValueError):
        db.list_migrations()
