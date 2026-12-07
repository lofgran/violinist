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
    adjustPageWidth: false, // (renderMeasures turns this on)
    header: "auto", // title + composer above page 1 (renderMeasures hides it)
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

  toolkit.select({}); // forget a measure range left by renderMeasures
  if (!toolkit.loadData(xml)) {
    loadedXml = null;
    throw new Error("Verovio could not read this score.");
  }
  loadedXml = null; // loaded with page options; renderMeasures must reload

  const pageCount = toolkit.getPageCount();
  const pages = [];
  for (let page = 1; page <= pageCount; page += 1) {
    pages.push(toolkit.renderToSVG(page));
  }
  return pages;
}

/** The score text renderMeasures last loaded (reloading costs time). */
let loadedXml = null;

/**
 * Draw a few measures as ONE line of music (no line breaks).
 *
 * Used by the Check step to show each line read from the scan right
 * under the scan's own line. The score is loaded once; each call then
 * only selects a measure range and lays it out again.
 *
 * @param {string} xml       MusicXML text (measures numbered 1, 2, 3 …)
 * @param {number} first     first measure number to draw
 * @param {number} last      last measure number to draw
 * @param {number} [scale]   zoom percent
 * @returns {Promise<string>} SVG text (scales to its box: width 100%)
 */
export async function renderMeasures(xml, first, last, scale = DEFAULT_SCALE) {
  const toolkit = await getToolkit();
  if (loadedXml !== xml) {
    toolkit.setOptions({
      scale,
      breaks: "none", // everything selected on one line, like the scan
      adjustPageWidth: true, // page as wide as the music, no blank space
      adjustPageHeight: true,
      header: "none", // no title above each line
      footer: "none",
      svgViewBox: true,
      pageMarginLeft: 20,
      pageMarginRight: 20,
      pageMarginTop: 10,
      pageMarginBottom: 10,
    });
    if (!toolkit.loadData(xml)) {
      loadedXml = null;
      throw new Error("Verovio could not read this score.");
    }
    loadedXml = xml;
  }
  toolkit.select({ measureRange: `${first}-${last}` });
  toolkit.redoLayout();
  return toolkit.renderToSVG(1);
}

/**
 * Keep only some parts of a score (the "My part" view).
 *
 * Removes the other <part> elements and their <score-part> entries.
 * The file on the server is not changed.
 *
 * @param {string} xml       MusicXML text
 * @param {string[]} partIds parts to keep, e.g. ["P2"]
 * @returns {string} MusicXML text with only those parts (unchanged if none match)
 */
export function keepParts(xml, partIds) {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  const parts = [...doc.querySelectorAll("score-partwise > part")];
  if (!parts.some((p) => partIds.includes(p.getAttribute("id")))) return xml;
  for (const part of parts) {
    if (!partIds.includes(part.getAttribute("id"))) part.remove();
  }
  for (const entry of doc.querySelectorAll("part-list > score-part")) {
    if (!partIds.includes(entry.getAttribute("id"))) entry.remove();
  }
  return new XMLSerializer().serializeToString(doc);
}

/**
 * List a score's parts: [{id: "P1", name: "Violin"}], in score order.
 * @param {string} xml
 * @returns {{id: string, name: string}[]}
 */
export function listParts(xml) {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  return [...doc.querySelectorAll("part-list > score-part")].map((sp) => ({
    id: sp.getAttribute("id"),
    name: sp.querySelector("part-name")?.textContent?.trim() || "Part",
  }));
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

// Key names by number of sharps (+) or flats (−), for major and minor.
const MAJOR_KEYS = {
  "-7": "C♭",
  "-6": "G♭",
  "-5": "D♭",
  "-4": "A♭",
  "-3": "E♭",
  "-2": "B♭",
  "-1": "F",
  0: "C",
  1: "G",
  2: "D",
  3: "A",
  4: "E",
  5: "B",
  6: "F♯",
  7: "C♯",
};
const MINOR_KEYS = {
  "-7": "A♭",
  "-6": "E♭",
  "-5": "B♭",
  "-4": "F",
  "-3": "C",
  "-2": "G",
  "-1": "D",
  0: "A",
  1: "E",
  2: "B",
  3: "F♯",
  4: "C♯",
  5: "G♯",
  6: "D♯",
  7: "A♯",
};

/**
 * Key and time signature in force at a measure, as short text for a chip
 * (used where a scan crop starts mid-line, so no clef/key/time is drawn).
 *
 * Walks the first part's measures up to `measure` (by position, 1-based)
 * and keeps the last <key> and <time> seen.
 *
 * @param {string} xml      MusicXML text
 * @param {number} measure  measure position, 1-based
 * @returns {string} e.g. "A major · 4/4" ("" if neither is written)
 */
export function musicContextAt(xml, measure) {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  const measures = doc.querySelectorAll(
    "score-partwise > part:first-of-type > measure",
  );
  let key = "";
  let time = "";
  for (const [i, m] of [...measures].entries()) {
    if (i >= measure) break;
    const k = m.querySelector("attributes > key");
    if (k) {
      const fifths = k.querySelector("fifths")?.textContent?.trim() ?? "0";
      const minor = k.querySelector("mode")?.textContent?.trim() === "minor";
      const name = (minor ? MINOR_KEYS : MAJOR_KEYS)[fifths];
      key = name ? `${name} ${minor ? "minor" : "major"}` : "";
    }
    const t = m.querySelector("attributes > time");
    if (t) {
      const beats = t.querySelector("beats")?.textContent?.trim();
      const type = t.querySelector("beat-type")?.textContent?.trim();
      time = beats && type ? `${beats}/${type}` : "";
    }
  }
  return [key, time].filter(Boolean).join(" · ");
}
