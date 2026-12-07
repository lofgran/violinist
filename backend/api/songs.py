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
    DELETE /api/songs/{id}               delete forever (the app asks first)
    GET    /api/songs/{id}/score         the current score as MusicXML text (for Verovio)
    PUT    /api/songs/{id}/score         attach or replace the score (old one kept as a version)
    GET    /api/songs/{id}/export        download as .musicxml (default) or ?format=mxl
    POST   /api/songs/{id}/opened        remember that the current profile opened this song
    POST   /api/songs/blank              create a song with an empty score ("Blank score…")
    GET    /api/songs/{id}/check         PDF/photo import: measures to check, lines on the scan
    PATCH  /api/songs/{id}/check         mark measures {"ok_keys": [...], "wrong_keys": [...]}
    GET    /api/songs/{id}/scan/{page}   picture of an imported page (to compare with the music)
    GET    /api/songs/{id}/split         where a new piece probably starts (final bar lines)
    POST   /api/songs/{id}/split         split into two songs at a measure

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
import shutil
import sqlite3
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field, field_validator

from backend import storage
from backend.db import db
from backend.music import blank_score, musicxml_io, split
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
    # MusicXML part id you play (e.g. 'P1') in a multi-part score; None = first part.
    my_part_id: str | None = Field(default=None, max_length=64)

    @field_validator(
        "title", "composer", "source_note", "key_signature", "time_signature", "my_part_id"
    )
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
    "my_part_id",
)


class BlankScoreRequest(BaseModel):
    """Settings for "Add Music → Blank score…" (defaults agreed 2026-12-06)."""

    title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS)
    composer: str | None = Field(default=None, max_length=MAX_FIELD_CHARS)
    source_note: str | None = Field(default=None, max_length=MAX_FIELD_CHARS)
    key_fifths: int = Field(default=0, ge=-7, le=7)  # sharps (+) / flats (-); 0 = C major
    key_mode: str = Field(default="major", pattern="^(major|minor)$")
    beats: int = Field(default=4, ge=1, le=16)  # time signature top number
    beat_type: int = Field(default=4)  # time signature bottom number: 1, 2, 4, 8, 16
    measures: int = Field(default=16, ge=1, le=blank_score.MAX_MEASURES)
    tempo_bpm: float = Field(default=80, ge=MIN_TEMPO_BPM, le=MAX_TEMPO_BPM)
    tag_ids: list[int] = Field(default_factory=list)

    @field_validator("beat_type")
    @classmethod
    def _beat_type(cls, value: int) -> int:
        """Only note values that exist: whole, half, quarter, eighth, sixteenth."""
        if value not in (1, 2, 4, 8, 16):
            raise ValueError("must be 1, 2, 4, 8 or 16")
        return value


class SplitRequest(BaseModel):
    """Split a song in two: measures from ``start_measure`` on become a new song."""

    start_measure: int = Field(ge=2)  # 1-based position of the new song's first measure
    new_title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS)


class CheckChanges(BaseModel):
    """Measures marked on "Check scan" (by source key, e.g. "p10m3")."""

    ok_keys: list[str]  # ✓ Looks right
    wrong_keys: list[str] = []  # ✗ Wrong: still "Needs check" until fixed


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
            "my_part_id": chosen.my_part_id or meta.my_part_id,
        }
    )

    with db.open_db() as conn:
        song_id = create_song_with_score(conn, filled, "musicxml", xml_bytes)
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

    Safety: the Song screen asks for confirmation first (Song → ⋯ →
    Delete…). Archive stays the gentle way to hide a song. Backups keep it.

    Raises:
        HTTPException 404 if there is no such song.
    """
    with db.open_db() as conn:
        _require_song(conn, song_id)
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
        # The new score may have other parts, so "my part" goes back to the guess.
        conn.execute(
            "UPDATE songs SET source_kind = 'musicxml', content_hash = ?, my_part_id = ?,"
            " updated_at = ? WHERE id = ?",
            (
                musicxml_io.content_hash(xml_bytes),
                musicxml_io.read_metadata(xml_bytes).my_part_id,
                stamp,
                song_id,
            ),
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


@router.post("/songs/blank", status_code=201)
def create_blank_song(request: BlankScoreRequest) -> dict:
    """Create a song with an empty violin score (whole-measure rests).

    Fill it in with the Editor (Phase 2b).

    Returns:
        The new song.
    """
    xml = blank_score.make_blank_score(
        title=request.title.strip(),
        composer=(request.composer or "").strip() or None,
        key_fifths=request.key_fifths,
        key_mode=request.key_mode,
        beats=request.beats,
        beat_type=request.beat_type,
        measures=request.measures,
        tempo_bpm=request.tempo_bpm,
    )
    meta = musicxml_io.read_metadata(xml)
    details = SongDetails(
        title=request.title,
        composer=request.composer,
        source_note=request.source_note,
        key_signature=meta.key_signature,
        time_signature=meta.time_signature,
        target_tempo_bpm=request.tempo_bpm,
        tag_ids=request.tag_ids,
    )
    with db.open_db() as conn:
        song_id = create_song_with_score(conn, details, "app", xml)
    return get_song(song_id)


@router.get("/songs/{song_id}/check")
def get_check(song_id: int) -> dict:
    """Measures to check and lines on the scan, for a PDF/photo import.

    Returns:
        check.json: {"source_file", "pages", "lines", "flags"} (see
        ``backend/omr/jobs.keep_scan_with_song``). 404 if the song wasn't
        imported from a PDF/photo.
    """
    with db.open_db() as conn:
        _require_song(conn, song_id)
    path = storage.scan_dir(song_id) / "check.json"
    if not path.is_file():
        raise HTTPException(404, "This song wasn't imported from a PDF or photo.")
    return json.loads(path.read_text())


@router.patch("/songs/{song_id}/check")
def update_check(song_id: int, changes: CheckChanges) -> dict:
    """Mark measures OK, wrong, or neither. Updates "Needs check".

    A measure marked wrong is not OK, so the song keeps "Needs check"
    until it is fixed (Editor, Phase 2b).

    Returns:
        The updated check.json contents.
    """
    check = get_check(song_id)
    ok = set(changes.ok_keys)
    wrong = set(changes.wrong_keys)
    for flag in check["flags"]:
        flag["wrong"] = flag.get("key") in wrong
        flag["ok"] = flag.get("key") in ok and not flag["wrong"]
    (storage.scan_dir(song_id) / "check.json").write_text(json.dumps(check, indent=2))
    unresolved = any(not f["ok"] for f in check["flags"])
    with db.open_db() as conn:
        conn.execute(
            "UPDATE songs SET needs_check = ?, updated_at = ? WHERE id = ?",
            (int(unresolved), db.now_utc(), song_id),
        )
    return check


@router.get("/songs/{song_id}/scan/{page}")
def scan_picture(song_id: int, page: int) -> FileResponse:
    """Picture of an imported page (``songs/<id>/scan/page-007.png``)."""
    path = storage.scan_dir(song_id) / f"page-{page:03d}.png"
    if not path.is_file():
        raise HTTPException(404, "No picture of that page.")
    return FileResponse(path, media_type="image/png")


@router.get("/songs/{song_id}/split")
def split_suggestions(song_id: int) -> dict:
    """Where a new piece probably starts (after a final bar line mid-score).

    Returns:
        {"measures": total measure count,
         "suggested": [{"start_measure": 17, "reason": "final bar line after m.16 · …"}]}
    """
    xml = _score_bytes(song_id)
    return {
        "measures": musicxml_io.read_metadata(xml).measure_count,
        "suggested": split.suggest_breaks(xml),
    }


@router.post("/songs/{song_id}/split", status_code=201)
def split_song(song_id: int, request: SplitRequest) -> dict:
    """Split a song in two at a measure.

    The song keeps measures 1 … start_measure-1 (its old score is kept as
    a version, so nothing is lost); a new song gets the rest, with the same
    composer, source, tags and "my part". Lesson notes stay with the first
    song. For a PDF/photo import, each song keeps the scan lines and
    measures to check that belong to it, and each half gets the current
    repairs (misread triplets / time signature, beams) with fresh flags.

    Returns:
        {"first": Song, "second": Song}
    """
    from backend.omr import scan_check  # here: keeps songs.py light for MusicXML-only use

    xml = _score_bytes(song_id)
    total = musicxml_io.read_metadata(xml).measure_count
    if request.start_measure > total:
        raise HTTPException(422, f"This song has {total} measures.")
    with db.open_db() as conn:
        song = _require_song(conn, song_id)
        first_xml, second_xml = split.split_score(
            xml, [request.start_measure], [song["title"], request.new_title.strip()]
        )
        from_scan = song["source_kind"] in ("pdf", "scan")
        check_path = storage.scan_dir(song_id) / "check.json"
        check = json.loads(check_path.read_text()) if check_path.is_file() else None
        halves = [
            scan_check.slice_check(check, 1, request.start_measure - 1) if check else None,
            scan_check.slice_check(check, request.start_measure, total) if check else None,
        ]
        if from_scan:
            # Run today's repairs on each half (triplets, time signature,
            # beams): songs imported before a repair existed get it now.
            first_xml, halves[0] = scan_check.refresh_piece(first_xml, halves[0])
            second_xml, halves[1] = scan_check.refresh_piece(second_xml, halves[1])
        _keep_version(conn, song_id, note=f"before splitting at m.{request.start_measure}")
        conn.execute(
            "UPDATE songs SET content_hash = ?, updated_at = ? WHERE id = ?",
            (musicxml_io.content_hash(first_xml), db.now_utc(), song_id),
        )
        _write_score(song_id, first_xml)
        tag_ids = [
            r[0] for r in conn.execute("SELECT tag_id FROM song_tags WHERE song_id = ?", (song_id,))
        ]
        meta = musicxml_io.read_metadata(second_xml)
        details = SongDetails(
            title=request.new_title,
            composer=song["composer"],
            source_note=song["source_note"],
            key_signature=meta.key_signature,
            time_signature=meta.time_signature,
            target_tempo_bpm=song["target_tempo_bpm"],
            my_part_id=song["my_part_id"],
            tag_ids=tag_ids,
        )
        new_id = create_song_with_score(conn, details, song["source_kind"], second_xml)

        if check is not None:
            for target_id, part in zip((song_id, new_id), halves, strict=True):
                folder = storage.scan_dir(target_id)
                folder.mkdir(parents=True, exist_ok=True)
                for page in part["pages"]:
                    picture = storage.scan_dir(song_id) / f"page-{page:03d}.png"
                    if picture.is_file() and target_id != song_id:
                        shutil.copy2(picture, folder / picture.name)
                (folder / "check.json").write_text(json.dumps(part, indent=2))
                unresolved = any(not f["ok"] for f in part["flags"])
                conn.execute(
                    "UPDATE songs SET needs_check = ? WHERE id = ?", (int(unresolved), target_id)
                )
    return {"first": get_song(song_id), "second": get_song(new_id)}


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------


def _score_bytes(song_id: int) -> bytes:
    """The song's current score, or 404."""
    with db.open_db() as conn:
        _require_song(conn, song_id)
    path = storage.score_path(song_id)
    if not path.is_file():
        raise HTTPException(404, "This song has no score yet.")
    return path.read_bytes()


def create_song_with_score(
    conn: sqlite3.Connection,
    details: SongDetails,
    source_kind: str,
    xml_bytes: bytes,
    needs_check: bool = False,
) -> int:
    """Insert a song and write its score. Used by MusicXML, PDF/photo and blank-score imports.

    Args:
        conn: Open database (the caller's transaction).
        details: Title, tags, ... (already filled in).
        source_kind: 'musicxml', 'pdf', 'scan' or 'app'.
        xml_bytes: The score.
        needs_check: True = measures still to check (PDF/photo imports).

    Returns:
        The new song id.
    """
    song_id = _insert_song(
        conn, details, source_kind=source_kind, content_hash=musicxml_io.content_hash(xml_bytes)
    )
    if needs_check:
        conn.execute("UPDATE songs SET needs_check = 1 WHERE id = ?", (song_id,))
    # Write the file inside the transaction: if writing fails, the
    # database row is rolled back too, so there is no song without music.
    _write_score(song_id, xml_bytes)
    return song_id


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
                           time_signature, target_tempo_bpm, my_part_id, content_hash,
                           created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            details.title,
            details.composer,
            source_kind,
            details.source_note,
            details.key_signature,
            details.time_signature,
            details.target_tempo_bpm,
            details.my_part_id,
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
