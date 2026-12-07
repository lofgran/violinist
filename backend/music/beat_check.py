"""
music/beat_check.py — finds measures whose beats don't add up.

What it does:
    For every measure of every part, adds up how long the notes and rests
    last and compares that with the time signature. A 4/4 measure holding
    only 2 beats (or 5) is listed so you can check it against the scan.

Why this is the main "needs your check" signal:
    homr doesn't say how sure it is about each note. But most of its
    mistakes are rhythm mistakes (a missed dot, a beam read as a 16th
    instead of an 8th, a triplet read as plain notes), and those break the
    measure's total. Tested on Canon in D: the 9 wrong measures were
    exactly the 9 measures this check listed (build_order.md, Phase 2).

How it fits the app:
    ``backend/omr/jobs.py`` runs it on every imported score; the Editor
    (Phase 2b) will run it after each edit to show beat counts.

MusicXML background (enough to read this file):
    ``<divisions>`` = ticks per quarter note. A note's ``<duration>`` is in
    ticks. ``<chord/>`` notes sound with the previous note (no extra time).
    Grace notes have no duration. ``<backup>`` steps back in time to write
    a second voice; ``<forward>`` skips ahead. So a measure's length is the
    furthest point the "cursor" reaches.

Key dependencies: standard library only (xml.etree, fractions).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from fractions import Fraction

# Kinds of finding, shown differently in the Check list:
SHORT = "short"  # fewer beats than the time signature: often a missed dot or note
LONG = "long"  # more beats: often a misread rhythm (or a free cadenza)
PICKUP = "pickup"  # short FIRST measure: usually a pickup (upbeat), often fine
PICKUP_END = "pickup_end"  # short LAST measure after a pickup: they complete each other


@dataclass
class BeatFlag:
    """One measure whose beats don't add up.

    Attributes:
        measure: 1-based measure position in the part (not the printed number).
        part_id: MusicXML part id, e.g. "P1".
        part_name: e.g. "Violin".
        found_beats: beats the notes add up to, in the time signature's beat
            unit (quarter notes in 4/4, eighths in 6/8). Rounded to 1/100.
        expected_beats: beats the time signature asks for, e.g. 4.
        kind: SHORT, LONG, PICKUP or PICKUP_END.
    """

    measure: int
    part_id: str
    part_name: str
    found_beats: float
    expected_beats: float
    kind: str

    def to_dict(self) -> dict:
        """JSON-friendly dict."""
        return asdict(self)


def check_beats(xml_bytes: bytes) -> list[BeatFlag]:
    """List every measure whose beats don't match its time signature.

    Args:
        xml_bytes: A partwise MusicXML score.

    Returns:
        Flags in score order (measure, then part). Empty if all add up.
        Measures in unmetered passages (``<senza-misura>``) or before any
        time signature are skipped.
    """
    root = ET.fromstring(xml_bytes)
    names = {
        sp.get("id"): (sp.findtext("part-name") or sp.get("id") or "").strip()
        for sp in root.findall("part-list/score-part")
    }
    flags: list[BeatFlag] = []
    for part in root.findall("part"):
        part_id = part.get("id", "")
        flags.extend(_check_part(part, part_id, names.get(part_id, part_id)))
    flags.sort(key=lambda f: (f.measure, f.part_id))
    return flags


def _check_part(part: ET.Element, part_id: str, part_name: str) -> list[BeatFlag]:
    """Beat-check one part. See ``check_beats``."""
    divisions = 1  # ticks per quarter note until <divisions> says otherwise
    beats: Fraction | None = None  # time signature top number (None = unknown/free)
    beat_type = 4  # time signature bottom number

    measures = part.findall("measure")
    flags: list[BeatFlag] = []
    for position, measure in enumerate(measures, start=1):
        cursor = longest = Fraction(0)  # in ticks
        for child in measure:
            if child.tag == "attributes":
                if child.findtext("divisions"):
                    divisions = int(float(child.findtext("divisions")))
                time = child.find("time")
                if time is not None:
                    beats, beat_type = _read_time(time)
            elif child.tag == "note":
                if child.find("grace") is not None or child.find("chord") is not None:
                    continue  # no time of its own
                cursor += _ticks(child)
            elif child.tag == "backup":
                cursor -= _ticks(child)
            elif child.tag == "forward":
                cursor += _ticks(child)
            longest = max(longest, cursor)

        if beats is None or divisions <= 0:
            continue
        # One beat = one beat_type note = 4/beat_type quarter notes.
        ticks_per_beat = Fraction(divisions * 4, beat_type)
        expected_ticks = beats * ticks_per_beat
        if longest == expected_ticks:
            continue
        found = longest / ticks_per_beat
        kind = SHORT if longest < expected_ticks else LONG
        if kind == SHORT and position == 1:
            kind = PICKUP
        elif kind == SHORT and position == len(measures) and flags and flags[0].kind == PICKUP:
            kind = PICKUP_END
        flags.append(
            BeatFlag(
                measure=position,
                part_id=part_id,
                part_name=part_name,
                found_beats=round(float(found), 2),
                expected_beats=round(float(beats), 2),
                kind=kind,
            )
        )
    return flags


def _ticks(element: ET.Element) -> Fraction:
    """The <duration> of a note/backup/forward in ticks (0 if missing)."""
    text = element.findtext("duration")
    return Fraction(text) if text else Fraction(0)


def _read_time(time: ET.Element) -> tuple[Fraction | None, int]:
    """Read a <time> element.

    Returns:
        (beats per measure, beat type). Beats is None for free time
        (``<senza-misura>``). "3+2" counts as 5. With several signatures
        in one element (rare), only the first is used.
    """
    if time.find("senza-misura") is not None:
        return None, 4
    top = time.findtext("beats") or ""
    bottom = time.findtext("beat-type") or "4"
    try:
        total = sum(Fraction(p) for p in top.split("+") if p.strip())
        return (total or None), int(bottom)
    except (ValueError, ZeroDivisionError):
        return None, 4
