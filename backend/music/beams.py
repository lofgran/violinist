"""
music/beams.py — joins eighths, sixteenths (and shorter) with beams, beat by beat.

What it does:
    homr reads the notes but writes no beams, so Verovio drew every eighth
    with its own flag. ``add_beams()`` adds MusicXML ``<beam>`` marks the
    way printed music usually groups them:

        2/4, 3/4, 4/4 …   one group per quarter-note beat   (♫ ♫)
        2/2, 3/2 …        one group per half-note beat
        6/8, 9/8, 12/8, 3/8  one group per dotted quarter (3 eighths)

    A group stops at a rest, a longer note, or the end of the beat. Inside
    a group, sixteenths get a second beam; a lone sixteenth next to an
    eighth gets a short "hook".

    Measures that already have beams (e.g. MusicXML from MuseScore) are
    left alone.

How it fits the app:
    ``backend/omr/jobs.py`` runs it on every PDF/photo import, after
    ``rhythm_repair`` (so repaired triplets are grouped correctly).

MusicXML background:
    ``<beam number="1">begin|continue|end</beam>`` on each note: number 1
    = the eighth-note beam, 2 = the sixteenth beam, and so on. "forward
    hook" / "backward hook" = a short beam stub. Chords carry the beam on
    their first note only. ``<backup>`` starts another voice in the same
    measure; ``<voice>`` says which.

Key dependencies: standard library + ``backend/music/score_tree.py``.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

# Beams needed for each note value (MusicXML <type>): eighth = 1 beam, …
BEAM_LEVELS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4}

# Note children that must come AFTER <beam> (MusicXML schema order).
AFTER_BEAM = ("notations", "lyric", "play", "listen")


def add_beams(root: ET.Element) -> int:
    """Add beams to every part of a score, in place.

    Args:
        root: Parsed MusicXML (``score_tree.parse``).

    Returns:
        How many beam groups were added.
    """
    added = 0
    for part in root.findall("part"):
        divisions = 1  # ticks per quarter note
        beats, beat_type = 4, 4
        for measure in part.findall("measure"):
            for attributes in measure.findall("attributes"):
                if attributes.findtext("divisions"):
                    divisions = int(float(attributes.findtext("divisions")))
                if attributes.find("time/beats") is not None:
                    try:
                        beats = int(attributes.findtext("time/beats").split("+")[0])
                        beat_type = int(attributes.findtext("time/beat-type"))
                    except (TypeError, ValueError):
                        pass  # odd time signature: keep the last good one
            if measure.find("note/beam") is not None:
                continue  # already beamed by whoever wrote the file
            group = group_length(divisions, beats, beat_type)
            for notes in _groups(measure, group):
                _write_beams(notes)
                added += 1
    return added


def group_length(divisions: int, beats: int, beat_type: int) -> Fraction:
    """Length of one beam group, in ticks (see the table in the module docstring).

    Compound time (top number divisible by 3, eighths or shorter: 6/8,
    9/8, 12/8, 3/8) groups by three beat-notes = a dotted quarter.
    """
    beat = Fraction(divisions * 4, beat_type)
    if beat_type >= 8 and beats % 3 == 0:
        return beat * 3
    return beat


def _groups(measure: ET.Element, group: Fraction) -> list[list[ET.Element]]:
    """Find runs of beamable notes (2+) inside one beat, per voice.

    Returns:
        Lists of chord-head <note> elements, each list one beam group.
    """
    groups: list[list[ET.Element]] = []
    current: list[ET.Element] = []
    current_key = None  # (voice, beat number) of the run being built
    position = Fraction(0)

    def close() -> None:
        nonlocal current
        if len(current) >= 2:
            groups.append(current)
        current = []

    for child in measure:
        if child.tag == "backup":
            close()
            position -= Fraction(child.findtext("duration") or 0)
            continue
        if child.tag == "forward":
            close()
            position += Fraction(child.findtext("duration") or 0)
            continue
        if child.tag != "note" or child.find("grace") is not None:
            continue
        if child.find("chord") is not None:
            continue  # chord tones share the head's beam
        length = Fraction(child.findtext("duration") or 0)
        start, position = position, position + length
        beamable = child.find("rest") is None and child.findtext("type") in BEAM_LEVELS
        beat_no = start // group if group else 0
        ends_in_beat = group and (start + length) <= (beat_no + 1) * group
        key = (child.findtext("voice") or "1", beat_no)
        if not (beamable and ends_in_beat):
            close()
            current_key = None
            continue
        if key != current_key:
            close()
            current_key = key
        current.append(child)
    close()
    return groups


def _write_beams(notes: list[ET.Element]) -> None:
    """Write <beam> marks for one group (levels 1, 2, … as the note values need)."""
    levels = [BEAM_LEVELS[n.findtext("type")] for n in notes]
    for level in range(1, max(levels) + 1):
        i = 0
        while i < len(notes):
            if levels[i] < level:
                i += 1
                continue
            run_end = i
            while run_end + 1 < len(notes) and levels[run_end + 1] >= level:
                run_end += 1
            if run_end > i:
                _put(notes[i], level, "begin")
                for j in range(i + 1, run_end):
                    _put(notes[j], level, "continue")
                _put(notes[run_end], level, "end")
            else:
                # A lone short note: a stub pointing into the group.
                _put(notes[i], level, "forward hook" if i == 0 else "backward hook")
            i = run_end + 1


def _put(note: ET.Element, level: int, value: str) -> None:
    """Insert <beam number=level>value</beam> at its schema place in a note."""
    beam = ET.Element("beam", number=str(level))
    beam.text = value
    for index, child in enumerate(note):
        if child.tag in AFTER_BEAM:
            note.insert(index, beam)
            return
    # No later elements: after the last real child (before trailing comments).
    index = len(note)
    while index > 0 and note[index - 1].tag is ET.Comment:
        index -= 1
    note.insert(index, beam)
