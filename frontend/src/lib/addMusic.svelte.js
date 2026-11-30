/**
 * addMusic.svelte.js — which "Add Music" dialog is open, shared app-wide.
 *
 * The "+ Add Music" menu lives in the top bar (every screen), the Library
 * has a drop zone, and the empty Library has big buttons. They all open
 * the same dialogs, which App.svelte shows through <AddMusicDialogs>.
 * This tiny shared state connects them without passing props around.
 *
 * The ".svelte.js" ending lets plain JS use Svelte runes ($state), so any
 * component reading `addMusic.dialog` updates when it changes.
 */

import { chooseMusicXmlFile } from "./files.js";

/**
 * @type {{dialog: null | "import" | "entry", file: File | null}}
 *   dialog  which dialog is open (null = none)
 *   file    the MusicXML file being imported (import dialog only)
 */
export const addMusic = $state({ dialog: null, file: null });

/**
 * Open the import dialog for a file (from Finder or a drop).
 * @param {File} file
 */
export function startImport(file) {
  addMusic.file = file;
  addMusic.dialog = "import";
}

/** Ask Finder for a MusicXML file, then open the import dialog. */
export async function pickAndImport() {
  const file = await chooseMusicXmlFile();
  if (file) startImport(file);
}

/** Open the "Song entry" dialog (details now, music later). */
export function startEntry() {
  addMusic.file = null;
  addMusic.dialog = "entry";
}

/** Close whichever dialog is open. */
export function closeAddMusic() {
  addMusic.dialog = null;
  addMusic.file = null;
}
