/**
 * api.js — every call from the browser to the local Python server.
 *
 * Why one file: if a URL or response shape changes, there is exactly one
 * place to fix. Screens import these functions instead of calling fetch().
 *
 * Rule (project.md §1.3): app data is NEVER kept in browser storage
 * (localStorage, IndexedDB, cache). Everything goes through these calls
 * to the server, which saves it to ~/Violinist.
 *
 * URLs are relative ("/api/..."). In normal use FastAPI serves the page,
 * so they hit it directly; in dev, Vite forwards /api to port 8000
 * (see vite.config.js).
 */

/**
 * Error thrown when the server answers with a non-2xx status.
 * @property {number} status HTTP status code (e.g. 500)
 */
export class ApiError extends Error {
  /**
   * @param {string} message
   * @param {number} status
   */
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * Send a request and return the parsed JSON body.
 * @param {string} path   e.g. "/api/status"
 * @param {RequestInit} [options]  fetch options (method, body, ...)
 * @returns {Promise<any>} parsed JSON
 * @throws {ApiError} on HTTP error; TypeError if the server is unreachable
 */
async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    // After ...options, so our default Accept is merged in, not replaced.
    headers: { Accept: "application/json", ...(options.headers || {}) },
  });
  if (!response.ok) {
    // FastAPI puts error text in {"detail": ...}; fall back to status text.
    let detail = response.statusText;
    try {
      detail = (await response.json()).detail ?? detail;
    } catch {
      /* body was not JSON; keep statusText */
    }
    throw new ApiError(errorText(detail), response.status);
  }
  // 204 No Content (e.g. after DELETE) has no body to parse.
  if (response.status === 204) return null;
  // Score text comes back as XML, everything else as JSON.
  const type = response.headers.get("Content-Type") || "";
  return type.includes("json") ? response.json() : response.text();
}

/**
 * Turn FastAPI's error "detail" into one readable line.
 * Usually it is a string; for invalid input (422) it is a list of
 * {loc, msg} objects, e.g. [{loc: ["body", "title"], msg: "too long"}].
 * @param {any} detail
 * @returns {string}
 */
function errorText(detail) {
  if (Array.isArray(detail)) {
    return detail
      .map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`)
      .join("; ");
  }
  return String(detail);
}

/**
 * Send JSON with a method (POST, PATCH, PUT).
 * @param {string} method
 * @param {string} path
 * @param {any} body  turned into JSON
 */
function sendJson(method, path, body) {
  return request(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/**
 * Upload a file (multipart form), plus optional extra text fields.
 * The browser sets the multipart Content-Type itself, so we must not.
 * @param {string} method
 * @param {string} path
 * @param {File} file
 * @param {Record<string, string>} [fields]
 */
function sendFile(method, path, file, fields = {}) {
  const form = new FormData();
  form.append("file", file);
  for (const [key, value] of Object.entries(fields)) form.append(key, value);
  return request(path, { method, body: form });
}

/**
 * Is the server up?
 * @returns {Promise<boolean>} true if GET /api/health answers ok
 */
export async function checkHealth() {
  try {
    const body = await request("/api/health");
    return body.ok === true;
  } catch {
    return false;
  }
}

/**
 * Install facts for the Settings status pill.
 * @returns {Promise<{app_version: string, data_dir: string, db_path: string,
 *   schema_version: number, profile: {id: number, name: string, initials: string},
 *   last_backup: null | {path: string, created_at: string, size_bytes: number}}>}
 */
export function getStatus() {
  return request("/api/status");
}

/**
 * Make a backup zip of the data folder now.
 * @returns {Promise<{path: string, created_at: string, size_bytes: number}>}
 */
export function makeBackup() {
  return request("/api/backup", { method: "POST" });
}

/**
 * The active profile (until the switcher exists: the default one).
 * @returns {Promise<{id: number, name: string, initials: string, created_at: string}>}
 */
export function getCurrentProfile() {
  return request("/api/profiles/current");
}

/**
 * Settings of the active profile, {key: value}. Units are in the key names
 * (e.g. intonation_tolerance_cents, timing_window_ms, a4_hz).
 * @returns {Promise<Record<string, any>>}
 */
export function getSettings() {
  return request("/api/settings");
}

/* =====================================================================
 * Library (Phase 1): songs, import/export, tags, lesson notes.
 * Server side: backend/api/songs.py, tags.py, lesson_notes.py
 * ===================================================================== */

/**
 * A song as the server sends it.
 * @typedef {object} Song
 * @property {number} id
 * @property {string} title
 * @property {string|null} composer
 * @property {string|null} source_note       where it is from, e.g. "Book 2 · p.12"
 * @property {string} source_kind            "musicxml" | "pdf" | "scan" | "app"
 * @property {string|null} key_signature     e.g. "D major"
 * @property {string|null} time_signature    e.g. "4/4"
 * @property {number|null} target_tempo_bpm  goal tempo, beats per minute
 * @property {boolean} needs_check           scanned import with unchecked spots (Phase 2)
 * @property {boolean} has_score             a score file exists
 * @property {boolean} archived
 * @property {number[]} tag_ids
 * @property {string|null} last_opened_at    ISO time (UTC) this profile last opened it
 * @property {number} highlight_count        open highlights (Phase 4)
 * @property {string} created_at
 */

/** @returns {Promise<Song[]>} every song, archived ones included */
export function listSongs() {
  return request("/api/songs");
}

/** @param {number|string} id  @returns {Promise<Song>} */
export function getSong(id) {
  return request(`/api/songs/${id}`);
}

/**
 * Create a song with details only (no music yet).
 * @param {{title: string, composer?: string, source_note?: string, tag_ids?: number[]}} details
 * @returns {Promise<Song>}
 */
export function createSongEntry(details) {
  return sendJson("POST", "/api/songs", details);
}

/**
 * Read a MusicXML file on the server without saving it.
 * @param {File} file  .musicxml, .mxl or .xml
 * @returns {Promise<{filename: string,
 *   metadata: {title: string|null, composer: string|null, key_signature: string|null,
 *     time_signature: string|null, tempo_bpm: number|null, measure_count: number,
 *     part_names: string[]},
 *   duplicates: {id: number, title: string, archived: boolean, reason: string}[]}>}
 */
export function previewImport(file) {
  return sendFile("POST", "/api/import/preview", file);
}

/**
 * Create a song from a MusicXML file.
 * @param {File} file
 * @param {object} details  title, composer, source_note, tag_ids (blanks are filled from the file)
 * @returns {Promise<Song>}
 */
export function importSong(file, details) {
  return sendFile("POST", "/api/songs/import", file, {
    details: JSON.stringify(details),
  });
}

/**
 * Change details, tags (tag_ids replaces the list) or archived (true/false).
 * @param {number|string} id
 * @param {object} changes  only the fields that changed
 * @returns {Promise<Song>}
 */
export function updateSong(id, changes) {
  return sendJson("PATCH", `/api/songs/${id}`, changes);
}

/** Delete an ARCHIVED song forever. @param {number|string} id */
export function deleteSong(id) {
  return request(`/api/songs/${id}`, { method: "DELETE" });
}

/** @param {number|string} id  @returns {Promise<string>} MusicXML text */
export function getScore(id) {
  return request(`/api/songs/${id}/score`, {
    headers: { Accept: "application/vnd.recordare.musicxml+xml" },
  });
}

/**
 * Attach or replace a song's score (the old one is kept as a version).
 * @param {number|string} id
 * @param {File} file
 * @returns {Promise<Song>}
 */
export function replaceScore(id, file) {
  return sendFile("PUT", `/api/songs/${id}/score`, file);
}

/**
 * Address that downloads the score. Open it (location.href) to save the file.
 * @param {number|string} id
 * @param {"musicxml"|"mxl"} format
 * @returns {string}
 */
export function exportUrl(id, format = "musicxml") {
  return `/api/songs/${id}/export?format=${format}`;
}

/** Remember that this song was just opened (Library "Last opened", Continue). */
export function markOpened(id) {
  return request(`/api/songs/${id}/opened`, { method: "POST" });
}

/**
 * @typedef {object} Tag
 * @property {number} id
 * @property {string} name
 * @property {string|null} description
 * @property {number} sort_order
 * @property {number} song_count      active songs with this tag
 * @property {number} archived_count  archived songs with this tag
 */

/** @returns {Promise<Tag[]>} in display order */
export function listTags() {
  return request("/api/tags");
}

/** @param {{name: string, description?: string}} tag  @returns {Promise<Tag>} */
export function createTag(tag) {
  return sendJson("POST", "/api/tags", tag);
}

/** @param {number} id  @param {{name?: string, description?: string}} changes */
export function updateTag(id, changes) {
  return sendJson("PATCH", `/api/tags/${id}`, changes);
}

/** @param {number} id */
export function deleteTag(id) {
  return request(`/api/tags/${id}`, { method: "DELETE" });
}

/** @param {number[]} ids  every tag id in the new order  @returns {Promise<Tag[]>} */
export function reorderTags(ids) {
  return sendJson("PUT", "/api/tags/order", { ids });
}

/**
 * @typedef {object} LessonNote
 * @property {number} id
 * @property {string} date    lesson day "YYYY-MM-DD"
 * @property {string|null} author  e.g. "Teacher", "Me"
 * @property {string} text
 */

/** @returns {Promise<LessonNote[]>} newest lesson first */
export function listLessonNotes(songId) {
  return request(`/api/songs/${songId}/lesson-notes`);
}

/** @param {{date?: string, author?: string, text: string}} note */
export function addLessonNote(songId, note) {
  return sendJson("POST", `/api/songs/${songId}/lesson-notes`, note);
}

/** @param {number} id  @param {{date?: string, author?: string, text?: string}} changes */
export function updateLessonNote(id, changes) {
  return sendJson("PATCH", `/api/lesson-notes/${id}`, changes);
}

/** @param {number} id */
export function deleteLessonNote(id) {
  return request(`/api/lesson-notes/${id}`, { method: "DELETE" });
}
