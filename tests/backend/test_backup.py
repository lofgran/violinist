"""
test_backup.py — backup zip contents and the "last backup" lookup.
"""

from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

from backend import storage
from backend.db import db


def test_backup_contains_db_and_files_but_not_old_backups(temp_data_dir: Path) -> None:
    db.init_db()
    song = temp_data_dir / "songs" / "1"
    song.mkdir(parents=True)
    (song / "score.musicxml").write_text("<score-partwise/>")

    first = storage.make_backup()
    second = storage.make_backup()  # must not contain `first`

    assert first.path != second.path  # same-second backups get unique names
    with zipfile.ZipFile(second.path) as zf:
        names = set(zf.namelist())
    assert "violinist.db" in names
    assert "songs/1/score.musicxml" in names
    assert not any(n.startswith("backups/") for n in names)
    assert not any(n.endswith(("-wal", "-shm")) for n in names)


def test_backup_db_copy_is_readable(tmp_path: Path) -> None:
    """The zipped database opens and has the default profile."""
    db.init_db()
    info = storage.make_backup()
    out = tmp_path / "unzipped"
    with zipfile.ZipFile(info.path) as zf:
        zf.extractall(out)
    conn = sqlite3.connect(out / "violinist.db")
    try:
        assert conn.execute("SELECT name FROM profiles").fetchone()[0] == "You"
    finally:
        conn.close()


def test_backup_to_other_folder(tmp_path: Path) -> None:
    db.init_db()
    dest = tmp_path / "elsewhere"
    info = storage.make_backup(dest)
    assert info.path.parent == dest
    assert info.path.is_file()


def test_latest_backup() -> None:
    db.init_db()
    assert storage.latest_backup() is None
    made = storage.make_backup()
    found = storage.latest_backup()
    assert found is not None
    assert found.path == made.path
    assert found.size_bytes > 0
    assert not list(storage.backups_dir().glob("*.partial"))
