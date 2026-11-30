/**
 * shortcuts.js — app-wide keyboard shortcuts.
 *
 * ⌘1–4 or ⌥1–4 (Option) jump to the top tabs: Library, Exercises, Log, Settings.
 *
 * Why both: Safari and Chrome usually keep ⌘1–9 for switching browser
 * tabs, so the page may never see ⌘ + number. ⌥ + number always reaches
 * the page. Plain number keys are left free on purpose: the score editor
 * uses 1–6 for note durations (project.md, Editor).
 *
 * We match on `event.code` ("Digit1") rather than `event.key`, because on
 * a Mac ⌥1 types "¡" and `key` would be "¡".
 */

import { TABS } from "./routes.js";
import { navigate } from "./router.svelte.js";

/**
 * Handle one keydown. Exported for clarity/testing; installed by installShortcuts().
 * @param {KeyboardEvent} event
 */
export function handleKeydown(event) {
  const modifier = event.metaKey || event.altKey;
  if (!modifier || event.ctrlKey || event.shiftKey) return;
  const match = /^Digit([1-4])$/.exec(event.code);
  if (!match) return;
  const tab = TABS[Number(match[1]) - 1];
  event.preventDefault(); // stop ⌥1 typing "¡" into a field
  navigate(tab.href.slice(1)); // "#/library" -> "/library"
}

/**
 * Start listening. Call once at app start.
 * @returns {() => void} function that stops listening
 */
export function installShortcuts() {
  window.addEventListener("keydown", handleKeydown);
  return () => window.removeEventListener("keydown", handleKeydown);
}
