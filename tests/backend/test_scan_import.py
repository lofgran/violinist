"""
test_scan_import.py — Phase 2a: beat check, joining pages, PDF/photo imports,
blank score and "my part".

homr itself is NOT run here (it needs ~130 MB of models and ~20 s per
page). Instead, small hand-written "pages" stand in for homr's output,
so the joining, checking and saving logic is tested quickly. Real-music
accuracy is tested by hand with tools/omr_accuracy.py.

Every test runs in its own temp data folder (conftest.py).
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile

from backend import storage
from backend.api import imports, songs
from backend.db import db
from backend.music import beat_check, blank_score, musicxml_io
from backend.omr import assemble, jobs

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "d_major_scale.musicxml"


@pytest.fixture(autouse=True)
def fresh_db() -> None:
    """Create the database before each test (temp folder from conftest)."""
    db.init_db()


# ---------------------------------------------------------------------
# Tiny MusicXML builders (divisions = 1: a quarter note lasts 1 tick)
# ---------------------------------------------------------------------


def note(step: str = "C", ticks: int = 1, chord: bool = False, grace: bool = False) -> str:
    """One <note>. ticks = length in quarter notes."""
    return (
        "<note>"
        + ("<grace/>" if grace else "")
        + ("<chord/>" if chord else "")
        + f"<pitch><step>{step}</step><octave>5</octave></pitch>"
        + ("" if grace else f"<duration>{ticks}</duration>")
        + "</note>"
    )


def measure(body: str, attrs: str = "", new_line: bool = False) -> str:
    """One <measure> with optional <attributes> content and line-start mark."""
    head = '<print new-system="yes"/>' if new_line else ""
    attributes = f"<attributes>{attrs}</attributes>" if attrs else ""
    return f"<measure>{head}{attributes}{body}</measure>"


START = (
    "<divisions>1</divisions><key><fifths>2</fifths></key>"
    "<time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef>"
)
FULL = note() * 4  # four quarter notes = one 4/4 measure


def score(*measures: str, name: str = "Voice") -> bytes:
    """A one-part score."""
    return (
        '<?xml version="1.0"?><score-partwise version="4.0">'
        f'<part-list><score-part id="P1"><part-name>{name}</part-name></score-part></part-list>'
        f'<part id="P1">{"".join(measures)}</part></score-partwise>'
    ).encode()


# ---------------------------------------------------------------------
# Beat check
# ---------------------------------------------------------------------


def test_beat_check_accepts_full_measures() -> None:
    assert beat_check.check_beats(FIXTURE.read_bytes()) == []
    assert beat_check.check_beats(score(measure(FULL, START), measure(FULL))) == []


def test_beat_check_finds_short_and_long_measures() -> None:
    xml = score(measure(FULL, START), measure(note() * 3), measure(note() * 5), measure(FULL))
    flags = beat_check.check_beats(xml)
    assert [(f.measure, f.found_beats, f.expected_beats, f.kind) for f in flags] == [
        (2, 3.0, 4.0, beat_check.SHORT),
        (3, 5.0, 4.0, beat_check.LONG),
    ]


def test_beat_check_ignores_chords_and_grace_notes_and_counts_voices() -> None:
    chords = note("C") + note("E", chord=True) + note("G", grace=True) + note() * 3
    # Voice 2 written after <backup>: the measure is as long as its longest voice.
    voices = FULL + "<backup><duration>4</duration></backup>" + note("A", ticks=2) * 2
    assert beat_check.check_beats(score(measure(chords, START), measure(voices))) == []


def test_beat_check_marks_pickups() -> None:
    xml = score(measure(note(), START), measure(FULL), measure(note() * 3))
    kinds = [f.kind for f in beat_check.check_beats(xml)]
    assert kinds == [beat_check.PICKUP, beat_check.PICKUP_END]


def test_beat_check_uses_the_time_signature_beat() -> None:
    """6/8 with divisions 2: six eighth notes = 6 beats."""
    attrs = "<divisions>2</divisions><time><beats>6</beats><beat-type>8</beat-type></time>"
    eighths = note(ticks=1) * 6
    assert beat_check.check_beats(score(measure(eighths, attrs))) == []
    flags = beat_check.check_beats(score(measure(eighths, attrs), measure(note(ticks=1) * 5)))
    assert flags[0].found_beats == 5.0 and flags[0].expected_beats == 6.0


# ---------------------------------------------------------------------
# Joining pages (assemble)
# ---------------------------------------------------------------------


def write_page(folder: Path, page: int, xml: bytes, boxes: list[str] | None) -> assemble.PageResult:
    """Save a fake homr page result."""
    stem = folder / f"page-{page:03d}"
    stem.with_suffix(".musicxml").write_bytes(xml)
    if boxes is not None:
        stem.with_suffix(".txt").write_text("\n".join(boxes))
    return assemble.PageResult(
        page, stem.with_suffix(".musicxml"), stem.with_suffix(".txt") if boxes else None
    )


def two_pages(tmp_path: Path) -> list[assemble.PageResult]:
    """Page 3: two lines (2 + 1 measures). Page 4: one line that changes to 3/4."""
    page3 = score(measure(FULL, START), measure(note() * 3), measure(FULL, new_line=True))
    page4 = score(measure(note() * 3, START.replace("<beats>4", "<beats>3")), measure(note() * 3))
    return [
        # rows: grand? cx cy w h — listed bottom line first to test sorting
        write_page(tmp_path, 3, page3, ["0 0.5 0.6 0.8 0.1", "0 0.5 0.2 0.8 0.1"]),
        write_page(tmp_path, 4, page4, ["0 0.5 0.3 0.8 0.1"]),
    ]


def test_assemble_joins_pages_into_numbered_lines(tmp_path: Path) -> None:
    xml, lines, keys = assemble.assemble(two_pages(tmp_path), set(), "Gavotte")
    assert [(ln.page, ln.index, ln.first_measure, ln.last_measure) for ln in lines] == [
        (3, 0, 1, 2),
        (3, 1, 3, 3),
        (4, 0, 4, 5),
    ]
    assert keys == ["p3m1", "p3m2", "p3m3", "p4m1", "p4m2"]
    # Boxes are sorted top to bottom and padded by 0.6 staff heights.
    top, second = lines[0].box, lines[1].box
    assert top[1] == pytest.approx(0.15 - 0.06) and second[1] == pytest.approx(0.55 - 0.06)

    meta = musicxml_io.read_metadata(xml)
    assert meta.title == "Gavotte" and meta.measure_count == 5
    assert meta.part_names == ["Violin"]  # homr's generic "Voice" renamed
    flags = beat_check.check_beats(xml)
    assert [f.measure for f in flags] == [2]  # page 4's 3/4 measures are fine


def test_assemble_leaves_out_unticked_lines_and_carries_the_key(tmp_path: Path) -> None:
    pages = two_pages(tmp_path)
    xml, lines, keys = assemble.assemble(pages, {(3, 0)}, "x")
    assert keys == ["p3m3", "p4m1", "p4m2"]
    assert lines[0].included is False and lines[0].first_measure is None
    assert lines[1].first_measure == 1
    meta = musicxml_io.read_metadata(xml)
    # The kept line had no <attributes> of its own: key/time/clef were carried over.
    assert meta.key_signature == "D major" and meta.time_signature == "4/4"
    assert beat_check.check_beats(xml) == []


def test_assemble_without_boxes_still_works(tmp_path: Path) -> None:
    page = write_page(tmp_path, 1, score(measure(FULL, START)), None)
    _, lines, _ = assemble.assemble([page], set(), "x")
    assert lines[0].box is None


# ---------------------------------------------------------------------
# Import jobs (upload, pages, check, save) with a pretend homr
# ---------------------------------------------------------------------


def make_pdf(pages: int) -> bytes:
    """A blank PDF with ``pages`` pages (pypdfium2 can create PDFs too)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument.new()
    for _ in range(pages):
        pdf.new_page(595, 842)  # A4 in points
    buffer = io.BytesIO()
    pdf.save(buffer)
    pdf.close()
    return buffer.getvalue()


def pretend_homr_read(job_id: str, tmp_path: Path) -> None:
    """Put fake page results in the job folder and mark it read (DONE)."""
    job = jobs.load_job(job_id)
    pages_dir = jobs.job_dir(job_id) / "pages"
    pages_dir.mkdir(exist_ok=True)
    for result in two_pages(tmp_path):
        stem = f"page-{result.page:03d}"
        (pages_dir / f"{stem}.musicxml").write_bytes(result.xml_path.read_bytes())
        (pages_dir / f"{stem}.txt").write_bytes(result.boxes_path.read_bytes())
        (pages_dir / f"{stem}.png").write_bytes(b"png")
    job.update(
        state=jobs.DONE,
        pages=[3, 4],
        page_status={"3": {"status": "done"}, "4": {"status": "done"}},
    )
    jobs._save_job(job)


def test_pdf_upload_counts_pages_and_makes_thumbnails() -> None:
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(5)), filename="Book 1.pdf")])
    assert job["state"] == jobs.CHOOSING and job["page_count"] == 5
    thumb = jobs.thumbnail_path(job["id"], 2)
    assert thumb.read_bytes().startswith(b"\x89PNG")
    with pytest.raises(HTTPException) as err:
        imports.page_thumbnail(job["id"], 9)
    assert err.value.status_code == 422
    assert [j["id"] for j in imports.list_imports()] == [job["id"]]


def test_upload_refuses_other_files() -> None:
    with pytest.raises(HTTPException) as err:
        imports.create_import([UploadFile(io.BytesIO(b"x"), filename="notes.docx")])
    assert err.value.status_code == 422
    with pytest.raises(HTTPException):
        imports.create_import([UploadFile(io.BytesIO(b"not a pdf"), filename="x.pdf")])
    assert list(storage.imports_dir().iterdir()) == []  # nothing left behind


def test_unknown_or_sneaky_job_ids_are_404() -> None:
    for bad in ("abc", "../../etc", "0123456789ab"):
        with pytest.raises(HTTPException) as err:
            imports.get_import(bad)
        assert err.value.status_code == 404


def test_start_checks_pages() -> None:
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(3)), filename="a.pdf")])
    with pytest.raises(HTTPException):
        imports.start_import(job["id"], imports.StartRequest(pages=[7]))


def test_check_step_and_save_create_a_song(tmp_path: Path) -> None:
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(5)), filename="Suzuki 1.pdf")])
    pretend_homr_read(job["id"], tmp_path)

    view = imports.get_import(job["id"])
    result = view["result"]
    assert len(result["lines"]) == 3 and result["kept_measures"] == 5
    assert [(f["measure"], f["key"], f["ok"]) for f in result["flags"]] == [(2, "p3m2", False)]

    # Untick page 4's line (another piece) and mark the short measure OK.
    view = imports.change_import(
        job["id"], imports.JobChanges(excluded_lines=[[4, 0]], ok_keys=["p3m2"])
    )
    assert view["result"]["kept_measures"] == 3
    assert view["result"]["flags"][0]["ok"] is True

    song = imports.save_import(job["id"], imports.SaveRequest(title="Lightly Row"))["songs"][0]
    assert song["source_kind"] == "pdf" and song["needs_check"] is False
    assert song["source_note"] == "Suzuki 1.pdf · pp.3–4"
    assert song["my_part_id"] == "P1"
    assert not jobs.job_dir(job["id"]).exists()  # import folder cleaned up

    check = songs.get_check(song["id"])
    assert check["pages"] == [3] and len(check["lines"]) == 2
    assert (storage.scan_dir(song["id"]) / "page-003.png").is_file()
    assert musicxml_io.read_metadata(storage.score_path(song["id"]).read_bytes()).measure_count == 3


def test_unresolved_flags_mark_the_song_needs_check(tmp_path: Path) -> None:
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(5)), filename="b.pdf")])
    pretend_homr_read(job["id"], tmp_path)
    song = imports.save_import(job["id"], imports.SaveRequest())["songs"][0]
    assert song["needs_check"] is True and song["title"] == "b"
    # "✗ Wrong" keeps it (still to fix); OK later (Check scan) clears it.
    check = songs.update_check(song["id"], songs.CheckChanges(ok_keys=[], wrong_keys=["p3m2"]))
    assert check["flags"][0]["wrong"] is True and check["flags"][0]["ok"] is False
    assert songs.get_song(song["id"])["needs_check"] is True
    songs.update_check(song["id"], songs.CheckChanges(ok_keys=["p3m2"]))
    assert songs.get_song(song["id"])["needs_check"] is False


def test_wrong_marks_in_the_import_travel_with_the_song(tmp_path: Path) -> None:
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(5)), filename="w.pdf")])
    pretend_homr_read(job["id"], tmp_path)
    view = imports.change_import(job["id"], imports.JobChanges(wrong_keys=["p3m2"]))
    assert [(f["ok"], f["wrong"]) for f in view["result"]["flags"]] == [(False, True)]
    song = imports.save_import(job["id"], imports.SaveRequest())["songs"][0]
    assert song["needs_check"] is True
    assert songs.get_check(song["id"])["flags"][0]["wrong"] is True


def test_save_before_reading_is_refused() -> None:
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(1)), filename="c.pdf")])
    with pytest.raises(HTTPException) as err:
        imports.save_import(job["id"], imports.SaveRequest(title="x"))
    assert err.value.status_code == 409


def test_jobs_cut_off_mid_read_are_marked_stopped() -> None:
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(1)), filename="d.pdf")])
    stored = jobs.load_job(job["id"])
    stored["state"] = jobs.READING
    jobs._save_job(stored)
    jobs.recover_jobs()
    assert jobs.load_job(job["id"])["state"] == jobs.STOPPED


def test_imports_are_not_backed_up() -> None:
    imports.create_import([UploadFile(io.BytesIO(make_pdf(1)), filename="e.pdf")])
    import zipfile

    info = storage.make_backup()
    with zipfile.ZipFile(info.path) as zf:
        assert not [n for n in zf.namelist() if n.startswith("imports/")]


def test_progress_view_follows_homr_messages() -> None:
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(4)), filename="f.pdf")])
    job_id = job["id"]
    stored = jobs.load_job(job_id)
    stored.update(state=jobs.READING, pages=[1, 2])
    jobs._save_job(stored)
    jobs._live[job_id] = {"subprocess": None, "progress": jobs._empty_progress(2)}
    try:
        jobs._handle_event(job_id, json.dumps({"event": "page_start", "page": 1}))
        jobs._apply_homr_message(job_id, "Found 8 connected staffs (after merging ...)")
        jobs._apply_homr_message(job_id, "Running TrOmr inference on staff image 3")
        progress = imports.get_import(job_id)["progress"]
        assert progress["label"] == "Reading page 1 of 2 (p. 1)"
        assert progress["detail"] == "Reading line 4 of 8"
        assert 0.25 < progress["fraction"] < 0.32  # (0.25 + 0.65 * 4/8) / 2
    finally:
        jobs._live.pop(job_id, None)


# ---------------------------------------------------------------------
# Blank score and "my part"
# ---------------------------------------------------------------------


def test_blank_score_is_valid_and_full() -> None:
    xml = blank_score.make_blank_score(
        "Study", key_fifths=-3, key_mode="minor", beats=6, beat_type=8
    )
    meta = musicxml_io.read_metadata(xml)
    assert (meta.key_signature, meta.time_signature, meta.measure_count) == ("C minor", "6/8", 16)
    assert meta.tempo_bpm == 80
    assert beat_check.check_beats(xml) == []


def test_blank_score_route_creates_a_song() -> None:
    song = songs.create_blank_song(songs.BlankScoreRequest(title="My étude", measures=8))
    assert song["source_kind"] == "app" and song["has_score"] is True
    assert song["key_signature"] == "C major" and song["time_signature"] == "4/4"
    assert song["target_tempo_bpm"] == 80
    with pytest.raises(ValueError):
        songs.BlankScoreRequest(title="x", beat_type=3)


def test_my_part_prefers_the_violin() -> None:
    parts = [{"id": "P1", "name": "Piano"}, {"id": "P2", "name": "Violino I"}]
    assert musicxml_io.default_part_id(parts) == "P2"
    assert musicxml_io.default_part_id([{"id": "P1", "name": "Flute"}]) == "P1"
    assert musicxml_io.default_part_id([]) is None


def test_my_part_is_saved_and_editable() -> None:
    song = songs.import_song(
        UploadFile(io.BytesIO(FIXTURE.read_bytes()), filename="scale.musicxml"), "{}"
    )
    assert song["my_part_id"] == "P1"
    changed = songs.update_song(song["id"], songs.SongDetails(my_part_id="P2"))
    assert changed["my_part_id"] == "P2"


def test_thumbnails_survive_many_requests_at_once() -> None:
    """The page picker asks for many thumbnails in parallel (PDFium isn't thread-safe)."""
    from concurrent.futures import ThreadPoolExecutor

    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(12)), filename="g.pdf")])
    with ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(lambda n: jobs.thumbnail_path(job["id"], n), range(1, 13)))
    assert all(p.read_bytes().startswith(b"\x89PNG") for p in paths)
