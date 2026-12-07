/**
 * routes.js — the list of screens and their addresses (hash routes).
 *
 * The app uses hash routes like "#/library" or "#/song/3". Only the part
 * after "#" changes, so the server only ever serves one page and there is
 * no router library to learn.
 *
 * Each route:
 *   pattern  path after "#", ":name" marks a parameter (e.g. "/song/:id")
 *   screen   key App.svelte uses to pick the component
 *   title    shown in the browser tab
 *   tab      which top-nav tab is highlighted ("library" | "exercises" | "log" | "settings")
 *   phase    build phase that fills this screen in (build_order.md); 0 = built
 *   blurb    one line on what the screen will do (shown on "coming soon")
 */

/** The four top-nav tabs, in order. ⌘/⌥ + 1–4 jumps to them. */
export const TABS = [
  { key: "library", label: "Library", href: "#/library" },
  { key: "exercises", label: "Exercises", href: "#/exercises" },
  { key: "log", label: "Log", href: "#/log" },
  { key: "settings", label: "Settings", href: "#/settings" },
];

/** All screens. First match wins, so keep specific patterns before general ones. */
export const ROUTES = [
  {
    pattern: "/library",
    screen: "library",
    title: "Library",
    tab: "library",
    phase: 0, // built in Phase 1
    blurb:
      "Songs and drills, search, tag filters and groups, and Continue where you left off.",
  },
  {
    pattern: "/import",
    screen: "import",
    title: "Import PDF or photos",
    tab: "library",
    phase: 0, // built in Phase 2a
    blurb:
      "Upload a PDF or photos, pick pages, let homr read the music, check it line by line against the scan, save.",
  },
  {
    pattern: "/import/:id",
    screen: "import",
    title: "Import PDF or photos",
    tab: "library",
    phase: 0, // built in Phase 2a
    blurb: "",
  },
  {
    pattern: "/drill/new",
    screen: "newDrill",
    title: "New drill",
    tab: "library",
    phase: 7,
    blurb: "Make a scale, arpeggio or pattern drill inside the app.",
  },
  {
    pattern: "/song/:id",
    screen: "song",
    title: "Song",
    tab: "library",
    phase: 0, // built in Phase 1
    blurb:
      "Score preview, teacher recordings, your playthroughs, lesson notes and highlights.",
  },
  {
    pattern: "/song/:id/check",
    screen: "songCheck",
    title: "Check scan",
    tab: "library",
    phase: 0, // built in Phase 2a
    blurb: "",
  },
  {
    pattern: "/practice/:id",
    screen: "practice",
    title: "Practice",
    tab: "library",
    phase: 4,
    blurb:
      "Score with red playhead, layers, Monitor, Record playthrough, metronome, loops.",
  },
  {
    pattern: "/review/:id",
    screen: "review",
    title: "Review",
    tab: "library",
    phase: 5,
    blurb:
      "Intonation and timing on the score, raw pitch graph, vibrato per measure, problem spots.",
  },
  {
    pattern: "/editor/:id",
    screen: "editor",
    title: "Edit score",
    tab: "library",
    phase: "2b",
    blurb:
      "Notes mode (change the music) and Annotations mode (marks on a layer). Full tools in Phase 6.",
  },
  {
    pattern: "/exercises",
    screen: "exercises",
    title: "Exercises",
    tab: "exercises",
    phase: 0,
    blurb: "",
  },
  {
    pattern: "/exercises/tuning",
    screen: "tuning",
    title: "Tuning",
    tab: "exercises",
    phase: 3,
    blurb: "Tune open strings against A4, then check the fifths.",
  },
  {
    pattern: "/exercises/tone",
    screen: "tone",
    title: "Tone",
    tab: "exercises",
    phase: 7,
    blurb:
      "Long tones with per-beat feedback, vibrato targets and a vibrato drill.",
  },
  {
    pattern: "/exercises/rhythm",
    screen: "rhythm",
    title: "Rhythm + clap",
    tab: "exercises",
    phase: 7,
    blurb:
      "Clap, tap or play an open string to a pattern from a song selection or the library.",
  },
  {
    pattern: "/log",
    screen: "log",
    title: "Log",
    tab: "log",
    phase: 8,
    blurb:
      "Honor-system practice minutes, worked-on chips, editable week, goals and progress.",
  },
  {
    pattern: "/settings",
    screen: "settings",
    title: "Settings",
    tab: "settings",
    phase: 0,
    blurb: "",
  },
];

/** Where "#/" or an empty hash goes. */
export const DEFAULT_PATH = "/library";

/**
 * Find the route for a path.
 * @param {string} path  e.g. "/song/3" (no "#")
 * @returns {{route: object, params: Record<string,string>} | null}
 *   the matching route and its parameters (e.g. {id: "3"}), or null
 */
export function matchRoute(path) {
  const parts = path.split("/").filter(Boolean);
  for (const route of ROUTES) {
    const want = route.pattern.split("/").filter(Boolean);
    if (want.length !== parts.length) continue;
    const params = {};
    const ok = want.every((piece, i) => {
      if (piece.startsWith(":")) {
        params[piece.slice(1)] = decodeURIComponent(parts[i]);
        return true;
      }
      return piece === parts[i];
    });
    if (ok) return { route, params };
  }
  return null;
}
