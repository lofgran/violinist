/**
 * files.js — picking music files (Finder dialog or drag-and-drop).
 *
 * Two kinds:
 *   MusicXML  (.musicxml .mxl .xml)  imported as is (Phase 1)
 *   Scans     (.pdf, or photos .jpg .jpeg .png)  read by homr (Phase 2a)
 *
 * Used by the "+ Add Music" menu, the Library drop zone, the Import
 * screen and the Song screen's "Attach / Replace score".
 */

/** File endings the server accepts as MusicXML (backend/music/musicxml_io.py). */
export const MUSICXML_ENDINGS = [".musicxml", ".mxl", ".xml"];

/** Value for <input type="file" accept=...> so Finder shows only these files. */
export const MUSICXML_ACCEPT = MUSICXML_ENDINGS.join(",");

/**
 * Does this file name look like MusicXML?
 * @param {string} name  e.g. "Gavotte.mxl"
 * @returns {boolean}
 */
export function isMusicXmlName(name) {
  const lower = name.toLowerCase();
  return MUSICXML_ENDINGS.some((ending) => lower.endsWith(ending));
}

/**
 * Open the Finder file dialog for one MusicXML file.
 *
 * Why a throw-away <input>: browsers only open the file dialog from an
 * <input type="file">, and only right after a click. Creating one on the
 * fly keeps that detail out of every screen.
 *
 * @returns {Promise<File|null>} the chosen file, or null if cancelled
 */
export function chooseMusicXmlFile() {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = MUSICXML_ACCEPT;
    input.addEventListener("change", () => resolve(input.files?.[0] ?? null));
    input.addEventListener("cancel", () => resolve(null));
    input.click();
  });
}

/** File endings read by the music reader: one PDF, or photos (one per page). */
export const SCAN_ENDINGS = [".pdf", ".jpg", ".jpeg", ".png"];

/**
 * Is this a PDF or photo the music reader can read?
 * @param {string} name  e.g. "Suzuki Book 1.pdf"
 * @returns {boolean}
 */
export function isScanName(name) {
  const lower = name.toLowerCase();
  return SCAN_ENDINGS.some((ending) => lower.endsWith(ending));
}

/**
 * Open the Finder file dialog for a PDF or photos (several photos allowed:
 * each photo is one page, in the order chosen).
 * @returns {Promise<File[]>} chosen files ([] if cancelled)
 */
export function chooseScanFiles() {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.multiple = true;
    input.accept = SCAN_ENDINGS.join(",");
    input.addEventListener("change", () => resolve([...(input.files ?? [])]));
    input.addEventListener("cancel", () => resolve([]));
    input.click();
  });
}
