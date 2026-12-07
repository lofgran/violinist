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
