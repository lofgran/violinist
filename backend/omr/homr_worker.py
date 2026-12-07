"""
omr/homr_worker.py — reads sheet music pictures with homr, one page at a time.

What it does:
    Runs as its own process (started by ``backend/omr/jobs.py``)::

        python -m backend.omr.homr_worker <job_folder>

    1. Makes sure homr's models are on disk (downloads them the first time,
       ~130 MB from GitHub).
    2. For each page listed in ``<job_folder>/request.json``: draws the PDF
       page as a picture (or uses the uploaded photo), runs homr on it and
       keeps three files in ``pages/``:
           page-007.png        the page picture (also shown in the Check step)
           page-007.musicxml   the music homr read on that page
           page-007.txt        where each staff sits on the picture
           page-007.ocr.json   printed text on the page (fingerings, words
                               like "rit.", titles), read with the same text
                               reader homr uses for titles (RapidOCR)
    3. A page homr can't read (title page, text, photos) is skipped with a
       short reason; the other pages still count.

    It tells the server how far it is by printing one JSON object per line
    on stdout, e.g. ``{"event": "page_done", "page": 7}``. homr itself
    prints its own progress lines on stderr ("Downloaded 12 of 51 MB",
    "Running TrOmr inference on staff image 3"); jobs.py reads those too
    to move the progress bar smoothly.

Why a separate process (same Python environment, same packages):
    - The server stays responsive while a page takes 10-30 s of number crunching.
    - "Cancel" can simply stop the process.
    - homr keeps big models in memory; they are freed when the process ends.

Key dependencies: homr (AGPL-3.0, optical music recognition), pypdfium2
(Apache-2.0/BSD-3, draws PDF pages; installed with homr), opencv + numpy
(installed with homr; only to save the page picture the way homr expects).
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

# Resolution for drawing PDF pages, in dots per inch. homr is trained on
# ~300 dpi pages; lower makes small noteheads blur, higher only costs time.
PDF_RENDER_DPI = 300

# A PDF point is 1/72 inch (PDF's own unit), so scale = dpi / 72.
POINTS_PER_INCH = 72.0


def emit(event: str, **fields: object) -> None:
    """Send one progress event to the server (one JSON line on stdout).

    Args:
        event: What happened, e.g. "page_start", "page_done", "page_failed".
        **fields: Extra facts, e.g. page=7, reason="No staff lines found".
    """
    print(json.dumps({"event": event, **fields}), flush=True)


def page_stem(page_number: int) -> str:
    """File name (without ending) for a page, e.g. 7 -> "page-007".

    Three digits keep files sorted in page order (books have 100s of pages).
    """
    return f"page-{page_number:03d}"


def render_pdf_page(pdf_path: Path, page_number: int, out_png: Path) -> None:
    """Draw one PDF page as a PNG picture, trimmed like homr trims pages.

    Same steps as ``homr.pdf_utils.render_pdf_to_image`` but for a single
    page: a 285-page book must not be drawn whole to import page 10.

    Args:
        pdf_path: The uploaded PDF.
        page_number: 1-based page number.
        out_png: Where to write the picture.
    """
    import cv2
    import numpy as np
    import pypdfium2 as pdfium
    from homr.autocrop import autocrop

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        page = pdf[page_number - 1]
        bitmap = page.render(scale=PDF_RENDER_DPI / POINTS_PER_INCH)
        rgb = np.array(bitmap.to_pil().convert("RGB"))
    finally:
        pdf.close()
    # homr works on OpenCV's BGR color order; autocrop trims white margins.
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    cv2.imwrite(str(out_png), autocrop(bgr))


def prepare_photo(photo_path: Path, out_png: Path) -> None:
    """Copy an uploaded photo/scan picture into pages/ as PNG, trimmed like PDF pages."""
    import cv2
    from homr.autocrop import autocrop

    image = cv2.imread(str(photo_path))
    if image is None:
        raise ValueError("This picture could not be opened.")
    cv2.imwrite(str(out_png), autocrop(image))


def make_homr_settings():
    """Pick homr's settings the same way its own command line does.

    On a Mac, homr uses Apple's CoreML for its first (segmentation) model,
    which needs a different model file than plain CPU. Copying homr's
    choice here means we download and use exactly the files homr expects.

    Returns:
        (ProcessingConfig, XmlGeneratorArguments, segnet_use_gpu, transformer_use_gpu)
    """
    from homr.main import ProcessingConfig
    from homr.music_xml_generator import XmlGeneratorArguments
    from homr.onnx_providers import coreml_available, cuda_available, rocm_available

    transformer_use_gpu = cuda_available() or rocm_available()
    segnet_use_gpu = transformer_use_gpu or coreml_available()
    config = ProcessingConfig(
        enable_debug=False,
        enable_cache=False,
        write_staff_positions=True,  # we need staff boxes for the Check step
        read_staff_positions=False,
        selected_staff=-1,  # -1 = all staffs on the page
        transformer_use_gpu=transformer_use_gpu,
        segnet_use_gpu=segnet_use_gpu,
        coreml_encoder=False,  # opt-in in homr; slow first compile
        title_detection=True,  # reads the piece's title from the first page
    )
    return config, XmlGeneratorArguments(), segnet_use_gpu, transformer_use_gpu


def ensure_models(segnet_use_gpu: bool, transformer_use_gpu: bool) -> None:
    """Download homr's models if they are missing (first run only).

    homr prints "Downloaded 12 of 51 MB (23%)" lines on stderr while it
    downloads; the server turns those into the download progress bar.
    """
    from homr.main import download_weights
    from homr.title_detection import download_ocr_weights

    emit("models_check")
    download_weights(segnet_use_gpu, transformer_use_gpu, coreml_encoder=False)
    download_ocr_weights()  # small text-reading model for the title
    emit("models_ready")


def run(job_dir: Path) -> int:
    """Read every requested page of one import job.

    Args:
        job_dir: The job folder (``~/Violinist/imports/<job_id>/``).

    Returns:
        Process exit code: 0 = finished (even if some pages were skipped),
        1 = could not start (models or request missing).
    """
    request = json.loads((job_dir / "request.json").read_text())
    pages_dir = job_dir / "pages"
    pages_dir.mkdir(exist_ok=True)

    import onnxruntime as ort
    from homr.main import process_image

    ort.set_default_logger_severity(3)  # only real errors from the model runtime

    config, xml_args, segnet_gpu, transformer_gpu = make_homr_settings()
    try:
        ensure_models(segnet_gpu, transformer_gpu)
    except Exception as err:  # noqa: BLE001 (report any download problem to the user)
        emit("models_failed", reason=str(err))
        return 1

    pages = request["pages"]  # 1-based page numbers, in reading order
    emit("start", pages=pages)
    for page_number in pages:
        stem = page_stem(page_number)
        png = pages_dir / f"{stem}.png"
        emit("page_start", page=page_number)
        try:
            if not png.exists():
                if request["source_type"] == "pdf":
                    render_pdf_page(job_dir / request["source_file"], page_number, png)
                else:
                    # Photos: the n-th uploaded picture is "page" n.
                    photo = job_dir / request["photos"][page_number - 1]
                    prepare_photo(photo, png)
            emit("page_rendered", page=page_number)
            process_image(str(png), config, xml_args)
            emit("page_text", page=page_number)
            read_text(png, pages_dir / f"{stem}.ocr.json")
        except Exception as err:  # noqa: BLE001 (one bad page must not stop the book)
            emit("page_failed", page=page_number, reason=plain_reason(err))
            print(traceback.format_exc(), file=sys.stderr)
            continue
        # homr also writes a small "teaser" preview we don't use.
        teaser = pages_dir / f"{stem}_teaser.png"
        if teaser.exists():
            teaser.unlink()
        emit("page_done", page=page_number)
    emit("finished")
    return 0


def read_text(png: Path, out_json: Path) -> None:
    """Read the printed text on a page and save each piece with its place.

    homr reads the notes but not fingerings (0-4), words such as "rit."
    or "dolce", or the titles of later pieces on a page. Its text reader
    (RapidOCR, already loaded for homr's own title) reads them well:
    tested on Suzuki Book 1, fingerings at ~100% confidence.
    ``backend/omr/marks.py`` decides what each text means.

    Writes:
        [{"text": "2", "score": 0.99, "box": [x0, y0, x1, y1]}] in page-picture
        pixels. An empty list if the reader isn't available or fails (the
        music is still fine without it).
    """
    import cv2
    from homr import title_detection

    items = []
    reader = getattr(title_detection, "_reader", None)
    image = cv2.imread(str(png))
    if reader is not None and image is not None:
        try:
            result = reader(image)
            # boxes is a numpy array: "or []" would be ambiguous, so test for None.
            boxes = result.boxes if result.boxes is not None else []
            texts = result.txts if result.txts is not None else []
            scores = result.scores if result.scores is not None else []
            for box, text, score in zip(boxes, texts, scores, strict=False):
                xs = [float(p[0]) for p in box]
                ys = [float(p[1]) for p in box]
                items.append(
                    {
                        "text": text,
                        "score": round(float(score), 3),
                        "box": [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))],
                    }
                )
        except Exception as err:  # noqa: BLE001 (text is a bonus; never fail the page)
            print(f"Text reading failed: {err}", file=sys.stderr)
    out_json.write_text(json.dumps(items))


def plain_reason(err: Exception) -> str:
    """Turn homr's error into a short sentence for the page list.

    homr says e.g. "No noteheads or clefs found" for a title page or a
    page of text. Those are normal in books, so we say so plainly.
    """
    text = str(err) or err.__class__.__name__
    if "noteheads" in text or "No staffs" in text:
        return "No music found on this page."
    return text


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python -m backend.omr.homr_worker <job_folder>", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(Path(sys.argv[1])))
