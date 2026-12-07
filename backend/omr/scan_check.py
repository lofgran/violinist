"""
omr/scan_check.py — the "measures to check" list of a PDF/photo import.

What it does:
    - ``build_flags()``  one list of everything worth a look, per measure:
          short / long / pickup / pickup_end   beats don't add up (beat_check)
          fixed    the app repaired a triplet mistake (rhythm_repair) — glance at it
          tuplet   the measure has triplets — homr often gets those wrong
      Each flag carries the measure's stable source key ("p10m3" = page 10,
      3rd measure on the page) so "Mark OK" survives renumbering.
    - ``piece_suggestions()``  where a new piece (song) probably starts, from
      the page layout and the music: a much bigger gap above a line (room
      for a title, as in method books), a final bar line, a page change
      after a final bar, a time or key change at a line start.
    - ``refresh_piece()``  re-runs the repairs (time signature, triplets,
      beams) on one piece and rebuilds its flags: used when a saved song is
      split, so songs imported before a repair existed get it too.
    - ``slice_check()``  the part of a check record that belongs to measures
      first..last, renumbered from 1: used when one import becomes several
      songs, or a song is split in two.

How it fits the app:
    ``backend/omr/jobs.py`` builds flags for the Check step and stores a
    check record with each saved song (``songs/<id>/scan/check.json``);
    ``backend/api/songs.py`` slices it when a song is split.

Check record shape (check.json)::

    {"source_file": "Suzuki Book 1.pdf", "pages": [10],
     "lines": [ScanLine dicts, see assemble.Line.to_dict],
     "flags": [flag dicts, see build_flags]}

Key dependencies: ``backend/music/beat_check.py``.
"""

from __future__ import annotations

import copy
import statistics

from backend.music import beams, beat_check, rhythm_repair, score_tree, split

# A gap between two lines this many times the page's usual line spacing
# means room for a title: a new piece. Measured on Suzuki Book 1: usual
# spacing ~0.07 of the page height, before a new piece 0.23-0.36 (3-5×);
# Zigeunerweisen (one piece, sections) never above 1.1×.
BIG_GAP_RATIO = 2.2

# A new page starts a new piece when the space above its first line is at
# least this many times its usual line spacing (room for a title). Measured:
# Suzuki pages that open with a title 2.6-3.5×, Zigeunerweisen p.1 1.85×;
# continuation pages 0.8-0.9×. Otherwise a new page continues the piece.
PAGE_TITLE_RATIO = 1.5

# Flag kinds that are not about beats (see module docstring).
FIXED = "fixed"
TUPLET = "tuplet"


def build_flags(
    xml: bytes,
    measure_keys: list[str],
    ok_keys: set[str],
    fixes: list[dict],
    tuplets: list[dict],
    piece_starts: list[int] | None = None,
    wrong_keys: set[str] | None = None,
) -> list[dict]:
    """Everything worth a look, in score order.

    Args:
        xml: The score (after repairs).
        measure_keys: Source key per measure (measure n -> measure_keys[n - 1]).
        ok_keys: Keys you marked OK.
        fixes: ``rhythm_repair.repair_triplets`` results.
        tuplets: ``rhythm_repair.tuplet_measures`` results.
        piece_starts: measures where a new piece starts: a short first
            measure there is a pickup too, and the short last measure of
            that piece its partner (same as at the very start).
        wrong_keys: Keys you marked "✗ Wrong" (to fix in the Editor).

    Returns:
        [{measure, part_id, part_name, kind, found_beats, expected_beats,
          detail, key, ok, wrong}]. ``ok`` and ``wrong`` are never both
        True. found/expected beats are None for "fixed" and "tuplet". A
        measure with a beat problem isn't listed again as "tuplet"; a
        repaired one is listed once, as "fixed".
    """
    names = _part_names(xml)
    flags = []
    beat_measures = set()
    for flag in beat_check.check_beats(xml):
        item = flag.to_dict()
        item["detail"] = None
        flags.append(item)
        beat_measures.add((flag.measure, flag.part_id))
    fixed = set()
    for fix in fixes:
        fixed.add((fix["measure"], fix["part_id"]))
        flags.append(
            _flag(fix["measure"], fix["part_id"], names, FIXED, f"Auto-fixed: {fix['change']}")
        )
    for item in tuplets:
        spot = (item["measure"], item["part_id"])
        if spot in beat_measures or spot in fixed:
            continue
        flags.append(_flag(item["measure"], item["part_id"], names, TUPLET, "Has a triplet"))
    _label_pickups(flags, piece_starts or [], _measure_count(xml))
    for item in flags:
        n = item["measure"]
        item["key"] = measure_keys[n - 1] if 0 < n <= len(measure_keys) else None
        item["wrong"] = item["key"] in (wrong_keys or set())
        item["ok"] = item["key"] in ok_keys and not item["wrong"]
    flags.sort(key=lambda f: (f["measure"], f["part_id"]))
    return flags


def _label_pickups(flags: list[dict], starts: list[int], total: int) -> None:
    """Relabel short first/last measures of later pieces as pickup / pickup_end."""
    short = {f["measure"]: f for f in flags if f["kind"] == beat_check.SHORT}
    bounds = sorted(starts) + [total + 1]
    for start, next_start in zip(bounds, bounds[1:], strict=False):
        if start in short:
            short[start]["kind"] = beat_check.PICKUP
            if next_start - 1 in short and next_start - 1 != start:
                short[next_start - 1]["kind"] = beat_check.PICKUP_END


def _measure_count(xml: bytes) -> int:
    """Measures in the first part."""
    part = score_tree.parse(xml).find("part")
    return len(part.findall("measure")) if part is not None else 0


def _flag(measure: int, part_id: str, names: dict, kind: str, detail: str) -> dict:
    """A flag that isn't about beats."""
    return {
        "measure": measure,
        "part_id": part_id,
        "part_name": names.get(part_id, part_id),
        "found_beats": None,
        "expected_beats": None,
        "kind": kind,
        "detail": detail,
    }


def _part_names(xml: bytes) -> dict[str, str]:
    """part id -> part name, from the score header."""
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml)
    return {
        sp.get("id", ""): (sp.findtext("part-name") or "").strip()
        for sp in root.findall("part-list/score-part")
    }


def slice_check(check: dict, first: int, last: int) -> dict:
    """The part of a check record for measures ``first``..``last``, renumbered from 1.

    Lines are cut to the range (a line split in the middle appears in both
    pieces, each with its own measures); flags outside the range are dropped.
    """
    offset = first - 1
    lines = []
    for line in check.get("lines", []):
        if line.get("first_measure") is None or not line.get("included", True):
            continue
        lo, hi = max(line["first_measure"], first), min(line["last_measure"], last)
        if lo > hi:
            continue
        piece_line = copy.deepcopy(line)
        start, stop = lo - line["first_measure"], hi - line["first_measure"] + 1
        piece_line["source_keys"] = line["source_keys"][start:stop]
        if line.get("measure_x"):
            piece_line["measure_x"] = line["measure_x"][start:stop]
        piece_line["first_measure"], piece_line["last_measure"] = lo - offset, hi - offset
        lines.append(piece_line)
    flags = []
    for flag in check.get("flags", []):
        if first <= flag["measure"] <= last:
            moved = dict(flag)
            moved["measure"] = flag["measure"] - offset
            flags.append(moved)
    return {
        "source_file": check.get("source_file"),
        "pages": sorted({line["page"] for line in lines}),
        "lines": lines,
        "flags": flags,
    }


def piece_suggestions(xml: bytes, lines: list[dict], measure_keys: list[str]) -> list[dict]:
    """Where a new piece probably starts.

    Args:
        xml: The joined score.
        lines: assemble.Line dicts (all lines; left-out ones are skipped).
        measure_keys: Source key per measure.

    Returns:
        [{"start_measure", "key", "reason", "likely"}], score order.
        likely True  = big gap above the line (a title), a new page with
                       room for a title at its top, or a final bar line
                       right before a page change: on by default.
        Each also has "title": text printed above that line (or None).
        likely False = a final bar line or a time/key change only: offered,
                       off by default (sections of one piece look like that).
    """
    root = score_tree.parse(xml)
    part = root.find("part")
    measures = part.findall("measure") if part is not None else []
    kept = [ln for ln in lines if ln.get("included") and ln.get("first_measure")]
    found: dict[int, dict] = {}
    title_at = {ln["first_measure"]: ln.get("title") for ln in kept}

    def add(start: int, reason: str, likely: bool) -> None:
        if not 1 < start <= len(measures):
            return
        item = found.setdefault(
            start,
            {
                "start_measure": start,
                "key": measure_keys[start - 1],
                "reasons": [],
                "likely": False,
            },
        )
        if reason not in item["reasons"]:
            item["reasons"].append(reason)
        item["likely"] = item["likely"] or likely

    # Usual line spacing per page (top of one line to the top of the next).
    spacing: dict[int, float] = {}
    for page in {ln["page"] for ln in lines}:
        tops = sorted(ln["box"][1] for ln in lines if ln["page"] == page and ln.get("box"))
        steps = [b - a for a, b in zip(tops, tops[1:], strict=False)]
        if len(steps) >= 2:
            spacing[page] = statistics.median(steps)

    for line, following in zip(kept, kept[1:], strict=False):
        end, start = line["last_measure"], following["first_measure"]
        final = end <= len(measures) and split.is_final_barline(measures[end - 1])
        if following["page"] == line["page"]:
            usual = spacing.get(line["page"])
            if usual and line.get("box") and following.get("box"):
                ratio = (following["box"][1] - line["box"][1]) / usual
                if ratio >= BIG_GAP_RATIO:
                    add(start, "big gap above the line (room for a title)", True)
        else:
            usual = spacing.get(following["page"])
            top = following["box"][1] if following.get("box") else 0.0
            if usual and top / usual >= PAGE_TITLE_RATIO:
                add(start, "new page with room for a title at the top", True)
            elif final:
                add(start, f"final bar line after m.{end}, then a new page", True)
        if final:
            add(start, f"final bar line after m.{end}", False)
        change = _time_or_key_change(measures[start - 1]) if start <= len(measures) else None
        if change and start in found:
            add(start, change, False)

    # Final bar lines inside a line (not at its end) are offered too.
    for position, measure in enumerate(measures[:-1], start=1):
        if split.is_final_barline(measure):
            add(position + 1, f"final bar line after m.{position}", False)

    return [
        {
            "start_measure": s,
            "key": item["key"],
            "reason": " · ".join(item["reasons"]),
            "likely": item["likely"],
            "title": title_at.get(s),
        }
        for s, item in sorted(found.items())
    ]


def _time_or_key_change(measure) -> str | None:
    """'time changes to 2/4' / 'key changes' if the measure starts with one."""
    time = measure.find("attributes/time")
    if time is not None and time.findtext("beats"):
        return f"time changes to {time.findtext('beats')}/{time.findtext('beat-type')}"
    if measure.find("attributes/key") is not None:
        return "key changes"
    return None


def refresh_piece(xml: bytes, check: dict | None) -> tuple[bytes, dict | None]:
    """Repair one piece read from a scan and rebuild its "measures to check".

    Args:
        xml: The piece's score.
        check: Its check record (``slice_check`` result), or None (then
            only the music is repaired).

    Returns:
        (repaired score, updated check record or None). Measures you
        marked OK before stay OK.
    """
    root = score_tree.parse(xml)
    fixes = rhythm_repair.repair_time_signatures(root)
    fixes += rhythm_repair.repair_triplets(root)
    tuplets = rhythm_repair.tuplet_measures(root)
    beams.add_beams(root)
    repaired = score_tree.to_bytes(root)
    if check is None:
        return repaired, None
    count = _measure_count(repaired)
    keys = [k for line in check["lines"] for k in line["source_keys"]]
    if len(keys) != count:  # lines don't cover every measure: plain numbers
        keys = [f"m{n}" for n in range(1, count + 1)]
    ok = {f["key"] for f in check["flags"] if f.get("ok")}
    wrong = {f["key"] for f in check["flags"] if f.get("wrong")}
    flags = build_flags(repaired, keys, ok, fixes, tuplets, wrong_keys=wrong)
    # Repairs made at import time are already in the score, so they aren't
    # found again: keep their "auto-fixed" notes (still worth a glance).
    seen = {(f["key"], f["kind"]) for f in flags}
    for old in check["flags"]:
        if old["kind"] == FIXED and (old["key"], FIXED) not in seen:
            flags.append(old)
    flags.sort(key=lambda f: (f["measure"], f["part_id"]))
    return repaired, check | {"flags": flags}
