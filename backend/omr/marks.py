"""
omr/marks.py — adds what homr can't read: fingerings, words like "rit.", piece titles.

What it does (for one line of music on one page):
    - **Fingerings**: a single 0-4 printed just above (or below) the staff,
      right over a note, becomes ``<fingering>`` on that note. homr often
      reads such a "1" as a trill sign, so a trill on the same note is
      removed.
    - **Words**: musical words from WORDS (rit., cresc., dim., dolce, pizz.,
      a tempo, Moderato, …) printed near the staff become a text direction
      at that spot.
    - **Bowings**: an up-bow (V) or down-bow (⊓) sign just above or below
      a note becomes ``<up-bow/>`` / ``<down-bow/>``. The text reader sees
      V as the letter "V" quite reliably; ⊓ only sometimes (as "n" or "П"),
      so down-bows get missed more often.
    - **Triplet hints**: a "3" near the notes says "maybe a triplet here".
      The rhythm repair only *adds* a triplet in a measure with such a
      hint (``rhythm_repair.repair_triplets(add_allowed=…)``), so a measure
      that is just misread doesn't get a made-up triplet.
    - **Title above a line**: the largest text between this line and the
      one above (e.g. "Song of the Wind"), used to name pieces.

    Positions come from two places: homr's ``<!-- imgpos: x, y -->`` note
    comments, and the text reader's boxes (``page-007.ocr.json``, written
    by ``homr_worker.read_text``). Both are pixels on the same page picture.

What it does NOT read: hairpins (the < > wedges for crescendo /
decrescendo), slurred-bowing details, and ⊓ signs the text reader can't
see. Those are drawn shapes, not text; see docs/phase-2b-plan.md.

How it fits the app:
    ``backend/omr/assemble.py`` calls ``apply_marks`` for each kept line
    while joining pages, and ``title_above`` for every line.

Key dependencies: standard library (xml.etree, re).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

# Text reader confidence (0-1) needed before trusting a text.
MIN_SCORE_FINGERING = 0.9
MIN_SCORE_WORD = 0.85
MIN_SCORE_TITLE = 0.9

# How far from the staff a fingering / word may sit, in staff heights
# (one staff height = the distance from the top to the bottom line).
FINGERING_ABOVE = 2.5
FINGERING_BELOW = 2.0
WORDS_ABOVE = 3.0
WORDS_BELOW = 3.0

# A fingering belongs to a note within this distance across, in staff heights.
MAX_FINGER_OFFSET = 1.2

# Text the reader gives for bowing signs (V = up-bow, ⊓ = down-bow).
UP_BOW_TEXTS = {"V", "v"}
DOWN_BOW_TEXTS = {"n", "П", "Π", "∏", "⊓", "ㄇ"}
MIN_SCORE_BOWING = 0.8

# A "3" this close (staff heights, above or below) hints at a triplet.
TRIPLET_ABOVE = 3.0
TRIPLET_BELOW = 3.0
MIN_SCORE_TRIPLET = 0.8

# Musical words we add as directions (lower case, without the final dot).
# Single letters (p, f) are dynamics, which homr already reads.
WORDS = {
    "rit", "ritard", "ritardando", "rall", "rallentando", "accel", "accelerando",
    "a tempo", "tempo i", "tempo primo", "cresc", "crescendo", "dim", "diminuendo",
    "decresc", "decrescendo", "dolce", "espress", "espressivo", "cantabile", "legato",
    "pizz", "arco", "sul g", "sul d", "sul a", "sul e", "poco rit", "poco a poco",
    "molto rit", "sempre", "subito", "morendo", "smorz", "smorzando", "sostenuto",
    "con moto", "con brio", "rubato", "tranquillo", "grazioso", "simile",
    "moderato", "allegro", "allegretto", "andante", "andantino", "adagio", "lento",
    "largo", "larghetto", "presto", "vivace", "grave", "maestoso", "tempo di marcia",
}  # fmt: skip

# Tempo words are printed bold above the music.
TEMPO_WORDS = {
    "moderato", "allegro", "allegretto", "andante", "andantino", "adagio", "lento",
    "largo", "larghetto", "presto", "vivace", "grave", "maestoso", "a tempo",
    "tempo i", "tempo primo", "tempo di marcia",
}  # fmt: skip

IMGPOS = re.compile(r"imgpos:\s*(\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)")


def normalize(text: str) -> str:
    """'Rit.' -> 'rit'; 'a  tempo' -> 'a tempo' (for looking up WORDS)."""
    return " ".join(text.lower().replace(".", " ").split())


def apply_marks(measures: list[ET.Element], items: list[dict], staff: list[float]) -> dict:
    """Add fingerings and words found near one line of music.

    Args:
        measures: The line's measures (first part), still holding homr's
            imgpos comments. Changed in place.
        items: Text reader results for the page: {"text", "score", "box": [x0, y0, x1, y1]} px.
        staff: The line's staff area [x0, y0, x1, y1] in px (top to bottom line).

    Returns:
        {"fingerings": n, "words": n, "trills_removed": n, "bowings": n,
         "triplet_hints": [measure index in ``measures`` (0-based), …]}
    """
    counts = {"fingerings": 0, "words": 0, "trills_removed": 0, "bowings": 0}
    hints: set[int] = set()
    x0, top, x1, bottom = staff
    height = max(bottom - top, 1.0)
    notes = _notes_with_x(measures)
    if not notes:
        counts["triplet_hints"] = []
        return counts

    claimed: dict[int, float] = {}  # id(note) -> distance of the fingering it got
    for item in items:
        cx = (item["box"][0] + item["box"][2]) / 2
        cy = (item["box"][1] + item["box"][3]) / 2
        if not x0 - height <= cx <= x1 + height:
            continue
        above = top - FINGERING_ABOVE * height <= cy < top
        below = bottom < cy <= bottom + FINGERING_BELOW * height
        text = item["text"].strip()
        small = item["box"][3] - item["box"][1] <= 0.9 * height

        # A "3" near the notes: maybe a triplet (it may be a fingering too).
        if text == "3" and item["score"] >= MIN_SCORE_TRIPLET:
            zone = top - TRIPLET_ABOVE * height <= cy <= bottom + TRIPLET_BELOW * height
            note, distance = _nearest(notes, cx, prefer_top=cy < top)
            if zone and note is not None and distance <= 2 * MAX_FINGER_OFFSET * height:
                hints.add(_measure_index(measures, notes, note))

        bow = "up-bow" if text in UP_BOW_TEXTS else "down-bow" if text in DOWN_BOW_TEXTS else None
        if bow and item["score"] >= MIN_SCORE_BOWING and (above or below) and small:
            note, distance = _nearest(notes, cx, prefer_top=above)
            if note is not None and distance <= MAX_FINGER_OFFSET * height:
                _set_bowing(note, bow)
                counts["bowings"] += 1
            continue

        if re.fullmatch(r"[0-4]", text) and item["score"] >= MIN_SCORE_FINGERING:
            if not (above or below) or item["box"][3] - item["box"][1] > 0.9 * height:
                continue
            note, distance = _nearest(notes, cx, prefer_top=above)
            if note is None or distance > MAX_FINGER_OFFSET * height:
                continue
            if claimed.get(id(note), float("inf")) <= distance:
                continue
            claimed[id(note)] = distance
            if _set_fingering(note, text, "above" if above else "below"):
                counts["trills_removed"] += 1
            counts["fingerings"] += 1
            continue

        word = normalize(text)
        near = top - WORDS_ABOVE * height <= cy <= bottom + WORDS_BELOW * height
        if word in WORDS and item["score"] >= MIN_SCORE_WORD and near:
            measure, note = _place_for_word(measures, notes, cx)
            if measure is not None:
                _add_words(measure, note, text, "above" if cy < top else "below", word)
                counts["words"] += 1
    counts["triplet_hints"] = sorted(hints)
    return counts


def title_above(
    items: list[dict], top_limit: float, staff_top: float, x_range: tuple[float, float]
) -> str | None:
    """The largest real text between ``top_limit`` and a line's staff (a piece title).

    Args:
        items: Text reader results for the page (px).
        top_limit: Upper edge of the search area (the line above's bottom, or 0).
        staff_top: The line's top staff line, px.
        x_range: (left, right) of the page area, px (for "is it centered?").

    Returns:
        The title text, or None. Numbers and texts under 3 letters don't
        count; musical words (Moderato) only if there is nothing else.
        When two are about the same size, the one nearer the middle wins.
    """
    middle = (x_range[0] + x_range[1]) / 2

    def pick(allow_words: bool) -> str | None:
        best, best_key = None, None
        for item in items:
            y0, y1 = item["box"][1], item["box"][3]
            text = item["text"].strip()
            if y0 < top_limit or y1 > staff_top or item["score"] < MIN_SCORE_TITLE:
                continue
            if len(re.findall(r"[^\W\d_]", text)) < 3:
                continue
            if normalize(text) in WORDS and not allow_words:
                continue
            cx = (item["box"][0] + item["box"][2]) / 2
            key = (round((y1 - y0) / 8), -abs(cx - middle))  # taller first, then centered
            if best_key is None or key > best_key:
                best, best_key = text, key
        return best

    # A tempo word (Moderato) is usually printed beside the title, but some
    # pieces are named by one (Suzuki "Allegro"): use it only if nothing else.
    return pick(allow_words=False) or pick(allow_words=True)


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------


def _notes_with_x(measures: list[ET.Element]) -> list[tuple[float, float, ET.Element, ET.Element]]:
    """(x, y, note, measure) for every pitched note with a homr position."""
    found = []
    for measure in measures:
        for note in measure.findall("note"):
            if note.find("rest") is not None:
                continue
            for child in note:
                if child.tag is ET.Comment and (m := IMGPOS.search(child.text or "")):
                    found.append((float(m.group(1)), float(m.group(2)), note, measure))
                    break
    return found


def _nearest(notes, x: float, prefer_top: bool):
    """The note nearest across to ``x``; in a chord, its top (or bottom) note."""
    best = None
    for nx, ny, note, _measure in notes:
        distance = abs(nx - x)
        key = (round(distance), ny if prefer_top else -ny)
        if best is None or key < best[0]:
            best = (key, note, distance)
    return (best[1], best[2]) if best else (None, float("inf"))


def _set_fingering(note: ET.Element, digit: str, placement: str) -> bool:
    """Write <technical><fingering> on a note; remove a trill homr read instead.

    Returns:
        True if a trill sign was removed.
    """
    notations = note.find("notations")
    if notations is None:
        notations = ET.Element("notations")
        _insert_before(note, notations, ("lyric", "play", "listen"))
    removed = False
    for ornaments in notations.findall("ornaments"):
        for trill in ornaments.findall("trill-mark"):
            ornaments.remove(trill)
            removed = True
        if len(ornaments) == 0:
            notations.remove(ornaments)
    technical = notations.find("technical")
    if technical is None:
        technical = ET.SubElement(notations, "technical")
    for old in technical.findall("fingering"):
        technical.remove(old)
    fingering = ET.SubElement(technical, "fingering", placement=placement)
    fingering.text = digit
    return removed


def _technical(note: ET.Element) -> ET.Element:
    """The note's <notations><technical> (made if missing)."""
    notations = note.find("notations")
    if notations is None:
        notations = ET.Element("notations")
        _insert_before(note, notations, ("lyric", "play", "listen"))
    technical = notations.find("technical")
    if technical is None:
        technical = ET.SubElement(notations, "technical")
    return technical


def _set_bowing(note: ET.Element, kind: str) -> None:
    """Write <up-bow/> or <down-bow/> on a note (replacing the other one)."""
    technical = _technical(note)
    for old in [*technical.findall("up-bow"), *technical.findall("down-bow")]:
        technical.remove(old)
    technical.insert(0, ET.Element(kind))  # bowings come first, by convention


def _measure_index(measures: list[ET.Element], notes, note: ET.Element) -> int:
    """Position (0-based) in ``measures`` of the measure holding ``note``."""
    for _x, _y, candidate, measure in notes:
        if candidate is note:
            return measures.index(measure)
    return 0


def _place_for_word(measures, notes, x: float):
    """(measure, note) where a word at ``x`` belongs: the nearest note across."""
    heads = [n for n in notes if n[2].find("chord") is None]  # not between chord tones
    if not heads:
        return None, None
    _nx, _ny, note, measure = min(heads, key=lambda n: abs(n[0] - x))
    return measure, note


def _add_words(measure: ET.Element, note: ET.Element, text: str, placement: str, word: str) -> None:
    """Insert <direction><words> right before ``note`` in ``measure``."""
    direction = ET.Element("direction", placement=placement)
    words = ET.SubElement(ET.SubElement(direction, "direction-type"), "words")
    words.text = text.strip()
    if word in TEMPO_WORDS:
        words.set("font-weight", "bold")
    else:
        words.set("font-style", "italic")
    children = list(measure)
    measure.insert(children.index(note), direction)


def _insert_before(note: ET.Element, new: ET.Element, later_tags: tuple[str, ...]) -> None:
    """Insert ``new`` before the first child tagged one of ``later_tags`` (else at the end)."""
    for index, child in enumerate(note):
        if child.tag in later_tags:
            note.insert(index, new)
            return
    index = len(note)
    while index > 0 and note[index - 1].tag is ET.Comment:
        index -= 1
    note.insert(index, new)
