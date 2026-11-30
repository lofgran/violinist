# Violinist — project spec

A free, open-source Mac app (GNU AGPL-3.0-or-later: free to use, share and modify, commercial use allowed; anyone who distributes or hosts a changed version must share its source) to help violinists practice: import and annotate sheet music, check intonation, vibrato, dynamics and timing, compare with teacher recordings, and keep a simple practice log.

Primary users: the owner and family (teen/adult, serious players). Runs locally on a Mac. iPad may come later (same code over Wi-Fi + HTTPS); do not build for it now.

**Mockups (source of truth for UI):** 
exported images in `docs/mockups/`.
Build order lives in `build_order.md`.

> **This file is the single source of truth.** Older notes (e.g. `requirements-draft.md` in the Claude project) are superseded. If anything conflicts, follow this file and ask.

---

## 1. Rules for coding assistants (read first)

1. **Comment extensively.** The owner knows Python well and JavaScript less. Code must be easy to edit later.
   - Every file starts with a header comment: what it does, how it fits the app, key dependencies.
   - Every function/class has a docstring (Python) or JSDoc (JS) covering purpose, inputs, outputs, side effects.
   - Comment the *why* behind non-obvious steps, especially audio math, music theory, and thresholds.
   - Every setting, constant, and database column gets a comment saying what it means and its units (Hz, cents, ms, dB).
   - Svelte components: a comment block at the top listing props, state, and events.
2. **Plain over clever.** Readable names, small functions, no deep abstractions. Prefer the standard library.
3. **Never use browser storage** (localStorage, IndexedDB, cache) for app data. All data goes through the local server to disk.
4. **Never write into the data folder from tests.** Use a temp folder.
5. **Ask before adding a new dependency.** Note why in the PR or commit, and check its license is compatible with AGPL-3.0 (MIT, BSD, ISC, Apache-2.0, LGPL, GPL-3.0, AGPL-3.0 are fine; GPL-2.0-only and "noncommercial" licenses are not). Audiveris stays a separate program called from the command line (it is Java).
6. **Match the mockups.** If a mockup and this spec conflict, ask.
7. Python: type hints, formatted with `ruff format`, linted with `ruff check`. JS/Svelte: Prettier defaults.

---

## 2. Architecture

| Part | Choice | Notes |
|---|---|---|
| Python env | uv (`uv sync`, `uv run …`) | Manages `.venv/` and `uv.lock`. `scripts/run.sh` calls it. |
| Server | Python 3.12+ (3.13 on the owner's Mac), FastAPI, Uvicorn | Serves the API and the built frontend at `http://localhost:8000`. |
| Database | SQLite (single file) | Built into Python. Holds metadata, marks, logs, results. |
| Big files | Plain files in the data folder | MusicXML, PDFs/scans, audio (FLAC), analysis JSON. |
| Frontend | Svelte 5 + Vite (no SvelteKit) | `npm run dev` for live editing; FastAPI serves `frontend/dist` in normal use. |
| Score rendering | Verovio (WASM, in browser) | Renders MusicXML to SVG. Stable note IDs anchor marks, highlights, playhead. |
| Score editing | music21 (Python, server) | Edits are API calls that change MusicXML, then re-render. Each save keeps a version. |
| Live audio | Web Audio API + AudioWorklet | Fast estimates: pitch, loudness, note onsets for tuner/Monitor/metronome. |
| Deep analysis | Python: numpy, scipy, librosa | Accurate pitch, vibrato, timing, dynamics for Review. Prototyped in `notebooks/`. |
| OMR (scan → music) | Audiveris CLI (`-batch -export`) | Called by the server as a separate program. Needs Java. Output MusicXML, user corrects. |
| PDF export | Verovio SVG + overlay → PDF | Marked score with selected layers. |

Live vs Review: live (browser) is quick and approximate; Review (Python) is accurate. Algorithms are tuned in Jupyter, then moved into `backend/analysis/`.

---

## 3. Data

- **Data folder:** `~/Violinist/` (outside the repo, never committed).
  ```
  ~/Violinist/
    violinist.db
    songs/<song_id>/score.musicxml, source.pdf, versions/<timestamp>.musicxml
    recordings/<song_id>/<recording_id>.flac
    analysis/<recording_id>.json
    backups/
  ```
- Everything saves immediately (no "save" needed for marks, log, settings). Score edits keep versions for rollback.
- Backup = zip of the data folder (button in Settings + `scripts/backup.py`). Time Machine also covers it.
- **Profiles** exist from day one. One default profile; switcher UI comes later.

### Main tables (v1 — final schema with column comments: `backend/db/schema.sql`)
Changes vs. the first sketch, made in Phase 0: added `song_activity` (Continue / last played / resume measure); `lesson_notes` gets `profile_id` and allows `song_id` NULL (general lesson notes); `songs` gets `composer`, `source_kind` + `source_note`, `needs_check`; `recordings` gets `sample_rate_hz`, measure range, `note`. Settings keys + defaults + units: `DEFAULT_SETTINGS` in `backend/db/db.py`. Schema changes after v1 go in `backend/db/migrations/` (see its README).

| Table | Purpose |
|---|---|
| `profiles` | id, name, initials, created_at |
| `settings` | profile_id, key, value (tolerance ¢, timing window ms, A4 Hz, vibrato targets, mic, metronome, page turn…) |
| `songs` | id, title, source (book/page/PDF/drill), key, time sig, target tempo, kind (piece/drill) |
| `score_versions` | song_id, path, created_at, note |
| `annotations` | song_id, profile_id (null = teacher layer), layer (teacher/mine), note_id or measure, type, payload JSON |
| `highlights` | song_id, profile_id, measure_start, measure_end, label, resolved |
| `recordings` | song_id, profile_id (null = teacher), kind (teacher/playthrough), path, duration, tempo, created_at, starred |
| `analyses` | recording_id, summary JSON (in-tune %, avg cents, vibrato, on-beat %), path to detail JSON |
| `lesson_notes` | song_id, date, author, text |
| `goals` | profile_id, text, detail, from_lesson_date, done |
| `log_entries` | profile_id, date, minutes, items (pieces/topics), note — **honor system, fully editable** |
| `exercise_results` | profile_id, exercise type, params, result JSON, created_at |
| `song_activity` | profile_id, song_id, last_opened_at, last_measure |

---

## 4. Screens (see mockups)

| Screen | Mockup | Key features |
|---|---|---|
| Library | [Library](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Library) | Songs + drills, search, filters, import, continue last song |
| Song | [Song](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Song) | Score preview, teacher recordings, playthroughs, lesson notes, highlights |
| Practice | [Practice](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Main) | Score, red playhead, layers, Monitor (mic on, nothing saved), Record playthrough, metronome, drag-select menu |
| Review | [Review](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Review) | Intonation + timing on score, raw pitch graph, vibrato per measure, stats, problem spots, playback |
| Tone exercise | [Tone](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Tone) | Long tones, per-beat assessment, vibrato targets + drill |
| Tuning | [Tuning](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Tuning) | Open strings, A4 reference, fifths check |
| Rhythm + clap | [Rhythm](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Rhythm) | Clap / tap / open string; pattern from song selection or library |
| Log + profile | [Log](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Log) | Honor-system minutes, worked-on chips, editable week, goals, progress |
| Import | [Import](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Import) | Upload → Audiveris → check flagged spots beside scan → save |
| Editor | [Editor](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Editor) | Notes vs Annotations mode, tool tabs, inspector, beat check |
| Settings | [Settings](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Settings) | Scoring, pitch, metronome, mic, page turning, data/backup |

### Behavior decisions
- **Navigation (Phase 0):** top tabs Library · Exercises · Log · Settings; ⌥1–4 (⌘1–4 where the browser allows) jump to them. **Tune** button in the top bar opens Tuning from anywhere. **Exercises** opens a hub (Tuning, Tone, Rhythm cards). Screens not built yet show "Coming in Phase N" + a link to their mockup. Settings shows a status pill (server, version, schema). Hash routes: `#/library`, `#/song/<id>`, `#/practice/<id>`, `#/review/<id>`, `#/editor/<id>`, `#/import`, `#/exercises/<tuning|tone|rhythm>`, `#/log`, `#/settings`.
- **Highlights:** filled band over measures. No outline, no icon. Feed the problem-spot list.
- **Layers:** Teacher, My marks, Highlights, Intonation results. Each toggles; export any combination.
- **Mic modes:** Monitor = live feedback, nothing saved, on by default when a song opens. Record playthrough = saved take.
- **Metronome:** tempo, visual beat, count-in (default 1 bar), click audible or muted (playhead only).
- **Playhead:** red vertical line.
- **Drag-select measures** → Highlight, Loop, Clap rhythm, Long tones.
- **Loop:** repeat a measure range (teacher recording, own take, or metronome), with speed control (pitch preserved).
- **Pitch graph:** raw (no smoothing) so vibrato wobble is visible. Vibrato assessed per measure (Review) or per beat (Tone): rate Hz, width ¢, evenness. Only on notes longer than a setting (default 0.4 s).
- **Timing view:** tick = where the beat is, dot = when played. Left/blue = early, right/orange = late. Same view for songs and clapping.
- **Colors:** flat = blue `#2563C9`, sharp = orange `#C2560C`, in tune = grey, highlight = `#F7D99B`, accent teal `#0B6B6B`. Never rely on red/green alone.
- **Tolerances** (Settings): intonation ±10¢ default, timing ±30 ms, tuning ±4¢, A4 = 440/442.

### Editor rules
- Two modes: **Notes** (changes MusicXML) and **Annotations** (marks on a chosen layer; MusicXML untouched).
- Tool tabs: Notes (whole, half, quarter, eighth, 16th with icons + labels; dotted; rest; ♯ ♭ ♮; insert; split; delete) · Lines (slur, tie, crescendo, decrescendo, shift line, triplet, gliss.) · Dynamics (pp–ff, sfz, fp, cresc./dim.) · Articulation (staccato, accent, tenuto, fermata, trill, pizz., arco, harmonic) · Bowing + fingers (down/up bow, fingers 0–4, string I–IV, position, lift) · Structure (key sig, time sig, tempo, repeats, endings, D.C., D.S., coda, double bar, rehearsal mark).
- **Slurs:** gentle low arc from first to last note. Create by first note → Slur → last note, or Slur → first → last. A slur is selectable; Delete removes it.
- **Missing notes:** every measure shows a beat count; a short measure shows a dashed "+" gap. Fill it by clicking +, or Split a note (½ | ½) and drag the new note ↕ (snaps to lines/spaces; ↑↓ = half step, ⌘↑↓ = octave). Typing A–G enters pitches.
- Undo for everything. Save writes a new score version.

### Out of scope (for now)
Camera/posture mirror, rewards, automatic practice-time tracking, dark mode, iPad, drone (maybe scales-only later).

---

## 5. Repo layout

```
violinist/
  project.md            this file
  build_order.md        phases
  README.md             install + run
  LICENSE               GNU AGPL-3.0-or-later
  uv.lock               exact Python package versions (commit it)
  .gitignore
  pyproject.toml        Python deps
  backend/
    app.py              FastAPI entry: API routes + serves frontend/dist
    api/                songs, recordings, analysis, import_omr, annotations, log, settings
    db/                 schema.sql, migrations/, db.py (connection + helpers)
    analysis/           pitch.py, vibrato.py, timing.py, dynamics.py, scoring.py
    music/              musicxml_edit.py, annotations.py, drills.py, export_pdf.py
    omr/                audiveris.py
    storage.py          data-folder paths, file save/load, versions, backup
  frontend/             Svelte 5 + Vite
    index.html, package.json, vite.config.js
    src/
      main.js, App.svelte
      lib/api.js        all server calls in one place
      lib/screens/      Library, Song, Practice, Review, Editor, Import, Settings, Log, exercises/
      lib/components/   shared UI (Tuner, Metronome, LayerChips, ScoreView, …)
      lib/audio/        mic.js, pitch-worklet.js, metronome.js, recorder.js
      lib/score/        render.js (Verovio), overlay.js, edit-tools.js
  notebooks/            pitch, vibrato, timing, dynamics experiments
  tests/                backend/, frontend/
  scripts/              run.sh, backup.py
  docs/                 extra notes
    mockups/            exported mockup images (one per screen)
```

Never commit: the data folder, recordings, scanned copyrighted music, `.venv/`, `node_modules/`, `frontend/dist/`, `*.db`.
