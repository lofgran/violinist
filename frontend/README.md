# Violinist frontend

Svelte 5 + Vite (no SvelteKit). See `../project.md` §2 and §5 for how it fits.

- `npm run dev` — dev server at http://localhost:5173 (forwards `/api` to :8000). Easier: `../scripts/run.sh dev`.
- `npm run build` — builds `dist/`, which the Python server serves at http://localhost:8000.
- `npm run format` — Prettier.

Where things are:

- `src/App.svelte` — shell: top bar + current screen.
- `src/lib/routes.js` — list of screens and their `#/...` addresses.
- `src/lib/router.svelte.js` — current route as Svelte state.
- `src/lib/api.js` — every server call (never use browser storage for app data).
- `src/lib/screens/` — one component per screen; `components/` — shared UI.
