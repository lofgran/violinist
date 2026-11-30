/**
 * format.js — small helpers that turn data into friendly text.
 *
 * Used by Library, Song and Settings so dates and sizes look the same
 * everywhere. Server times are ISO-8601 in UTC; these show local time.
 */

/**
 * Friendly day like the mockups: "today", "yesterday", "Nov 26",
 * or "Nov 26, 2025" for another year.
 * @param {string|null} iso  ISO-8601 time from the server (UTC), or null
 * @returns {string} "—" when there is no time
 */
export function formatDay(iso) {
  if (!iso) return "—";
  const when = new Date(iso);
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (when.toDateString() === today.toDateString()) return "today";
  if (when.toDateString() === yesterday.toDateString()) return "yesterday";
  const options = { month: "short", day: "numeric" };
  if (when.getFullYear() !== today.getFullYear()) options.year = "numeric";
  return when.toLocaleDateString([], options);
}

/**
 * Friendly day + time: "today 9:12", "yesterday 18:40", "Nov 26 9:12".
 * @param {string} iso ISO-8601 time from the server (UTC)
 * @returns {string}
 */
export function formatWhen(iso) {
  const time = new Date(iso).toLocaleTimeString([], {
    hour: "numeric",
    minute: "2-digit",
  });
  return `${formatDay(iso)} ${time}`;
}

/**
 * A lesson day "2026-11-24" as "Nov 24" (or "Nov 24, 2025" for another year).
 * Lesson dates are calendar days with no time zone, so they are read as
 * local midnight (not UTC, which could shift them a day).
 * @param {string} ymd  "YYYY-MM-DD"
 * @returns {string}
 */
export function formatLessonDate(ymd) {
  const [y, m, d] = ymd.split("-").map(Number);
  const when = new Date(y, m - 1, d);
  const options = { month: "short", day: "numeric" };
  if (y !== new Date().getFullYear()) options.year = "numeric";
  return when.toLocaleDateString([], options);
}

/**
 * Today's local date as "YYYY-MM-DD" (for <input type="date"> defaults).
 * @returns {string}
 */
export function todayYmd() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/**
 * File size as "512 KB" or "1.2 MB".
 * @param {number} bytes
 * @returns {string}
 */
export function formatSize(bytes) {
  if (bytes < 1_000_000) return `${Math.max(1, Math.round(bytes / 1000))} KB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

/**
 * Tempo as the mockup shows it: "♩ = 72". Drops ".0".
 * @param {number|null} bpm  beats per minute
 * @returns {string} "" when there is no tempo
 */
export function formatTempo(bpm) {
  if (!bpm) return "";
  return `♩ = ${Number.isInteger(bpm) ? bpm : bpm.toFixed(1)}`;
}
