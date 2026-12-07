"""
storage.py — where Violinist keeps its files, and the backup.

What it does:
    - Decides where the data folder is (default ``~/Violinist``).
    - Creates the folder layout on first run (songs/, recordings/, ...).
    - Makes backups: one .zip of the whole data folder in ``backups/``.

How it fits the app:
    Every other module asks this one for paths instead of building them
    itself, so the folder layout lives in exactly one place. The database
    file path also comes from here (see ``backend/db/db.py``).

Layout (project.md §3)::

    ~/Violinist/
      violinist.db
      songs/<song_id>/score.musicxml, versions/<timestamp>.musicxml,
                      scan/page-007.png + scan/check.json (PDF/photo imports)
      recordings/<song_id>/<recording_id>.flac
      analysis/<recording_id>.json
      imports/<job_id>/   PDF/photo imports in progress (not backed up)
      backups/

Key dependencies: standard library only (pathlib, shutil, sqlite3, zipfile).

Tests: set the environment variable ``VIOLINIST_DATA_DIR`` to a temp
folder so tests never touch your real data (project.md §1.4).
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

# Environment variable that overrides the data folder location.
# Used by tests (temp folder) and by anyone who wants data elsewhere.
DATA_DIR_ENV = "VIOLINIST_DATA_DIR"

# Default data folder: ~/Violinist (outside the repo, never committed).
DEFAULT_DATA_DIR = Path.home() / "Violinist"

# File name of the SQLite database inside the data folder.
DB_FILENAME = "violinist.db"

# File name of a song's current score inside songs/<song_id>/.
SCORE_FILENAME = "score.musicxml"

# Sub-folders created on first run. Order does not matter.
SUBFOLDERS = ("songs", "recordings", "analysis", "backups", "imports")

# Sub-folders left out of backups: older backups (they would nest forever)
# and imports still in progress (temporary; a saved import lives in songs/).
NOT_BACKED_UP = ("backups", "imports")

# Backup zips are named like "violinist-backup-20261129-180412.zip"
# (local time, so the name matches what you see in Finder).
BACKUP_PREFIX = "violinist-backup-"
BACKUP_TIME_FORMAT = "%Y%m%d-%H%M%S"


def data_dir() -> Path:
    """Return the data folder path (not created here).

    Returns:
        ``$VIOLINIST_DATA_DIR`` if set, else ``~/Violinist``.
        ``~`` in the env value is expanded.
    """
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override).expanduser()
    return DEFAULT_DATA_DIR


def db_path() -> Path:
    """Return the full path of the SQLite database file."""
    return data_dir() / DB_FILENAME


def backups_dir() -> Path:
    """Return the folder where backup zips are written."""
    return data_dir() / "backups"


def ensure_data_folder() -> Path:
    """Create the data folder and its sub-folders if missing.

    Safe to call every time the app starts: existing folders and files
    are left alone.

    Returns:
        The data folder path.

    Side effects:
        Creates folders on disk.
    """
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    for name in SUBFOLDERS:
        (root / name).mkdir(exist_ok=True)
    return root


def song_dir(song_id: int) -> Path:
    """Return ``songs/<song_id>/`` (score, source PDF, versions live here)."""
    return data_dir() / "songs" / str(song_id)


def score_path(song_id: int) -> Path:
    """Return ``songs/<song_id>/score.musicxml`` (the current score; may not exist yet)."""
    return song_dir(song_id) / SCORE_FILENAME


def versions_dir(song_id: int) -> Path:
    """Return ``songs/<song_id>/versions/`` (older copies of the score)."""
    return song_dir(song_id) / "versions"


def scan_dir(song_id: int) -> Path:
    """Return ``songs/<song_id>/scan/``: page pictures + check.json of a PDF/photo import."""
    return song_dir(song_id) / "scan"


def imports_dir() -> Path:
    """Return ``imports/``: one sub-folder per PDF/photo import in progress."""
    return data_dir() / "imports"


def relative_to_data(path: Path) -> str:
    """Return ``path`` relative to the data folder, as stored in the database.

    Example: ``~/Violinist/songs/3/versions/x.musicxml`` -> ``"songs/3/versions/x.musicxml"``.
    Rows store relative paths so the data folder can move (schema.sql conventions).
    """
    return path.relative_to(data_dir()).as_posix()


def remove_song_files(song_id: int) -> None:
    """Delete a song's folder and its recordings folder from disk, if present.

    Only called for "Delete forever" on an archived song, after the user
    confirmed. Backups still hold older copies.

    Side effects:
        Permanently removes ``songs/<id>/`` and ``recordings/<id>/``.
    """
    for folder in (song_dir(song_id), recordings_dir(song_id)):
        if folder.is_dir():
            shutil.rmtree(folder)


def recordings_dir(song_id: int) -> Path:
    """Return ``recordings/<song_id>/`` (FLAC takes for one song)."""
    return data_dir() / "recordings" / str(song_id)


def analysis_path(recording_id: int) -> Path:
    """Return ``analysis/<recording_id>.json`` (detailed analysis result)."""
    return data_dir() / "analysis" / f"{recording_id}.json"


# ---------------------------------------------------------------------
# Backup
# ---------------------------------------------------------------------


@dataclass
class BackupInfo:
    """Facts about one backup zip.

    Attributes:
        path: Full path of the zip file.
        created_at: When it was made, ISO-8601 in UTC (e.g. "2026-11-29T18:04:12+00:00").
        size_bytes: Zip file size in bytes.
    """

    path: Path
    created_at: str
    size_bytes: int

    def to_dict(self) -> dict:
        """Return a JSON-friendly dict (path as a string)."""
        return {
            "path": str(self.path),
            "created_at": self.created_at,
            "size_bytes": self.size_bytes,
        }


def make_backup(dest_dir: Path | None = None) -> BackupInfo:
    """Zip the whole data folder into one backup file.

    Why the database is copied specially: the app may be running and
    writing to ``violinist.db`` while we zip. Copying the raw file could
    catch it half-written. SQLite's built-in backup API makes a clean,
    consistent copy even while the app is in use, so we zip that copy.

    What is skipped: the ``backups/`` folder itself (otherwise every
    backup would contain all older backups and grow forever), imports
    still in progress (``imports/``, temporary), plus
    SQLite's temporary side files (``-wal``, ``-shm``, ``-journal``)
    which the clean copy already includes.

    Args:
        dest_dir: Folder to write the zip into. Default: ``<data>/backups``.

    Returns:
        BackupInfo for the new zip.

    Side effects:
        Writes one .zip file. Creates ``dest_dir`` if missing.
    """
    root = ensure_data_folder()
    dest = Path(dest_dir) if dest_dir else backups_dir()
    dest.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime(BACKUP_TIME_FORMAT)
    zip_path = _unique_path(dest / f"{BACKUP_PREFIX}{stamp}.zip")
    # Write to a ".partial" name first and rename at the end, so a crash
    # mid-backup never leaves a broken zip that looks finished.
    partial = zip_path.with_suffix(".zip.partial")

    skip_names = {DB_FILENAME, f"{DB_FILENAME}-wal", f"{DB_FILENAME}-shm", f"{DB_FILENAME}-journal"}

    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            # 1) Consistent copy of the database (if it exists yet).
            if db_path().exists():
                db_copy = Path(tmp) / DB_FILENAME
                _sqlite_safe_copy(db_path(), db_copy)
                zf.write(db_copy, arcname=DB_FILENAME)

            # 2) Every other file, keeping relative paths.
            for file in sorted(root.rglob("*")):
                if not file.is_file():
                    continue
                rel = file.relative_to(root)
                if rel.parts[0] in NOT_BACKED_UP:
                    continue
                if len(rel.parts) == 1 and rel.name in skip_names:
                    continue
                # Also skip if dest_dir is somewhere inside the data folder.
                if dest in file.parents:
                    continue
                zf.write(file, arcname=str(rel))

    partial.rename(zip_path)
    created = datetime.now(UTC).isoformat(timespec="seconds")
    return BackupInfo(path=zip_path, created_at=created, size_bytes=zip_path.stat().st_size)


def latest_backup(search_dir: Path | None = None) -> BackupInfo | None:
    """Find the newest backup zip, or None if there are none.

    "Newest" = latest file modification time, so it still works if you
    rename a zip.

    Args:
        search_dir: Folder to look in. Default: ``<data>/backups``.
    """
    folder = Path(search_dir) if search_dir else backups_dir()
    if not folder.is_dir():
        return None
    zips = [p for p in folder.glob(f"{BACKUP_PREFIX}*.zip") if p.is_file()]
    if not zips:
        return None
    newest = max(zips, key=lambda p: p.stat().st_mtime)
    stat = newest.stat()
    created = datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(timespec="seconds")
    return BackupInfo(path=newest, created_at=created, size_bytes=stat.st_size)


def _sqlite_safe_copy(src: Path, dst: Path) -> None:
    """Copy a SQLite database using SQLite's online backup API.

    Safe while other connections are reading/writing ``src``.
    """
    source = sqlite3.connect(src)
    target = sqlite3.connect(dst)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def _unique_path(path: Path) -> Path:
    """Return ``path``, or ``path`` with "-2", "-3"... if it already exists.

    Two backups in the same second would otherwise overwrite each other.
    """
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem}-{n}{path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1
