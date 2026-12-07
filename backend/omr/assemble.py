"""
omr/assemble.py — joins the pages homr read into one score, line by line.

What it does:
    homr reads one page at a time and writes one small MusicXML file per
    page. This module:

    1. Splits each page's music into *lines* (systems): the rows of staves
       you see on paper. homr marks the start of each line with
       ``<print new-system="yes"/>``.
    2. Matches each line to its place on the page picture, using the staff
       boxes homr saved (``page-007.txt``), so the Check step can show the
       scan line right above the music read from it.
    3. Finds where each measure sits across its line on the scan, from the
       note positions homr writes as ``<!-- imgpos: x, y -->`` comments,
       so the Check step can crop the scan to just the measures in question.
    4. Joins all pages into one score, leaving out lines you unticked
       (e.g. the next piece on the same page of a Suzuki book), and numbers
       the measures 1, 2, 3 … again. Final bar lines read as "heavy-heavy"
       become the usual thin + thick; the last measure gets a final bar
       line if it has none.

How it fits the app:
    ``backend/omr/jobs.py`` calls ``assemble()`` after homr finishes and
    each time you tick/untick a line. ``backend/music/beat_check.py`` then
    finds measures to check in the joined score.

MusicXML background:
    ``<attributes>`` at the start of a measure sets divisions (how many
    ticks a quarter note lasts), key, time signature and clef. They stay
    in force until changed. When lines are left out, the next kept line
    must still know the key/time/clef, so we carry them over. Repeating an
    unchanged key or time signature would print it again mid-score, so
    those repeats are removed.

Key dependencies: standard library only (xml.etree, copy, dataclasses).
"""

from __future__ import annotations

import copy
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from backend.music import score_tree, split
from backend.omr import marks

# Extra room above and below a line's staves when cropping the scan, as a
# fraction of one staff's height. Fingerings, bowings and ledger-line notes
# sit outside the five lines; 0.6 keeps most of them in view.
LINE_PADDING_STAFF_HEIGHTS = 0.6

# Part names homr writes when it can't read one. We swap in something
# friendlier based on the number of staves (1 staff = violin part).
GENERIC_PART_NAMES = {"", "voice", "part", "part 1", "p1"}


@dataclass
class PageResult:
    """What homr produced for one page.

    Attributes:
        page: 1-based page number in the upload.
        xml_path: homr's MusicXML for this page.
        boxes_path: homr's staff boxes (``.txt``), or None if missing.
        picture_path: the page picture homr read (``.png``), or None. Its
            width turns note positions (pixels) into fractions.
    """

    page: int
    xml_path: Path
    boxes_path: Path | None
    picture_path: Path | None = None


@dataclass
class Line:
    """One line (system) of music on a page.

    Attributes:
        page: 1-based page number.
        index: 0-based line number on that page, top to bottom.
        first_measure / last_measure: 1-based measure numbers in the joined
            score (None if the line is left out).
        box: [left, top, right, bottom] as fractions (0–1) of the page
            picture, or None if homr's boxes didn't match the lines.
        included: False = you unticked it; its measures are left out.
        source_keys: stable id of each measure, "p7m3" = page 7, 3rd
            measure on the page. Used for "Mark OK", which must survive
            renumbering when lines are ticked/unticked.
        measure_x: [left, right] of each measure across the page picture
            (fractions 0–1), in order; None if homr gave no note positions.
        staff_box: [left, top, right, bottom] of the staff lines only (no
            padding), fractions of the page picture; None like ``box``.
        title: the largest text between this line and the one above
            (a piece title, e.g. "Song of the Wind"), or None.
        marks: what the text reader added to this line:
            {"fingerings": n, "words": n, "trills_removed": n}.
    """

    page: int
    index: int
    first_measure: int | None
    last_measure: int | None
    box: list[float] | None
    included: bool
    source_keys: list[str] = field(default_factory=list)
    measure_x: list[list[float]] | None = None
    staff_box: list[float] | None = None
    title: str | None = None
    marks: dict | None = None

    def to_dict(self) -> dict:
        """JSON-friendly dict for the Check screen."""
        return {
            "page": self.page,
            "index": self.index,
            "first_measure": self.first_measure,
            "last_measure": self.last_measure,
            "box": self.box,
            "included": self.included,
            "source_keys": self.source_keys,
            "measure_x": self.measure_x,
            "staff_box": self.staff_box,
            "title": self.title,
            "marks": self.marks,
        }


def assemble(
    pages: list[PageResult], excluded: set[tuple[int, int]], fallback_title: str
) -> tuple[bytes, list[Line], list[str]]:
    """Join page results into one MusicXML score.

    Args:
        pages: homr's results, in reading order (skipped pages left out).
        excluded: (page, line index) pairs to leave out.
        fallback_title: Title to use if homr found none (e.g. the file name).

    Returns:
        (musicxml_bytes, lines, measure_keys):
            lines: every line on every page, kept or not.
            measure_keys: source key of each measure in the joined score,
                in order (measure n -> measure_keys[n - 1]).

    Raises:
        ValueError: if no page has any music.
    """
    if not pages:
        raise ValueError("No page had music homr could read.")

    roots = [score_tree.parse_file(p.xml_path) for p in pages]
    base = copy.deepcopy(roots[0])
    out_parts = base.findall("part")
    for part in out_parts:
        for measure in part.findall("measure"):
            part.remove(measure)

    lines: list[Line] = []
    measure_keys: list[str] = []
    # Per output part: the key/time/clef the source has reached ("actual")
    # and what the joined score has already stated ("emitted").
    states = [score_tree.AttrState() for _ in out_parts]
    next_number = 1

    for page, root in zip(pages, roots, strict=True):
        src_parts = root.findall("part")
        if not src_parts:
            continue
        # The first part decides where lines start; homr keeps parts in step.
        first_part_measures = src_parts[0].findall("measure")
        page_lines = _split_into_lines(first_part_measures)
        boxes, staffs = _line_boxes(page.boxes_path, len(page_lines), _staves_in(src_parts))
        width, height = _png_size(page.picture_path)
        texts = _read_texts(page.picture_path)
        texts_by_line = _texts_by_line(texts, staffs, height) if staffs and height else {}

        for line_index, measure_indices in enumerate(page_lines):
            keep = (page.page, line_index) not in excluded
            line = Line(
                page=page.page,
                index=line_index,
                first_measure=next_number if keep else None,
                last_measure=None,
                box=boxes[line_index] if boxes else None,
                staff_box=staffs[line_index] if staffs else None,
                included=keep,
                source_keys=[f"p{page.page}m{i + 1}" for i in measure_indices],
            )
            if line.box and width:
                line.measure_x = _measure_spans(
                    [first_part_measures[i] for i in measure_indices], line.box, width
                )
            if line.staff_box and width and texts:
                above = staffs[line_index - 1][3] * height if line_index else 0.0
                line.title = marks.title_above(
                    texts, above, line.staff_box[1] * height, (0.0, float(width))
                )
            for part_no, (out_part, state) in enumerate(zip(out_parts, states, strict=True)):
                if part_no >= len(src_parts):
                    continue  # page has fewer parts than page 1: nothing to add
                src_measures = src_parts[part_no].findall("measure")
                for pos, i in enumerate(measure_indices):
                    if i >= len(src_measures):
                        continue
                    measure = copy.deepcopy(src_measures[i])
                    if not keep:
                        state.read(measure, start_only=False)
                        continue
                    state.read(measure, start_only=True)
                    state.write(measure)
                    state.read_rest(measure)
                    _mark_line_start(measure, is_line_start=pos == 0, is_first=next_number == 1)
                    measure.set("number", str(next_number + pos))
                    out_part.append(measure)
            if keep and line.staff_box and width and texts:
                added = out_parts[0].findall("measure")[-len(measure_indices) :]
                staff_px = [
                    line.staff_box[0] * width,
                    line.staff_box[1] * height,
                    line.staff_box[2] * width,
                    line.staff_box[3] * height,
                ]
                line.marks = marks.apply_marks(added, texts_by_line.get(line_index, []), staff_px)
                # Hints by source key, so they survive re-numbering measures.
                line.marks["triplet_keys"] = [
                    line.source_keys[i] for i in line.marks.pop("triplet_hints")
                ]
            if keep:
                measure_keys.extend(line.source_keys)
                next_number += len(measure_indices)
                line.last_measure = next_number - 1
            lines.append(line)

    _tidy_header(base, fallback_title)
    split.normalize_final_barlines(base)
    split.end_with_final_barline(base)
    score_tree.strip_comments(base)  # page positions are kept in `lines` instead
    return score_tree.to_bytes(base), lines, measure_keys


# ---------------------------------------------------------------------
# Lines and boxes
# ---------------------------------------------------------------------


def _split_into_lines(measures: list[ET.Element]) -> list[list[int]]:
    """Group a page's measures into lines.

    Returns:
        One list of 0-based measure indices per line, top to bottom.
        A page with no line marks counts as one line.
    """
    lines: list[list[int]] = []
    for i, measure in enumerate(measures):
        starts_line = any(p.get("new-system") == "yes" for p in measure.findall("print"))
        if i == 0 or starts_line:
            lines.append([])
        lines[-1].append(i)
    return lines


def _staves_in(parts: list[ET.Element]) -> int:
    """Number of staves in one line, all parts together (violin 1, piano 2)."""
    total = 0
    for part in parts:
        staves = part.find("measure/attributes/staves")
        total += int(staves.text) if staves is not None and staves.text else 1
    return max(total, 1)


def _line_boxes(
    boxes_path: Path | None, line_count: int, staves_per_line: int
) -> tuple[list[list[float]] | None, list[list[float]] | None]:
    """Read homr's staff boxes and turn them into one box per line.

    homr writes one row per staff: ``<grand?> <center x> <center y> <width>
    <height>``, all as fractions of the page picture. A line can have
    several staves (piano = 2), so staves are grouped top to bottom.

    Returns:
        (padded, staffs): [left, top, right, bottom] fractions per line.
        padded = with room so fingerings above and notes below stay
        visible (for cropping); staffs = the staff lines only. (None, None)
        if the count of staves doesn't fit the count of lines (then the
        Check step shows the whole page instead of a cropped line).
    """
    if boxes_path is None or not boxes_path.is_file():
        return None, None
    staffs = []
    for row in boxes_path.read_text().splitlines():
        values = row.split()
        if len(values) != 5:
            continue
        cx, cy, w, h = (float(v) for v in values[1:])
        staffs.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
    staffs.sort(key=lambda box: box[1])  # top to bottom

    if len(staffs) == line_count:
        per_line = 1
    elif line_count and len(staffs) == line_count * staves_per_line:
        per_line = staves_per_line
    else:
        return None, None

    result, raw = [], []
    for i in range(line_count):
        group = staffs[i * per_line : (i + 1) * per_line]
        raw.append(
            [
                round(min(b[0] for b in group), 4),
                round(min(b[1] for b in group), 4),
                round(max(b[2] for b in group), 4),
                round(max(b[3] for b in group), 4),
            ]
        )
        staff_height = min(b[3] - b[1] for b in group)
        pad = staff_height * LINE_PADDING_STAFF_HEIGHTS
        result.append(
            [
                round(max(0.0, min(b[0] for b in group)), 4),
                round(max(0.0, min(b[1] for b in group) - pad), 4),
                round(min(1.0, max(b[2] for b in group)), 4),
                round(min(1.0, max(b[3] for b in group) + pad), 4),
            ]
        )
    return result, raw


# homr's note position comment, e.g. "imgpos: 1420, 729" (pixels on the page picture).
IMGPOS = re.compile(r"imgpos:\s*(\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)")


def _measure_spans(
    measures: list[ET.Element], box: list[float], width: int
) -> list[list[float]] | None:
    """Where each measure of a line sits across the page, as fractions of its width.

    homr gives a position per note. The bar line between two measures
    lies between the last note of one and the first note of the next, so
    the halfway point is used as the border. The first measure starts at
    the line's left edge (clef and key included); the last ends at its
    right edge.

    Returns:
        [[left, right], …] per measure, or None if a measure has no
        positions (e.g. an empty measure).
    """
    xs = []
    for measure in measures:
        found = [
            float(match.group(1)) / width
            for note in measure.iter("note")
            for child in note
            if child.tag is ET.Comment and (match := IMGPOS.search(child.text or ""))
        ]
        if not found:
            return None
        xs.append((min(found), max(found)))
    spans = []
    for i, (first_x, last_x) in enumerate(xs):
        left = box[0] if i == 0 else (xs[i - 1][1] + first_x) / 2
        right = box[2] if i == len(xs) - 1 else (last_x + xs[i + 1][0]) / 2
        spans.append([round(left, 4), round(right, 4)])
    return spans


def _png_size(path: Path | None) -> tuple[int | None, int | None]:
    """(width, height) in pixels of a PNG, read from its header (no image library needed).

    A PNG starts with an 8-byte signature, then the IHDR chunk whose data
    begins with width and height as 4-byte big-endian numbers (bytes 16–23).
    """
    if path is None or not path.is_file():
        return None, None
    with open(path, "rb") as f:
        head = f.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None, None
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def _texts_by_line(
    texts: list[dict], staffs: list[list[float]], height: int
) -> dict[int, list[dict]]:
    """Give each text to the ONE line whose staff is nearest up or down.

    A word printed between two lines must not be added to both.
    """
    result: dict[int, list[dict]] = {}
    for item in texts:
        cy = (item["box"][1] + item["box"][3]) / 2 / height

        def distance(staff: list[float], y: float = cy) -> float:
            return 0.0 if staff[1] <= y <= staff[3] else min(abs(y - staff[1]), abs(y - staff[3]))

        nearest = min(range(len(staffs)), key=lambda i: distance(staffs[i]))
        result.setdefault(nearest, []).append(item)
    return result


def _read_texts(picture: Path | None) -> list[dict]:
    """The page's text reader results (``page-007.ocr.json`` next to the picture), or []."""
    if picture is None:
        return []
    path = picture.with_name(picture.stem + ".ocr.json")
    try:
        return json.loads(path.read_text()) if path.is_file() else []
    except (OSError, ValueError):
        return []


def _mark_line_start(measure: ET.Element, is_line_start: bool, is_first: bool) -> None:
    """Keep exactly one ``<print new-system>`` per line start.

    The first measure of a page has no mark from homr (a page starts a new
    line anyway); once pages are joined it needs one so the score keeps
    the same lines as the paper (useful when comparing with the scan).
    """
    prints = [p for p in measure.findall("print") if p.get("new-system") == "yes"]
    if is_line_start and not is_first and not prints:
        measure.insert(0, ET.Element("print", {"new-system": "yes"}))
    elif is_first:
        for p in prints:
            measure.remove(p)


# ---------------------------------------------------------------------
# Title and part names
# ---------------------------------------------------------------------


def _tidy_header(root: ET.Element, fallback_title: str) -> None:
    """Set a sensible title and part name in the joined score.

    homr's title reader sometimes returns noise (e.g. "0#"); a title
    needs at least three letters to be kept.
    """
    title_el = root.find("work/work-title")
    title = (title_el.text or "").strip() if title_el is not None else ""
    if not _looks_like_title(title):
        work = root.find("work")
        if work is None:
            work = ET.Element("work")
            root.insert(0, work)
        if title_el is None:
            title_el = ET.SubElement(work, "work-title")
        title_el.text = fallback_title

    for score_part in root.findall("part-list/score-part"):
        name = score_part.find("part-name")
        if name is None or (name.text or "").strip().lower() in GENERIC_PART_NAMES:
            part = root.find(f"part[@id='{score_part.get('id')}']")
            staves = _staves_in([part]) if part is not None else 1
            if name is None:
                name = ET.SubElement(score_part, "part-name")
            name.text = "Violin" if staves == 1 else "Piano"


def _looks_like_title(text: str) -> bool:
    """True if ``text`` has at least three letters (any alphabet)."""
    return len(re.findall(r"[^\W\d_]", text)) >= 3
