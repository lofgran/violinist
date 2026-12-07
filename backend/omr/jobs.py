"""
omr/jobs.py — PDF / photo imports: from upload to a song in the Library.

What it does (one "import job" per upload):
    1. ``create_job``     saves the upload in ``~/Violinist/imports/<job_id>/``
                          and counts its pages. Nothing is read yet.
    2. ``start_job``      you picked pages; homr reads them in a separate
                          process (``homr_worker.py``), one job at a time.
                          ``job_view`` reports progress for the progress bar:
                          model download (first time only), then page by
                          page and line by line.
    3. ``job_view``       when done: the lines of music found, matched to
                          their place on each page, plus measures whose
                          beats don't add up (``beat_check``).
                          The music is cleaned up on the way: triplet
                          mistakes repaired when the beats prove it
                          (``rhythm_repair``) and eighths/sixteenths beamed
                          (``beams``). A final bar line in the middle
                          suggests a new piece starts there (``split``).
    4. ``update_job``     untick lines, mark measures OK, choose where new
                          pieces start.
    5. save (``backend/api/imports.py``) creates one song per piece and
                          ``keep_scan_with_songs`` keeps the page pictures +
                          check list in ``songs/<id>/scan/``, then deletes
                          the job folder.

Files in a job folder::

    job.json          state, chosen pages, unticked lines, measures marked OK
    request.json      what the worker should read (written by start_job)
    source.pdf        the uploaded PDF (or photos/photo-01.jpg, ...)
    thumbs/007.png    small page pictures for the page picker
    pages/page-007.*  homr's results per page (see homr_worker.py)
    score.musicxml    all chosen pages joined (rebuilt on every change)
    worker.log        homr's own messages, for troubleshooting

Why jobs live on disk (not only in memory): a 30-page import takes a
while; if you close the tab, the job is still there when you come back.
If the server itself stops mid-read, the job is marked "stopped" on the
next start and can be started again.

Key dependencies: pypdfium2 (page count + thumbnails), the standard
library (subprocess, threading, json). homr runs in the worker process.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from backend import storage
from backend.music import beams, musicxml_io, rhythm_repair, score_tree
from backend.omr import assemble, scan_check

# Repo root (the folder above backend/): the worker runs from here so
# "python -m backend.omr.homr_worker" finds the backend package.
REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# File types we accept. Photos: what phones and scanners save.
PDF_SUFFIX = ".pdf"
PHOTO_SUFFIXES = (".png", ".jpg", ".jpeg")

# Upload limits. A scanned 300-page method book is ~30-100 MB.
MAX_PDF_BYTES = 300 * 1024 * 1024  # 300 MB
MAX_PHOTO_BYTES = 40 * 1024 * 1024  # 40 MB per photo
MAX_PHOTOS = 40  # photos per import
MAX_PAGES_PER_READ = 40  # pages read in one go (~10-20 min on a laptop)

# Page picker thumbnails: width in pixels (shown at ~120 px, sharp on Retina).
THUMB_WIDTH_PX = 240

# Approximate size of homr's models, in MB, for "will download ~N MB".
# (51 MB segmentation + 46 MB encoder + 36 MB decoder, measured 2026-12-06.)
MODEL_DOWNLOAD_MB = 133

# Job states, in the order a job normally goes through them.
CHOOSING = "choosing"  # uploaded; waiting for you to pick pages
QUEUED = "queued"  # waiting for another import to finish
DOWNLOADING = "downloading"  # first run: fetching homr's models
READING = "reading"  # homr is reading pages
DONE = "done"  # ready to check and save
FAILED = "failed"  # nothing usable came out (message in "error")
STOPPED = "stopped"  # you pressed Stop, or the app closed mid-read
RUNNING_STATES = (QUEUED, DOWNLOADING, READING)

# Job ids: 12 random hex characters, also the folder name.
JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{12}$")

# Only one homr process at a time: it already uses every CPU core.
_one_at_a_time = threading.Lock()

# PDFium (the PDF library inside pypdfium2) must not be used by two
# threads at once: the page picker asks for many thumbnails in parallel,
# and FastAPI answers each in its own thread. Everything PDFium does in
# the server goes through this lock.
_pdfium_lock = threading.Lock()

# Live progress of running jobs, kept in memory (changes many times per
# second while homr works; job.json is only written on page events).
# job_id -> {"subprocess": Popen, "progress": dict}
_live: dict[str, dict] = {}
_live_lock = threading.Lock()


class JobError(ValueError):
    """A problem to show the user as-is (bad file, unknown job, wrong step)."""


# ---------------------------------------------------------------------
# 1. Create
# ---------------------------------------------------------------------


def create_job(files: list[tuple[str, bytes]]) -> dict:
    """Save an upload as a new import job.

    Args:
        files: [(file name, bytes)]. Either one PDF, or 1+ photos
            (PNG/JPEG; each photo = one page, in the order given).

    Returns:
        The job view (see ``job_view``), state CHOOSING.

    Raises:
        JobError: wrong file type, too big, unreadable PDF.
    """
    if not files:
        raise JobError("Choose a PDF or one or more photos of the music.")
    names = [name.lower() for name, _ in files]
    is_pdf = len(files) == 1 and names[0].endswith(PDF_SUFFIX)
    if not is_pdf and not all(n.endswith(PHOTO_SUFFIXES) for n in names):
        raise JobError("Choose one PDF, or photos (.jpg / .png). Not both at once.")
    if not is_pdf and len(files) > MAX_PHOTOS:
        raise JobError(f"Up to {MAX_PHOTOS} photos at a time, please.")

    job_id = secrets.token_hex(6)
    folder = job_dir(job_id)
    folder.mkdir(parents=True)
    try:
        if is_pdf:
            name, data = files[0]
            if len(data) > MAX_PDF_BYTES:
                raise JobError("This PDF is over 300 MB. Split it, or export fewer pages.")
            (folder / "source.pdf").write_bytes(data)
            page_count = _pdf_page_count(folder / "source.pdf")
            job = _new_job(job_id, name, "pdf", page_count)
            job["source_file"] = "source.pdf"
        else:
            photos_dir = folder / "photos"
            photos_dir.mkdir()
            photos = []
            for i, (name, data) in enumerate(files, start=1):
                if len(data) > MAX_PHOTO_BYTES:
                    raise JobError(f"{name} is over 40 MB.")
                target = photos_dir / f"photo-{i:02d}{Path(name).suffix.lower()}"
                target.write_bytes(data)
                photos.append(target.relative_to(folder).as_posix())
            label = files[0][0] if len(files) == 1 else f"{len(files)} photos"
            job = _new_job(job_id, label, "photos", len(photos))
            job["photos"] = photos
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    _save_job(job)
    return job_view(job_id)


def _new_job(job_id: str, filename: str, source_type: str, page_count: int) -> dict:
    """The starting contents of job.json."""
    return {
        "id": job_id,
        "filename": filename,  # what you uploaded, e.g. "Suzuki Book 1.pdf"
        "source_type": source_type,  # "pdf" | "photos"
        "page_count": page_count,  # pages in the PDF / number of photos
        "state": CHOOSING,
        "error": None,  # message when FAILED / STOPPED
        "pages": [],  # chosen 1-based page numbers, in reading order
        "page_status": {},  # "7" -> {"status": "done"|"skipped", "reason": str|None}
        "excluded_lines": [],  # [[page, line index]] unticked in the Check step
        "ok_keys": [],  # measures marked OK, by source key ("p7m3")
        "wrong_keys": [],  # measures marked "✗ Wrong" (to fix in the Editor)
        "breaks": None,  # source keys where new pieces start; None = use the suggestions
        "saved_lines": [],  # [[page, line index]] of songs already saved from this import
        "saved_songs": [],  # [{"id", "title"}] songs already saved from this import
        "seconds_per_page": None,  # measured speed, for the time estimate
        "created_at": _now(),
        "updated_at": _now(),
    }


def _pdf_page_count(pdf_path: Path) -> int:
    """Number of pages in a PDF. Raises JobError if it can't be opened."""
    import pypdfium2 as pdfium

    with _pdfium_lock:
        try:
            pdf = pdfium.PdfDocument(str(pdf_path))
        except pdfium.PdfiumError as err:
            raise JobError("This PDF can't be opened (damaged or password-protected).") from err
        try:
            count = len(pdf)
        finally:
            pdf.close()
    if count == 0:
        raise JobError("This PDF has no pages.")
    return count


# ---------------------------------------------------------------------
# Page thumbnails and pictures
# ---------------------------------------------------------------------


def thumbnail_path(job_id: str, page: int) -> Path:
    """Small PNG of one page for the page picker (made on first request).

    Raises:
        JobError: unknown job or page.
    """
    job = load_job(job_id)
    _check_page(job, page)
    out = job_dir(job_id) / "thumbs" / f"{page:03d}.png"
    if out.is_file():
        return out
    out.parent.mkdir(exist_ok=True)
    if job["source_type"] == "pdf":
        import pypdfium2 as pdfium

        with _pdfium_lock:
            if out.is_file():  # another request made it while we waited
                return out
            pdf = pdfium.PdfDocument(str(job_dir(job_id) / job["source_file"]))
            try:
                pdf_page = pdf[page - 1]
                scale = THUMB_WIDTH_PX / pdf_page.get_width()  # PDF width is in points
                image = pdf_page.render(scale=scale).to_pil()
            finally:
                pdf.close()
        # Save under a temporary name, then rename: a half-written file is never served.
        partial = out.with_suffix(".partial.png")
        image.save(partial)
        partial.replace(out)
    else:
        from PIL import Image  # Pillow: installed with pypdfium2/homr

        with Image.open(job_dir(job_id) / job["photos"][page - 1]) as image:
            image.thumbnail((THUMB_WIDTH_PX, THUMB_WIDTH_PX * 2))
            image.convert("RGB").save(out)
    return out


def page_picture_path(job_id: str, page: int) -> Path:
    """Full-size picture of a page homr read (``pages/page-007.png``).

    Raises:
        JobError: unknown job/page, or the page hasn't been read yet.
    """
    job = load_job(job_id)
    _check_page(job, page)
    path = job_dir(job_id) / "pages" / f"page-{page:03d}.png"
    if not path.is_file():
        raise JobError("That page hasn't been read yet.")
    return path


def _check_page(job: dict, page: int) -> None:
    """Raise JobError unless ``page`` is between 1 and the page count."""
    if not 1 <= page <= job["page_count"]:
        raise JobError(f"Page {page} doesn't exist (this file has {job['page_count']}).")


# ---------------------------------------------------------------------
# 2. Start / stop reading
# ---------------------------------------------------------------------


def start_job(job_id: str, pages: list[int]) -> dict:
    """Start reading the chosen pages in the background.

    Args:
        pages: 1-based page numbers, in reading order (duplicates dropped).

    Returns:
        The job view (state QUEUED, then DOWNLOADING/READING).

    Raises:
        JobError: no/too many pages, bad page numbers, already running.
    """
    job = load_job(job_id)
    if job["state"] in RUNNING_STATES:
        raise JobError("This import is already being read.")
    pages = list(dict.fromkeys(pages))  # drop repeats, keep order
    if not pages:
        raise JobError("Choose at least one page.")
    if len(pages) > MAX_PAGES_PER_READ:
        raise JobError(f"Up to {MAX_PAGES_PER_READ} pages at a time, please (one piece or two).")
    for page in pages:
        _check_page(job, page)

    folder = job_dir(job_id)
    # Start clean: results from an earlier, different page choice are dropped.
    for stale in ("pages", "score.musicxml"):
        target = folder / stale
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()

    request = {"source_type": job["source_type"], "pages": pages}
    if job["source_type"] == "pdf":
        request["source_file"] = job["source_file"]
    else:
        request["photos"] = job["photos"]
    (folder / "request.json").write_text(json.dumps(request, indent=2))

    job.update(
        state=QUEUED,
        error=None,
        pages=pages,
        page_status={},
        excluded_lines=[],
        ok_keys=[],
        wrong_keys=[],
        breaks=None,
        started_at=_now(),
    )
    _save_job(job)
    with _live_lock:
        _live[job_id] = {"subprocess": None, "progress": _empty_progress(len(pages))}
    threading.Thread(target=_run_worker, args=(job_id,), daemon=True).start()
    return job_view(job_id)


def stop_job(job_id: str) -> dict:
    """Stop reading. Pages already read are dropped; you can start again.

    Returns:
        The job view (state STOPPED).
    """
    job = load_job(job_id)
    with _live_lock:
        live = _live.get(job_id)
        if live:
            live["stop_requested"] = True
            proc = live.get("subprocess")
            if proc and proc.poll() is None:
                proc.terminate()  # the worker thread notices and records STOPPED
    waiting = live is not None and live.get("subprocess") is None
    if job["state"] in RUNNING_STATES and (live is None or waiting):
        # Not started yet (queued) or nothing running: stop right away.
        _finish(job_id, STOPPED, "Stopped.")
    return job_view(job_id)


def _run_worker(job_id: str) -> None:
    """Background thread: run homr_worker.py for one job and follow its progress.

    Waits for any other import to finish first (``_one_at_a_time``).
    Side effects: updates job.json and ``_live``; writes worker.log.
    """
    try:
        with _one_at_a_time:
            _run_worker_now(job_id)
    except JobError:
        pass  # the import was deleted while it ran; nothing left to update


def _run_worker_now(job_id: str) -> None:
    """Body of ``_run_worker``, run while holding ``_one_at_a_time``."""
    with _live_lock:
        live = _live.get(job_id)
        cancelled = live is None or live.get("stop_requested")
    if cancelled:
        _finish(job_id, STOPPED, "Stopped.")
        return
    folder = job_dir(job_id)
    with open(folder / "worker.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "backend.omr.homr_worker", str(folder)],
            cwd=REPO_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        with _live_lock:
            live["subprocess"] = proc
        # homr's own messages (stderr) are read in a second thread so
        # neither pipe can fill up and block the worker.
        reader = threading.Thread(
            target=_follow_homr_messages, args=(job_id, proc, log), daemon=True
        )
        reader.start()
        for line in proc.stdout:
            _handle_event(job_id, line)
        proc.wait()
        reader.join(timeout=5)

    with _live_lock:
        stopped = bool(_live.get(job_id, {}).get("stop_requested"))
    job = load_job(job_id)
    if stopped:
        _finish(job_id, STOPPED, "Stopped.")
    elif job["state"] == FAILED:
        pass  # already recorded (e.g. model download failed)
    elif not any(s["status"] == "done" for s in job["page_status"].values()):
        reason = (
            "homr couldn't find music on the chosen pages."
            if proc.returncode == 0
            else "The music reader stopped unexpectedly. See worker.log in the import folder."
        )
        _finish(job_id, FAILED, reason)
    else:
        _finish(job_id, DONE, None)


def _handle_event(job_id: str, line: str) -> None:
    """Apply one JSON progress event from the worker (see homr_worker.emit)."""
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return  # not ours (a library printed to stdout); ignore
    kind = event.get("event")
    page = event.get("page")
    with _live_lock:
        progress = _live[job_id]["progress"]
        if kind == "models_check":
            progress["stage"] = DOWNLOADING
        elif kind in ("models_ready", "start"):
            progress["stage"] = READING
        elif kind == "page_start":
            progress.update(
                page=page, page_started=time.monotonic(), staff=0, staff_count=0, step="drawing"
            )
        elif kind == "page_rendered":
            progress["step"] = "finding"
        elif kind == "page_text":
            progress["step"] = "words"
    if kind == "models_check":
        _set_state(job_id, DOWNLOADING)
    elif kind == "start":
        _set_state(job_id, READING)
    elif kind == "models_failed":
        _finish(
            job_id,
            FAILED,
            "Couldn't download the music reader's models. Check the internet "
            f"connection and try again. ({event.get('reason')})",
        )
    elif kind in ("page_done", "page_failed"):
        job = load_job(job_id)
        status = "done" if kind == "page_done" else "skipped"
        job["page_status"][str(page)] = {"status": status, "reason": event.get("reason")}
        with _live_lock:
            progress = _live[job_id]["progress"]
            progress["pages_finished"] += 1
            started = progress.get("page_started")
            if started and status == "done":
                took = time.monotonic() - started
                progress["page_seconds"].append(took)
                job["seconds_per_page"] = round(
                    sum(progress["page_seconds"]) / len(progress["page_seconds"]), 1
                )
        _save_job(job)


# homr's own progress lines on stderr (see homr/main.py, download_utils.py).
_DOWNLOAD_START = re.compile(r"Downloading (\d+) models")
_DOWNLOAD_MODEL = re.compile(r"^Downloading (\S+)$")
_DOWNLOAD_MB = re.compile(r"Downloaded (\d+) of (\d+) MB")
_STAFF_COUNT = re.compile(r"Found (\d+) connected staffs")
_STAFF_STEP = re.compile(r"Running TrOmr inference on staff image (\d+)")


def _follow_homr_messages(job_id: str, proc: subprocess.Popen, log) -> None:
    """Read homr's messages (stderr) into worker.log and the live progress.

    homr redraws its download line with "\\r" instead of starting a new
    line, so we split on both "\\r" and "\\n".
    """
    buffer = ""
    while True:
        chunk = proc.stderr.read(512)
        if not chunk:
            break
        log.write(chunk)
        buffer += chunk
        *complete, buffer = re.split(r"[\r\n]", buffer)
        for text in complete:
            _apply_homr_message(job_id, text.strip())
    log.flush()


def _apply_homr_message(job_id: str, text: str) -> None:
    """Move the live progress forward from one homr message."""
    if not text:
        return
    with _live_lock:
        live = _live.get(job_id)
        if live is None:
            return
        progress = live["progress"]
        if match := _DOWNLOAD_START.search(text):
            progress["models_total"] = int(match.group(1))
            progress["models_done"] = -1  # becomes 0 on the first "Downloading <name>"
        elif (match := _DOWNLOAD_MODEL.match(text)) and progress.get("models_total"):
            progress["models_done"] += 1
            progress["download_mb"], progress["download_total_mb"] = 0, None
        elif match := _DOWNLOAD_MB.search(text):
            progress["download_mb"] = int(match.group(1))
            progress["download_total_mb"] = int(match.group(2))
        elif match := _STAFF_COUNT.search(text):
            progress["staff_count"] = int(match.group(1))
            progress["step"] = "reading"
        elif match := _STAFF_STEP.search(text):
            progress["staff"] = int(match.group(1)) + 1  # homr counts from 0
            progress["step"] = "reading"


def _empty_progress(page_total: int) -> dict:
    """Starting live progress for a job reading ``page_total`` pages."""
    return {
        "stage": QUEUED,
        "page": None,  # page number being read
        "pages_finished": 0,
        "page_total": page_total,
        "step": None,  # "drawing" | "finding" | "reading" (lines)
        "staff": 0,  # lines read on this page so far
        "staff_count": 0,  # lines found on this page
        "page_started": None,
        "page_seconds": [],  # time each finished page took
        "models_total": 0,
        "models_done": 0,
        "download_mb": 0,
        "download_total_mb": None,
    }


def _progress_view(job: dict) -> dict | None:
    """Turn live progress into what the progress bar shows.

    Returns:
        {"fraction": 0..1, "label": str, "detail": str, "seconds_left": int|None,
         "download": None | {"fraction", "label"}}, or None if not running.
    """
    with _live_lock:
        live = _live.get(job["id"])
        progress = dict(live["progress"]) if live else None
    if progress is None or job["state"] not in RUNNING_STATES:
        return None

    download = None
    if progress["models_total"]:
        total = progress["models_total"]
        done = max(progress["models_done"], 0)
        part = (
            progress["download_mb"] / progress["download_total_mb"]
            if progress["download_total_mb"]
            else 0.0
        )
        mb = progress["download_mb"]
        of = progress["download_total_mb"] or "?"
        download = {
            "fraction": round(min(1.0, (done + part) / total), 3),
            "label": f"Downloading the music reader (one time only), part {done + 1} of "
            f"{total}: {mb} of {of} MB",
        }
        if job["state"] == READING:
            download = None  # finished

    page_total = progress["page_total"] or 1
    within = 0.0  # how far into the current page, 0..1
    if progress["step"] == "finding":
        within = 0.15  # page drawn; finding staffs (~15% of a page's time)
    elif progress["step"] == "reading" and progress["staff_count"]:
        within = 0.25 + 0.65 * progress["staff"] / progress["staff_count"]
    elif progress["step"] == "words":
        within = 0.9  # last ~10% of a page: reading its printed text
    fraction = min(1.0, (progress["pages_finished"] + within) / page_total)

    number = min(progress["pages_finished"] + 1, page_total)
    label = f"Reading page {number} of {page_total}"
    if progress["page"]:
        label += f" (p. {progress['page']})"
    detail = {
        "drawing": "Preparing the page…",
        "finding": "Finding the lines of music…",
        "words": "Reading fingerings and words…",
        "reading": f"Reading line {max(progress['staff'], 1)} of {progress['staff_count']}",
    }.get(progress["step"] or "", "")
    if job["state"] == QUEUED:
        label, detail = "Waiting for another import to finish…", ""
    elif job["state"] == DOWNLOADING:
        label, detail = "Getting the music reader ready…", ""

    seconds_left = None
    if progress["page_seconds"]:
        per_page = sum(progress["page_seconds"]) / len(progress["page_seconds"])
        seconds_left = int(per_page * (page_total - progress["pages_finished"] - within))
    return {
        "fraction": round(fraction, 3),
        "label": label,
        "detail": detail,
        "seconds_left": seconds_left,
        "download": download,
    }


def _set_state(job_id: str, state: str) -> None:
    """Record a new state in job.json."""
    job = load_job(job_id)
    if job["state"] != state:
        job["state"] = state
        _save_job(job)


def _finish(job_id: str, state: str, error: str | None) -> None:
    """Record the final state and forget the live progress."""
    job = load_job(job_id)
    job.update(state=state, error=error)
    _save_job(job)
    with _live_lock:
        _live.pop(job_id, None)
    if state == DONE:
        rebuild_score(job)


def recover_jobs() -> None:
    """On server start: mark jobs that were mid-read as stopped.

    Their worker process ended with the old server, so they can't finish.
    """
    folder = storage.imports_dir()
    if not folder.is_dir():
        return
    for job_file in folder.glob("*/job.json"):
        try:
            job = json.loads(job_file.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if job.get("state") in RUNNING_STATES:
            job.update(state=STOPPED, error="Stopped when the app closed. Start it again.")
            job_file.write_text(json.dumps(job, indent=2))


# ---------------------------------------------------------------------
# 3. Results: joined score, lines, measures to check
# ---------------------------------------------------------------------


def _page_results(job: dict) -> list[assemble.PageResult]:
    """homr's results for pages that were read, in reading order."""
    pages_dir = job_dir(job["id"]) / "pages"
    results = []
    for page in job["pages"]:
        if job["page_status"].get(str(page), {}).get("status") != "done":
            continue
        stem = f"page-{page:03d}"
        xml = pages_dir / f"{stem}.musicxml"
        if xml.is_file():
            boxes = pages_dir / f"{stem}.txt"
            picture = pages_dir / f"{stem}.png"
            results.append(
                assemble.PageResult(
                    page,
                    xml,
                    boxes if boxes.is_file() else None,
                    picture if picture.is_file() else None,
                )
            )
    return results


def rebuild_score(job: dict) -> dict:
    """Join the read pages (minus unticked lines), clean up, find what to check.

    Steps: join pages (``assemble``) → repair triplet mistakes the beats
    prove (``rhythm_repair``) → add beams (``beams``) → list measures to
    check (``scan_check``) → find where new pieces start (``split``).

    Side effects: writes ``score.musicxml`` in the job folder.

    Returns:
        {"lines", "flags", "pieces", "xml", "measure_keys"}; pieces: see ``_pieces``.
    """
    excluded = {(int(p), int(i)) for p, i in job["excluded_lines"]}
    saved = {(int(p), int(i)) for p, i in job.get("saved_lines", [])}
    xml, lines, keys = assemble.assemble(
        _page_results(job), excluded | saved, fallback_title=_title_from_filename(job["filename"])
    )
    line_dicts = [line.to_dict() | {"saved": (line.page, line.index) in saved} for line in lines]
    if not keys:
        raise ValueError("Every line of this import is saved or left out.")
    # Pieces first: a misread time signature is fixed per piece, not across two.
    suggested = scan_check.piece_suggestions(xml, line_dicts, keys)
    pieces = _pieces(job, suggested, keys, line_dicts, xml)
    root = score_tree.parse(xml)
    fixes = rhythm_repair.repair_time_signatures(root, pieces["starts"])
    # Add a triplet only where the scan shows a "3" (marks.py); otherwise a
    # misread measure would get a made-up triplet instead of a check flag.
    hinted = {
        keys.index(key) + 1
        for line in line_dicts
        for key in (line.get("marks") or {}).get("triplet_keys", [])
        if key in keys
    }
    fixes += rhythm_repair.repair_triplets(root, add_allowed=hinted)
    tuplets = rhythm_repair.tuplet_measures(root)
    beams.add_beams(root)
    xml = score_tree.to_bytes(root)
    (job_dir(job["id"]) / "score.musicxml").write_bytes(xml)
    flags = scan_check.build_flags(
        xml,
        keys,
        set(job["ok_keys"]),
        fixes,
        tuplets,
        pieces["starts"],
        wrong_keys=set(job.get("wrong_keys", [])),  # older jobs have none
    )
    return {
        "lines": line_dicts,
        "flags": flags,
        "pieces": pieces,
        "xml": xml,
        "measure_keys": keys,
    }


def _pieces(
    job: dict, suggested: list[dict], keys: list[str], lines: list[dict], xml: bytes
) -> dict:
    """Where the music splits into separate pieces (songs), and their titles.

    Args:
        suggested: ``scan_check.piece_suggestions`` results.

    Returns:
        {"suggested": [{"start_measure", "key", "reason", "likely", "title"}],
         "starts": [17, …],    measure numbers where a new song starts (active)
         "ranges": [[1, 16], [17, 30]],   first/last measure of each song
         "titles": ["Lightly Row", "Song of the Wind"]}   read from the page (or "")
        Active starts = your choice (job "breaks", by source key) if you
        changed it, else the *likely* suggestions.
    """
    chosen = job.get("breaks")
    active_keys = chosen if chosen is not None else [s["key"] for s in suggested if s["likely"]]
    starts = sorted({keys.index(k) + 1 for k in active_keys if k in keys and keys.index(k) > 0})
    bounds = [1, *starts, len(keys) + 1]
    ranges = [[bounds[i], bounds[i + 1] - 1] for i in range(len(bounds) - 1)]
    title_at = {ln["first_measure"]: ln.get("title") for ln in lines if ln.get("first_measure")}
    first_title = title_at.get(1) or musicxml_io.read_metadata(xml).title or ""
    titles = [first_title] + [title_at.get(start) or "" for start in starts]
    return {"suggested": suggested, "starts": starts, "ranges": ranges, "titles": titles}


def mark_saved(job_id: str, built: dict, first: int, last: int, song: dict) -> bool:
    """Remember that measures first..last were saved as ``song``; hide their lines.

    Returns:
        True if lines are left to check and save; False if the import is
        finished (then its folder is deleted).
    """
    job = load_job(job_id)
    saved = job.setdefault("saved_lines", [])
    for line in built["lines"]:
        inside = (
            line["included"] and first <= line["first_measure"] and line["last_measure"] <= last
        )
        if inside:
            saved.append([line["page"], line["index"]])
    job.setdefault("saved_songs", []).append({"id": song["id"], "title": song["title"]})
    remaining = any(
        line["included"] and [line["page"], line["index"]] not in saved for line in built["lines"]
    )
    if remaining:
        _save_job(job)
        return True
    shutil.rmtree(job_dir(job_id), ignore_errors=True)
    return False


def update_job(
    job_id: str,
    excluded_lines: list[list[int]] | None,
    ok_keys: list[str] | None,
    breaks: list[str] | None = None,
    wrong_keys: list[str] | None = None,
) -> dict:
    """Change which lines are kept, which measures are OK, where pieces start.

    Args:
        excluded_lines: [[page, line index]] to leave out, or None = no change.
        ok_keys: measure source keys marked OK, or None = no change.
        breaks: source keys of measures that start a new piece (song), or
            None = no change. [] = keep everything as one song.
        wrong_keys: measure source keys marked "✗ Wrong", or None = no change.

    Returns:
        The job view with the rebuilt score.
    """
    job = load_job(job_id)
    if job["state"] != DONE:
        raise JobError("Wait until the pages are read.")
    if excluded_lines is not None:
        job["excluded_lines"] = [[int(p), int(i)] for p, i in excluded_lines]
    if ok_keys is not None:
        job["ok_keys"] = sorted(set(ok_keys))
    if breaks is not None:
        job["breaks"] = list(dict.fromkeys(breaks))
    if wrong_keys is not None:
        job["wrong_keys"] = sorted(set(wrong_keys))
    _save_job(job)
    return job_view(job_id)


def score_bytes(job_id: str) -> bytes:
    """The joined score of a finished job (MusicXML)."""
    job = load_job(job_id)
    path = job_dir(job_id) / "score.musicxml"
    if job["state"] != DONE or not path.is_file():
        raise JobError("This import has no music yet.")
    return path.read_bytes()


def job_view(job_id: str) -> dict:
    """Everything the Import screen needs about one job.

    Returns:
        job.json fields, plus:
            progress   live progress (while reading), see ``_progress_view``
            result     when DONE: {"lines", "flags", "metadata", "kept_measures"}
                       (lines with page/box/measures, flags = measures to check)
    """
    job = load_job(job_id)
    view = {k: v for k, v in job.items()}
    view["progress"] = _progress_view(job)
    view["result"] = None
    if job["state"] == DONE:
        try:
            built = rebuild_score(job)
        except ValueError as err:
            view["state"], view["error"] = FAILED, str(err)
            return view
        meta = musicxml_io.read_metadata(built["xml"])
        view["result"] = {
            "lines": built["lines"],
            "flags": built["flags"],
            "pieces": built["pieces"],
            "metadata": meta.to_dict(),
            "kept_measures": meta.measure_count,
        }
    return view


def list_jobs() -> list[dict]:
    """Unfinished imports, newest first (for "Continue an import")."""
    folder = storage.imports_dir()
    jobs = []
    if folder.is_dir():
        for job_file in folder.glob("*/job.json"):
            try:
                job = json.loads(job_file.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            jobs.append(
                {k: job.get(k) for k in ("id", "filename", "state", "page_count", "pages")}
                | {"updated_at": job.get("updated_at")}
            )
    jobs.sort(key=lambda j: j["updated_at"] or "", reverse=True)
    return jobs


def delete_job(job_id: str) -> None:
    """Stop (if running) and remove an import and its files."""
    load_job(job_id)  # raises if unknown
    stop_job(job_id)
    shutil.rmtree(job_dir(job_id), ignore_errors=True)


# ---------------------------------------------------------------------
# 5. Keep page pictures + check list with the saved song
# ---------------------------------------------------------------------


def check_record(job: dict, built: dict) -> dict:
    """The whole import's check record (kept lines + flags), see ``scan_check``."""
    kept_lines = [line for line in built["lines"] if line["included"]]
    return {
        "source_file": job["filename"],
        "pages": sorted({line["page"] for line in kept_lines}),
        "lines": kept_lines,
        "flags": built["flags"],
    }


def keep_scan_with_songs(
    job_id: str, songs: list[tuple[int, dict]], delete_job: bool = True
) -> None:
    """Copy what each saved song needs from the job, then (by default) delete the job folder.

    Args:
        songs: [(song id, its check record from ``scan_check.slice_check``)].

    Kept in ``songs/<id>/scan/``:
        page-007.png   pictures of the pages its lines are on (to compare later)
        check.json     its lines (page, box, measures) and measures to check

    The uploaded PDF itself is NOT copied: a method book can be 100s of
    pages for one short piece. Keep your PDFs where they are.
    """
    for song_id, check in songs:
        target = storage.scan_dir(song_id)
        target.mkdir(parents=True, exist_ok=True)
        for page in check["pages"]:
            source = job_dir(job_id) / "pages" / f"page-{page:03d}.png"
            if source.is_file():
                shutil.copy2(source, target / source.name)
        (target / "check.json").write_text(json.dumps(check, indent=2))
    if delete_job:
        shutil.rmtree(job_dir(job_id), ignore_errors=True)


# ---------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------


def models_ready() -> bool:
    """True if homr's models are already downloaded (no wait on first import).

    Mirrors ``homr.main.download_weights``: which model files homr needs
    depends on whether a GPU / Apple CoreML is available.
    """
    try:
        from homr.onnx_providers import coreml_available, cuda_available, rocm_available
        from homr.segmentation.config import segnet_path_onnx, segnet_path_onnx_fp16
        from homr.transformer.configs import default_config
    except ImportError:
        return False
    transformer_gpu = cuda_available() or rocm_available()
    segnet_gpu = transformer_gpu or coreml_available()
    paths = default_config.filepaths
    needed = [segnet_path_onnx_fp16 if segnet_gpu else segnet_path_onnx]
    if transformer_gpu:
        needed += [paths.encoder_path_fp16, paths.decoder_path_fp16]
    else:
        needed += [paths.encoder_path, paths.decoder_path]
    return all(Path(p).exists() for p in needed)


def job_dir(job_id: str) -> Path:
    """``imports/<job_id>/``. Raises JobError for ids that aren't ours (no ../ tricks)."""
    if not JOB_ID_PATTERN.match(job_id or ""):
        raise JobError("Unknown import.")
    return storage.imports_dir() / job_id


def load_job(job_id: str) -> dict:
    """Read job.json. Raises JobError if the job doesn't exist."""
    path = job_dir(job_id) / "job.json"
    if not path.is_file():
        raise JobError("Unknown import (it may have been saved or deleted).")
    return json.loads(path.read_text())


def _save_job(job: dict) -> None:
    """Write job.json (via a temporary file, so a crash never leaves half a file)."""
    job["updated_at"] = _now()
    path = job_dir(job["id"]) / "job.json"
    partial = path.with_suffix(".json.partial")
    partial.write_text(json.dumps(job, indent=2))
    partial.replace(path)


def _now() -> str:
    """Current time, ISO-8601 UTC (same format as the database)."""
    from backend.db import db

    return db.now_utc()


def _title_from_filename(filename: str) -> str:
    """ "Suzuki_Book_1.pdf" -> "Suzuki Book 1" (fallback title)."""
    stem = re.sub(r"\.(pdf|png|jpe?g)$", "", filename.rsplit("/", 1)[-1], flags=re.I)
    return " ".join(stem.replace("_", " ").split()) or "Untitled"
