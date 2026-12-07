"""
music/blank_score.py — makes an empty violin score to fill in with the Editor.

What it does:
    ``make_blank_score()`` writes a one-part MusicXML score: treble clef,
    the key / time / tempo you chose, and N measures that each hold one
    whole-measure rest. "Add Music → Blank score…" uses it.

Defaults (agreed 2026-12-06): C major, 4/4, 16 measures, ♩ = 80, treble clef.

MusicXML background:
    ``<divisions>`` = ticks per quarter note. We use 4, so a 16th note = 1
    tick and every common time signature fills a whole number of ticks.
    A whole-measure rest is ``<rest measure="yes"/>`` lasting the whole
    measure, whatever the time signature (this is how notation programs
    write an empty bar).

Key dependencies: standard library only (xml.etree).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

# Most measures a blank score may have (a long piece is ~200).
MAX_MEASURES = 500

# Ticks per quarter note (see module docstring).
DIVISIONS = 4


def make_blank_score(
    title: str,
    composer: str | None = None,
    key_fifths: int = 0,
    key_mode: str = "major",
    beats: int = 4,
    beat_type: int = 4,
    measures: int = 16,
    tempo_bpm: float = 80,
) -> bytes:
    """Build an empty violin score.

    Args:
        title: Shown above the music.
        composer: Optional, shown top right.
        key_fifths: Sharps (1..7) or flats (-1..-7); 0 = no sharps/flats.
        key_mode: "major" or "minor" (only changes the key's name).
        beats / beat_type: Time signature, e.g. 3 and 4 for 3/4.
        measures: How many empty measures (1..MAX_MEASURES).
        tempo_bpm: Metronome mark in quarter notes per minute.

    Returns:
        Plain MusicXML as bytes (UTF-8).
    """
    root = ET.Element("score-partwise", version="4.0")
    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = title
    identification = ET.SubElement(root, "identification")
    if composer:
        ET.SubElement(identification, "creator", type="composer").text = composer
    encoding = ET.SubElement(identification, "encoding")
    ET.SubElement(encoding, "software").text = "Violinist"

    part_list = ET.SubElement(root, "part-list")
    score_part = ET.SubElement(part_list, "score-part", id="P1")
    ET.SubElement(score_part, "part-name").text = "Violin"

    part = ET.SubElement(root, "part", id="P1")
    # Length of one measure in ticks: beats × (ticks in one beat_type note).
    measure_ticks = beats * DIVISIONS * 4 // beat_type
    for number in range(1, measures + 1):
        measure = ET.SubElement(part, "measure", number=str(number))
        if number == 1:
            _add_start(measure, key_fifths, key_mode, beats, beat_type, tempo_bpm)
        note = ET.SubElement(measure, "note")
        ET.SubElement(note, "rest", measure="yes")
        ET.SubElement(note, "duration").text = str(measure_ticks)
    if measures:
        barline = ET.SubElement(part[-1], "barline", location="right")
        ET.SubElement(barline, "bar-style").text = "light-heavy"  # final double bar

    xml = ET.tostring(root, encoding="unicode")
    head = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n'
    )
    return (head + xml).encode("utf-8")


def _add_start(
    measure: ET.Element, fifths: int, mode: str, beats: int, beat_type: int, tempo_bpm: float
) -> None:
    """Put clef, key, time and tempo into the first measure."""
    attributes = ET.SubElement(measure, "attributes")
    ET.SubElement(attributes, "divisions").text = str(DIVISIONS)
    key = ET.SubElement(attributes, "key")
    ET.SubElement(key, "fifths").text = str(fifths)
    ET.SubElement(key, "mode").text = mode
    time = ET.SubElement(attributes, "time")
    ET.SubElement(time, "beats").text = str(beats)
    ET.SubElement(time, "beat-type").text = str(beat_type)
    clef = ET.SubElement(attributes, "clef")
    ET.SubElement(clef, "sign").text = "G"  # treble clef: G on the 2nd line
    ET.SubElement(clef, "line").text = "2"

    # Printed metronome mark (♩ = 80) + the same tempo for playback.
    direction = ET.SubElement(measure, "direction", placement="above")
    direction_type = ET.SubElement(direction, "direction-type")
    metronome = ET.SubElement(direction_type, "metronome")
    ET.SubElement(metronome, "beat-unit").text = "quarter"
    ET.SubElement(metronome, "per-minute").text = _number(tempo_bpm)
    ET.SubElement(direction, "sound", tempo=_number(tempo_bpm))


def _number(value: float) -> str:
    """80.0 -> "80", 72.5 -> "72.5"."""
    return str(int(value)) if float(value).is_integer() else str(value)
