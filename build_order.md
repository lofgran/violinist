# Violinist — build order (v2, agreed 2026-11-29; Phase 1 notes added same day; Phase 2a 2026-12-06)

Goal: every phase ends with something usable on the Mac. See `project.md` for the spec.

Change from v1: import and a **core** editor move up, because all later features need your real music in the app. The full editor (every tool tab) stays later so the hardest part doesn't stall everything.

## Phase 0: Foundation
- Repo, folder structure, README, .gitignore, AGPL-3.0 license.
- **Status:** built 2026-11-29 (run `scripts/run.sh`; tests: `uv run pytest`).
- FastAPI server + Svelte/Vite frontend start with one command (`scripts/run.sh`).
- SQLite schema v1 (profiles included, one default profile), `~/Violinist/` data folder, backup script.
- App shell: top nav, empty screens.
- **Usable result:** app opens; data folder + database created; backup works.

## Phase 1: Library + score display
- **Status:** built 2026-11-29 (v0.2.0, schema v2).
- Add a song from a MusicXML file (`.musicxml`, `.mxl`, `.xml`): import dialog with details read from the file, tag picker, duplicate warning. Drag-and-drop onto the Library.
- **+ Add Music ▾** menu (Import: MusicXML / PDF-scan greyed; Create: Song entry / drill + blank score greyed).
- Song entries without music; attach or replace a score later (old score kept as a version).
- Tags (many per song, 7 defaults, managed in Settings). Library: Continue on top, search ("/"), tag chips with counts, group by tag, sort, show archived, empty state.
- Song page: Verovio score (lazy-loaded), details with autosave, lesson notes, Export ▾ (`.musicxml`, `.mxl`), archive / unarchive, delete forever (archived only).
- Prettier formats `.svelte` files (`prettier-plugin-svelte`).
- New dependencies: `python-multipart` (Apache-2.0), `verovio` (LGPL-3.0), `prettier-plugin-svelte` (MIT, dev).
- **Usable result:** your music library on screen.

## Phase 2: Import + core editor (split into 2a and 2b, 2026-12-06)
**Decisions (2026-12-06):** OMR engine = **homr** (Python, AGPL-3.0) instead of Audiveris: no Java, same uv environment (checked: homr + librosa + numpy 2.5 resolve together on Python 3.13). Flagged spots = **beat check** (homr gives no per-note confidence). Check layout = **line-by-line strips** (scan line above the music read from it). Multi-part scores: keep all, pick **my part**, view My part / All parts. Accuracy test pairs live in `~/Violinist-testdata` (not committed).

### Phase 2a: Import
- **Status:** built 2026-12-06 (v0.3.0, schema v3).
- Add Music → **PDF or photos** (also drop on the Library): upload with progress → page picker (thumbnails; type "9-10") → homr reads page by page in a worker process (progress per page and line, time left; first run: model download bar ~130 MB) → Check strips with beat-check highlights, Mark OK, Prev/Next ⏎, untick lines of another piece, whole-page view → Save (title, source, tags, my part). Title pages are skipped. Unfinished imports listed on the Library.
- Song: "Needs check" banner + `#/song/<id>/check` to mark measures OK later; My part select + My part / All parts switch.
- Add Music → **Blank score** (C major, 4/4, 16 measures, ♩ = 80 defaults).
- `tools/omr_accuracy.py`: compare read music with a known-good MusicXML.
- **Fixes after owner testing (2026-12-06):** beams added by beat (homr writes none); final bar lines kept, pieces on one page become separate songs (gap for a title ≥ 2.2× line spacing; final bar line alone = offered, off); Song → **Split into two songs…** (re-runs repairs on scanned songs); Check shows **problem spots only** by default (scan crop beside read, from homr's note positions); **triplet repair** (remove false / add missed triplets when that makes the measure fit exactly) + **time-signature repair** (most measures of a piece disagree) — both shown as "auto-fixed" for a glance; measures with triplets flagged too. Tested on Suzuki Book 1 pp.10, 11, 13, 14, 16, 17, 18: every two-piece page split at the right measure; p.11 14 flags → 2 real pickups; p.18 8 → 0; Canon still 102/102; Zigeunerweisen pp.2–5 stays one piece.
- **Fixes round 2 (2026-12-06 night):** import reviewed and saved **one song at a time** (tabs, "Save this song", "Don't import this song", saved chips; a new page without a title continues the song); **marks** from the text reader: fingerings, words (rit., cresc., a tempo…), bowings (V up-bow; ⊓ down-bow sometimes), song titles; triplets **added only where the scan shows a "3"**; label "undid a misread triplet" (was "removed a triplet", read as if the app saw one); problem spots show only the flagged measures, scan vs reading labelled and coloured (teal reading); short menus (Song ⋯: Check scan · Split song · Replace score · Archive · Delete…; Add Music: MusicXML file · PDF or photos · Empty song · Blank score · Scale drill). 97 tests.
- **Fixes round 3 (2026-12-07):** phased import: **Songs found → Check → Details & save**, one song at a time; Check = **spot slider** (✓ Looks right / ✗ Wrong, Enter / X, auto-advance, dots, ← / →); ✗ = `wrong_keys` (keeps Needs check; Editor fixes it in 2b); scan and reading stacked, same left edge and width, reading cropped tight, clef/key/time only at a line start (else a key chip); Song ⋯ **Delete…** for any song (asks first). "Discard the rest" bug report: the 30-measure Lightly Row was from before round 2; discard works. 99 tests.
- Tested: Canon in D (born-digital PDF, 6 pp., piano) 100% pitches + rhythm, 102/102 measures. Suzuki Book 1 p.10 (150-dpi scan): 3 measures flagged, all real misreads (quarters read as triplets). Zigeunerweisen p.2 (300-dpi scan): runs and tuplets flagged; 8va lines, fingerings and bowings not read.
- New dependencies: `homr[cpu]` (AGPL-3.0; brings onnxruntime MIT, opencv-python-headless Apache-2.0, rapidocr Apache-2.0, Pillow), `pypdfium2` (Apache-2.0/BSD-3, also installed by homr; called directly for page pictures). onnxruntime needs macOS 14+.
- **Usable result:** your books and PDFs in the app, checked against the scan.

### Phase 2b: Core editor
- Plan: `docs/phase-2b-plan.md` (scope, order of work, open questions).
- Core Notes-mode editing: select note, change pitch (drag ↕, ↑↓, A–G), change duration, accidentals, insert / split / delete, rests, measure beat check, undo, score versions. music21 arrives here.
- "Fix" on a Check slide (✗ Wrong spots first) opens the Editor at that measure, scan crop shown above.
- **Usable result:** imported music corrected.

## Phase 3: Live audio basics
- Mic → live pitch → tuner needle (Monitor). Loudness meter.
- Metronome: tempo, beat dots, count-in, audible/muted. Tuning screen.
- **Usable result:** tuner + metronome to practice with.

## Phase 4: Practice screen + basic annotations
- Score + red playhead (metronome-driven), auto-scroll / manual page turn.
- Annotations mode basics: fingerings, up/down bow, text; layers (Teacher, My marks, Highlights).
- Drag-select → Highlight / Loop. Record playthrough, record teacher, playback with speed.
- **Usable result:** practice from the app with your marked score.

## Phase 5: Review + analysis (Python)
- Notebooks first: pitch, vibrato (rate / width / evenness), onsets (timing), loudness.
- Review screen: intonation + timing on score, raw pitch graph with vibrato per measure, stats, problem spots, solo you/teacher/both.
- **Usable result:** real feedback on every recorded take.

## Phase 6: Full editor + PDF export
- Remaining tool tabs: slurs/ties/hairpins, dynamics, articulation, string/position, structure (key/time changes, repeats, endings, D.C./D.S./coda).
- Export marked PDF with chosen layers (Song → Export ▾ → Marked PDF).

## Phase 7: Exercises
- Tone (long tones + vibrato drill), Rhythm + clap (from song selection or library).
- Scale & arpeggio drill generator (**Add Music → Create → Scale & arpeggio drill…**): key, octaves, rhythm, bowing; writes MusicXML into the Library.

## Phase 8: Log + profiles UI
- Honor-system log, goals, profile switcher, per-profile settings. Small and independent: can slot in any time.

## Phase 9: Auto page turn
- Score following from live pitch, half-page turns, pedal support.

## Later / maybe
- iPad. Drone for scales.

## Decision
- Keep this order: import + core editor (Phase 2) **before** live audio (Phase 3). Your real music in the app first.
