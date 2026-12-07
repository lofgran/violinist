<!--
  LineStrip.svelte — a stretch of music: the scan above, what was read below.

  Two uses (CheckView decides):
    • Problem spot  just the measures in question (no measures around
                    them), cropped from the scan and drawn by Verovio,
                    side by side in size. Default view of the Check step.
    • Whole line    every measure of a line, with "Use this line" and
                    "New song starts here" (Import only).

    ┌ p.10 · line 1 · m.2–4   [m.3 · Auto-fixed: undid a misread triplet  Mark OK]   [Page] ┐
    │ ● ORIGINAL SCAN  cropped to m.3 (grey frame), highlighted                     │
    │ ● APP’S READING  m.3 drawn from the music read (teal notes, teal frame)       │
    └───────────────────────────────────────────────────────────────────────────────┘

  Where each measure sits across the scan comes from homr's note positions
  (line.measure_x). Without them the whole line is shown.

  Highlight bands use the app's highlight color #F7D99B (orange-yellow),
  always with a text chip saying what is wrong (never color alone).

  Props:
    line        ScanLine     page, index, first/last measure, box, measure_x, included
    flags       BeatFlag[]   flags in the measures shown
    xml         string|null  the score (null while it reloads)
    pageUrl     string       address of the page picture
    first/last  number       measures to show (default: the whole line)
    current     boolean      the spot "Next ⏎" moved to (outlined)
    canExclude  boolean      show "Use this line"
    pieceStart  boolean|null null = no piece control; true/false = "New song starts here" state
    oninclude   function     (included: boolean) => void
    onpiece     function     (starts: boolean) => void
    onok        function     (flag, ok: boolean) => void (per-flag "Mark OK")
    markable    boolean      show per-flag "Mark OK" (false in the spot
                             slider: it has big ✓ / ✗ buttons instead)
    onpage      function     () => void, show the whole page
  State:
    svg         string       Verovio drawing ("" = not drawn yet)
    error       string       drawing failed
    visible     boolean      scrolled into view at least once
    natural     {w, h}       page picture size in px (for cropping)
    bands       object[]     highlight rectangles over flagged measures (read side)
-->
<script>
  import { musicContextAt, renderMeasures } from "../score/render.js";

  /** @type {{line: any, flags: any[], xml: string|null, pageUrl: string, first?: number, last?: number, current?: boolean, canExclude?: boolean, pieceStart?: boolean|null, oninclude?: (v: boolean) => void, onpiece?: (v: boolean) => void, onok?: (flag: any, ok: boolean) => void, markable?: boolean, onpage: () => void}} */
  let {
    line,
    flags,
    xml,
    pageUrl,
    first = undefined,
    last = undefined,
    current = false,
    canExclude = false,
    pieceStart = null,
    oninclude,
    onpiece,
    onok,
    markable = true,
    onpage,
  } = $props();

  // Verovio zoom for strips, in percent: a bit smaller than the Song
  // screen (40) so the drawn music is about as tall as the scanned line.
  const STRIP_SCALE = 32;

  // Flag kinds that only ask for a glance (already repaired, or usually
  // fine): teal instead of the yellow "doesn't add up" highlight.
  const SOFT = ["fixed", "tuplet", "pickup", "pickup_end"];

  let svg = $state("");
  let error = $state("");
  let visible = $state(false);
  let natural = $state(null);
  let bands = $state([]);
  // Tallest the scan crop may be, px (keep in step with .scan max-height):
  // a narrow crop (one measure) is limited in width instead of cut off.
  const SCAN_MAX_HEIGHT = 180;

  /** @type {HTMLElement} */ let strip;
  // $state: the music box appears only once drawn; the band effect must rerun then.
  /** @type {HTMLElement | null} */ let music = $state(null);

  // Measures shown (whole line unless a range was given).
  let from = $derived(first ?? line.first_measure);
  let to = $derived(last ?? line.last_measure);
  let isSpot = $derived(
    line.included && (from !== line.first_measure || to !== line.last_measure),
  );

  let label = $derived(
    !line.included ? "left out" : from === to ? `m.${from}` : `m.${from}–${to}`,
  );

  /** [left, right] of measure n across the page (fractions), or null. */
  function span(n) {
    const spans = line.measure_x;
    if (!spans || !line.included) return null;
    return spans[n - line.first_measure] ?? null;
  }

  // Part of the page to show: the line's box, narrowed to the measures shown.
  let area = $derived.by(() => {
    if (!line.box) return null;
    const [left, top, right, bottom] = line.box;
    const a = span(from);
    const b = span(to);
    // A little room either side (1% of the page) so bar lines show.
    return a && b
      ? [Math.max(left, a[0] - 0.01), top, Math.min(right, b[1] + 0.01), bottom]
      : [left, top, right, bottom];
  });

  // CSS for cropping the page picture to `area`.
  let crop = $derived.by(() => {
    if (!area || !natural) return null;
    const [left, top, right, bottom] = area;
    const width = right - left;
    const height = bottom - top;
    return {
      ratio: (width * natural.w) / (height * natural.h),
      imgWidth: `${100 / width}%`,
      imgLeft: `${(-left / width) * 100}%`,
      imgTop: `${(-top / height) * 100}%`,
    };
  });

  // Highlight bands on the scan side (from measure positions), in % of the crop.
  let scanBands = $derived.by(() => {
    if (!area) return [];
    const [left, , right] = area;
    return flags
      .map((flag) => {
        const s = span(flag.measure);
        if (!s) return null;
        return {
          flag,
          left: `${((s[0] - left) / (right - left)) * 100}%`,
          width: `${((s[1] - s[0]) / (right - left)) * 100}%`,
        };
      })
      .filter(Boolean);
  });

  // Draw only once the strip has been on screen (saves time on long pieces).
  $effect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          visible = true;
          observer.disconnect();
        }
      },
      { rootMargin: "400px" },
    );
    observer.observe(strip);
    return () => observer.disconnect();
  });

  // (Re)draw when visible and the score or measure range changes.
  $effect(() => {
    if (!visible || !xml || !line.included) {
      svg = "";
      return;
    }
    let cancelled = false;
    renderMeasures(xml, from, to, STRIP_SCALE)
      .then((drawing) => {
        if (!cancelled) {
          svg = drawing;
          error = "";
        }
      })
      .catch((err) => {
        if (!cancelled) error = err.message;
      });
    return () => (cancelled = true);
  });

  // Does the strip start where the line starts? Then the scan crop shows
  // the clef, key and time, and the reading draws them too. A spot that
  // starts mid-line shows neither: the key and time go in a small chip.
  let atLineStart = $derived(from === line.first_measure);
  let context = $derived(!atLineStart && xml ? musicContextAt(xml, from) : "");

  // Tidy the drawing so it lines up with the scan crop above it.
  $effect(() => {
    if (!svg || !music) return;
    queueMicrotask(() => tidyDrawing(music, !atLineStart));
  });

  // Place highlight bands over flagged measures once the drawing is in
  // the page, and again when the window (and so the drawing) resizes.
  $effect(() => {
    if (!svg || !music) return;
    const place = () => (bands = findBands());
    queueMicrotask(place);
    const observer = new ResizeObserver(place);
    observer.observe(music);
    return () => observer.disconnect();
  });

  /**
   * Where each flagged measure sits in the drawing.
   * Verovio draws every measure as <g class="measure">, in order, so the
   * n-th one is measure `from` + n.
   * @returns {{left: number, width: number, flag: any}[]} px from the music box
   */
  function findBands() {
    const box = music.getBoundingClientRect();
    const drawn = music.querySelectorAll("g.measure");
    return flags
      .map((flag) => {
        const g = drawn[flag.measure - from];
        if (!g) return null;
        const r = g.getBoundingClientRect();
        return { left: r.left - box.left, width: r.width, flag };
      })
      .filter(Boolean);
  }

  /**
   * Make the reading line up with the scan: left-aligned, and when the
   * crop starts mid-line, without Verovio's clef + key signature in front
   * (the scan has none there); the drawing is then cut to start just
   * before the first note.
   * @param {HTMLElement} box  element holding Verovio's <svg>
   * @param {boolean} dropStart remove the clef / key / time at the start
   */
  function tidyDrawing(box, dropStart) {
    const outer = box.querySelector("svg");
    if (!outer) return;
    outer.setAttribute("preserveAspectRatio", "xMinYMin meet"); // left edge
    const first = outer.querySelector("g.measure");
    if (dropStart && first) {
      for (const g of first.querySelectorAll(
        ":scope > g.staff > g.clef, :scope > g.staff > g.keySig, :scope > g.staff > g.meterSig",
      )) {
        g.remove();
      }
    }
    // Crop to the music: Verovio's page has margins and room above and
    // below, which would make a 1-measure spot tiny. Screen boxes are
    // turned into the drawing's units: with "xMinYMin meet" the drawing
    // starts at the top-left and is scaled by the smaller of the two fits.
    const vb = outer.viewBox.baseVal;
    const rect = outer.getBoundingClientRect();
    const system = outer.querySelector("g.system");
    if (!system || !vb.width || !rect.width || !rect.height) return;
    const scale = Math.min(rect.width / vb.width, rect.height / vb.height);
    const toX = (px) => vb.x + (px - rect.left) / scale;
    const toY = (py) => vb.y + (py - rect.top) / scale;
    const music = system.getBoundingClientRect();
    let left = toX(music.left);
    if (dropStart && first) {
      // Mid-line spot: start just before the first note, not at the
      // staff's left end (where the clef was).
      const note = first.querySelector("g.note, g.rest, g.mRest, g.chord");
      if (note) left = toX(note.getBoundingClientRect().left);
    }
    // Verovio's inner <svg> is sized "100%" of the outer viewBox; pin it to
    // the uncut size first, or cutting the viewBox would rescale it.
    const inner = outer.querySelector(":scope > svg");
    inner?.setAttribute("width", String(vb.width));
    inner?.setAttribute("height", String(vb.height));
    const pad = 4; // drawing units: a little air around the music
    const x = Math.max(vb.x, left - pad);
    const y = Math.max(vb.y, toY(music.top) - pad);
    const right = Math.min(vb.x + vb.width, toX(music.right) + pad);
    const bottom = Math.min(vb.y + vb.height, toY(music.bottom) + pad);
    outer.setAttribute("viewBox", `${x} ${y} ${right - x} ${bottom - y}`);
  }

  /**
   * Short text for a flag, e.g. "m.10 · 1⅔ of 2 beats" or
   * "m.3 · Auto-fixed: undid a misread triplet".
   * @param {any} flag
   */
  function flagText(flag) {
    if (flag.detail) return `m.${flag.measure} · ${flag.detail}`;
    const beats = `${fraction(flag.found_beats)} of ${fraction(flag.expected_beats)} beats`;
    if (flag.kind === "pickup") return `m.${flag.measure} · pickup? ${beats}`;
    if (flag.kind === "pickup_end")
      return `m.${flag.measure} · end of pickup? ${beats}`;
    return `m.${flag.measure} · ${beats}`;
  }

  /** 1.67 -> "1⅔", 2.5 -> "2½" (beats read better as fractions). */
  function fraction(value) {
    const whole = Math.floor(value + 0.001);
    const rest = value - whole;
    const glyphs = [
      [0.25, "¼"],
      [0.333, "⅓"],
      [0.5, "½"],
      [0.667, "⅔"],
      [0.75, "¾"],
    ];
    if (rest < 0.02) return String(whole);
    const match = glyphs.find(([v]) => Math.abs(rest - v) < 0.02);
    return match
      ? `${whole || ""}${match[1]}`
      : String(Math.round(value * 10) / 10);
  }
</script>

<article
  class="card strip"
  class:current
  class:spot={isSpot}
  class:excluded={!line.included}
  bind:this={strip}
  tabindex="-1"
  aria-label={`Page ${line.page}, line ${line.index + 1}, ${label}`}
>
  <header>
    <span class="where">
      <b>p.{line.page} · line {line.index + 1}</b>
      <span class="muted">· {label}</span>
      {#if context}
        <span class="context" title="Key and time here (not drawn mid-line)">
          {context}
        </span>
      {/if}
    </span>
    <span class="flags">
      {#each flags as flag (flag.key + flag.kind)}
        <span
          class="flag {flag.kind}"
          class:ok={flag.ok}
          class:wrong={flag.wrong}
        >
          {flag.ok ? "✓ " : flag.wrong ? "✗ " : ""}{flagText(flag)}
          {#if markable}<button
              class="link"
              aria-pressed={flag.ok}
              onclick={() => {
                onok?.(flag, !flag.ok);
                // Focus the strip, not the button: Enter then means "next
                // spot" instead of clicking this button again.
                strip.focus({ preventScroll: true });
              }}
            >
              {flag.ok ? "Undo" : "Mark OK"}
            </button>{/if}
        </span>
      {/each}
    </span>
    {#if pieceStart !== null && line.included && line.first_measure > 1}
      <label
        class="toggle"
        title="Save the music from this line on as a separate song"
      >
        <input
          type="checkbox"
          checked={pieceStart}
          onchange={(e) => onpiece?.(e.currentTarget.checked)}
        />
        New song starts here
      </label>
    {/if}
    {#if canExclude}
      <label class="toggle">
        <input
          type="checkbox"
          checked={line.included}
          onchange={(e) => oninclude?.(e.currentTarget.checked)}
        />
        Use this line
      </label>
    {/if}
    <button class="btn small" onclick={onpage}>Page</button>
  </header>

  <div class="pair">
    <!-- Scan (cropped from the page picture). -->
    <div class="half scan-half">
      <div class="label scan-label" aria-hidden="true">
        <span class="swatch"></span>Original scan
      </div>
      {#if area}
        <div
          class="scan"
          style:aspect-ratio={crop ? crop.ratio : "8 / 1"}
          style:max-width={crop ? `${SCAN_MAX_HEIGHT * crop.ratio}px` : null}
          role="img"
          aria-label={`Scan of page ${line.page}, line ${line.index + 1}, ${label}`}
        >
          <img
            src={pageUrl}
            alt=""
            style:width={crop?.imgWidth}
            style:left={crop?.imgLeft}
            style:top={crop?.imgTop}
            style:visibility={crop ? "visible" : "hidden"}
            onload={(e) =>
              (natural = {
                w: e.currentTarget.naturalWidth,
                h: e.currentTarget.naturalHeight,
              })}
          />
          <!-- A spot shows only flagged measures: no band needed there. -->
          {#each isSpot ? [] : scanBands as band (band.flag.key + band.flag.kind)}
            <div
              class="band"
              class:ok={band.flag.ok}
              class:soft={SOFT.includes(band.flag.kind)}
              style:left={band.left}
              style:width={band.width}
              aria-hidden="true"
            ></div>
          {/each}
        </div>
      {:else}
        <p class="muted note">
          Couldn’t find this line on the page picture. Use “Page” to see the
          whole page.
        </p>
      {/if}
    </div>

    <!-- The music read from it. -->
    {#if line.included}
      <div class="half read-half">
        <div class="label read-label" aria-hidden="true">
          <span class="swatch"></span>App’s reading
        </div>
        <div
          class="music"
          class:spot={isSpot}
          bind:this={music}
          style:max-width={isSpot && crop
            ? `${SCAN_MAX_HEIGHT * crop.ratio}px`
            : null}
        >
          {#if error}
            <p class="notice warn">Couldn’t draw these measures: {error}</p>
          {:else if !svg}
            <p class="muted note">Drawing…</p>
          {:else}
            {@html svg}
            {#each isSpot ? [] : bands as band (band.flag.key + band.flag.kind)}
              <div
                class="band"
                class:ok={band.flag.ok}
                class:soft={SOFT.includes(band.flag.kind)}
                style:left={`${band.left}px`}
                style:width={`${band.width}px`}
                aria-hidden="true"
              ></div>
            {/each}
          {/if}
        </div>
      </div>
    {/if}
  </div>
</article>

<style>
  .strip {
    padding: 10px 14px 12px;
    display: flex;
    flex-direction: column;
    gap: 6px;
    scroll-margin: 90px;
  }
  .strip.current {
    outline: 3px solid var(--accent);
    outline-offset: 1px;
  }
  .strip.excluded {
    background: var(--surface-alt);
  }
  .strip.excluded .scan {
    opacity: 0.4;
  }
  header {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .where {
    font-size: 13px;
    white-space: nowrap;
  }
  .flags {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
    margin-right: auto;
  }
  /* Measure to check: highlight color + text (never color alone). */
  .flag {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 3px 4px 3px 10px;
    border-radius: 14px;
    background: var(--highlight);
    font-size: 12px;
    font-weight: 600;
  }
  /* Auto-fixed / has a triplet: lighter, it's a "glance", not an error. */
  .flag.fixed,
  .flag.tuplet,
  .flag.pickup,
  .flag.pickup_end {
    background: var(--accent-soft);
    color: #084f4f;
  }
  .flag.ok {
    background: var(--hover);
    color: var(--muted);
  }
  .flag.wrong {
    background: var(--surface);
    outline: 1px solid var(--sharp);
    color: var(--sharp);
  }
  .link {
    border: none;
    background: var(--surface);
    border-radius: 10px;
    padding: 3px 8px;
    font: inherit;
    font-size: 12px;
    font-weight: 600;
    color: var(--accent);
    cursor: pointer;
  }
  .toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  .toggle input {
    width: 18px;
    height: 18px;
    accent-color: var(--accent);
  }
  /* Scan above reading, both from the same left edge and the same width,
     so a note in one sits over the same note in the other. */
  .pair {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .half {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .context {
    margin-left: 8px;
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid var(--border);
    font-size: 12px;
    color: var(--muted);
  }
  /* Scan vs reading: each half has its own colour, label chip and frame,
     so they can't be mixed up at a glance. Scan = paper (grey frame,
     black print); reading = teal frame, notes drawn in teal. */
  .label {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    align-self: flex-start;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .swatch {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: currentColor;
  }
  .scan-label {
    background: var(--hover);
    color: var(--ink);
  }
  .read-label {
    background: var(--accent-soft);
    color: var(--accent);
  }
  .scan-half .scan {
    outline: 1px solid var(--input-border);
  }
  .read-half .music {
    padding: 4px 6px;
    border-radius: 6px;
    outline: 1px solid var(--accent);
    background: color-mix(in srgb, var(--accent-soft) 35%, var(--surface));
  }
  /* Draw the read notes in teal: Verovio colours lines with currentColor
     and fills with fill="#000000" (attributes lose to any CSS rule). */
  .read-half .music :global(svg) {
    color: var(--accent);
    fill: currentColor;
  }
  .read-half .music :global([fill="#000000"]) {
    fill: currentColor;
  }
  .scan {
    position: relative;
    width: 100%;
    overflow: hidden;
    border-radius: 6px;
    background: var(--surface-alt);
    max-height: 180px; /* = SCAN_MAX_HEIGHT */
  }
  .scan img {
    position: absolute;
    max-width: none;
    height: auto;
  }
  .music {
    position: relative;
    min-height: 40px;
  }
  /* Verovio writes the part name ("Violin") before the first line; the
     strip already says which line this is. */
  .music :global(g.label) {
    display: none;
  }
  /* A spot's measures are named in the header; Verovio's small measure
     number (e.g. "3") at the left only looks like a triplet sign there. */
  .music.spot :global(g.mNum) {
    display: none;
  }
  .music :global(svg) {
    overflow: hidden; /* Verovio says "visible"; the left cut must hide */
    width: 100%;
    height: auto;
    display: block;
    max-height: 180px; /* = SCAN_MAX_HEIGHT */
  }
  /* Highlight band behind the notes (multiply keeps the notes black). */
  .band {
    position: absolute;
    top: 0;
    bottom: 0;
    background: var(--highlight);
    mix-blend-mode: multiply;
    border-radius: 4px;
    pointer-events: none;
  }
  .band.soft {
    background: var(--accent-soft);
  }
  .band.ok {
    background: var(--hover);
  }
  .note {
    margin: 0;
    font-size: 13px;
  }
</style>
