"""
api/lesson_notes.py — what the teacher said, per song, by date.

Routes:
    GET    /api/songs/{song_id}/lesson-notes   notes for one song, newest lesson first
    POST   /api/songs/{song_id}/lesson-notes   add a note {date, author, text}
    PATCH  /api/lesson-notes/{id}              change date / author / text (saves as you type)
    DELETE /api/lesson-notes/{id}              remove a note

How it fits the app:
    Shown in the Song screen's "Lesson notes" card (mockup: Song). Notes
    belong to a profile (whose lesson it was); until the profile switcher
    exists that is the default profile. General notes not tied to a song
    (song_id NULL) arrive with the Log screen in Phase 8.
"""

from __future__ import annotations

import sqlite3
from datetime import date as Date

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, field_validator

from backend.db import db

router = APIRouter(prefix="/api", tags=["lesson notes"])

# Longest note we accept, in characters (a long lesson summary is ~2,000).
MAX_NOTE_CHARS = 10_000


class NoteIn(BaseModel):
    """Body for adding or changing a lesson note. PATCH may send only some fields.

    Attributes:
        date: Lesson day, 'YYYY-MM-DD' (local calendar day).
        author: Who said it, e.g. 'Teacher' or 'Me'.
        text: The note itself.
    """

    date: Date | None = None
    author: str | None = Field(default=None, max_length=60)
    text: str | None = Field(default=None, max_length=MAX_NOTE_CHARS)

    @field_validator("author")
    @classmethod
    def _strip_author(cls, value: str | None) -> str | None:
        """Trim spaces; empty -> None."""
        return (value or "").strip() or None


@router.get("/songs/{song_id}/lesson-notes")
def list_notes(song_id: int) -> list[dict]:
    """Return the current profile's notes for a song, newest lesson date first."""
    with db.open_db() as conn:
        _require_song(conn, song_id)
        profile_id = db.default_profile(conn)["id"]
        rows = conn.execute(
            "SELECT * FROM lesson_notes WHERE song_id = ? AND profile_id = ?"
            " ORDER BY date DESC, created_at DESC",
            (song_id, profile_id),
        )
        return [dict(row) for row in rows]


@router.post("/songs/{song_id}/lesson-notes", status_code=201)
def add_note(song_id: int, note: NoteIn) -> dict:
    """Add a lesson note. ``date`` defaults to today, ``author`` to 'Teacher'."""
    if not (note.text or "").strip():
        raise HTTPException(422, "The note is empty.")
    with db.open_db() as conn:
        _require_song(conn, song_id)
        profile_id = db.default_profile(conn)["id"]
        cursor = conn.execute(
            "INSERT INTO lesson_notes (profile_id, song_id, date, author, text, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                profile_id,
                song_id,
                (note.date or Date.today()).isoformat(),
                note.author or "Teacher",
                note.text.strip(),
                db.now_utc(),
            ),
        )
        return _note(conn, cursor.lastrowid)


@router.patch("/lesson-notes/{note_id}")
def update_note(note_id: int, note: NoteIn) -> dict:
    """Change a note's date, author or text. Only fields sent are changed."""
    sent = note.model_dump(exclude_unset=True)
    if "text" in sent and not (note.text or "").strip():
        raise HTTPException(422, "The note is empty. Delete it instead.")
    with db.open_db() as conn:
        _note(conn, note_id)  # 404 if missing
        if "date" in sent and note.date:
            conn.execute(
                "UPDATE lesson_notes SET date = ? WHERE id = ?", (note.date.isoformat(), note_id)
            )
        if "author" in sent:
            conn.execute("UPDATE lesson_notes SET author = ? WHERE id = ?", (note.author, note_id))
        if "text" in sent:
            conn.execute(
                "UPDATE lesson_notes SET text = ? WHERE id = ?", (note.text.strip(), note_id)
            )
        return _note(conn, note_id)


@router.delete("/lesson-notes/{note_id}", status_code=204)
def delete_note(note_id: int) -> Response:
    """Remove a lesson note."""
    with db.open_db() as conn:
        _note(conn, note_id)
        conn.execute("DELETE FROM lesson_notes WHERE id = ?", (note_id,))
    return Response(status_code=204)


def _note(conn: sqlite3.Connection, note_id: int) -> dict:
    """Return one note as a dict, or raise 404."""
    row = conn.execute("SELECT * FROM lesson_notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Lesson note not found.")
    return dict(row)


def _require_song(conn: sqlite3.Connection, song_id: int) -> None:
    """Raise 404 if the song does not exist."""
    if conn.execute("SELECT 1 FROM songs WHERE id = ?", (song_id,)).fetchone() is None:
        raise HTTPException(404, "Song not found.")
