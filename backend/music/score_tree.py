"""
music/score_tree.py — small helpers for working on a MusicXML tree.

What it does:
    - ``parse()``      reads MusicXML into an ElementTree, keeping comments
                       (homr writes each note's place on the page as
                       ``<!-- imgpos: x, y -->``; the Check step uses them).
    - ``to_bytes()``   writes it back with the usual header.
    - ``AttrState``    carries key / time / clef / divisions across measures
                       that are left out (unticked lines) or start a new
                       piece (splitting), so every piece starts complete and
                       nothing is printed twice.

How it fits the app:
    Used by ``backend/omr/assemble.py`` (joining pages), ``split.py``
    (one score → several songs), ``beams.py`` and ``rhythm_repair.py``.

MusicXML background:
    ``<attributes>`` at the start of a measure sets divisions (ticks per
    quarter note), key, time signature and clef. They stay in force until
    changed. The order of its children is fixed by the MusicXML schema.

Key dependencies: standard library only (xml.etree).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

# Order of children inside <attributes>, from the MusicXML 4.0 schema.
# Rebuilding in this order keeps the file valid for Verovio and MuseScore.
ATTRIBUTE_ORDER = (
    "footnote",
    "level",
    "divisions",
    "key",
    "time",
    "staves",
    "part-symbol",
    "instruments",
    "clef",
    "staff-details",
    "transpose",
    "for-part",
    "directive",
    "measure-style",
)


def parse(xml_bytes: bytes) -> ET.Element:
    """Parse MusicXML, keeping comments (e.g. homr's ``imgpos``). Returns the root."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    parser.feed(xml_bytes)
    return parser.close()


def parse_file(path) -> ET.Element:
    """``parse()`` for a file on disk."""
    with open(path, "rb") as f:
        return parse(f.read())


def strip_comments(root: ET.Element) -> None:
    """Remove every comment (they describe homr's page picture, not the music)."""
    for parent in root.iter():
        for child in list(parent):
            if child.tag is ET.Comment:
                parent.remove(child)


# ---------------------------------------------------------------------
# Carrying key / time / clef across measures that are left out
# ---------------------------------------------------------------------


class AttrState:
    """Remembers divisions, key, time and clefs for one part.

    ``actual``  = what the source music has reached (every measure, kept or not)
    ``emitted`` = what the joined score has already stated
    Values are stored as text (ET.tostring) so they are easy to compare.
    """

    def __init__(self) -> None:
        self.actual: dict[str, str] = {}
        self.emitted: dict[str, str] = {}

    @staticmethod
    def _slot(child: ET.Element) -> str | None:
        """Name a remembered setting: "divisions", "key", "time", "clef1", "clef2"…"""
        if child.tag in ("divisions", "key", "time"):
            return child.tag
        if child.tag == "clef":
            return f"clef{child.get('number', '1')}"
        return None

    def read(self, measure: ET.Element, start_only: bool) -> None:
        """Update ``actual`` from this measure's <attributes>.

        Args:
            start_only: True = only the <attributes> before the first note
                (the measure's starting state); False = all of them.
        """
        for attributes in attribute_blocks(measure, start=True, rest=not start_only):
            for child in attributes:
                slot = self._slot(child)
                if slot:
                    self.actual[slot] = ET.tostring(child, encoding="unicode").strip()

    def read_rest(self, measure: ET.Element) -> None:
        """Note changes made mid-measure (e.g. a clef change) in a kept measure.

        They stay where they are in the measure, so they count as stated.
        """
        for attributes in attribute_blocks(measure, start=False, rest=True):
            for child in attributes:
                slot = self._slot(child)
                if slot:
                    text = ET.tostring(child, encoding="unicode").strip()
                    self.actual[slot] = self.emitted[slot] = text

    def write(self, measure: ET.Element) -> None:
        """Make this kept measure state exactly what changed since the last kept one.

        Adds settings that changed while lines were left out; removes
        settings that merely repeat what is already in force.
        """
        start_blocks = attribute_blocks(measure, start=True, rest=False)
        attributes = start_blocks[0] if start_blocks else None
        if attributes is None:
            attributes = ET.Element("attributes")
            measure.insert(first_music_index(measure), attributes)
        present = {self._slot(c): c for c in attributes if self._slot(c)}

        for slot, text in self.actual.items():
            if self.emitted.get(slot) == text:
                if slot in present:
                    attributes.remove(present[slot])  # unchanged: don't print again
            elif slot not in present:
                attributes.append(ET.fromstring(text))  # changed in a left-out line
        self.emitted.update(self.actual)
        sort_attributes(attributes)
        if len(attributes) == 0:
            measure.remove(attributes)


def attribute_blocks(measure: ET.Element, start: bool, rest: bool) -> list[ET.Element]:
    """The measure's <attributes> elements before its first note ("start")
    and/or after it ("rest")."""
    blocks, seen_music = [], False
    for child in measure:
        if child.tag in ("note", "backup", "forward"):
            seen_music = True
        elif child.tag == "attributes" and ((start and not seen_music) or (rest and seen_music)):
            blocks.append(child)
    return blocks


def first_music_index(measure: ET.Element) -> int:
    """Where <attributes> goes: after any <print> at the start of the measure."""
    for i, child in enumerate(measure):
        if child.tag != "print":
            return i
    return len(measure)


def sort_attributes(attributes: ET.Element) -> None:
    """Put <attributes> children in schema order (clefs by staff number)."""
    children = list(attributes)

    def order(child: ET.Element) -> tuple[int, int]:
        rank = ATTRIBUTE_ORDER.index(child.tag) if child.tag in ATTRIBUTE_ORDER else 99
        return rank, int(child.get("number", "1") or 1)

    for child in children:
        attributes.remove(child)
    for child in sorted(children, key=order):
        attributes.append(child)


def to_bytes(root: ET.Element) -> bytes:
    """Serialize a score with the XML declaration and MusicXML doctype other programs expect."""
    xml = ET.tostring(root, encoding="unicode")
    head = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n'
    )
    return (head + xml).encode("utf-8")
