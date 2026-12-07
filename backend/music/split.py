"""
music/split.py — one score → several pieces (songs).

What it does:
    - ``suggest_breaks()``  finds places where a new piece probably starts:
      right after a *final* bar line (thin + thick, no repeat dots) that
      isn't the last measure. Method books like Suzuki print two or three
      short pieces on one page, and the music reader reads the whole page.
      A time or key change right after makes the guess stronger; the
      reason text says so.
    - ``split_score()``  cuts a score at the measures you choose. Every
      piece gets its own clef / key / time at the start (carried over from
      before the cut), a final bar line at the end, and measures numbered
      from 1 again.
    - ``end_with_final_barline()``  adds a final bar line to the last
      measure if it has no bar line at all (a piece read from a scan
      should end like the printed one).

How it fits the app:
    The Import screen offers "Save as N songs" at the suggested breaks
    (``backend/omr/jobs.py``); the Song screen's "Split into two songs…"
    uses ``split_score`` on a saved song (``backend/api/songs.py``).

MusicXML background:
    A bar line other than the plain single line is written as
    ``<barline location="right"><bar-style>light-heavy</bar-style></barline>``.
    "light-heavy" = thin + thick = the final bar. A repeat sign adds
    ``<repeat direction="backward"/>`` (with or without a bar-style).
    homr sometimes reads a final bar as "heavy-heavy"; we treat it the same.

Key dependencies: standard library + ``backend/music/score_tree.py``.
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET

from backend.music import score_tree

# Bar-line styles that end a piece (when there is no repeat sign).
FINAL_STYLES = ("light-heavy", "heavy-heavy")


def suggest_breaks(xml_bytes: bytes) -> list[dict]:
    """Where new pieces probably start.

    Args:
        xml_bytes: A partwise MusicXML score.

    Returns:
        [{"start_measure": 17, "reason": "final bar line after m.16 · time changes to 2/4"}]
        in score order. Measure numbers are positions (1 = first measure).
        Empty if the score looks like one piece.
    """
    root = score_tree.parse(xml_bytes)
    part = root.find("part")
    if part is None:
        return []
    measures = part.findall("measure")
    breaks = []
    for position, measure in enumerate(measures[:-1], start=1):
        if not is_final_barline(measure):
            continue
        reason = f"final bar line after m.{position}"
        following = measures[position]
        time = following.find("attributes/time")
        key = following.find("attributes/key")
        if time is not None and time.findtext("beats"):
            reason += f" · time changes to {time.findtext('beats')}/{time.findtext('beat-type')}"
        elif key is not None:
            reason += " · key changes"
        breaks.append({"start_measure": position + 1, "reason": reason})
    return breaks


def is_final_barline(measure: ET.Element) -> bool:
    """True if the measure ends with a final bar line (thin + thick, no repeat)."""
    for barline in measure.findall("barline"):
        if barline.get("location", "right") != "right":
            continue
        if barline.find("repeat") is not None:
            return False
        if (barline.findtext("bar-style") or "") in FINAL_STYLES:
            return True
    return False


def split_score(
    xml_bytes: bytes, starts: list[int], titles: list[str] | None = None
) -> list[bytes]:
    """Cut a score into pieces.

    Args:
        xml_bytes: A partwise MusicXML score.
        starts: Measure positions (1-based) where a new piece begins, e.g.
            [17] → pieces m.1–16 and m.17–end. Values ≤ 1 or past the end
            are ignored; duplicates too.
        titles: Optional title per piece (written into each score).

    Returns:
        One MusicXML score (bytes) per piece, in order.
    """
    root = score_tree.parse(xml_bytes)
    count = len(root.find("part").findall("measure")) if root.find("part") is not None else 0
    cuts = sorted({s for s in starts if 1 < s <= count})
    ranges = []
    first = 1
    for cut in cuts:
        ranges.append((first, cut - 1))
        first = cut
    ranges.append((first, count))

    pieces = []
    for number, (first, last) in enumerate(ranges):
        piece = keep_measures(root, first, last)
        end_with_final_barline(piece)
        if titles and number < len(titles) and titles[number]:
            set_title(piece, titles[number])
        pieces.append(score_tree.to_bytes(piece))
    return pieces


def keep_measures(root: ET.Element, first: int, last: int) -> ET.Element:
    """A copy of the score with only measures ``first``..``last`` (1-based, inclusive).

    Key / time / clef in force at ``first`` are written into its first
    measure; measures are renumbered from 1; the first measure loses any
    "new line" / "new page" mark.
    """
    piece = copy.deepcopy(root)
    for part in piece.findall("part"):
        state = score_tree.AttrState()
        measures = part.findall("measure")
        for position, measure in enumerate(measures, start=1):
            if position < first or position > last:
                state.read(measure, start_only=False)
                part.remove(measure)
                continue
            state.read(measure, start_only=True)
            state.write(measure)
            state.read_rest(measure)
            measure.set("number", str(position - first + 1))
            if position == first:
                for mark in measure.findall("print"):
                    measure.remove(mark)
    return piece


def end_with_final_barline(root: ET.Element) -> None:
    """Give the last measure of each part a final bar line if it has no right bar line."""
    for part in root.findall("part"):
        measures = part.findall("measure")
        if not measures:
            continue
        last = measures[-1]
        if any(b.get("location", "right") == "right" for b in last.findall("barline")):
            continue
        barline = ET.SubElement(last, "barline", location="right")
        ET.SubElement(barline, "bar-style").text = "light-heavy"


def normalize_final_barlines(root: ET.Element) -> None:
    """Write homr's "heavy-heavy" final bars as the usual "light-heavy"."""
    for style in root.iter("bar-style"):
        if style.text == "heavy-heavy":
            style.text = "light-heavy"


def set_title(root: ET.Element, title: str) -> None:
    """Set the score's work title (creating <work> if needed); drop a movement title."""
    work = root.find("work")
    if work is None:
        work = ET.Element("work")
        root.insert(0, work)
    title_el = work.find("work-title")
    if title_el is None:
        title_el = ET.SubElement(work, "work-title")
    title_el.text = title
    movement = root.find("movement-title")
    if movement is not None:
        root.remove(movement)
