/**
 * render.js — turn MusicXML into SVG pictures of the score with Verovio.
 *
 * Verovio is a music engraving library compiled to WebAssembly (it runs
 * C++ code in the browser). It reads MusicXML and draws each page as SVG.
 * Every note in that SVG has a stable id, which later phases use to place
 * marks, highlights and the red playhead (project.md §2).
 *
 * Why it loads lazily: the Verovio module is ~7 MB. Loading it only when a
 * score is first shown keeps the Library fast. After the first load the
 * same "toolkit" is reused for every score.
 *
 * Key dependency: verovio (npm, LGPL-3.0).
 */

/** @type {Promise<any> | null} the one shared Verovio toolkit, once loading has started */
let toolkitPromise = null;

/**
 * Get the shared Verovio toolkit, loading it the first time.
 * @returns {Promise<any>} a VerovioToolkit
 */
export function getToolkit() {
  if (!toolkitPromise) {
    toolkitPromise = (async () => {
      // import() here (not at the top) is what makes the 7 MB load lazy:
      // Vite splits it into its own file, fetched on first use.
      const [{ default: createVerovioModule }, { VerovioToolkit }] =
        await Promise.all([import("verovio/wasm"), import("verovio/esm")]);
      const module = await createVerovioModule();
      return new VerovioToolkit(module);
    })();
    // If loading fails, forget the failed attempt so the next call retries.
    toolkitPromise.catch(() => (toolkitPromise = null));
  }
  return toolkitPromise;
}

/**
 * Zoom: Verovio "scale" in percent. 40 = notes about the size of a
 * printed part on a laptop screen; bigger = larger notes, fewer per line.
 */
export const DEFAULT_SCALE = 40;

/**
 * Render a whole score to SVG, one string per page.
 *
 * Lines are broken to fit `widthPx`, so call again when the space changes.
 *
 * @param {string} xml       MusicXML text
 * @param {number} widthPx   width available on screen, in CSS pixels
 * @param {number} [scale]   zoom percent (DEFAULT_SCALE)
 * @returns {Promise<string[]>} SVG text per page (each fills its box: width 100%)
 * @throws {Error} if Verovio can't read the file
 */
export async function renderScore(xml, widthPx, scale = DEFAULT_SCALE) {
  const toolkit = await getToolkit();

  toolkit.setOptions({
    // Verovio measures pages in its own units: CSS px × 100 / scale.
    pageWidth: Math.max(600, Math.round((widthPx * 100) / scale)),
    scale,
    adjustPageHeight: true, // page as tall as its music, no blank space
    breaks: "auto", // our own line breaks, to fit the screen
    footer: "none", // no "page 1" footer
    svgViewBox: true, // SVG scales with its box (CSS width: 100%)
    pageMarginLeft: 50,
    pageMarginRight: 50,
    pageMarginTop: 50,
    pageMarginBottom: 50,
  });

  if (!toolkit.loadData(xml)) {
    throw new Error("Verovio could not read this score.");
  }

  const pageCount = toolkit.getPageCount();
  const pages = [];
  for (let page = 1; page <= pageCount; page += 1) {
    pages.push(toolkit.renderToSVG(page));
  }
  return pages;
}

/**
 * Count the measures in a MusicXML score (first part only; every part
 * has the same number). Uses the browser's own XML reader.
 * @param {string} xml  MusicXML text
 * @returns {number}
 */
export function countMeasures(xml) {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  const firstPart = doc.querySelector("part");
  return firstPart ? firstPart.querySelectorAll(":scope > measure").length : 0;
}
