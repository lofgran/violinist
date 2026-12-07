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
5. **Ask before adding a new dependency.** Note why in the PR or commit, and check its license is compatible with AGPL-3.0 (MIT, BSD, ISC, Apache-2.0, LGPL, GPL-3.0, AGPL-3.0 are fine; GPL-2.0-only and "noncommercial" licenses are not). homr (reads PDFs/photos of music) runs in its own worker process (`python -m backend.omr.homr_worker`) from the same uv environment, one import at a time.
6. **Match the mockups.** If a mockup and this spec conflict, ask.
7. Python: type hints, formatted with `ruff format`, linted with `ruff check`. JS/Svelte: Prettier defaults, with `prettier-plugin-svelte` for `.svelte` files (`cd frontend && npm run format`).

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
| MusicXML reading | Python standard library (`xml.etree`, `zipfile`) | Import reads title/composer/key/time/tempo; unzips `.mxl`; exports `.musicxml` / `.mxl`. `backend/music/musicxml_io.py`. |
| Score editing | music21 (Python, server, from Phase 2b) | Edits are API calls that change MusicXML, then re-render. Each save keeps a version. |
| Live audio | Web Audio API + AudioWorklet | Fast estimates: pitch, loudness, note onsets for tuner/Monitor/metronome. |
| Deep analysis | Python: numpy, scipy, librosa | Accurate pitch, vibrato, timing, dynamics for Review. Prototyped in `notebooks/`. |
| OMR (scan → music) | homr (Python, AGPL-3.0, onnxruntime; CoreML on Mac) | Reads one page at a time in a worker process; models (~130 MB) download on first use with a progress bar. Pages joined by `backend/omr/assemble.py`; measures whose beats don't add up are flagged (`backend/music/beat_check.py`). Accuracy check: `tools/omr_accuracy.py`. Replaced Audiveris 2026-12-06 (no Java). |
| PDF export | Verovio SVG + overlay → PDF | Marked score with selected layers. |

Live vs Review: live (browser) is quick and approximate; Review (Python) is accurate. Algorithms are tuned in Jupyter, then moved into `backend/analysis/`.

---

## 3. Data

- **Data folder:** `~/Violinist/` (outside the repo, never committed).
- **Repo (code):** `~/code/violinist` (moved there 2026-12-06).
  ⚠️ macOS ignores upper/lower case in folder names, so `~/violinist` **is** the data folder `~/Violinist`. Never clone the repo there. `.gitignore` still guards `/songs/`, `/recordings/`, `/analysis/`, `/backups/` and `*.db` as a safety net. To use another data folder, set `VIOLINIST_DATA_DIR`.
  ```
  ~/Violinist/
    violinist.db
    songs/<song_id>/score.musicxml, versions/<timestamp>.musicxml
                    scan/page-007.png, scan/check.json   (PDF/photo imports: pages used + measures to check)
    recordings/<song_id>/<recording_id>.flac
    analysis/<recording_id>.json
    imports/<job_id>/   PDF/photo imports in progress (not backed up; gone once saved or discarded)
    backups/
  ```
- Everything saves immediately (no "save" needed for marks, log, settings). Score edits keep versions for rollback.
- Backup = zip of the data folder (button in Settings + `scripts/backup.py`). Time Machine also covers it.
- **Profiles** exist from day one. One default profile; switcher UI comes later.

### Main tables (schema v3 — final schema with column comments: `backend/db/schema.sql`)
**v2 (Phase 1, `migrations/002_tags_archive.sql`):** `tags` + `song_tags`, `songs.archived_at`, `songs.content_hash`, 7 default tags.
**v3 (Phase 2a, `migrations/003_scan_import.sql`):** `songs.my_part_id` (part you play in a multi-part score; NULL = first part).
Changes vs. the first sketch, made in Phase 0: added `song_activity` (Continue / last played / resume measure); `lesson_notes` gets `profile_id` and allows `song_id` NULL (general lesson notes); `songs` gets `composer`, `source_kind` + `source_note`, `needs_check`; `recordings` gets `sample_rate_hz`, measure range, `note`. Settings keys + defaults + units: `DEFAULT_SETTINGS` in `backend/db/db.py`. Schema changes after v1 go in `backend/db/migrations/` (see its README).

| Table | Purpose |
|---|---|
| `profiles` | id, name, initials, created_at |
| `settings` | profile_id, key, value (tolerance ¢, timing window ms, A4 Hz, vibrato targets, mic, metronome, page turn…) |
| `songs` | id, title, source (book/page/PDF/drill), key, time sig, target tempo, kind (piece/drill), `archived_at` (v2), `content_hash` (v2, duplicate check) |
| `tags` | (v2) id, name (unique, case ignored), description, sort_order — shared by all profiles |
| `song_tags` | (v2) song_id, tag_id — a song can have many tags |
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
| Library | [Library](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Library) | Continue (top), search, tag chips with counts, group by tag, sort, show archived, drag-and-drop import, empty state |
| Song | [Song](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Song) | Score preview, details + tags (autosave), lesson notes, Export ▾, ⋯ (attach/replace score, archive, delete); recordings + highlights from Phase 4 |
| Practice | [Practice](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Main) | Score, red playhead, layers, Monitor (mic on, nothing saved), Record playthrough, metronome, drag-select menu |
| Review | [Review](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Review) | Intonation + timing on score, raw pitch graph, vibrato per measure, stats, problem spots, playback |
| Tone exercise | [Tone](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Tone) | Long tones, per-beat assessment, vibrato targets + drill |
| Tuning | [Tuning](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Tuning) | Open strings, A4 reference, fifths check |
| Rhythm + clap | [Rhythm](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Rhythm) | Clap / tap / open string; pattern from song selection or library |
| Log + profile | [Log](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Log) | Honor-system minutes, worked-on chips, editable week, goals, progress |
| Import | [Import](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Import) | Upload → choose pages → homr reads (progress bar) → songs found → check spots (slider, ✓ / ✗) → details & save, one song at a time |
| Editor | [Editor](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Editor) | Notes vs Annotations mode, tool tabs, inspector, beat check |
| Settings | [Settings](https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4#artboard-Settings) | Scoring, pitch, metronome, mic, page turning, data/backup |

### Behavior decisions
- **Navigation (Phase 0):** top tabs Library · Exercises · Log · Settings; ⌥1–4 (⌘1–4 where the browser allows) jump to them. **Tune** button in the top bar opens Tuning from anywhere. **Exercises** opens a hub (Tuning, Tone, Rhythm cards). Screens not built yet show "Coming in Phase N" + a link to their mockup. Settings shows a status pill (server, version, schema). Hash routes: `#/library`, `#/song/<id>`, `#/practice/<id>`, `#/review/<id>`, `#/editor/<id>`, `#/import`, `#/exercises/<tuning|tone|rhythm>`, `#/log`, `#/settings`.
- **Top bar (Phase 1):** **+ Add Music ▾** replaces the mockup's "+ Import music" and "+ New drill". Two sections, no sub-menus, short labels on one line each with a grey hint: *Import* → **MusicXML file** (.mxl · .musicxml), **PDF or photos** (app reads the notes) · *Create* → **Empty song** (add music later), **Blank score** (write the notes), **Scale drill** (Phase 7, greyed; one generator for scales, arpeggios or both). Not-yet-built items show greyed with their phase.
- **Tags (Phase 1):** a song can have many tags. Defaults: Lessons (lesson pieces + studies/études), Performance, Scales & arpeggios, Technique, Orchestra & ensemble, Sight-reading, Theory & ear. Plain words over jargon. Add / rename / describe / reorder / delete in Settings → Tags, or add inline in any tag picker. Deleting a tag never deletes songs.
- **Library (Phase 1):** Continue card at the top. Chips: All · each tag (with count) · Untagged · Needs check · Has highlights; chips with 0 songs hide. "Group by tag" shows foldable sections (a song with two tags appears in both). Sort: Last opened · Title A–Z · Recently added. Columns: Title (+ composer) · Tags · Source · Last opened ("Problem spots" and "Teacher" return when Phase 4 gives them data). "/" focuses search. Drop a `.musicxml`/`.mxl` anywhere to import. View choices are kept in memory only (no browser storage).
- **Import (PDF / photos, Phase 2a):** `#/import`. Upload one PDF (a whole book is fine) or photos (one per page) → pick pages (thumbnails, Shift-click ranges, or type "9-10") → homr reads page by page (progress bar per page and line, time left; first run shows a model-download bar), then the text reader (RapidOCR, part of homr) reads the words on each page → the server cleans up: **time signature** fixed when most measures of a piece disagree with it; **triplets**: a misread one is undone when that makes the measure add up exactly, a missing one is added only where the scan shows a "3" (else the measure stays flagged); eighths/16ths **beamed** by beat; final bar lines kept. **Marks**: homr reads dynamics, fermatas, slurs, ties, staccato, accents; the app adds **fingerings** (0–4 over/under a note; removes homr's false trill from a "1"), **words** (rit., cresc., dim., dolce, a tempo, tempo words), **bowings** (V = up-bow reliably, ⊓ = down-bow sometimes) and **song titles**. Not read: hairpins (< >) and other drawn shapes (later). **Songs**: a gap above a line ≥ 2.2× the usual line spacing (room for a title) starts a new song; a new page whose first line has room for a title starts one too, a new page without one **continues** the song; a final bar line alone is offered ("Split here"), off by default. **Phased review** (steps after reading): **4 Songs found** ("Found 2 songs": one row per song with an editable title, m.a–b, "3 to check" / "✓ adds up", Join ↑, Skip, Split-here offers, Check ›; saved songs show ticked with Open) → **5 Check** that song: a **spot slider**, one spot at a time (just the flagged measures, next-door ones together), **● Original scan** (grey frame) above **● App's reading** (teal frame, notes in teal), same left edge and width, the reading cropped tight to the music; clef/key/time drawn only when the crop starts a line, else a small "A major · 2/2" chip; big **✓ Looks right** (Enter) / **✗ Wrong** (X) buttons, a short flash, then it slides to the next open spot; dots (✓ / ✗ / ○ m.N) jump; ← / → move; a Done card leads to Details. ✗ marks measures "to fix" (`wrong_keys`): the song keeps **Needs check**, and the Editor (2b) will open on that slide. **All lines** view = every line of the song, "Use this line", "New song starts here", "Page" → **6 Details & save**: title, composer, source, tags, my part (carried to the next song) → **Save this song** → back to Songs found with it ticked. "Discard import" / "Discard the rest" on Songs found. Pages with no music (title pages) are skipped. Reading runs on the server: leave and come back via the Library's "Unfinished imports" banner. Measures not marked ✓ set **Needs check**; Song → ⋯ → **Check scan** (`#/song/<id>/check`, same spot slider) to mark them later. The PDF itself is not copied, only the page pictures used.
- **Split a song (Phase 2a):** Song → ⋯ → **Split song** → measure (suggested after a final bar line) + new title. First song keeps m.1…N-1 (old score kept as a version), new song gets the rest (renumbered, own clef/key/time, final bar line, same composer/source/tags/my part; lesson notes stay). Scanned songs: each half also gets today's repairs and its own scan lines + measures to check.
- **My part (Phase 2a):** scores with 2+ parts store `my_part_id` (guess: first part named violin, else the first). Song screen: My part select + My part / All parts switch (view only; file unchanged). Practice and Review follow my part.
- **Blank score (Phase 2a):** Add Music → Blank score → title, key (+ major/minor), time, measures, tempo, tags. Defaults C major, 4/4, 16 measures, ♩ = 80, treble clef; whole-measure rests to fill in with the Editor.
- **Import (MusicXML):** dialog shows what the file contains, lets you fix title/composer/source and pick tags, and warns about duplicates (same file by SHA-256, or same title) with a link to the existing song. Files over 50 MB, `timewise` MusicXML and non-MusicXML are refused with a plain message.
- **Archive or delete:** archiving hides a song from the Library and keeps everything. **Delete…** (Song ⋯, any song; "Delete forever" on the archived banner) asks first, then removes the song for good (lesson notes are kept as general notes; backups still have it).
- **Song ⋯ menu:** short actions, one line each, no hints: Check scan (scanned songs) · Split song · Replace score / Attach music · Archive / Unarchive · Delete… (orange, asks first).
- **Export:** Song → Export ▾ → MusicXML (`.musicxml`) or compressed (`.mxl`) to share with family or a teacher; Marked PDF in Phase 6.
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
    api/                songs, tags, lesson_notes (Phase 1); imports (Phase 2a); recordings, analysis, annotations, log, settings later
    db/                 schema.sql, migrations/, db.py (connection + helpers)
    analysis/           pitch.py, vibrato.py, timing.py, dynamics.py, scoring.py
    music/              musicxml_io.py (Phase 1); score_tree.py, beat_check.py, rhythm_repair.py, beams.py, split.py, blank_score.py (2a); musicxml_edit.py, annotations.py, drills.py, export_pdf.py later
    omr/                homr_worker.py (runs homr), jobs.py (import jobs, progress), assemble.py (join pages, lines + measures ↔ scan), scan_check.py (what to check, piece suggestions), marks.py (fingerings, bowings, words, titles from the text reader)
    storage.py          data-folder paths, file save/load, versions, backup
  frontend/             Svelte 5 + Vite
    index.html, package.json, vite.config.js
    src/
      main.js, App.svelte
      lib/api.js        all server calls in one place
      lib/screens/      Library, Song, Practice, Review, Editor, Import, Settings, Log, exercises/
      lib/components/   shared UI (Menu, Dialog, TagPicker, ScoreView, AddMusicMenu, PagePicker, ReadingProgress, CheckView, LineStrip, ProgressBar, BlankScoreDialog, SplitSongDialog, …; Tuner, Metronome, LayerChips later)
      lib/audio/        mic.js, pitch-worklet.js, metronome.js, recorder.js
      lib/score/        render.js (Verovio), overlay.js, edit-tools.js
  notebooks/            pitch, vibrato, timing, dynamics experiments
  tests/                backend/, frontend/
  scripts/              run.sh, backup.py
  tools/                omr_accuracy.py (compare read music with a known-good MusicXML)
  docs/                 extra notes
    mockups/            exported mockup images (one per screen)
```

Never commit: the data folder, recordings, scanned copyrighted music, `.venv/`, `node_modules/`, `frontend/dist/`, `*.db`.
