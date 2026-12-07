"""
test_library_api.py — Phase 1 Library routes: songs, import/export, archive,
tags and lesson notes.

Like test_api.py, these call the route functions directly (no HTTP client
needed). Uploads are built with FastAPI's ``UploadFile`` around bytes.
Every test runs in its own temp data folder (conftest.py).
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile

from backend import storage
from backend.api import lesson_notes, songs, tags
from backend.app import app
from backend.db import db

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "d_major_scale.musicxml"


@pytest.fixture(autouse=True)
def fresh_db() -> None:
    """Create the database before each test (temp folder from conftest)."""
    db.init_db()


def upload(name: str = "scale.musicxml", data: bytes | None = None) -> UploadFile:
    """Make an UploadFile like the browser would send."""
    return UploadFile(
        file=io.BytesIO(FIXTURE.read_bytes() if data is None else data), filename=name
    )


def import_scale(**details: object) -> dict:
    """Import the fixture score with optional dialog details; return the new song."""
    return songs.import_song(file=upload(), details=json.dumps(details))


def tag_id(name: str) -> int:
    """Return the id of a default tag by name."""
    return next(t["id"] for t in tags.list_tags() if t["name"] == name)


# --- routes exist ---------------------------------------------------------


def test_routes_registered() -> None:
    paths = set(app.openapi()["paths"])
    for path in (
        "/api/songs",
        "/api/songs/{song_id}",
        "/api/import/preview",
        "/api/songs/import",
        "/api/songs/{song_id}/score",
        "/api/songs/{song_id}/export",
        "/api/tags",
        "/api/tags/order",
        "/api/songs/{song_id}/lesson-notes",
        "/api/lesson-notes/{note_id}",
    ):
        assert path in paths


# --- import ---------------------------------------------------------------


def test_preview_reads_file_and_saves_nothing() -> None:
    result = songs.import_preview(file=upload("D scale.mxl", _as_mxl()))
    assert result["metadata"]["title"] == "D Major Scale"
    assert result["metadata"]["key_signature"] == "D major"
    assert result["duplicates"] == []
    assert songs.list_songs() == []


def test_import_fills_from_file_and_dialog_wins() -> None:
    song = import_scale(
        title="Scale warm-up", source_note="Book 1 · p.3", tag_ids=[tag_id("Lessons")]
    )
    assert song["title"] == "Scale warm-up"  # dialog value wins
    assert song["composer"] == "Test Fixture"  # gap filled from the file
    assert song["key_signature"] == "D major"
    assert song["time_signature"] == "4/4"
    assert song["target_tempo_bpm"] == 72
    assert song["source_kind"] == "musicxml"
    assert song["tag_ids"] == [tag_id("Lessons")]
    assert song["has_score"] is True
    assert storage.score_path(song["id"]).read_bytes() == FIXTURE.read_bytes()


def test_duplicate_warning_same_file_and_same_title() -> None:
    first = import_scale()
    result = songs.import_preview(file=upload())
    assert result["duplicates"] == [
        {"id": first["id"], "title": "D Major Scale", "archived": False, "reason": "same file"}
    ]
    songs.create_song_entry(songs.SongDetails(title="d major scale"))
    reasons = [d["reason"] for d in songs.import_preview(file=upload())["duplicates"]]
    assert reasons == ["same file", "same title"]


def test_bad_upload_is_422_with_message() -> None:
    with pytest.raises(HTTPException) as err:
        songs.import_preview(file=upload("notes.pdf", b"%PDF"))
    assert err.value.status_code == 422
    assert "MusicXML" in err.value.detail


# --- song entry, edit, tags ----------------------------------------------


def test_song_entry_then_attach_score_keeps_version() -> None:
    entry = songs.create_song_entry(songs.SongDetails(title="Gavotte", source_note="Book 2 · p.18"))
    assert entry["has_score"] is False
    assert entry["source_kind"] == "app"

    attached = songs.replace_score(entry["id"], file=upload())
    assert attached["has_score"] is True
    assert attached["source_kind"] == "musicxml"

    songs.replace_score(entry["id"], file=upload("again.musicxml"))  # second time keeps a version
    with db.open_db() as conn:
        versions = conn.execute("SELECT path FROM score_versions").fetchall()
    assert len(versions) == 1
    assert (storage.data_dir() / versions[0]["path"]).is_file()


def test_entry_needs_title() -> None:
    with pytest.raises(HTTPException) as err:
        songs.create_song_entry(songs.SongDetails(title="   "))
    assert err.value.status_code == 422


def test_patch_changes_only_sent_fields_and_tags() -> None:
    song = import_scale()
    changed = songs.update_song(
        song["id"],
        songs.SongDetails.model_validate({"composer": "", "tag_ids": [tag_id("Technique")]}),
    )
    assert changed["composer"] is None  # blank -> cleared
    assert changed["title"] == "D Major Scale"  # not sent -> unchanged
    assert changed["tag_ids"] == [tag_id("Technique")]

    with pytest.raises(HTTPException):
        songs.update_song(song["id"], songs.SongDetails(tag_ids=[9999]))


# --- archive, delete, export, opened -------------------------------------


def test_delete_without_archiving_first() -> None:
    song = import_scale()
    songs.delete_song(song["id"])  # Song → ⋯ → Delete… (asks first)
    assert songs.list_songs() == []
    assert not storage.song_dir(song["id"]).exists()


def test_archive_then_delete_forever() -> None:
    song = import_scale()
    archived = songs.update_song(song["id"], songs.SongDetails(archived=True))
    assert archived["archived"] is True
    assert songs.list_songs()[0]["archived"] is True  # still listed (Library hides it)

    songs.delete_song(song["id"])
    assert songs.list_songs() == []
    assert not storage.song_dir(song["id"]).exists()


def test_unarchive() -> None:
    song = import_scale()
    songs.update_song(song["id"], songs.SongDetails(archived=True))
    assert songs.update_song(song["id"], songs.SongDetails(archived=False))["archived"] is False


def test_export_musicxml_and_mxl() -> None:
    song = import_scale(title="Étude in D♯?")
    plain = songs.export_song(song["id"], format="musicxml")
    assert plain.body == FIXTURE.read_bytes()
    header = plain.headers["content-disposition"]
    assert 'filename="tude in D.musicxml"' in header  # ASCII fallback, "?" removed
    assert "filename*=UTF-8''%C3%89tude%20in%20D%E2%99%AF.musicxml" in header

    packed = songs.export_song(song["id"], format="mxl")
    with zipfile.ZipFile(io.BytesIO(packed.body)) as zf:
        assert zf.read("score.musicxml") == FIXTURE.read_bytes()


def test_opened_sets_last_opened_and_orders_list() -> None:
    first = import_scale(title="First")
    second = import_scale(title="Second")
    songs.mark_opened(first["id"])
    listed = songs.list_songs()
    assert listed[0]["id"] == first["id"]
    assert listed[0]["last_opened_at"] is not None
    assert listed[1]["id"] == second["id"] and listed[1]["last_opened_at"] is None


# --- tags -----------------------------------------------------------------


def test_default_tags_and_counts() -> None:
    names = [t["name"] for t in tags.list_tags()]
    assert names == [
        "Lessons",
        "Performance",
        "Scales & arpeggios",
        "Technique",
        "Orchestra & ensemble",
        "Sight-reading",
        "Theory & ear",
    ]
    assert all(t["song_count"] == 0 and t["archived_count"] == 0 for t in tags.list_tags())
    song = import_scale(tag_ids=[tag_id("Lessons")])
    songs.update_song(song["id"], songs.SongDetails(archived=True))
    lessons = next(t for t in tags.list_tags() if t["name"] == "Lessons")
    assert (lessons["song_count"], lessons["archived_count"]) == (0, 1)


def test_tag_create_rename_unique_delete_reorder() -> None:
    made = tags.create_tag(tags.TagIn(name="  Duets  "))
    assert made["name"] == "Duets"
    with pytest.raises(HTTPException) as err:
        tags.create_tag(tags.TagIn(name="duets"))  # same name, different case
    assert err.value.status_code == 409

    assert tags.update_tag(made["id"], tags.TagIn(name="Duets & trios"))["name"] == "Duets & trios"

    song = import_scale(tag_ids=[made["id"]])
    tags.delete_tag(made["id"])
    assert songs.get_song(song["id"])["tag_ids"] == []

    ids = [t["id"] for t in tags.list_tags()]
    reordered = tags.reorder_tags(tags.TagOrder(ids=list(reversed(ids))))
    assert [t["id"] for t in reordered] == list(reversed(ids))
    with pytest.raises(HTTPException):
        tags.reorder_tags(tags.TagOrder(ids=ids[:2]))


# --- lesson notes ---------------------------------------------------------


def test_lesson_notes_add_edit_delete() -> None:
    song = import_scale()
    old = lesson_notes.add_note(
        song["id"],
        lesson_notes.NoteIn.model_validate({"date": "2026-11-17", "text": "Vibrato m.6"}),
    )
    new = lesson_notes.add_note(
        song["id"], lesson_notes.NoteIn.model_validate({"date": "2026-11-24", "text": "Shift m.13"})
    )
    assert old["author"] == "Teacher"
    assert [n["id"] for n in lesson_notes.list_notes(song["id"])] == [new["id"], old["id"]]

    edited = lesson_notes.update_note(old["id"], lesson_notes.NoteIn(author="Me"))
    assert (edited["author"], edited["text"]) == ("Me", "Vibrato m.6")

    with pytest.raises(HTTPException):
        lesson_notes.update_note(old["id"], lesson_notes.NoteIn(text="  "))

    lesson_notes.delete_note(old["id"])
    assert len(lesson_notes.list_notes(song["id"])) == 1


def _as_mxl() -> bytes:
    """Return the fixture packed as a .mxl file."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="s.musicxml"/></rootfiles></container>',
        )
        zf.writestr("s.musicxml", FIXTURE.read_bytes())
    return buffer.getvalue()
