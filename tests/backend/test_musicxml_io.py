"""
test_musicxml_io.py — reading MusicXML (plain + .mxl), metadata, and .mxl export.

Uses tests/fixtures/d_major_scale.musicxml, a tiny original score
(D major scale, 4/4, ♩ = 72, 4 measures, one Violin part).
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from backend.music import musicxml_io
from backend.music.musicxml_io import ScoreError

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "d_major_scale.musicxml"


def scale_bytes() -> bytes:
    """Return the fixture score's bytes."""
    return FIXTURE.read_bytes()


def test_reads_metadata() -> None:
    meta = musicxml_io.read_metadata(scale_bytes())
    assert meta.title == "D Major Scale"
    assert meta.composer == "Test Fixture"
    assert meta.key_signature == "D major"
    assert meta.time_signature == "4/4"
    assert meta.tempo_bpm == 72
    assert meta.measure_count == 4
    assert meta.part_names == ["Violin"]


def test_mxl_round_trip() -> None:
    """make_mxl() output loads back to the same score, so hashes match too."""
    mxl = musicxml_io.make_mxl(scale_bytes())
    with zipfile.ZipFile(io.BytesIO(mxl)) as zf:
        assert zf.namelist()[0] == "mimetype"  # spec: mimetype entry comes first
        assert zf.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
    back = musicxml_io.load_score_bytes(mxl, "Scale.MXL")
    assert back == scale_bytes()
    assert musicxml_io.content_hash(back) == musicxml_io.content_hash(scale_bytes())


def test_mxl_without_container_uses_first_score() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("piece.musicxml", scale_bytes())
    assert musicxml_io.load_score_bytes(buffer.getvalue(), "x.mxl") == scale_bytes()


@pytest.mark.parametrize(
    ("data", "name", "message"),
    [
        (b"%PDF-1.7", "scan.pdf", "Choose a MusicXML file"),
        (b"<score-partwise><part", "broken.musicxml", "not valid MusicXML"),
        (b"<html></html>", "page.xml", "not a MusicXML score"),
        (b"<score-timewise><part/></score-timewise>", "t.musicxml", "timewise"),
        (b"<score-partwise></score-partwise>", "empty.musicxml", "no music"),
        (b"not a zip", "bad.mxl", "damaged"),
    ],
)
def test_bad_files_get_readable_errors(data: bytes, name: str, message: str) -> None:
    with pytest.raises(ScoreError, match=message):
        musicxml_io.load_score_bytes(data, name)


@pytest.mark.parametrize(
    ("fifths", "mode", "expected"),
    [
        ("0", None, "C major"),
        ("-3", "minor", "C minor"),
        ("7", "major", "C♯ major"),
        ("-1", None, "F major"),
    ],
)
def test_key_names(fifths: str, mode: str | None, expected: str) -> None:
    mode_xml = f"<mode>{mode}</mode>" if mode else ""
    xml = (
        "<score-partwise><part id='P1'><measure number='1'><attributes>"
        f"<key><fifths>{fifths}</fifths>{mode_xml}</key>"
        "</attributes></measure></part></score-partwise>"
    ).encode()
    assert musicxml_io.read_metadata(xml).key_signature == expected


def test_missing_fields_are_none() -> None:
    xml = b"<score-partwise><part id='P1'><measure number='1'/></part></score-partwise>"
    meta = musicxml_io.read_metadata(xml)
    assert (meta.title, meta.composer, meta.key_signature, meta.tempo_bpm) == (None,) * 4
    assert meta.measure_count == 1
