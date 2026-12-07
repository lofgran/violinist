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

import { chooseMusicXmlFile, chooseScanFiles } from "./files.js";
import { navigate } from "./router.svelte.js";

/**
 * @type {{dialog: null | "import" | "entry" | "blank", file: File | null, scanFiles: File[]}}
 *   dialog     which dialog is open (null = none)
 *   file       the MusicXML file being imported (import dialog only)
 *   scanFiles  a PDF or photos waiting to be uploaded by the Import screen
 *              (handed over here because files can't travel in the address)
 */
export const addMusic = $state({ dialog: null, file: null, scanFiles: [] });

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

/** Open the "Empty song" dialog (details now, music later). */
export function startEntry() {
  addMusic.file = null;
  addMusic.dialog = "entry";
}

/**
 * Import a PDF or photos: the Import screen uploads them (with a progress
 * bar), then shows the page picker.
 * @param {File[]} files  one PDF, or photos
 */
export function startScanImport(files) {
  if (!files.length) return;
  addMusic.scanFiles = files;
  navigate("/import");
}

/** Ask Finder for a PDF or photos, then go to the Import screen. */
export async function pickAndScan() {
  startScanImport(await chooseScanFiles());
}

/** Open the "Blank score" dialog (empty violin score for the Editor). */
export function startBlank() {
  addMusic.file = null;
  addMusic.dialog = "blank";
}

/** Close whichever dialog is open. */
export function closeAddMusic() {
  addMusic.dialog = null;
  addMusic.file = null;
}
