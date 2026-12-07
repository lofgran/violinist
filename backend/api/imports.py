"""
api/imports.py — importing PDFs and photos of sheet music (Phase 2a).

Routes (the Import screen calls these in order):
    GET    /api/imports/reader             is the music reader (homr) ready, or will it download?
    GET    /api/imports                    unfinished imports ("Continue an import")
    POST   /api/imports                    upload one PDF or 1+ photos -> new import
    GET    /api/imports/{id}               state, progress; when done: lines + measures to check
    GET    /api/imports/{id}/thumbs/{n}    small picture of page n (page picker)
    GET    /api/imports/{id}/pages/{n}     full picture of page n, once read (Check step)
    POST   /api/imports/{id}/start         read the chosen pages {"pages": [9, 10]}
    POST   /api/imports/{id}/stop          stop reading
    PATCH  /api/imports/{id}               untick lines / mark measures OK
    GET    /api/imports/{id}/score         the music read so far, as MusicXML (Verovio)
    POST   /api/imports/{id}/save          create one song per piece; the import is then gone
    DELETE /api/imports/{id}               discard the import

How it fits the app:
    The work happens in ``backend/omr/jobs.py`` (files, background reading)
    and ``backend/omr/homr_worker.py`` (homr itself). Saving reuses the
    song helpers in ``backend/api/songs.py``.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from backend.api import songs
from backend.db import db
from backend.music import musicxml_io, split
from backend.omr import jobs, scan_check
from backend.omr.jobs import JobError

router = APIRouter(prefix="/api/imports", tags=["imports"])


class StartRequest(BaseModel):
    """Pages to read: 1-based page numbers, in reading order."""

    pages: list[int] = Field(min_length=1)


class JobChanges(BaseModel):
    """Check-step changes. Leave a field out to keep it as it is."""

    excluded_lines: list[list[int]] | None = None  # [[page, line index]] left out
    ok_keys: list[str] | None = None  # measures marked OK, e.g. ["p10m3"]
    wrong_keys: list[str] | None = None  # measures marked "✗ Wrong" (to fix later)
    breaks: list[str] | None = None  # measures starting a new song, e.g. ["p10m17"]; [] = one song


class SaveRequest(songs.SongDetails):
    """Song details from the Save panel, plus a title for each further piece.

    ``title`` names the first piece; ``piece_titles`` the 2nd, 3rd, …
    (when the import is split into several songs). Everything else
    (composer, source, tags, my part) is shared by all pieces.
    """

    piece_titles: list[str] = Field(default_factory=list)
    # Save only this song (0 = first piece still in the import). The other
    # pieces stay in the import to check and save next. None = all pieces.
    piece: int | None = Field(default=None, ge=0)


@router.get("/reader")
def reader_status() -> dict:
    """Is homr ready to read music?

    Returns:
        {"models_ready": bool, "download_mb": int}
        models_ready False = the first import downloads ``download_mb`` MB.
    """
    return {"models_ready": jobs.models_ready(), "download_mb": jobs.MODEL_DOWNLOAD_MB}


@router.get("")
def list_imports() -> list[dict]:
    """Imports not saved or discarded yet, newest first."""
    return jobs.list_jobs()


@router.post("", status_code=201)
def create_import(files: list[UploadFile] = File(...)) -> dict:  # noqa: B008 (FastAPI style)
    """Upload a PDF, or photos (one per page). Nothing is read yet.

    Returns:
        The import (state "choosing"): see ``jobs.job_view``.
    """
    received = []
    for upload in files:
        # Read one byte past the limit so a too-big file is noticed without
        # holding gigabytes in memory.
        data = upload.file.read(jobs.MAX_PDF_BYTES + 1)
        received.append((upload.filename or "upload", data))
    return _run(jobs.create_job, received)


@router.get("/{job_id}")
def get_import(job_id: str) -> dict:
    """The import's state, live progress, and results once read. Poll while reading."""
    return _run(jobs.job_view, job_id)


@router.get("/{job_id}/thumbs/{page}")
def page_thumbnail(job_id: str, page: int) -> FileResponse:
    """Small PNG of a page, for the page picker."""
    return FileResponse(_run(jobs.thumbnail_path, job_id, page), media_type="image/png")


@router.get("/{job_id}/pages/{page}")
def page_picture(job_id: str, page: int) -> FileResponse:
    """Full PNG of a page homr read (cropped to lines in the Check step)."""
    return FileResponse(_run(jobs.page_picture_path, job_id, page), media_type="image/png")


@router.post("/{job_id}/start")
def start_import(job_id: str, request: StartRequest) -> dict:
    """Start reading the chosen pages in the background."""
    return _run(jobs.start_job, job_id, request.pages)


@router.post("/{job_id}/stop")
def stop_import(job_id: str) -> dict:
    """Stop reading (you can pick pages and start again)."""
    return _run(jobs.stop_job, job_id)


@router.patch("/{job_id}")
def change_import(job_id: str, changes: JobChanges) -> dict:
    """Untick lines (another piece on the same page) or mark measures OK."""
    return _run(
        jobs.update_job,
        job_id,
        changes.excluded_lines,
        changes.ok_keys,
        changes.breaks,
        changes.wrong_keys,
    )


@router.get("/{job_id}/score", response_class=PlainTextResponse)
def import_score(job_id: str) -> PlainTextResponse:
    """The joined score (kept lines only) as MusicXML text."""
    xml = _run(jobs.score_bytes, job_id)
    return PlainTextResponse(xml, media_type="application/vnd.recordare.musicxml+xml")


@router.post("/{job_id}/save", status_code=201)
def save_import(job_id: str, details: SaveRequest) -> dict:
    """Create the song(s) from the checked import: one per piece.

    Args:
        details: Title, composer, source, tags, my_part_id from the Save
            panel (blanks are filled from the music read), and
            ``piece_titles`` for pieces 2, 3, … if the import is split.

    Returns:
        {"songs": [Song, …], "remaining": bool}. With ``piece`` set, only
        that song is saved and the import keeps the others ("remaining"
        True while any are left). The import folder is deleted when
        nothing is left; page pictures and each song's measures to check
        go to ``songs/<id>/scan/``.
    """
    job = _run(jobs.load_job, job_id)
    if job["state"] != jobs.DONE:
        raise HTTPException(409, "Wait until the pages are read.")
    built = _run(jobs.rebuild_score, job)
    xml = built["xml"]
    meta = musicxml_io.read_metadata(xml)
    ranges = built["pieces"]["ranges"]
    if details.piece is not None and details.piece >= len(ranges):
        raise HTTPException(422, f"This import has {len(ranges)} song(s).")
    read_titles = built["pieces"]["titles"]
    if details.piece is not None:
        titles = [""] * len(ranges)
        titles[details.piece] = details.title or read_titles[details.piece] or "Untitled"
    else:
        titles = [details.title or meta.title or "Untitled", *details.piece_titles]
        titles += [
            read_titles[n] or f"{titles[0]} ({n + 1})" for n in range(len(titles), len(ranges))
        ]
    scores = split.split_score(xml, built["pieces"]["starts"], titles)
    whole_check = jobs.check_record(job, built)

    pages = job["pages"]
    default_source = job["filename"] + (
        f" · p.{pages[0]}" if len(pages) == 1 else f" · pp.{pages[0]}–{pages[-1]}"
    )
    source_kind = "pdf" if job["source_type"] == "pdf" else "scan"
    shared = details.model_dump(exclude={"piece_titles", "title", "piece"}, exclude_unset=True)
    created: list[tuple[int, dict]] = []
    with db.open_db() as conn:
        for number, ((first, last), score, title) in enumerate(
            zip(ranges, scores, titles, strict=False)
        ):
            if details.piece is not None and number != details.piece:
                continue
            piece_meta = musicxml_io.read_metadata(score)
            check = scan_check.slice_check(whole_check, first, last)
            filled = songs.SongDetails(
                **shared,
                title=title,
            ).model_copy(
                update={
                    "source_note": details.source_note or default_source,
                    "key_signature": piece_meta.key_signature,
                    "time_signature": piece_meta.time_signature,
                    "my_part_id": details.my_part_id or piece_meta.my_part_id,
                }
            )
            unresolved = any(not f["ok"] for f in check["flags"])
            song_id = songs.create_song_with_score(
                conn, filled, source_kind, score, needs_check=unresolved
            )
            created.append((song_id, check))
        # Inside the transaction: if copying fails, no song is created.
        jobs.keep_scan_with_songs(job_id, created, delete_job=details.piece is None)
    saved = [songs.get_song(song_id) for song_id, _ in created]
    remaining = False
    if details.piece is not None:
        first, last = ranges[details.piece]
        remaining = jobs.mark_saved(job_id, built, first, last, saved[0])
    return {"songs": saved, "remaining": remaining}


@router.delete("/{job_id}", status_code=204)
def discard_import(job_id: str) -> None:
    """Stop and delete an import and its files."""
    _run(jobs.delete_job, job_id)


def _run(function, *args):
    """Call a jobs.* function; turn JobError into a readable 4xx answer.

    Unknown imports answer 404, everything else (bad file, wrong step) 422.
    """
    try:
        return function(*args)
    except JobError as err:
        status = 404 if "Unknown import" in str(err) else 422
        raise HTTPException(status, str(err)) from err
    except json.JSONDecodeError as err:  # damaged job.json
        raise HTTPException(500, f"This import's files are damaged: {err}") from err
