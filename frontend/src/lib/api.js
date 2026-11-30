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
    headers: { Accept: "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!response.ok) {
    // FastAPI puts error text in {"detail": ...}; fall back to status text.
    let detail = response.statusText;
    try {
      detail = (await response.json()).detail ?? detail;
    } catch {
      /* body was not JSON; keep statusText */
    }
    throw new ApiError(String(detail), response.status);
  }
  return response.json();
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
