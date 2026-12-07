"""
musicxml_io.py — read MusicXML files (plain or compressed) and write exports.

What it does:
    - ``load_score_bytes()`` takes an uploaded file (``.musicxml``, ``.xml``
      or compressed ``.mxl``) and returns the plain MusicXML text as bytes.
    - ``read_metadata()`` pulls title, composer, key, time signature, tempo,
      measure count and part names out of that text, so the import dialog
      can fill its fields for you.
    - ``content_hash()`` fingerprints a score, for "already in your library".
    - ``make_mxl()`` packs a score into a compressed ``.mxl`` for sharing.

How it fits the app:
    ``backend/api/songs.py`` calls these during import, export and
    "Replace score". The score is always saved as plain
    ``songs/<id>/score.musicxml`` (Verovio and the Phase 2 editor read it).

Why the standard library (xml.etree, zipfile) and not music21:
    Reading a handful of header fields needs no music theory, and the
    standard library is fast and has no install. music21 arrives in
    Phase 2 when scores get edited (project.md §2).

MusicXML background (enough to read this file):
    A score is ``<score-partwise>`` -> ``<part>`` (one per instrument) ->
    ``<measure>`` -> notes. Title and composer sit near the top in
    ``<work>`` / ``<movement-title>`` / ``<identification>``. Key, time
    and tempo sit inside the first measure's ``<attributes>`` and
    ``<direction>`` elements.

Key dependencies: standard library only (hashlib, io, zipfile, xml.etree).
"""

from __future__ import annotations

import hashlib
import io
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath

# Largest score we accept, in bytes (after unzipping). Real violin parts
# are well under 5 MB; this stops a broken or hostile file from filling
# memory. 50 MB = 50 * 1024 * 1024.
MAX_SCORE_BYTES = 50 * 1024 * 1024

# File endings we accept for MusicXML uploads.
PLAIN_SUFFIXES = (".musicxml", ".xml")
COMPRESSED_SUFFIX = ".mxl"

# Media type written into exported .mxl files (MusicXML 4.0 spec, "mimetype" entry).
MXL_MIMETYPE = "application/vnd.recordare.musicxml"

# Key names by number of sharps (+) or flats (-), the MusicXML <fifths> value.
# Index 0 = 7 flats ... index 7 = no sharps/flats ... index 14 = 7 sharps.
MAJOR_KEYS = ["C♭", "G♭", "D♭", "A♭", "E♭", "B♭", "F", "C", "G", "D", "A", "E", "B", "F♯", "C♯"]
MINOR_KEYS = ["A♭", "E♭", "B♭", "F", "C", "G", "D", "A", "E", "B", "F♯", "C♯", "G♯", "D♯", "A♯"]


class ScoreError(ValueError):
    """Raised when an upload is not a MusicXML score we can use.

    The message is written for the user and is shown in the import dialog.
    """


@dataclass
class ScoreMetadata:
    """Facts read from a MusicXML file. Any field can be None if the file lacks it.

    Attributes:
        title: Work or movement title, e.g. "Gavotte".
        composer: e.g. "F.-J. Gossec".
        key_signature: e.g. "D major", "B minor".
        time_signature: e.g. "4/4", "6/8".
        tempo_bpm: Tempo marking in beats per minute (the score's own beat
            unit if it has a metronome mark, else quarter notes), e.g. 72.0.
        measure_count: Number of measures in the first part.
        part_names: Instrument names, e.g. ["Violin"]. More than one part
            means the file is a full score (e.g. violin + piano).
        parts: Same parts with their MusicXML ids, [{"id": "P1", "name": "Violin"}],
            for the "My part" picker.
        my_part_id: Best guess at the part you play: the first part
            named violin/violino/violon, else the first part.
    """

    title: str | None = None
    composer: str | None = None
    key_signature: str | None = None
    time_signature: str | None = None
    tempo_bpm: float | None = None
    measure_count: int = 0
    part_names: list[str] = field(default_factory=list)
    parts: list[dict] = field(default_factory=list)
    my_part_id: str | None = None

    def to_dict(self) -> dict:
        """Return a JSON-friendly dict."""
        return asdict(self)


def load_score_bytes(data: bytes, filename: str) -> bytes:
    """Turn an uploaded file into plain MusicXML bytes, checking it on the way.

    Args:
        data: The uploaded file's raw bytes.
        filename: Its original name; the ending decides how it is read.

    Returns:
        Plain MusicXML (``<score-partwise>``) as bytes, ready to save as
        ``score.musicxml``.

    Raises:
        ScoreError: wrong file type, broken zip/XML, too big, or not a
            partwise MusicXML score.
    """
    suffix = PurePosixPath(filename.lower()).suffix
    if suffix == COMPRESSED_SUFFIX:
        xml_bytes = _unzip_mxl(data)
    elif suffix in PLAIN_SUFFIXES:
        xml_bytes = data
    else:
        raise ScoreError("Choose a MusicXML file (.musicxml, .mxl or .xml).")

    if len(xml_bytes) > MAX_SCORE_BYTES:
        raise ScoreError("This file is too large to be a single score (over 50 MB).")
    _parse_root(xml_bytes)  # raises ScoreError if it is not usable
    return xml_bytes


def read_metadata(xml_bytes: bytes) -> ScoreMetadata:
    """Read title, composer, key, time, tempo, measures and parts from MusicXML.

    Only looks at the first part's first measures for key/time/tempo: that
    is where a score states them. Later changes are ignored here.

    Args:
        xml_bytes: Plain MusicXML, as returned by ``load_score_bytes``.

    Returns:
        ScoreMetadata with whatever the file contains.
    """
    root = _parse_root(xml_bytes)
    meta = ScoreMetadata()

    # Title: prefer <work><work-title>, then <movement-title>.
    meta.title = _text(root, "work/work-title") or _text(root, "movement-title")

    # Composer: <identification><creator type="composer">.
    for creator in root.findall("identification/creator"):
        if creator.get("type") == "composer" and (creator.text or "").strip():
            meta.composer = creator.text.strip()
            break

    # Part names, from the <part-list> header.
    meta.parts = [
        {"id": sp.get("id", ""), "name": _text(sp, "part-name") or "Part"}
        for sp in root.findall("part-list/score-part")
    ]
    meta.part_names = [p["name"] for p in meta.parts]
    meta.my_part_id = default_part_id(meta.parts)

    part = root.find("part")
    if part is None:
        return meta
    measures = part.findall("measure")
    meta.measure_count = len(measures)

    # Key, time and tempo: first one found in the first few measures.
    # (Pickup measures sometimes put the tempo in measure 1 or 2.)
    for measure in measures[:4]:
        if meta.key_signature is None:
            meta.key_signature = _key_name(measure.find("attributes/key"))
        if meta.time_signature is None:
            meta.time_signature = _time_name(measure.find("attributes/time"))
        if meta.tempo_bpm is None:
            meta.tempo_bpm = _tempo(measure)
    return meta


def default_part_id(parts: list[dict]) -> str | None:
    """Guess which part a violinist plays.

    Args:
        parts: [{"id", "name"}] in score order.

    Returns:
        Id of the first part whose name mentions the violin (English,
        Italian, French, German spellings), else the first part's id,
        or None if there are no parts. "Violin II" still counts: in a
        duet you pick the other one by hand.
    """
    for part in parts:
        name = part["name"].lower()
        if any(word in name for word in ("violin", "violino", "violon", "violine", "vln", "vn.")):
            return part["id"]
    return parts[0]["id"] if parts else None


def content_hash(xml_bytes: bytes) -> str:
    """Return the SHA-256 fingerprint (64 hex characters) of a score.

    Same bytes = same hash. Used to warn when importing a file that is
    already in the library. Hashing the unzipped text means a ``.mxl`` and
    the ``.musicxml`` inside it count as the same file.
    """
    return hashlib.sha256(xml_bytes).hexdigest()


def make_mxl(xml_bytes: bytes, inner_name: str = "score.musicxml") -> bytes:
    """Pack a score into a compressed MusicXML (``.mxl``) file.

    Layout follows the MusicXML spec so MuseScore, Finale, Sibelius and
    Dorico open it: an uncompressed ``mimetype`` entry first, then
    ``META-INF/container.xml`` pointing at the score.

    Args:
        xml_bytes: Plain MusicXML.
        inner_name: File name of the score inside the zip.

    Returns:
        The ``.mxl`` file as bytes.
    """
    container = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<container>\n"
        "  <rootfiles>\n"
        f'    <rootfile full-path="{inner_name}" media-type="{MXL_MIMETYPE}"/>\n'
        "  </rootfiles>\n"
        "</container>\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("mimetype", MXL_MIMETYPE, compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr(inner_name, xml_bytes, compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------


def _unzip_mxl(data: bytes) -> bytes:
    """Return the score inside a ``.mxl`` zip.

    The spec says ``META-INF/container.xml`` names the score ("rootfile").
    Some programs skip that file, so fall back to the first .musicxml/.xml
    entry outside META-INF.
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as err:
        raise ScoreError("This .mxl file is damaged (not a valid zip).") from err

    with zf:
        names = zf.namelist()
        target = None
        if "META-INF/container.xml" in names:
            try:
                container = ET.fromstring(zf.read("META-INF/container.xml"))
                rootfile = container.find(".//rootfile")
                if rootfile is not None:
                    target = rootfile.get("full-path")
            except ET.ParseError:
                target = None  # broken container: use the fallback below
        if target not in names:
            candidates = [
                n
                for n in names
                if not n.startswith("META-INF/") and n.lower().endswith(PLAIN_SUFFIXES)
            ]
            target = candidates[0] if candidates else None
        if target is None:
            raise ScoreError("No MusicXML score found inside this .mxl file.")

        # Check the unzipped size BEFORE reading, so a tiny zip that
        # unpacks to gigabytes ("zip bomb") is refused.
        if zf.getinfo(target).file_size > MAX_SCORE_BYTES:
            raise ScoreError("This file is too large to be a single score (over 50 MB).")
        return zf.read(target)


def _parse_root(xml_bytes: bytes) -> ET.Element:
    """Parse MusicXML and return the root element, or raise ScoreError.

    ElementTree never downloads the DTD named in a MusicXML file's
    DOCTYPE line, so parsing works offline and is safe.
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as err:
        raise ScoreError(f"This file is not valid MusicXML ({err}).") from err
    if root.tag == "score-timewise":
        raise ScoreError(
            "This is 'timewise' MusicXML, which the app can't show yet. "
            "Export it again as standard (partwise) MusicXML."
        )
    if root.tag != "score-partwise":
        raise ScoreError("This XML file is not a MusicXML score.")
    if root.find("part") is None:
        raise ScoreError("This MusicXML file has no music in it (no parts).")
    return root


def _text(element: ET.Element, path: str) -> str | None:
    """Return stripped text at ``path`` under ``element``, or None if missing/blank."""
    found = element.find(path)
    if found is None or found.text is None:
        return None
    text = " ".join(found.text.split())  # collapse line breaks/spaces in titles
    return text or None


def _key_name(key: ET.Element | None) -> str | None:
    """Turn ``<key><fifths>2</fifths><mode>major</mode></key>`` into "D major".

    ``fifths`` = number of sharps (positive) or flats (negative), -7..7.
    Missing ``mode`` means major (most files leave it out).
    """
    if key is None:
        return None
    fifths_text = _text(key, "fifths")
    if fifths_text is None:
        return None
    try:
        fifths = int(fifths_text)
    except ValueError:
        return None
    if not -7 <= fifths <= 7:
        return None
    mode = (_text(key, "mode") or "major").lower()
    if mode == "minor":
        return f"{MINOR_KEYS[fifths + 7]} minor"
    return f"{MAJOR_KEYS[fifths + 7]} major"


def _time_name(time: ET.Element | None) -> str | None:
    """Turn ``<time><beats>3</beats><beat-type>4</beat-type></time>`` into "3/4"."""
    if time is None:
        return None
    beats = _text(time, "beats")
    beat_type = _text(time, "beat-type")
    if beats and beat_type:
        return f"{beats}/{beat_type}"
    return None


def _tempo(measure: ET.Element) -> float | None:
    """Return the tempo marked in one measure, in beats per minute, or None.

    Order of preference:
      1. A printed metronome mark (♩ = 72): ``<metronome><per-minute>``.
         This is in the score's own beat unit, which is what a player sets.
      2. A playback tempo: ``<sound tempo="72">``, always quarter notes per minute.
    """
    for per_minute in measure.iter("per-minute"):
        number = _to_number(per_minute.text)
        if number:
            return number
    for sound in measure.iter("sound"):
        number = _to_number(sound.get("tempo"))
        if number:
            return number
    return None


def _to_number(text: str | None) -> float | None:
    """Parse "72" or "72.5" into a float; None for blanks or text like "c. 72"."""
    try:
        value = float((text or "").strip())
    except ValueError:
        return None
    return value if value > 0 else None
