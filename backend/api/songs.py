"""
api/songs.py — the Library: songs, their scores, archive, import and export.

Routes:
    GET    /api/songs                    every song (archived too) with tags + last opened
    GET    /api/songs/{id}               one song
    POST   /api/songs                    create a song entry with no music yet ("Song entry…")
    POST   /api/import/preview           read an uploaded MusicXML file, return what's in it
                                         + possible duplicates (saves nothing)
    POST   /api/songs/import             create a song from an uploaded MusicXML file
    PATCH  /api/songs/{id}               change details, tags, or archive / unarchive
    DELETE /api/songs/{id}               delete forever (only allowed once archived)
    GET    /api/songs/{id}/score         the current score as MusicXML text (for Verovio)
    PUT    /api/songs/{id}/score         attach or replace the score (old one kept as a version)
    GET    /api/songs/{id}/export        download as .musicxml (default) or ?format=mxl
    POST   /api/songs/{id}/opened        remember that the current profile opened this song

How it fits the app:
    The Library and Song screens call these through ``frontend/src/lib/api.js``.
    Files go to ``~/Violinist/songs/<id>/`` via ``storage``; MusicXML parsing
    lives in ``backend/music/musicxml_io.py``.

Profiles: the library (songs, tags) is shared by everyone in the family.
"Last opened" and lesson notes belong to a profile; until the profile
switcher exists (Phase 8) that is always the default profile.

Endpoints are plain ``def`` (not ``async def``): FastAPI runs them in a
worker thread, which suits blocking work like SQLite and file writes.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field, field_validator

from backend import storage
from backend.db import db
from backend.music import musicxml_io
from backend.music.musicxml_io import ScoreError

router = APIRouter(prefix="/api", tags=["songs"])

# Longest title / text field we accept, in characters.
MAX_TITLE_CHARS = 200
MAX_FIELD_CHARS = 200

# Sensible range for a target tempo, beats per minute.
MIN_TEMPO_BPM = 20
MAX_TEMPO_BPM = 400

# Largest upload we read, in bytes. A compressed .mxl can't be bigger than
# the unzipped limit, so the same 50 MB cap works for both.
MAX_UPLOAD_BYTES = musicxml_io.MAX_SCORE_BYTES


# ---------------------------------------------------------------------
# Request bodies (pydantic checks types and limits before our code runs)
# ---------------------------------------------------------------------


class SongDetails(BaseModel):
    """Editable details of a song. Used for create, import and PATCH.

    Every field is optional so PATCH can send only what changed. For
    create, ``title`` is required (checked in the route).
    """

    title: str | None = Field(default=None, max_length=MAX_TITLE_CHARS)
    composer: str | None = Field(default=None, max_length=MAX_FIELD_CHARS)
    source_note: str | None = Field(default=None, max_length=MAX_FIELD_CHARS)  # 'Book 2 · p.12'
    key_signature: str | None = Field(default=None, max_length=40)  # 'D major'
    time_signature: str | None = Field(default=None, max_length=20)  # '4/4'
    target_tempo_bpm: float | None = Field(default=None, ge=MIN_TEMPO_BPM, le=MAX_TEMPO_BPM)
    tag_ids: list[int] | None = None  # replaces the song's whole tag list
    archived: bool | None = None  # True = archive, False = bring back

    @field_validator("title", "composer", "source_note", "key_signature", "time_signature")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        """Trim spaces; turn empty text into None so blank fields are stored as NULL."""
        if value is None:
            return None
        value = value.strip()
        return value or None


# Columns a PATCH may change directly (tag_ids and archived are handled separately).
DETAIL_COLUMNS = (
    "title",
    "composer",
    "source_note",
    "key_signature",
    "time_signature",
    "target_tempo_bpm",
)


# ---------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------


@router.get("/songs")
def list_songs() -> list[dict]:
    """Return every song, archived ones included, newest activity first.

    The Library filters, sorts and groups in the browser (fast for
    hundreds of songs), so this returns everything in one go.

    Each item: see ``_song_rows``.
    """
    with db.open_db() as conn:
        profile_id = db.default_profile(conn)["id"]
        return _song_rows(conn, profile_id)


@router.get("/songs/{song_id}")
def get_song(song_id: int) -> dict:
    """Return one song (same fields as the list). 404 if it does not exist."""
    with db.open_db() as conn:
        profile_id = db.default_profile(conn)["id"]
        rows = _song_rows(conn, profile_id, song_id=song_id)
    if not rows:
        raise HTTPException(404, "Song not found.")
    return rows[0]


@router.post("/songs", status_code=201)
def create_song_entry(details: SongDetails) -> dict:
    """Create a song with details only; music can be attached later.

    Used by "Add Music → Song entry…", e.g. to add "Book 2 p.12" before it is scanned.

    Returns:
        The new song (as ``get_song``).
    """
    if not details.title:
        raise HTTPException(422, "A title is required.")
    with db.open_db() as conn:
        # source_kind 'app' = made in the app (no file imported yet).
        song_id = _insert_song(conn, details, source_kind="app", content_hash=None)
    return get_song(song_id)


@router.post("/import/preview")
def import_preview(file: UploadFile = File(...)) -> dict:  # noqa: B008 (FastAPI style)
    """Read an uploaded MusicXML file and report what is in it. Saves nothing.

    The import dialog shows this so you can check the details, pick tags,
    and see a warning if the music is already in the library.

    Returns:
        {"filename": str,
         "metadata": ScoreMetadata as dict (title, composer, key, ...),
         "duplicates": [{"id", "title", "archived", "reason"}]}
        ``reason`` is "same file" (identical score) or "same title".

    Raises:
        HTTPException 422 with a user-readable message if the file is unusable.
    """
    xml_bytes = _read_upload(file)
    meta = musicxml_io.read_metadata(xml_bytes)
    # No title inside the file? Use the file name without its ending.
    if not meta.title:
        meta.title = _title_from_filename(file.filename or "")
    with db.open_db() as conn:
        duplicates = _find_duplicates(conn, musicxml_io.content_hash(xml_bytes), meta.title)
    return {"filename": file.filename, "metadata": meta.to_dict(), "duplicates": duplicates}


@router.post("/songs/import", status_code=201)
def import_song(
    file: UploadFile = File(...),  # noqa: B008 (FastAPI style)
    details: str = Form("{}"),
) -> dict:
    """Create a song from an uploaded MusicXML file.

    Args:
        file: The ``.musicxml`` / ``.mxl`` / ``.xml`` file.
        details: JSON text of ``SongDetails`` from the import dialog (title,
            tags ...). Anything left out is filled from the file itself.

    Returns:
        The new song.

    Side effects:
        Writes ``songs/<id>/score.musicxml`` and a database row.
    """
    try:
        chosen = SongDetails.model_validate(json.loads(details or "{}"))
    except (json.JSONDecodeError, ValueError) as err:
        raise HTTPException(422, f"Bad details: {err}") from err

    xml_bytes = _read_upload(file)
    meta = musicxml_io.read_metadata(xml_bytes)

    # Dialog values win; the file fills the gaps.
    filled = chosen.model_copy(
        update={
            "title": chosen.title or meta.title or _title_from_filename(file.filename or ""),
            "composer": chosen.composer or meta.composer,
            "key_signature": chosen.key_signature or meta.key_signature,
            "time_signature": chosen.time_signature or meta.time_signature,
            "target_tempo_bpm": chosen.target_tempo_bpm or _clamp_tempo(meta.tempo_bpm),
        }
    )

    with db.open_db() as conn:
        song_id = _insert_song(
            conn,
            filled,
            source_kind="musicxml",
            content_hash=musicxml_io.content_hash(xml_bytes),
        )
        # Write the file inside the transaction: if writing fails, the
        # database row is rolled back too, so there is no song without music.
        _write_score(song_id, xml_bytes)
    return get_song(song_id)


@router.patch("/songs/{song_id}")
def update_song(song_id: int, changes: SongDetails) -> dict:
    """Change a song's details, tags, or archive state. Saves immediately.

    Only fields present in the request change. ``tag_ids`` replaces the
    whole tag list. ``archived: true`` archives, ``false`` un-archives.

    Returns:
        The updated song.
    """
    sent = changes.model_dump(exclude_unset=True)
    if "title" in sent and not changes.title:
        raise HTTPException(422, "A title is required.")

    with db.open_db() as conn:
        _require_song(conn, song_id)
        stamp = db.now_utc()

        columns = [c for c in DETAIL_COLUMNS if c in sent]
        if columns:
            assignments = ", ".join(f"{c} = ?" for c in columns)
            values = [getattr(changes, c) for c in columns]
            conn.execute(
                f"UPDATE songs SET {assignments}, updated_at = ? WHERE id = ?",
                (*values, stamp, song_id),
            )

        if "archived" in sent:
            conn.execute(
                "UPDATE songs SET archived_at = ?, updated_at = ? WHERE id = ?",
                (stamp if changes.archived else None, stamp, song_id),
            )

        if changes.tag_ids is not None:
            _set_tags(conn, song_id, changes.tag_ids)
    return get_song(song_id)


@router.delete("/songs/{song_id}", status_code=204)
def delete_song(song_id: int) -> Response:
    """Delete a song forever: its row, notes, marks, recordings and files.

    Safety: only works on an archived song (archive is the normal way to
    remove something). The Song screen asks for confirmation first.

    Raises:
        HTTPException 409 if the song is not archived.
    """
    with db.open_db() as conn:
        song = _require_song(conn, song_id)
        if song["archived_at"] is None:
            raise HTTPException(409, "Archive the song before deleting it forever.")
        # ON DELETE CASCADE removes tags links, notes' song link, marks, recordings rows.
        conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
    storage.remove_song_files(song_id)
    return Response(status_code=204)


@router.get("/songs/{song_id}/score", response_class=PlainTextResponse)
def get_score(song_id: int) -> PlainTextResponse:
    """Return the current score as MusicXML text. 404 if the song has no music yet."""
    path = storage.score_path(song_id)
    if not path.is_file():
        raise HTTPException(404, "This song has no score yet.")
    return PlainTextResponse(path.read_bytes(), media_type="application/vnd.recordare.musicxml+xml")


@router.put("/songs/{song_id}/score")
def replace_score(song_id: int, file: UploadFile = File(...)) -> dict:  # noqa: B008
    """Attach a score to a song entry, or replace its score.

    The old score (if any) is copied to ``songs/<id>/versions/<time>.musicxml``
    and listed in ``score_versions`` so it can be restored later.

    Returns:
        The updated song.
    """
    xml_bytes = _read_upload(file)
    with db.open_db() as conn:
        _require_song(conn, song_id)
        old = storage.score_path(song_id)
        if old.is_file():
            _keep_version(conn, song_id, note=f"before replacing with {file.filename}")
        stamp = db.now_utc()
        conn.execute(
            "UPDATE songs SET source_kind = 'musicxml', content_hash = ?, updated_at = ?"
            " WHERE id = ?",
            (musicxml_io.content_hash(xml_bytes), stamp, song_id),
        )
        _write_score(song_id, xml_bytes)
    return get_song(song_id)


@router.get("/songs/{song_id}/export")
def export_song(
    song_id: int, format: str = Query("musicxml", pattern="^(musicxml|mxl)$")
) -> Response:
    """Download the score to share it (e.g. with family or a teacher).

    Args:
        format: "musicxml" (plain text, opens everywhere) or "mxl"
            (compressed, smaller).

    Returns:
        The file as a download named after the song, e.g. "Gavotte.musicxml".
    """
    with db.open_db() as conn:
        song = _require_song(conn, song_id)
    path = storage.score_path(song_id)
    if not path.is_file():
        raise HTTPException(404, "This song has no score to export yet.")

    xml_bytes = path.read_bytes()
    base = _safe_filename(song["title"])
    if format == "mxl":
        body = musicxml_io.make_mxl(xml_bytes)
        name, media = f"{base}.mxl", "application/vnd.recordare.musicxml"
    else:
        body = xml_bytes
        name, media = f"{base}.musicxml", "application/vnd.recordare.musicxml+xml"
    return Response(body, media_type=media, headers={"Content-Disposition": _attachment(name)})


@router.post("/songs/{song_id}/opened")
def mark_opened(song_id: int) -> dict:
    """Record that the current profile opened this song now (Library "Last opened", Continue).

    Returns:
        {"song_id": int, "last_opened_at": ISO time}
    """
    with db.open_db() as conn:
        _require_song(conn, song_id)
        profile_id = db.default_profile(conn)["id"]
        stamp = db.now_utc()
        # UPSERT: add a row the first time, update it afterwards.
        # last_measure is left alone (Practice sets it in Phase 4).
        conn.execute(
            "INSERT INTO song_activity (profile_id, song_id, last_opened_at) VALUES (?, ?, ?)"
            " ON CONFLICT (profile_id, song_id)"
            " DO UPDATE SET last_opened_at = excluded.last_opened_at",
            (profile_id, song_id, stamp),
        )
    return {"song_id": song_id, "last_opened_at": stamp}


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------


def _song_rows(conn: sqlite3.Connection, profile_id: int, song_id: int | None = None) -> list[dict]:
    """Load songs with everything the Library and Song screens show.

    Args:
        conn: Open database.
        profile_id: Whose "last opened" and highlights to include.
        song_id: Only this song, or None for all.

    Returns:
        List of dicts, newest-opened first, with the songs columns plus:
            tag_ids          list[int]  tags on the song
            last_opened_at   str|None   when this profile last opened it
            last_measure     int|None   where they stopped (Phase 4)
            highlight_count  int        open (unresolved) highlights for this profile
            has_score        bool       a score file exists
            archived         bool       archived_at is set
    """
    where = "WHERE s.id = ?" if song_id is not None else ""
    params: list = [profile_id, profile_id]
    if song_id is not None:
        params.append(song_id)
    rows = conn.execute(
        f"""
        SELECT s.*,
               a.last_opened_at,
               a.last_measure,
               (SELECT COUNT(*) FROM highlights h
                 WHERE h.song_id = s.id AND h.profile_id = ? AND h.resolved = 0) AS highlight_count,
               (SELECT GROUP_CONCAT(st.tag_id) FROM song_tags st
                 WHERE st.song_id = s.id) AS tag_list
          FROM songs s
          LEFT JOIN song_activity a ON a.song_id = s.id AND a.profile_id = ?
          {where}
         ORDER BY a.last_opened_at IS NULL, a.last_opened_at DESC, s.created_at DESC
        """,
        params,
    ).fetchall()

    songs = []
    for row in rows:
        item = dict(row)
        tag_list = item.pop("tag_list")
        item["tag_ids"] = sorted(int(t) for t in tag_list.split(",")) if tag_list else []
        item["has_score"] = storage.score_path(item["id"]).is_file()
        item["archived"] = item["archived_at"] is not None
        item["needs_check"] = bool(item["needs_check"])
        item.pop("content_hash", None)  # internal; the browser does not need it
        songs.append(item)
    return songs


def _insert_song(
    conn: sqlite3.Connection, details: SongDetails, source_kind: str, content_hash: str | None
) -> int:
    """Insert a songs row (+ tags) and return its new id."""
    stamp = db.now_utc()
    cursor = conn.execute(
        """
        INSERT INTO songs (title, composer, source_kind, source_note, key_signature,
                           time_signature, target_tempo_bpm, content_hash, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            details.title,
            details.composer,
            source_kind,
            details.source_note,
            details.key_signature,
            details.time_signature,
            details.target_tempo_bpm,
            content_hash,
            stamp,
            stamp,
        ),
    )
    song_id = cursor.lastrowid
    if details.tag_ids:
        _set_tags(conn, song_id, details.tag_ids)
    return song_id


def _set_tags(conn: sqlite3.Connection, song_id: int, tag_ids: list[int]) -> None:
    """Replace a song's tags with ``tag_ids``. Unknown tag ids -> 422."""
    wanted = sorted(set(tag_ids))
    if wanted:
        marks = ",".join("?" * len(wanted))
        known = {r[0] for r in conn.execute(f"SELECT id FROM tags WHERE id IN ({marks})", wanted)}
        missing = set(wanted) - known
        if missing:
            raise HTTPException(422, f"Unknown tag id(s): {sorted(missing)}")
    conn.execute("DELETE FROM song_tags WHERE song_id = ?", (song_id,))
    conn.executemany(
        "INSERT INTO song_tags (song_id, tag_id) VALUES (?, ?)", [(song_id, t) for t in wanted]
    )


def _require_song(conn: sqlite3.Connection, song_id: int) -> sqlite3.Row:
    """Return the songs row, or raise 404."""
    row = conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Song not found.")
    return row


def _read_upload(file: UploadFile) -> bytes:
    """Read an uploaded MusicXML file and return plain MusicXML bytes.

    Raises:
        HTTPException 413 if too big, 422 (with a readable message) if unusable.
    """
    # Read one byte past the limit: if we get it, the file is too big.
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "This file is too large to be a single score (over 50 MB).")
    try:
        return musicxml_io.load_score_bytes(data, file.filename or "")
    except ScoreError as err:
        raise HTTPException(422, str(err)) from err


def _write_score(song_id: int, xml_bytes: bytes) -> None:
    """Save ``xml_bytes`` as the song's current score.

    Writes to a temporary name, then renames: a crash mid-write never
    leaves a half-written score behind.
    """
    path = storage.score_path(song_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".musicxml.partial")
    partial.write_bytes(xml_bytes)
    partial.replace(path)


def _keep_version(conn: sqlite3.Connection, song_id: int, note: str) -> None:
    """Copy the current score into versions/ and record it in score_versions."""
    folder = storage.versions_dir(song_id)
    folder.mkdir(parents=True, exist_ok=True)
    # Local time in the file name so it matches what you see in Finder.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = folder / f"{stamp}.musicxml"
    n = 2
    while target.exists():  # two saves in the same second
        target = folder / f"{stamp}-{n}.musicxml"
        n += 1
    target.write_bytes(storage.score_path(song_id).read_bytes())
    conn.execute(
        "INSERT INTO score_versions (song_id, path, note, created_at) VALUES (?, ?, ?, ?)",
        (song_id, storage.relative_to_data(target), note, db.now_utc()),
    )


def _find_duplicates(conn: sqlite3.Connection, digest: str, title: str | None) -> list[dict]:
    """Find songs with the same score file or the same title (case ignored).

    Returns:
        [{"id", "title", "archived", "reason"}], "same file" matches first.
    """
    found: dict[int, dict] = {}
    for row in conn.execute(
        "SELECT id, title, archived_at FROM songs WHERE content_hash = ?", (digest,)
    ):
        found[row["id"]] = _dup(row, "same file")
    if title:
        for row in conn.execute(
            "SELECT id, title, archived_at FROM songs WHERE title = ? COLLATE NOCASE", (title,)
        ):
            found.setdefault(row["id"], _dup(row, "same title"))
    return list(found.values())


def _dup(row: sqlite3.Row, reason: str) -> dict:
    """Shape one duplicate match for the import dialog."""
    return {
        "id": row["id"],
        "title": row["title"],
        "archived": row["archived_at"] is not None,
        "reason": reason,
    }


def _title_from_filename(filename: str) -> str:
    """Make a title from a file name: "gavotte_gossec.mxl" -> "gavotte gossec"."""
    stem = re.sub(r"\.(musicxml|mxl|xml)$", "", filename.rsplit("/", 1)[-1], flags=re.I)
    return " ".join(stem.replace("_", " ").split()) or "Untitled"


def _safe_filename(title: str) -> str:
    """Make a download file name from a title: drop characters Finder/Windows dislike."""
    cleaned = re.sub(r'[\\/:*?"<>|]+', " ", title)
    cleaned = " ".join(cleaned.split())[:100]
    return cleaned or "score"


def _attachment(name: str) -> str:
    """Build a Content-Disposition header that makes the browser save ``name``.

    HTTP headers only carry plain ASCII safely, but titles can hold "É" or
    "♯". So we send an ASCII fallback name plus the real name encoded the
    standard way (RFC 6266 ``filename*=UTF-8''...``), which browsers prefer.
    """
    ascii_name = name.encode("ascii", "ignore").decode() or "score"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


def _clamp_tempo(bpm: float | None) -> float | None:
    """Keep a tempo read from a file only if it is in the allowed range."""
    if bpm is None or not (MIN_TEMPO_BPM <= bpm <= MAX_TEMPO_BPM):
        return None
    return round(bpm, 1)
