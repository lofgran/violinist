# Phase 2b plan — Core editor (Notes mode)

Short plan for a clean start. Spec: `project.md` §4 "Editor rules" + the
[Editor mockup](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Editor)
(local copy: `docs/mockups/Score editor — click the tool tabs.png`).
Phase 2a is finished: imports are checked one song at a time, and unresolved
measures leave the song marked **Needs check**.

## Goal (usable result)
Fix what the scan reader got wrong: change, add or delete notes until every
measure adds up and matches the scan, then save a new score version.

## Scope: in 2b
- **Editor screen** `#/editor/<id>` (route already exists; "Edit score" on the Song screen opens it).
  Layout from the mockup: score in the middle, the **Notes** tool tab, inspector on the right, beat count per measure.
- **Select** a note (click; ←/→ next/previous; Esc clears). The selected note is outlined.
- **Pitch:** drag ↕ (snaps to lines/spaces), ↑/↓ half step, ⌘↑/↓ octave, type A–G. Accidentals ♯ ♭ ♮.
- **Duration:** whole, half, quarter, eighth, 16th (icons + labels; number keys), dotted, rest ↔ note.
- **Insert / split / delete:** split a note in two halves (½ | ½); insert after the selection; delete (makes a rest, so later beats don't move).
- **Beat check per measure while editing:** a short measure shows a dashed "+" gap; click it to fill.
- **Triplets:** make / unmake (3 selected equal notes), since the scan repair can't always tell.
- **Undo / redo** for everything (⌘Z / ⇧⌘Z), kept in memory until saved.
- **Save** writes a new score version. The old file goes to `songs/<id>/versions/` and is listed in `score_versions` (that table already exists).
  The score re-renders, and the song's check list refreshes (fixed measures drop off).
- **"Fix" from Check spots:** the spot slider (Import step 5 and Check scan) already has ✓ Looks right / ✗ Wrong; ✗ stores `wrong_keys`. Add a **Fix** button on the slide (shown for ✗ and open spots) that opens the Editor at that measure, with the scan crop above the score; after saving the fix, the spot turns ✓.
- **music21** arrives here (approved). It handles note math (durations, pitch spelling, beat counts) on the server. The browser sends edits; the server applies them to MusicXML.

## Not in 2b (later phases)
- Annotations mode (layers, highlights) → Phase 4. The Lines, Dynamics, Articulation, Bowing and Structure tool tabs show greyed with their phase.
- Hairpins (< >) and drawn bowing shapes on import (needs image template matching) → later import improvement.
- Multi-voice editing (more than one voice per staff). 2b edits voice 1; measures with a second voice are view-only, with a note saying so.

## Suggested order of work
1. Backend: `backend/music/edit.py` (apply one edit to a MusicXML tree: set pitch, set duration, split, insert, delete, toggle triplet), with tests per edit.
   Then `POST /api/songs/{id}/score/edits` (preview, not saved) and `PUT /api/songs/{id}/score` (save as a version).
2. Frontend: Editor screen; Verovio render with element ids → click to select; inspector; keyboard; undo stack (a list of edits, replayed).
3. Beat counts and "+" gaps (reuse `beat_check`).
4. Fix-from-Check: route with `?measure=N`, scan crop panel (reuse `LineStrip` scan half).
5. Tests (backend edits; one Playwright flow: open a Suzuki import, Fix m.3, save, Needs check clears) → docs → deliver.

## Open questions for the owner (ask before building)
1. **Mouse or keyboard first?** Both are planned. Which should feel best on day one?
2. **Fingerings and bowings read from the scan:** editable in 2b (simple "remove / change" in the inspector), or wait for the Bowing tab in Phase 4?
3. **Scan reference while editing:** a crop above the score (planned), or a side panel showing the whole page?
4. **Marked-OK measures:** when such a measure is edited later, should it stay OK or be re-checked? (And should a fixed ✗ spot turn ✓ by itself?)
5. **Saving:** only an explicit Save (planned), or autosave a draft too?
6. Edit inside the Import slider (before saving), or only after saving (Song → Check scan → Fix)?
