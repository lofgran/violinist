"""
db.py — open the SQLite database, create/upgrade it, small helpers.

What it does:
    - ``connect()`` opens ``violinist.db`` with the settings we always want
      (foreign keys on, rows readable by column name).
    - ``init_db()`` runs at app start: creates the database from
      ``schema.sql`` if new, applies any migrations, and makes sure a
      default profile with default settings exists.
    - Small helpers to read the default profile and its settings.

How it fits the app:
    API routes (``backend/api/``) call ``connect()`` for each request.
    The schema version is stored in SQLite's built-in ``PRAGMA user_version``
    (an integer in the file header), so no extra table is needed.

Key dependencies: standard library ``sqlite3`` and ``json``.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from backend import storage

# Folder holding this file, schema.sql and migrations/.
DB_PACKAGE_DIR = Path(__file__).resolve().parent
SCHEMA_FILE = DB_PACKAGE_DIR / "schema.sql"
MIGRATIONS_DIR = DB_PACKAGE_DIR / "migrations"

# First schema version. Migration files must be numbered 2 and up.
# schema.sql itself always holds the NEWEST schema (see migrations/README.md).
BASE_SCHEMA_VERSION = 1

# Migration files look like "002_add_tags.sql": number, underscore, name.
MIGRATION_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")

# The profile created on first run (matches the mockup's "Y You" chip).
DEFAULT_PROFILE_NAME = "You"
DEFAULT_PROFILE_INITIALS = "Y"

# Default settings for every new profile. Key -> value (stored as JSON).
# Units are in the key name where it matters. Source: project.md §4 and
# the Settings mockup.
DEFAULT_SETTINGS: dict[str, object] = {
    # --- Scoring ---
    "intonation_tolerance_cents": 10,  # note counts as in tune within ± this many cents (¢)
    "timing_window_ms": 30,  # note counts as on the beat within ± this many milliseconds
    "vibrato_target_rate_hz": [5, 6],  # goal vibrato speed range, cycles per second (Tone)
    "vibrato_target_width_cents": [15, 25],  # goal vibrato width range, cents (Tone)
    # --- Pitch ---
    "a4_hz": 440,  # reference pitch for A4, Hz (440 or 442 typical)
    "tuning_tolerance_cents": 4,  # open string counts as tuned within ± cents (Tuning)
    "vibrato_min_note_s": 0.4,  # only check vibrato on notes longer than this, seconds
    # --- Metronome ---
    "count_in_bars": 1,  # bars of clicks before Practice / Record / Clap
    "click_during_song": True,  # False = silent, red playhead line only
    "metronome_sound": "woodblock",  # click sound name
    # --- Microphone ---
    "mic_device_id": None,  # browser audio input id; None = system default
    "noise_gate": True,  # ignore quiet background noise
    "monitor_on_open": True,  # Monitor (live feedback, nothing saved) starts when a song opens
    # --- Page turning ---
    "page_turn_mode": "auto",  # 'auto' (follow playing) or 'manual'
    "half_page_turns": True,  # show the next page's top early
    "page_turn_input": "keys",  # 'keys' or 'pedal' (Bluetooth pedal sends key presses)
}


def now_utc() -> str:
    """Return the current time as ISO-8601 UTC text, e.g. '2026-11-29T18:04:12+00:00'."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: Path | None = None) -> sqlite3.Connection:
    """Open the database with Violinist's standard settings.

    Args:
        path: Database file. Default: ``storage.db_path()``.

    Returns:
        An open ``sqlite3.Connection``. Rows behave like dicts
        (``row["title"]``). Caller must close it (or use ``open_db()``).

    Why these settings:
        - ``foreign_keys = ON``: SQLite ignores REFERENCES rules unless told,
          so deleting a song would leave orphan rows. This turns them on.
        - ``journal_mode = WAL``: lets the app read while it writes; safer
          if the app quits mid-write.
        - ``busy_timeout``: wait up to 5 s instead of failing at once when
          another request is writing.
    """
    conn = sqlite3.connect(path or storage.db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")  # milliseconds
    return conn


@contextmanager
def open_db(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager: open, commit on success, roll back on error, close.

    Example::

        with open_db() as conn:
            conn.execute("UPDATE songs SET title = ? WHERE id = ?", (title, song_id))
    """
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def schema_version(conn: sqlite3.Connection) -> int:
    """Return the schema version stored in the database (0 = empty/new)."""
    return conn.execute("PRAGMA user_version").fetchone()[0]


def list_migrations() -> list[tuple[int, Path]]:
    """Return migration files as (version, path), sorted by version.

    Raises:
        ValueError: if a .sql file in migrations/ has a bad name, or two
            files share a number. Better to fail loudly at start than to
            skip a migration silently.
    """
    found: dict[int, Path] = {}
    if not MIGRATIONS_DIR.is_dir():
        return []
    for file in MIGRATIONS_DIR.glob("*.sql"):
        match = MIGRATION_NAME.match(file.name)
        if not match:
            raise ValueError(f"Bad migration file name: {file.name} (want e.g. 002_add_tags.sql)")
        version = int(match.group(1))
        if version <= BASE_SCHEMA_VERSION:
            raise ValueError(f"Migration {file.name} must be numbered above {BASE_SCHEMA_VERSION}")
        if version in found:
            other = found[version].name
            raise ValueError(f"Two migrations numbered {version}: {other}, {file.name}")
        found[version] = file
    return sorted(found.items())


def latest_version() -> int:
    """Return the newest schema version: the highest migration number, or 1."""
    migrations = list_migrations()
    return migrations[-1][0] if migrations else BASE_SCHEMA_VERSION


def init_db(path: Path | None = None) -> int:
    """Create or upgrade the database, and make sure a default profile exists.

    Steps:
        1. Create the data folder (storage.ensure_data_folder).
        2. If the database is new (version 0): run schema.sql (always the
           newest schema) and set the version to ``latest_version()``.
        3. If the database is older: apply each migration numbered above its
           version, in order, each in its own transaction.
        4. If there are no profiles: add the default profile + settings.
        5. Add any default setting keys a profile is missing (so new
           settings added in later versions appear automatically).

    Args:
        path: Database file. Default: ``storage.db_path()``.

    Returns:
        The schema version after upgrading.

    Side effects:
        Creates folders, the database file, and rows.
    """
    storage.ensure_data_folder()
    conn = connect(path)
    try:
        if schema_version(conn) == 0:
            # New database: schema.sql always describes the NEWEST schema,
            # so stamp it with the newest version and skip all migrations.
            # executescript runs many statements; wrap in a transaction so a
            # half-created schema never gets saved.
            conn.executescript(
                "BEGIN;\n"
                + SCHEMA_FILE.read_text(encoding="utf-8")
                + f"\nPRAGMA user_version = {latest_version()};\nCOMMIT;"
            )

        for version, file in list_migrations():
            if version > schema_version(conn):
                conn.executescript(
                    "BEGIN;\n"
                    + file.read_text(encoding="utf-8")
                    + f"\nPRAGMA user_version = {version};\nCOMMIT;"
                )

        _ensure_default_profile(conn)
        _fill_missing_settings(conn)
        conn.commit()
        return schema_version(conn)
    finally:
        conn.close()


def _ensure_default_profile(conn: sqlite3.Connection) -> None:
    """Add the default profile if the profiles table is empty."""
    count = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]
    if count == 0:
        conn.execute(
            "INSERT INTO profiles (name, initials, is_default, created_at) VALUES (?, ?, 1, ?)",
            (DEFAULT_PROFILE_NAME, DEFAULT_PROFILE_INITIALS, now_utc()),
        )


def _fill_missing_settings(conn: sqlite3.Connection) -> None:
    """Give every profile every DEFAULT_SETTINGS key it does not have yet.

    Existing values are never overwritten (INSERT OR IGNORE).
    """
    stamp = now_utc()
    profile_ids = [row["id"] for row in conn.execute("SELECT id FROM profiles")]
    for profile_id in profile_ids:
        rows = [(profile_id, key, json.dumps(val), stamp) for key, val in DEFAULT_SETTINGS.items()]
        conn.executemany(
            "INSERT OR IGNORE INTO settings (profile_id, key, value, updated_at)"
            " VALUES (?, ?, ?, ?)",
            rows,
        )


def default_profile(conn: sqlite3.Connection) -> dict:
    """Return the default profile as a dict (id, name, initials, created_at).

    Falls back to the lowest id if none is marked default.
    """
    row = conn.execute(
        "SELECT id, name, initials, created_at FROM profiles ORDER BY is_default DESC, id LIMIT 1"
    ).fetchone()
    if row is None:
        raise LookupError("No profiles in database; init_db() should have created one.")
    return dict(row)


def get_settings(conn: sqlite3.Connection, profile_id: int) -> dict[str, object]:
    """Return all settings for one profile as {key: python value}."""
    rows = conn.execute("SELECT key, value FROM settings WHERE profile_id = ?", (profile_id,))
    return {row["key"]: json.loads(row["value"]) for row in rows}
