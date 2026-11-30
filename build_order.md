# Violinist — build order (v2, agreed 2026-11-29)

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
- Add a song from a MusicXML file. Render with Verovio. Library list, Song page, lesson notes.
- **Usable result:** your music library on screen.

## Phase 2: Import + core editor
- PDF/scan → Audiveris → MusicXML. Import screen with flagged uncertain spots beside the scan.
- Core Notes-mode editing: select note, change pitch (drag ↕, ↑↓, A–G), change duration, accidentals, insert / split / delete, rests, measure beat check, undo, score versions.
- **Usable result:** your books and PDFs in the app, corrected.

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
- Export marked PDF with chosen layers.

## Phase 7: Exercises
- Tone (long tones + vibrato drill), Rhythm + clap (from song selection or library).

## Phase 8: Log + profiles UI
- Honor-system log, goals, profile switcher, per-profile settings. Small and independent: can slot in any time.

## Phase 9: Auto page turn
- Score following from live pitch, half-page turns, pedal support.

## Later / maybe
- iPad. Drone for scales.

## Decision
- Keep this order: import + core editor (Phase 2) **before** live audio (Phase 3). Your real music in the app first.
