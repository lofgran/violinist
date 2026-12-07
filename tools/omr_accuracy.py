"""
tools/omr_accuracy.py — how well did the music reader (homr) do?

What it does:
    Compares music read from a PDF/photo with a known-good MusicXML file
    of the same piece, measure by measure, and prints:
        - pitches right (ignoring rhythm)
        - pitches + rhythm right
        - measures that match exactly, and a list of the ones that don't

    Notes are compared as a bag per measure: (staff, pitch or rest, length
    in quarter notes). Order inside a measure, beams, slurs, dynamics and
    fingerings are ignored: homr doesn't read fingerings, and this tool is
    about wrong notes and rhythms.

How to use it (from the repo root):
    # one pair of files
    uv run python tools/omr_accuracy.py read.musicxml known-good.mxl

    # every pair in a folder: <name>.musicxml (read by the app, e.g. Song →
    # Export) next to <name>.good.musicxml or <name>.good.mxl
    uv run python tools/omr_accuracy.py ~/Violinist-testdata

    Test files stay out of git (project.md: no copyrighted scans in the repo).

Key dependencies: standard library + backend/music/musicxml_io.py (reads .mxl).
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from pathlib import Path

# Allow "python tools/omr_accuracy.py" from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.music import musicxml_io  # noqa: E402

# A note as compared: (staff number, "C#5" or "rest", length in quarter notes)
NoteKey = tuple[int, str, Fraction]


def measures_of(path: Path) -> list[Counter[NoteKey]]:
    """Read a score into one bag of notes per measure (all parts together).

    Args:
        path: .musicxml, .xml or .mxl file.

    Returns:
        List indexed by measure position (0 = first measure).
    """
    xml = musicxml_io.load_score_bytes(path.read_bytes(), path.name)
    root = ET.fromstring(xml)
    bags: list[Counter[NoteKey]] = []
    staff_offset = 0  # number parts' staves one after another: violin 1, piano 2-3
    for part in root.findall("part"):
        divisions = Fraction(1)
        staves_in_part = 1
        for index, measure in enumerate(part.findall("measure")):
            while len(bags) <= index:
                bags.append(Counter())
            for element in measure.iter():
                if element.tag == "divisions" and element.text:
                    divisions = Fraction(element.text)
                elif element.tag == "staves" and element.text:
                    staves_in_part = int(element.text)
            for note in measure.findall("note"):
                if note.find("grace") is not None:
                    continue
                staff = staff_offset + int(note.findtext("staff") or 1)
                length = Fraction(note.findtext("duration") or 0) / divisions
                bags[index][(staff, _pitch(note), length)] += 1
        staff_offset += staves_in_part
    return bags


def _pitch(note: ET.Element) -> str:
    """ "C#5", "Bb4" or "rest"."""
    if note.find("rest") is not None:
        return "rest"
    step = note.findtext("pitch/step") or "?"
    alter = int(float(note.findtext("pitch/alter") or 0))
    octave = note.findtext("pitch/octave") or "?"
    return f"{step}{'#' * alter if alter > 0 else 'b' * -alter}{octave}"


def compare(read_path: Path, good_path: Path) -> dict:
    """Compare a read score with the known-good one.

    Returns:
        {"measures_read", "measures_good", "pitch_recall", "note_recall",
         "note_precision", "exact_measures", "wrong": [(measure, missing, extra)]}
        Recall = share of the good notes that were found; precision = share
        of the read notes that are right.
    """
    read, good = measures_of(read_path), measures_of(good_path)
    total_good = sum(sum(bag.values()) for bag in good)
    total_read = sum(sum(bag.values()) for bag in read)
    matched = pitch_matched = exact = 0
    wrong = []
    for i in range(max(len(read), len(good))):
        a = good[i] if i < len(good) else Counter()
        b = read[i] if i < len(read) else Counter()
        matched += sum((a & b).values())
        pitch_matched += sum((_pitches(a) & _pitches(b)).values())
        if a == b:
            exact += 1
        else:
            wrong.append((i + 1, a - b, b - a))
    return {
        "measures_read": len(read),
        "measures_good": len(good),
        "pitch_recall": pitch_matched / total_good if total_good else 0.0,
        "note_recall": matched / total_good if total_good else 0.0,
        "note_precision": matched / total_read if total_read else 0.0,
        "exact_measures": exact,
        "wrong": wrong,
    }


def _pitches(bag: Counter[NoteKey]) -> Counter[tuple[int, str]]:
    """Drop note lengths: compare pitches only."""
    out: Counter[tuple[int, str]] = Counter()
    for (staff, pitch, _length), n in bag.items():
        out[(staff, pitch)] += n
    return out


def report(read_path: Path, good_path: Path) -> None:
    """Print a short report for one pair."""
    r = compare(read_path, good_path)
    print(f"\n{read_path.name}  vs  {good_path.name}")
    print(f"  measures       {r['measures_read']} read, {r['measures_good']} expected")
    print(f"  pitches right  {r['pitch_recall']:.1%}")
    print(f"  notes right    {r['note_recall']:.1%} (pitch + rhythm)")
    exact, total = r["exact_measures"], max(r["measures_read"], r["measures_good"])
    print(f"  exact measures {exact} of {total}")
    for measure, missing, extra in r["wrong"][:15]:
        print(f"    m{measure}: missing {_short(missing)}  extra {_short(extra)}")
    if len(r["wrong"]) > 15:
        print(f"    … and {len(r['wrong']) - 15} more")


def _short(bag: Counter[NoteKey]) -> str:
    """ "C#5×2 (1/2)" style summary of a few notes."""
    items = [f"{p}{'' if n == 1 else f'×{n}'} ({length})" for (_s, p, length), n in bag.items()]
    return ", ".join(items[:4]) + (" …" if len(items) > 4 else "") or "-"


def main(args: list[str]) -> int:
    """Command-line entry. Returns the exit code."""
    if len(args) == 2:
        report(Path(args[0]), Path(args[1]))
        return 0
    if len(args) == 1 and Path(args[0]).expanduser().is_dir():
        folder = Path(args[0]).expanduser()
        pairs = 0
        for read in sorted(folder.glob("*.musicxml")):
            if ".good." in read.name:
                continue
            for ending in (".good.musicxml", ".good.mxl"):
                good = read.with_name(read.stem + ending)
                if good.is_file():
                    report(read, good)
                    pairs += 1
        print(f"\n{pairs} pair(s) compared.")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
