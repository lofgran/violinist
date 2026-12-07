"""
test_pieces_and_rhythm.py — Phase 2a fixes (2026-12-06): beams, triplet
repair, splitting a page into pieces, splitting a saved song, and the
"measures to check" list.

Scores are built by hand (tiny MusicXML), so each test shows the exact
situation it checks. Every test runs in its own temp data folder.
"""

from __future__ import annotations

import io
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi import UploadFile

from backend import storage
from backend.api import imports, songs
from backend.db import db
from backend.music import beams, beat_check, musicxml_io, rhythm_repair, score_tree, split
from backend.omr import assemble, jobs, marks, scan_check
from tests.backend.test_scan_import import make_pdf


@pytest.fixture(autouse=True)
def fresh_db() -> None:
    db.init_db()


# ---------------------------------------------------------------------
# Builders. divisions = 6: quarter 6, eighth 3, 16th 1.5 (not whole!), triplet quarter 4.
# ---------------------------------------------------------------------


def n(
    kind: str = "quarter", ticks: int = 6, step: str = "A", rest: bool = False, extra: str = ""
) -> str:
    """One note (or rest) of a type and length."""
    what = "<rest/>" if rest else f"<pitch><step>{step}</step><octave>4</octave></pitch>"
    return (
        f"<note>{what}<duration>{ticks}</duration><voice>1</voice><type>{kind}</type>{extra}</note>"
    )


TRIPLET = (
    "<time-modification><actual-notes>3</actual-notes>"
    "<normal-notes>2</normal-notes></time-modification>"
)


def score(*measures: str, beats: int = 4, beat_type: int = 4, divisions: int = 6) -> bytes:
    """One-part score; the first measure carries clef/key/time."""
    head = (
        f"<attributes><divisions>{divisions}</divisions><key><fifths>3</fifths></key>"
        f"<time><beats>{beats}</beats><beat-type>{beat_type}</beat-type></time>"
        "<clef><sign>G</sign><line>2</line></clef></attributes>"
    )
    body = "".join(
        f'<measure number="{i + 1}">{head if i == 0 else ""}{m}</measure>'
        for i, m in enumerate(measures)
    )
    return (
        '<?xml version="1.0"?><score-partwise version="4.0"><part-list>'
        '<score-part id="P1"><part-name>Violin</part-name></score-part></part-list>'
        f'<part id="P1">{body}</part></score-partwise>'
    ).encode()


def beams_of(root: ET.Element, measure: int = 1) -> list[list[str]]:
    """Beam marks per note in a measure: [["begin"], ["end"], []]."""
    m = root.find("part").findall("measure")[measure - 1]
    return [[b.text for b in note.findall("beam")] for note in m.findall("note")]


FINAL = '<barline location="right"><bar-style>light-heavy</bar-style></barline>'
REPEAT = (
    '<barline location="right"><bar-style>light-heavy</bar-style>'
    '<repeat direction="backward"/></barline>'
)


# ---------------------------------------------------------------------
# Beams
# ---------------------------------------------------------------------


def test_eighths_are_beamed_by_beat() -> None:
    root = score_tree.parse(score(n("eighth", 3) * 4 + n() * 2, beats=4))
    assert beams.add_beams(root) == 2
    assert beams_of(root) == [["begin"], ["end"], ["begin"], ["end"], [], []]


def test_sixteenths_get_a_second_beam_and_hooks() -> None:
    # beat 1: four 16ths; beat 2: eighth + 16th + 16th (divisions 4 here)
    sixteenth = n("16th", 1)
    eighth = n("eighth", 2)
    root = score_tree.parse(
        score(sixteenth * 4 + eighth + sixteenth * 2 + n(ticks=4) * 2, divisions=4)
    )
    beams.add_beams(root)
    marks = beams_of(root)
    assert marks[0] == ["begin", "begin"] and marks[3] == ["end", "end"]
    assert (
        marks[4] == ["begin"] and marks[5] == ["continue", "begin"] and marks[6] == ["end", "end"]
    )


def test_rests_and_beats_break_groups_and_existing_beams_stay() -> None:
    root = score_tree.parse(
        score(n("eighth", 3) + n("eighth", 3, rest=True) + n("eighth", 3) * 2 + n() * 3)
    )
    beams.add_beams(root)
    assert beams_of(root)[:4] == [[], [], ["begin"], ["end"]]
    already = score(
        n("eighth", 3, extra='<beam number="1">begin</beam>') + n("eighth", 3) + n() * 3
    )
    root = score_tree.parse(already)
    assert beams.add_beams(root) == 0


def test_compound_time_groups_three_eighths() -> None:
    root = score_tree.parse(score(n("eighth", 3) * 6, beats=6, beat_type=8))
    beams.add_beams(root)
    assert beams_of(root) == [["begin"], ["continue"], ["end"]] * 2


# ---------------------------------------------------------------------
# Triplet repair
# ---------------------------------------------------------------------


def test_false_triplet_is_removed() -> None:
    """Suzuki 'Lightly Row' m.3: four quarters read as 1 + a quarter triplet."""
    trio = n(ticks=4, extra=TRIPLET) * 3
    root = score_tree.parse(score(n() * 4, n() + trio))
    fixes = rhythm_repair.repair_triplets(root)
    assert fixes == [{"measure": 2, "part_id": "P1", "change": "undid a misread triplet"}]
    xml = score_tree.to_bytes(root)
    assert beat_check.check_beats(xml) == []
    assert rhythm_repair.tuplet_measures(root) == []


def test_missed_triplet_is_added() -> None:
    """Three eighths read without their '3' make a 4/4 measure too long."""
    root = score_tree.parse(score(n() * 4, n("eighth", 3) * 3 + n() * 3))
    fixes = rhythm_repair.repair_triplets(root)
    assert fixes[0]["change"] == "made 3 eighths a triplet"
    xml = score_tree.to_bytes(root)
    assert beat_check.check_beats(xml) == []
    assert rhythm_repair.tuplet_measures(root) == [{"measure": 2, "part_id": "P1"}]
    notes = root.find("part").findall("measure")[1].findall("note")
    assert notes[0].find("notations/tuplet").get("type") == "start"
    assert notes[2].find("notations/tuplet").get("type") == "stop"


def test_triplet_is_added_only_where_the_scan_shows_a_3() -> None:
    """With hints, a too-long measure without a "3" stays as read (and flagged)."""
    root = score_tree.parse(score(n() * 4, n("eighth", 3) * 3 + n() * 3))
    assert rhythm_repair.repair_triplets(root, add_allowed={1}) == []
    assert rhythm_repair.tuplet_measures(root) == []
    fixes = rhythm_repair.repair_triplets(root, add_allowed={2})
    assert fixes[0]["change"] == "made 3 eighths a triplet"


def test_missed_sixteenth_triplet_rescales_ticks() -> None:
    """2/3 of a 16th (1.5 ticks... here 3) needs finer ticks: the part is scaled ×3."""
    sixteenth = n("16th", 1)
    root = score_tree.parse(
        score(n(ticks=4) * 4, sixteenth * 3 + n("eighth", 2) + n(ticks=4) * 3, divisions=4)
    )
    fixes = rhythm_repair.repair_triplets(root)
    assert fixes and "triplet" in fixes[0]["change"]
    assert root.find("part/measure/attributes/divisions").text == "12"
    assert beat_check.check_beats(score_tree.to_bytes(root)) == []


def test_no_repair_when_nothing_fits_or_two_voices() -> None:
    long_measure = n() * 4 + n("eighth", 3)  # half a beat too long: no triplet fits that
    root = score_tree.parse(score(n() * 4, long_measure))
    assert rhythm_repair.repair_triplets(root) == []
    voices = n() * 3 + "<backup><duration>18</duration></backup>" + n() * 3
    root = score_tree.parse(score(n() * 4, voices))
    assert rhythm_repair.repair_triplets(root) == []


# ---------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------


def test_final_barline_suggests_a_new_piece() -> None:
    time_24 = "<attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>"
    xml = score(n() * 4, n() * 4 + FINAL, time_24 + n() * 2, n() * 2 + REPEAT)
    assert split.suggest_breaks(xml) == [
        {"start_measure": 3, "reason": "final bar line after m.2 · time changes to 2/4"}
    ]
    assert split.suggest_breaks(score(n() * 4 + REPEAT, n() * 4)) == []  # repeat ≠ end


def test_split_score_gives_complete_pieces() -> None:
    xml = score(n() * 4, n() * 4 + FINAL, n() * 4, n() * 4)
    first, second = split.split_score(xml, [3], ["Lightly Row", "Song of the Wind"])
    a, b = musicxml_io.read_metadata(first), musicxml_io.read_metadata(second)
    assert (a.title, a.measure_count) == ("Lightly Row", 2)
    # The second piece starts with its own key, time and clef, numbered from 1.
    assert (b.title, b.measure_count, b.key_signature, b.time_signature) == (
        "Song of the Wind",
        2,
        "A major",
        "4/4",
    )
    root = score_tree.parse(second)
    assert root.find("part/measure").get("number") == "1"
    assert root.find("part/measure/attributes/clef/sign").text == "G"
    assert split.is_final_barline(root.find("part").findall("measure")[-1])  # ends with a final bar


def test_assemble_turns_heavy_heavy_into_a_final_bar_and_ends_with_one(tmp_path: Path) -> None:
    xml = score(n() * 4 + FINAL.replace("light-heavy", "heavy-heavy"), n() * 4)
    page = tmp_path / "page-001.musicxml"
    page.write_bytes(xml)
    joined, _, _ = assemble.assemble([assemble.PageResult(1, page, None)], set(), "x")
    root = score_tree.parse(joined)
    measures = root.find("part").findall("measure")
    assert split.is_final_barline(measures[0]) and split.is_final_barline(measures[1])


def test_measure_positions_come_from_homr_note_positions(tmp_path: Path) -> None:
    """homr writes <!-- imgpos: x, y --> per note; the line's measures get spans."""
    pos = lambda x: f"<!-- imgpos: {x}, 100 -->"  # noqa: E731
    m1 = "".join(n(extra=pos(x)) for x in (200, 300, 400, 500))
    m2 = "".join(n(extra=pos(x)) for x in (700, 800, 900, 1000))
    page = tmp_path / "page-001.musicxml"
    page.write_bytes(score(m1, m2))
    boxes = tmp_path / "page-001.txt"
    boxes.write_text("0 0.5 0.2 0.9 0.05")  # line from x 0.05 to 0.95 of the page
    picture = tmp_path / "page-001.png"
    # Minimal PNG header: signature + IHDR with width 1200.
    picture.write_bytes(
        b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + (1200).to_bytes(4, "big") + b"\x00" * 8
    )
    xml, lines, _ = assemble.assemble([assemble.PageResult(1, page, boxes, picture)], set(), "x")
    assert lines[0].measure_x == [[0.05, 0.5], [0.5, 0.95]]  # border halfway between 500 and 700
    assert b"imgpos" not in xml  # positions don't stay in the saved score


# ---------------------------------------------------------------------
# Import: several songs from one page; song split
# ---------------------------------------------------------------------


def two_piece_job(tmp_path: Path) -> str:
    """An import whose page holds two pieces (final bar after m.2) and a false triplet in m.4."""
    job = imports.create_import([UploadFile(io.BytesIO(make_pdf(2)), filename="Suzuki 1.pdf")])
    stored = jobs.load_job(job["id"])
    pages_dir = jobs.job_dir(job["id"]) / "pages"
    pages_dir.mkdir()
    trio = n(ticks=4, extra=TRIPLET) * 3
    new_line = '<print new-system="yes"/>'
    # Four lines: [m1] [m2 + final bar] — big gap (a title) — [m3 m4] [m5]
    xml = score(
        n() * 4,
        new_line + n() * 4 + FINAL,
        new_line + n() * 4,
        n() + trio,
        new_line + n("eighth", 3) * 8,
    )
    (pages_dir / "page-002.musicxml").write_bytes(xml)
    (pages_dir / "page-002.png").write_bytes(b"png")
    centers = (0.125, 0.195, 0.495, 0.565)  # usual spacing 0.07; 0.30 before line 3
    (pages_dir / "page-002.txt").write_text("\n".join(f"0 0.5 {c} 0.8 0.05" for c in centers))
    stored.update(state=jobs.DONE, pages=[2], page_status={"2": {"status": "done"}})
    jobs._save_job(stored)
    return job["id"]


def test_import_suggests_pieces_and_lists_repairs(tmp_path: Path) -> None:
    job_id = two_piece_job(tmp_path)
    result = imports.get_import(job_id)["result"]
    assert result["pieces"]["starts"] == [3]
    assert result["pieces"]["ranges"] == [[1, 2], [3, 5]]
    kinds = {(f["measure"], f["kind"]) for f in result["flags"]}
    assert (4, scan_check.FIXED) in kinds  # false triplet removed, shown for a glance
    xml = imports.import_score(job_id).body
    assert b'<beam number="1">begin</beam>' in xml  # eighths in m.5 beamed


def test_final_bar_line_alone_is_only_offered(tmp_path: Path) -> None:
    """Without a big gap, a final bar line may just end a section: offered, not on."""
    job_id = two_piece_job(tmp_path)
    (jobs.job_dir(job_id) / "pages" / "page-002.txt").unlink()  # no layout known
    pieces = imports.get_import(job_id)["result"]["pieces"]
    assert pieces["starts"] == []
    assert pieces["suggested"][0]["likely"] is False
    assert pieces["suggested"][0]["reason"] == "final bar line after m.2"


def test_import_saves_one_song_per_piece(tmp_path: Path) -> None:
    job_id = two_piece_job(tmp_path)
    saved = imports.save_import(
        job_id, imports.SaveRequest(title="Lightly Row", piece_titles=["Song of the Wind"])
    )["songs"]
    assert [s["title"] for s in saved] == ["Lightly Row", "Song of the Wind"]
    second = saved[1]
    assert second["needs_check"] is True  # the auto-fixed m.4 (now m.2) wants a glance
    check = songs.get_check(second["id"])
    assert [f["measure"] for f in check["flags"]] == [2]
    meta = musicxml_io.read_metadata(storage.score_path(second["id"]).read_bytes())
    assert meta.measure_count == 3 and meta.key_signature == "A major"


def test_choosing_no_breaks_keeps_one_song(tmp_path: Path) -> None:
    job_id = two_piece_job(tmp_path)
    view = imports.change_import(job_id, imports.JobChanges(breaks=[]))
    assert view["result"]["pieces"]["ranges"] == [[1, 5]]
    saved = imports.save_import(job_id, imports.SaveRequest(title="Both"))["songs"]
    assert len(saved) == 1


def test_split_a_saved_song(tmp_path: Path) -> None:
    job_id = two_piece_job(tmp_path)
    imports.change_import(job_id, imports.JobChanges(breaks=[]))
    song = imports.save_import(job_id, imports.SaveRequest(title="Merged", tag_ids=[1]))["songs"][0]

    assert songs.split_suggestions(song["id"])["suggested"][0]["start_measure"] == 3
    result = songs.split_song(
        song["id"], songs.SplitRequest(start_measure=3, new_title="Song of the Wind")
    )
    first, second = result["first"], result["second"]
    assert first["title"] == "Merged" and second["title"] == "Song of the Wind"
    assert second["tag_ids"] == [1] and second["source_kind"] == "pdf"

    def count(song_id: int) -> int:
        return musicxml_io.read_metadata(storage.score_path(song_id).read_bytes()).measure_count

    assert (count(first["id"]), count(second["id"])) == (2, 3)
    assert list(storage.versions_dir(first["id"]).glob("*.musicxml"))  # old score kept
    # Each song keeps its own scan lines and measures to check.
    assert songs.get_check(first["id"])["flags"] == []
    assert first["needs_check"] is False and second["needs_check"] is True
    assert (storage.scan_dir(second["id"]) / "page-002.png").is_file()


def test_split_rejects_bad_measures() -> None:
    song = songs.create_blank_song(songs.BlankScoreRequest(title="x", measures=4))
    from fastapi import HTTPException
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        songs.SplitRequest(start_measure=1, new_title="y")

    with pytest.raises(HTTPException):
        songs.split_song(song["id"], songs.SplitRequest(start_measure=9, new_title="y"))


def test_slice_check_renumbers_lines_and_flags() -> None:
    check = {
        "source_file": "a.pdf",
        "pages": [1],
        "lines": [
            {
                "page": 1,
                "index": 0,
                "first_measure": 1,
                "last_measure": 4,
                "included": True,
                "source_keys": ["p1m1", "p1m2", "p1m3", "p1m4"],
                "measure_x": [[0, 1]] * 4,
                "box": None,
            },
        ],
        "flags": [{"measure": 3, "key": "p1m3", "ok": False}],
    }
    part = scan_check.slice_check(check, 3, 4)
    line = part["lines"][0]
    assert (line["first_measure"], line["last_measure"], line["source_keys"]) == (
        1,
        2,
        ["p1m3", "p1m4"],
    )
    assert part["flags"] == [{"measure": 1, "key": "p1m3", "ok": False}]
    assert json.dumps(part)  # stays JSON-friendly


def test_misread_time_signature_is_fixed_per_piece() -> None:
    """Suzuki p.11: piece 1 is 4/4 but read as 2/4; piece 2 (from m.6) really is 2/4."""
    trio = n(ticks=4, extra=TRIPLET) * 3
    piece1 = [n() * 4, n() * 4, n() * 2 + trio, n() * 4, n() * 4]  # false triplet in m.3
    piece2 = [n() * 2] * 5
    root = score_tree.parse(score(*piece1, *piece2, beats=2))
    fixes = rhythm_repair.repair_time_signatures(root, [6])
    assert fixes == [
        {
            "measure": 1,
            "part_id": "P1",
            "change": "time signature 2/4 → 4/4 (most measures have 4 beats)",
        }
    ]
    rhythm_repair.repair_triplets(root)
    xml = score_tree.to_bytes(root)
    assert beat_check.check_beats(xml) == []  # piece 2 kept its own 2/4
    assert musicxml_io.read_metadata(split.split_score(xml, [6])[1]).time_signature == "2/4"


def test_splitting_an_old_import_repairs_each_half() -> None:
    """A song saved before the repairs existed (false triplet, no beams) gets them on split."""
    trio = n(ticks=4, extra=TRIPLET) * 3
    old = score(n() * 4, n() + trio + FINAL, n("eighth", 3) * 8, n() * 4)
    with db.open_db() as conn:
        song_id = songs.create_song_with_score(
            conn, songs.SongDetails(title="Old import"), "pdf", old, needs_check=True
        )
    result = songs.split_song(song_id, songs.SplitRequest(start_measure=3, new_title="Second"))
    first = storage.score_path(result["first"]["id"]).read_bytes()
    second = storage.score_path(result["second"]["id"]).read_bytes()
    assert beat_check.check_beats(first) == []  # false triplet removed
    assert b"<beam" in second  # eighths beamed


def test_songs_are_saved_one_at_a_time(tmp_path: Path) -> None:
    """Save song 1, check song 2 later: the import keeps what isn't saved yet."""
    job_id = two_piece_job(tmp_path)
    first = imports.save_import(job_id, imports.SaveRequest(title="Lightly Row", piece=0))
    assert first["remaining"] is True and first["songs"][0]["title"] == "Lightly Row"
    view = imports.get_import(job_id)
    assert view["result"]["pieces"]["ranges"] == [[1, 3]]  # only song 2 is left
    assert view["saved_songs"][0]["title"] == "Lightly Row"
    second = imports.save_import(job_id, imports.SaveRequest(title="Song of the Wind", piece=0))
    assert second["remaining"] is False
    assert not jobs.job_dir(job_id).exists()
    assert (
        musicxml_io.read_metadata(
            storage.score_path(second["songs"][0]["id"]).read_bytes()
        ).measure_count
        == 3
    )


def test_a_new_page_without_title_room_continues_the_song() -> None:
    """A page that starts right at the top continues the song; title room starts a new one."""

    def line(page: int, index: int, measure: int, top: float, title: str | None = None) -> dict:
        return {
            "page": page,
            "index": index,
            "included": True,
            "first_measure": measure,
            "last_measure": measure,
            "box": [0.1, top, 0.9, top + 0.05],
            "title": title,
        }

    page1 = [line(1, i, i + 1, 0.2 + 0.07 * i) for i in range(3)]

    def page2(top: float) -> list[dict]:
        return [line(2, i, 4 + i, top + 0.07 * i, "Next" if i == 0 else None) for i in range(3)]

    xml = score(*[n() * 4] * 6)
    keys = [f"m{i}" for i in range(1, 7)]
    assert scan_check.piece_suggestions(xml, page1 + page2(0.06), keys) == []
    found = scan_check.piece_suggestions(xml, page1 + page2(0.2), keys)
    assert found[0]["start_measure"] == 4 and found[0]["likely"] and found[0]["title"] == "Next"


# ---------------------------------------------------------------------
# Fingerings, words and titles from the page text (marks.py)
# ---------------------------------------------------------------------


def _line_measures() -> list[ET.Element]:
    """One measure, four notes at x = 100, 200, 300, 400 (staff from y 500 to 540)."""
    trill = "<notations><ornaments><trill-mark/></ornaments></notations>"
    notes = "".join(
        n(extra=(trill if x == 200 else "") + f"<!-- imgpos: {x}, 520 -->")
        for x in (100, 200, 300, 400)
    )
    root = score_tree.parse(score(notes))
    return root.find("part").findall("measure")


def test_fingerings_go_on_the_nearest_note_and_replace_false_trills() -> None:
    measures = _line_measures()
    items = [
        {"text": "1", "score": 0.99, "box": [195, 470, 210, 492]},  # above note 2 (homr's "trill")
        {"text": "3", "score": 0.99, "box": [395, 545, 410, 567]},  # below note 4
        {
            "text": "7",
            "score": 0.99,
            "box": [295, 470, 310, 492],
        },  # not a finger (bow mark misread)
        {"text": "2", "score": 0.5, "box": [95, 470, 110, 492]},  # too unsure
        {"text": "rit.", "score": 0.97, "box": [280, 455, 330, 480]},
        {"text": "Doucement", "score": 0.99, "box": [100, 600, 300, 630]},  # not a musical word
    ]
    counts = marks.apply_marks(measures, items, [50, 500, 450, 540])
    assert counts == {
        "fingerings": 2,
        "words": 1,
        "trills_removed": 1,
        "bowings": 0,
        "triplet_hints": [0],  # the "3" below note 4 could be a triplet sign
    }
    notes = measures[0].findall("note")
    assert notes[1].find("notations/technical/fingering").text == "1"
    assert notes[1].find("notations/ornaments") is None
    assert notes[3].find("notations/technical/fingering").get("placement") == "below"
    direction = measures[0].find("direction")
    assert direction.find("direction-type/words").text == "rit."
    assert list(measures[0]).index(direction) < list(measures[0]).index(notes[2])


def test_title_above_prefers_the_big_centered_text() -> None:
    items = [
        {"text": "Song of the Wind", "score": 1.0, "box": [400, 100, 800, 160]},
        {"text": "Folk Song", "score": 1.0, "box": [1000, 120, 1150, 145]},
        {"text": "Moderato", "score": 1.0, "box": [100, 180, 260, 210]},
    ]
    assert marks.title_above(items, 50, 250, (0, 1200)) == "Song of the Wind"
    assert marks.title_above(items[2:], 50, 250, (0, 1200)) == "Moderato"  # only a tempo word
    assert marks.title_above(items, 220, 250, (0, 1200)) is None  # nothing in that band


def test_bowings_from_the_text_reader() -> None:
    """V above a note = up-bow; "n" (how ⊓ is often read) = down-bow."""
    measures = _line_measures()
    items = [
        {"text": "V", "score": 0.95, "box": [192, 470, 208, 490]},  # above note 2
        {"text": "n", "score": 0.9, "box": [292, 470, 308, 490]},  # above note 3
        {"text": "V", "score": 0.95, "box": [100, 300, 116, 320]},  # far above: not a bowing
    ]
    counts = marks.apply_marks(measures, items, [50, 500, 450, 540])
    assert counts["bowings"] == 2
    notes = measures[0].findall("note")
    assert notes[1].find("notations/technical/up-bow") is not None
    assert notes[2].find("notations/technical/down-bow") is not None
    assert notes[0].find("notations") is None
