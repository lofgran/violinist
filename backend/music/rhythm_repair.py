"""
music/rhythm_repair.py — fixes the music reader's triplet mistakes when the beats prove it.

Why: homr's most common rhythm mistake is triplets. It reads plain notes
as triplets (Suzuki "Lightly Row": four quarters read as 1 + a quarter-
note triplet), or misses the little "3" and reads triplets as plain
notes. Either way the measure's beats stop adding up.

What it does, for each measure whose beats don't add up (one voice only):
    1. Remove triplets: if the measure adds up once its triplet notes are
       plain notes again, do that ("undid a misread triplet": homr saw a
       triplet that isn't on the page).
    2. Add triplets: look for groups of 3 equal notes in a row (e.g. three
       eighths) not yet in a triplet. If turning some of them into triplets
       makes the measure add up exactly, do that, using as few groups as
       possible, earliest first ("made 3 eighths a triplet").
    Nothing is changed when neither fits exactly, or when the measure has
    two voices (too many possibilities; left for the Editor).

Before that, ``repair_time_signatures()`` fixes a misread time signature:
if most measures of a section hold the same number of beats and the time
signature disagrees (Suzuki "Go Tell Aunt Rhody": 4/4 read as 2/4, so
every measure looked too long), the time signature is changed to match.

Every repair is reported, so the Check step shows it ("auto-fixed") for
a quick look against the scan. ``tuplet_measures()`` lists measures that
still contain triplets, also shown for a look, because homr gets them
wrong often.

How it fits the app:
    ``backend/omr/jobs.py`` runs ``repair_time_signatures()`` then
    ``repair_triplets()`` on each PDF/photo import, before beaming and the
    beat check.

MusicXML background:
    A triplet note has ``<time-modification><actual-notes>3</actual-notes>
    <normal-notes>2</normal-notes></time-modification>`` (3 in the time of
    2) and a duration 2/3 of the plain note. ``<tuplet type="start|stop">``
    in ``<notations>`` draws the bracket and "3". ``<divisions>`` = ticks
    per quarter; if 2/3 of a note isn't a whole number of ticks, the
    part's ticks are all multiplied by 3 first.

Key dependencies: standard library (xml.etree, fractions, itertools) + score_tree.
"""

from __future__ import annotations

import copy
import itertools
import xml.etree.ElementTree as ET
from fractions import Fraction

from backend.music import score_tree

# Time signature repair: a section needs at least this many measures, and
# at least this share of them (pickup excluded) must agree on one length.
MIN_SECTION_MEASURES = 4
MIN_AGREEING_SHARE = 0.6

# Most groups of 3 to try in one measure (2^12 = 4096 combinations max).
MAX_CANDIDATE_GROUPS = 12

# Plural note names for the report.
TYPE_NAMES = {
    "whole": "whole notes",
    "half": "half notes",
    "quarter": "quarters",
    "eighth": "eighths",
    "16th": "sixteenths",
    "32nd": "32nds",
}

# Note children that come after <time-modification> (MusicXML schema order).
AFTER_TIME_MOD = ("stem", "notehead", "notehead-text", "staff", "beam", "notations", "lyric")


def repair_triplets(root: ET.Element, add_allowed: set[int] | None = None) -> list[dict]:
    """Fix triplet mistakes in place (see module docstring).

    Args:
        root: Parsed MusicXML.
        add_allowed: Measure positions (1-based) where a triplet may be
            *added*, e.g. where the scan shows a "3". None = anywhere.
            Removing a misread triplet is always allowed.

    Returns:
        [{"measure": 3, "part_id": "P1", "change": "undid a misread triplet"}], score order.
    """
    fixes = []
    _parents.clear()  # ids from an earlier score must not linger
    for part in root.findall("part"):
        part_id = part.get("id", "")
        divisions = 1
        beats: Fraction | None = None
        beat_type = 4
        for position, measure in enumerate(part.findall("measure"), start=1):
            for attributes in measure.findall("attributes"):
                if attributes.findtext("divisions"):
                    divisions = int(float(attributes.findtext("divisions")))
                time = attributes.find("time")
                if time is not None:
                    beats, beat_type = _read_time(time)
            if beats is None or measure.find("backup") is not None:
                continue
            expected = beats * Fraction(divisions * 4, beat_type)
            notes = _timed_notes(measure)
            total = sum((_ticks(n) for n in notes), Fraction(0))
            if total == expected or not notes:
                continue
            if position == 1 and total < expected:
                continue  # probably a pickup measure: short on purpose
            change = _try_remove(notes, total, expected)
            if change is None and (add_allowed is None or position in add_allowed):
                change, scale = _try_add(notes, total, expected)
                if change and scale != 1:
                    _scale_part(part, scale)
                    divisions *= scale
                    change, _ = _try_add(_timed_notes(measure), total * scale, expected * scale)
            if change:
                fixes.append({"measure": position, "part_id": part_id, "change": change})
    return fixes


def repair_time_signatures(root: ET.Element, section_starts: list[int] | None = None) -> list[dict]:
    """Change a misread time signature to what most of its measures hold.

    A "section" runs from one time signature to the next, or to the start
    of another piece (``section_starts``: a Suzuki page holds two pieces,
    and a fix in the first must not leak into the second). In each section
    of MIN_SECTION_MEASURES+ measures (first measure left out: it may be a
    pickup), each measure votes for its length, both as read and with its
    triplets undone (homr's false triplets scatter the lengths). If at
    least MIN_AGREEING_SHARE of the measures agree on a length other than
    the time signature's, and it is a whole number of beats, the section's
    time signature becomes that (beat type kept, e.g. 2/4 → 4/4).

    Args:
        root: Parsed MusicXML (changed in place).
        section_starts: Extra measure positions (1-based) where a section
            begins, e.g. where a new piece starts.

    Returns:
        [{"measure": first measure of the section, "part_id",
          "change": "time signature 2/4 → 4/4 (most measures have 4 beats)"}]
    """
    starts = set(section_starts or [])
    fixes = []
    for part in root.findall("part"):
        measures = part.findall("measure")
        divisions = 1
        time: ET.Element | None = None  # the <time> in force
        sections: list[dict] = []
        for position, measure in enumerate(measures, start=1):
            own_time = None
            for attributes in measure.findall("attributes"):
                if attributes.findtext("divisions"):
                    divisions = int(float(attributes.findtext("divisions")))
                if attributes.find("time/beats") is not None:
                    own_time = time = attributes.find("time")
            if time is None:
                continue
            if own_time is not None or position in starts or not sections:
                sections.append(
                    {
                        "start": position,
                        "time": time,
                        "own": own_time is not None,
                        "divisions": divisions,
                        "votes": [],
                    }
                )
            if measure.find("backup") is None and (notes := _timed_notes(measure)):
                sections[-1]["votes"].append(_lengths(notes))
        for index, section in enumerate(sections):
            following = sections[index + 1] if index + 1 < len(sections) else None
            change = _fix_section(section, following, measures)
            if change:
                fixes.append(
                    {"measure": section["start"], "part_id": part.get("id", ""), "change": change}
                )
    return fixes


def _lengths(notes: list[ET.Element]) -> set[Fraction]:
    """A measure's length as read, and with every tuplet note made plain."""
    read = sum((_ticks(n) for n in notes), Fraction(0))
    plain = Fraction(0)
    for note in notes:
        if note.find("time-modification") is not None:
            actual, normal = _ratio(note)
            plain += _ticks(note) * actual / normal
        else:
            plain += _ticks(note)
    return {read, plain}


def _fix_section(section: dict, following: dict | None, measures: list[ET.Element]) -> str | None:
    """Change one section's time signature if its measures clearly disagree with it."""
    votes = section["votes"][1:]  # first measure may be a pickup
    if len(votes) < MIN_SECTION_MEASURES - 1:
        return None
    time = section["time"]
    beats, beat_type = _read_time(time)
    if beats is None:
        return None
    candidates = set().union(*votes)
    best = max(candidates, key=lambda length: sum(length in v for v in votes))
    if sum(best in v for v in votes) < MIN_AGREEING_SHARE * len(votes):
        return None
    new_beats = best / Fraction(section["divisions"] * 4, beat_type)
    if new_beats == beats or new_beats.denominator != 1 or not 1 <= new_beats <= 12:
        return None

    old_text = f"{time.findtext('beats')}/{beat_type}"
    new_text = f"{int(new_beats)}/{beat_type}"
    # The next section may only inherit this time signature: give it its own
    # copy of the OLD one first, so the change stays inside this section.
    if following is not None and not following["own"]:
        kept = copy.deepcopy(time)
        _put_time(measures[following["start"] - 1], kept)
        following["time"], following["own"] = kept, True
    if section["own"]:
        target = time
    else:  # inherited from an earlier piece: write a new one here
        target = copy.deepcopy(time)
        _put_time(measures[section["start"] - 1], target)
    target.find("beats").text = str(int(new_beats))
    target.attrib.pop("symbol", None)  # a "common"/"cut" symbol no longer matches
    return f"time signature {old_text} → {new_text} (most measures have {int(new_beats)} beats)"


def _put_time(measure: ET.Element, time: ET.Element) -> None:
    """Put a <time> into a measure's starting <attributes> (made if needed), in schema order."""
    blocks = score_tree.attribute_blocks(measure, start=True, rest=False)
    if blocks:
        attributes = blocks[0]
        for old in attributes.findall("time"):
            attributes.remove(old)
    else:
        attributes = ET.Element("attributes")
        measure.insert(score_tree.first_music_index(measure), attributes)
    attributes.append(time)
    score_tree.sort_attributes(attributes)


def tuplet_measures(root: ET.Element) -> list[dict]:
    """Measures that contain triplets (or other tuplets): [{"measure", "part_id"}]."""
    found = []
    for part in root.findall("part"):
        for position, measure in enumerate(part.findall("measure"), start=1):
            if measure.find("note/time-modification") is not None:
                found.append({"measure": position, "part_id": part.get("id", "")})
    return found


# ---------------------------------------------------------------------
# 1. Remove triplets
# ---------------------------------------------------------------------


def _try_remove(notes: list[ET.Element], total: Fraction, expected: Fraction) -> str | None:
    """Turn every tuplet note back into a plain note if that makes the measure fit."""
    tuplets = [n for n in notes if n.find("time-modification") is not None]
    if not tuplets:
        return None
    plain_total = total
    new_lengths = {}
    for note in tuplets:
        actual, normal = _ratio(note)
        plain = _ticks(note) * actual / normal
        if plain.denominator != 1:
            return None
        new_lengths[id(note)] = plain
        plain_total += plain - _ticks(note)
    if plain_total != expected:
        return None
    for note in tuplets:
        for tone in _with_chord_tones(note):
            tone.find("duration").text = str(int(new_lengths[id(note)]))
            if tone.find("time-modification") is not None:
                tone.remove(tone.find("time-modification"))
            for notations in tone.findall("notations"):
                for tuplet in notations.findall("tuplet"):
                    notations.remove(tuplet)
    groups = max(1, len(tuplets) // 3)
    return "undid a misread triplet" if groups == 1 else f"undid {groups} misread triplets"


# ---------------------------------------------------------------------
# 2. Add triplets
# ---------------------------------------------------------------------


def _try_add(
    notes: list[ET.Element], total: Fraction, expected: Fraction
) -> tuple[str | None, int]:
    """Make some groups of 3 equal notes into triplets if that fits exactly.

    Returns:
        (report text or None, scale). scale 3 = durations must be ×3 first
        (2/3 of a note isn't a whole number of ticks); nothing changed yet.
    """
    excess = total - expected
    if excess <= 0:
        return None, 1
    candidates = _candidate_groups(notes)[:MAX_CANDIDATE_GROUPS]
    # Each group of three notes of length d shrinks from 3d to 2d: saves d.
    for size in range(1, len(candidates) + 1):
        for chosen in itertools.combinations(candidates, size):
            if sum((_ticks(g[0]) for g in chosen), Fraction(0)) != excess:
                continue
            if any((_ticks(g[0]) * 2 / 3).denominator != 1 for g in chosen):
                return "scale", 3
            for group in chosen:
                _make_triplet(group)
            kinds = {TYPE_NAMES.get(g[0].findtext("type") or "", "notes") for g in chosen}
            what = " and ".join(sorted(kinds))
            if size == 1:
                return f"made 3 {what} a triplet", 1
            return f"made {size} groups of 3 {what} triplets", 1
    return None, 1


def _candidate_groups(notes: list[ET.Element]) -> list[list[ET.Element]]:
    """Non-overlapping runs of 3 notes in a row with the same type and length, not tuplets."""
    groups = []
    i = 0
    while i + 2 < len(notes):
        trio = notes[i : i + 3]
        same = (
            all(n.find("time-modification") is None for n in trio)
            and len({(n.findtext("type"), _ticks(n), len(n.findall("dot"))) for n in trio}) == 1
            and trio[0].findtext("type") in TYPE_NAMES
        )
        if same:
            groups.append(trio)
            i += 3
        else:
            i += 1
    return groups


def _make_triplet(group: list[ET.Element]) -> None:
    """Write 3-in-the-time-of-2 on three notes, with the bracket on the first and last."""
    for index, note in enumerate(group):
        new_length = str(int(_ticks(note) * 2 / 3))
        for tone in _with_chord_tones(note):  # a chord's notes all change together
            tone.find("duration").text = new_length
            modification = ET.Element("time-modification")
            ET.SubElement(modification, "actual-notes").text = "3"
            ET.SubElement(modification, "normal-notes").text = "2"
            _insert_before(tone, modification, AFTER_TIME_MOD)
        if index in (0, 2):
            notations = note.find("notations")
            if notations is None:
                notations = ET.Element("notations")
                _insert_before(note, notations, ("lyric",))
            ET.SubElement(notations, "tuplet", type="start" if index == 0 else "stop")


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------


def _timed_notes(measure: ET.Element) -> list[ET.Element]:
    """Notes and rests that take time (no grace notes, no chord tones), in order."""
    heads = [
        n
        for n in measure.findall("note")
        if n.find("grace") is None and n.find("chord") is None and n.find("duration") is not None
    ]
    for head in heads:
        _parents[id(head)] = measure
    return heads


def _with_chord_tones(head: ET.Element) -> list[ET.Element]:
    """A note plus the chord tones written right after it (``<chord/>``).

    ElementTree has no parent links, so ``_parents`` (filled by
    ``_timed_notes``) remembers each head's measure.
    """
    measure = _parents.get(id(head))
    if measure is None:
        return [head]
    children = list(measure)
    tones = [head]
    for child in children[children.index(head) + 1 :]:
        if child.tag != "note":
            if child.tag is ET.Comment:
                continue
            break
        if child.find("chord") is None:
            break
        tones.append(child)
    return tones


# head note id -> its <measure> (see _with_chord_tones)
_parents: dict[int, ET.Element] = {}


def _ticks(note: ET.Element) -> Fraction:
    """A note's <duration> in ticks."""
    return Fraction(note.findtext("duration") or 0)


def _ratio(note: ET.Element) -> tuple[int, int]:
    """(actual, normal) of a tuplet note, e.g. (3, 2)."""
    mod = note.find("time-modification")
    return int(mod.findtext("actual-notes") or 3), int(mod.findtext("normal-notes") or 2)


def _read_time(time: ET.Element) -> tuple[Fraction | None, int]:
    """(beats, beat type) of a <time>; beats None for free time."""
    if time.find("senza-misura") is not None:
        return None, 4
    try:
        top = sum(Fraction(p) for p in (time.findtext("beats") or "").split("+") if p.strip())
        return (top or None), int(time.findtext("beat-type") or 4)
    except (ValueError, ZeroDivisionError):
        return None, 4


def _scale_part(part: ET.Element, factor: int) -> None:
    """Multiply every tick count in a part (divisions and durations) by ``factor``."""
    for element in part.iter():
        if element.tag in ("divisions", "duration") and element.text:
            element.text = str(int(Fraction(element.text) * factor))


def _insert_before(note: ET.Element, new: ET.Element, later_tags: tuple[str, ...]) -> None:
    """Insert ``new`` before the first child whose tag is in ``later_tags`` (else at the end)."""
    for index, child in enumerate(note):
        if child.tag in later_tags:
            note.insert(index, new)
            return
    index = len(note)
    while index > 0 and note[index - 1].tag is ET.Comment:
        index -= 1
    note.insert(index, new)
