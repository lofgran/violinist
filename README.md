# violinist

A local Mac app for better violin practice: import and annotate sheet music, check
intonation, vibrato, dynamics and timing, compare with teacher recordings, and keep a
simple practice log.

- **Spec:** [project.md](project.md) is the single source of truth for features, architecture and coding rules.
- **Build order:** [build_order.md](build_order.md)
- **Mockups:** [docs/mockups/](docs/mockups/)

## Install (once)

0. **Get the code** into `~/code/violinist`:
   `mkdir -p ~/code && git clone https://github.com/lofgran/violinist.git ~/code/violinist`
   Do **not** clone to `~/violinist`: macOS ignores upper/lower case, so that is the
   same folder as your data folder `~/Violinist`.
1. **uv** (manages Python + packages): `curl -LsSf https://astral.sh/uv/install.sh | sh`
   (or `brew install uv`). Python 3.12 or newer.
2. **Node.js + npm** (builds the frontend): https://nodejs.org (LTS) or `brew install node`.
3. **macOS 14 (Sonoma) or newer** for reading PDFs/photos (the music reader's onnxruntime
   needs it). The first PDF/photo import downloads its models (~130 MB, once).

## Run

```bash
scripts/run.sh        # normal use → opens http://localhost:8000
scripts/run.sh dev    # live editing → opens http://localhost:5173 (auto-reload)
```

The first start creates your data folder **`~/Violinist/`** (database, songs, recordings,
backups). It lives outside this repo and is never committed.

## Back up

- In the app: **Settings → Back up now**, or
- Terminal: `uv run python scripts/backup.py` (add `--dest ~/Desktop` to save elsewhere).

Backups are zips in `~/Violinist/backups/`. Time Machine also covers the folder.

## Import PDFs and photos

**+ Add Music → PDF or photos**: pick the pages and let the app read them (about 20–30 s
per page). It lists the songs it found; for each one, step through its problem spots
(✓ Looks right / ✗ Wrong, Enter / X), check the details and save it. Misread triplets and time signatures are repaired where the beats
prove it; fingerings, bowings (up-bow reliably) and words like *rit.* are read too. A song
saved as one can be split later (Song → ⋯ → Split song).
To measure how well it reads:

```bash
uv run python tools/omr_accuracy.py read.musicxml known-good.mxl   # one pair
uv run python tools/omr_accuracy.py ~/Violinist-testdata          # name.musicxml + name.good.mxl pairs
```

## Develop

```bash
uv run pytest                   # backend tests (use a temp data folder, never ~/Violinist)
uv run ruff check . && uv run ruff format .
cd frontend && npm run format   # Prettier for Svelte/JS/CSS/HTML
```

Keyboard: **⌥1–4** (or ⌘1–4 where the browser allows) jump to Library, Exercises, Log, Settings.

## License

Copyright (C) 2026 Stefan Lofgran.

[GNU AGPL-3.0-or-later](LICENSE): free to use, study, share and change, including
commercially. If you distribute a changed version, or run one for others over a network,
you must share its source code under the same license.
