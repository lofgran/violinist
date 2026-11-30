/**
 * files.js — picking MusicXML files (Finder dialog or drag-and-drop).
 *
 * Used by the "+ Add Music" menu, the Library drop zone and the Song
 * screen's "Attach / Replace score".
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
