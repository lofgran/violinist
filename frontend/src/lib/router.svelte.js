/**
 * router.svelte.js — tracks the current hash route as Svelte state.
 *
 * The ".svelte.js" ending lets this plain JS file use Svelte 5 runes
 * ($state). Any component that reads `router.path` / `router.match`
 * re-renders automatically when the address changes.
 *
 * Usage:
 *   import { router, navigate } from "./router.svelte.js";
 *   router.match?.route.screen   // e.g. "settings"
 *   navigate("/settings");       // same as clicking <a href="#/settings">
 *
 * Plain <a href="#/..."> links work too; they change the hash and the
 * "hashchange" listener below picks it up.
 */

import { DEFAULT_PATH, matchRoute } from "./routes.js";

/**
 * Read the path from the address bar ("#/song/3" -> "/song/3").
 * @returns {string}
 */
function currentPath() {
  const path = window.location.hash.replace(/^#/, "");
  return path && path !== "/" ? path : DEFAULT_PATH;
}

/**
 * Reactive route state.
 * @type {{path: string, match: ReturnType<typeof matchRoute>}}
 */
export const router = $state({
  path: currentPath(),
  match: matchRoute(currentPath()),
});

/** Update `router` from the address bar. Runs on every hash change. */
function sync() {
  router.path = currentPath();
  router.match = matchRoute(router.path);
}

window.addEventListener("hashchange", sync);

/**
 * Go to a screen.
 * @param {string} path  e.g. "/settings" (no "#")
 */
export function navigate(path) {
  window.location.hash = path;
}
