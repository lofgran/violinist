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
 * @property {boolean} needs_check           PDF/photo import with measures still to check
 * @property {string|null} my_part_id        MusicXML part id you play (null = first part)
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

/* =====================================================================
 * PDF / photo import (Phase 2a). Server side: backend/api/imports.py,
 * backend/omr/jobs.py (homr reads the pages in a worker process).
 * ===================================================================== */

/**
 * One line (system) of music found on a page.
 * @typedef {object} ScanLine
 * @property {number} page             1-based page number
 * @property {number} index            0-based line number on the page, top to bottom
 * @property {number|null} first_measure  measure numbers in the joined score
 * @property {number|null} last_measure   (null when the line is left out)
 * @property {number[]|null} box       [left, top, right, bottom], fractions of the page picture
 * @property {boolean} included        false = unticked (e.g. the next piece on the page)
 * @property {string[]} source_keys    stable measure ids, e.g. "p10m3"
 */

/**
 * A measure whose beats don't add up (backend/music/beat_check.py).
 * @typedef {object} BeatFlag
 * @property {number} measure          1-based measure number
 * @property {string} part_name
 * @property {number} found_beats      e.g. 2
 * @property {number} expected_beats   e.g. 4
 * @property {"short"|"long"|"pickup"|"pickup_end"} kind
 * @property {string} key              stable id, e.g. "p10m3" (for Mark OK)
 * @property {boolean} ok              you marked it OK
 */

/**
 * @returns {Promise<{models_ready: boolean, download_mb: number}>}
 *   models_ready false = the first import downloads ~download_mb MB
 */
export function getReaderStatus() {
  return request("/api/imports/reader");
}

/** @returns {Promise<object[]>} unfinished imports, newest first */
export function listImports() {
  return request("/api/imports");
}

/**
 * Upload a PDF or photos, reporting upload progress.
 *
 * Uses XMLHttpRequest instead of fetch() because only XHR tells us how
 * many bytes have been sent (for the upload progress bar).
 *
 * @param {File[]} files  one PDF, or photos (one per page)
 * @param {(fraction: number) => void} [onprogress]  0..1 while sending
 * @returns {Promise<object>} the new import (state "choosing")
 */
export function uploadScan(files, onprogress) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const file of files) form.append("files", file);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/imports");
    xhr.setRequestHeader("Accept", "application/json");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onprogress?.(event.loaded / event.total);
    };
    xhr.onload = () => {
      let body = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* not JSON */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body);
      else
        reject(
          new ApiError(errorText(body?.detail ?? xhr.statusText), xhr.status),
        );
    };
    xhr.onerror = () => reject(new TypeError("Can’t reach the server."));
    xhr.send(form);
  });
}

/**
 * An import's state, live progress and (when read) lines + measures to check.
 * @param {string} id
 */
export function getImport(id) {
  return request(`/api/imports/${id}`);
}

/** Address of a page's small picture (page picker). */
export function importThumbUrl(id, page) {
  return `/api/imports/${id}/thumbs/${page}`;
}

/** Address of a page's full picture, once read (Check step). */
export function importPageUrl(id, page) {
  return `/api/imports/${id}/pages/${page}`;
}

/** Read these pages (1-based, in reading order). @param {string} id @param {number[]} pages */
export function startImport(id, pages) {
  return sendJson("POST", `/api/imports/${id}/start`, { pages });
}

/** Stop reading. @param {string} id */
export function stopImport(id) {
  return request(`/api/imports/${id}/stop`, { method: "POST" });
}

/**
 * Untick lines / mark measures OK / choose where new songs start.
 * @param {string} id
 * @param {{excluded_lines?: number[][], ok_keys?: string[], wrong_keys?: string[], breaks?: string[]}} changes
 *   breaks: source keys of measures that start a new song ([] = one song)
 */
export function updateImport(id, changes) {
  return sendJson("PATCH", `/api/imports/${id}`, changes);
}

/** @param {string} id  @returns {Promise<string>} MusicXML of the kept lines */
export function getImportScore(id) {
  return request(`/api/imports/${id}/score`, {
    headers: { Accept: "application/vnd.recordare.musicxml+xml" },
  });
}

/**
 * Create the song(s), one per piece. The import is gone afterwards.
 * @param {string} id
 * @param {object} details  title, composer, source_note, tag_ids, my_part_id,
 *   piece_titles (titles of songs 2, 3, …)
 * @returns {Promise<{songs: Song[]}>}
 */
export function saveImport(id, details) {
  return sendJson("POST", `/api/imports/${id}/save`, details);
}

/** Discard an import and its files. @param {string} id */
export function deleteImport(id) {
  return request(`/api/imports/${id}`, { method: "DELETE" });
}

/**
 * Measures to check + lines on the scan of an imported song.
 * @param {number|string} songId
 * @returns {Promise<{source_file: string, pages: number[], lines: ScanLine[], flags: BeatFlag[]}>}
 */
export function getSongCheck(songId) {
  return request(`/api/songs/${songId}/check`);
}

/**
 * Mark measures on a saved song: ✓ looks right (okKeys) or ✗ wrong
 * (wrongKeys, still "Needs check" until fixed). Keys left out = open.
 * @param {number} songId
 * @param {string[]} okKeys
 * @param {string[]} [wrongKeys]
 */
export function updateSongCheck(songId, okKeys, wrongKeys = []) {
  return sendJson("PATCH", `/api/songs/${songId}/check`, {
    ok_keys: okKeys,
    wrong_keys: wrongKeys,
  });
}

/**
 * New ✓ / ✗ key lists after marking some flags (shared by the Import and
 * Check scan screens).
 * @param {string[]} okKeys     keys marked ✓ so far
 * @param {string[]} wrongKeys  keys marked ✗ so far
 * @param {{key: string}[]} flags the flags just marked
 * @param {"ok"|"wrong"|"open"} state
 * @returns {{ok: string[], wrong: string[]}}
 */
export function markKeys(okKeys, wrongKeys, flags, state) {
  const ok = new Set(okKeys);
  const wrong = new Set(wrongKeys);
  for (const flag of flags) {
    ok.delete(flag.key);
    wrong.delete(flag.key);
    if (state === "ok") ok.add(flag.key);
    if (state === "wrong") wrong.add(flag.key);
  }
  return { ok: [...ok], wrong: [...wrong] };
}

/** Address of an imported song's page picture. */
export function songScanUrl(songId, page) {
  return `/api/songs/${songId}/scan/${page}`;
}

/**
 * Create a song with an empty violin score.
 * @param {{title: string, composer?: string, key_fifths: number, key_mode: string,
 *   beats: number, beat_type: number, measures: number, tempo_bpm: number,
 *   tag_ids: number[]}} settings
 * @returns {Promise<Song>}
 */
export function createBlankSong(settings) {
  return sendJson("POST", "/api/songs/blank", settings);
}

/**
 * Where a song probably splits into two pieces (final bar lines mid-score).
 * @param {number|string} songId
 * @returns {Promise<{measures: number, suggested: {start_measure: number, reason: string}[]}>}
 */
export function getSplitSuggestions(songId) {
  return request(`/api/songs/${songId}/split`);
}

/**
 * Split a song in two: measures from startMeasure on become a new song.
 * The old score is kept as a version.
 * @param {number|string} songId
 * @param {number} startMeasure  first measure of the new song (2 or more)
 * @param {string} newTitle
 * @returns {Promise<{first: Song, second: Song}>}
 */
export function splitSong(songId, startMeasure, newTitle) {
  return sendJson("POST", `/api/songs/${songId}/split`, {
    start_measure: startMeasure,
    new_title: newTitle,
  });
}
