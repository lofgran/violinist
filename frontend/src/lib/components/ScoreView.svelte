<!--
  ScoreView.svelte — draws a MusicXML score as sheet music (Verovio SVG).

  Renders every page, stacked, at the width of its box. When the window
  is resized it re-renders after a short pause, so lines re-break to fit.

  Props:
    xml        string     MusicXML text of the score
    onrender   function   optional ({pages: number}) => void after each render
  State:
    pages      string[]   SVG text, one per page
    status     string     "loading" (first load of Verovio) | "ready" | "failed"
    error      string     message if Verovio could not read the score
    width      number     current box width in CSS px (bound from the DOM)
-->
<script>
  import { renderScore } from "../score/render.js";

  /** @type {{xml: string, onrender?: (info: {pages: number}) => void}} */
  let { xml, onrender } = $props();

  let pages = $state([]);
  let status = $state("loading");
  let error = $state("");
  let width = $state(0);

  // Wait this long after the last resize before re-rendering, in ms.
  // Rendering a long score takes a moment, so don't do it on every pixel.
  const RESIZE_DELAY_MS = 250;

  // Plain variable (not $state) on purpose: reading it inside the effect
  // below must not make the effect re-run when it changes.
  let hasRendered = false;

  // Re-render when the score or the (settled) width changes.
  $effect(() => {
    const currentXml = xml;
    const currentWidth = width;
    if (!currentXml || currentWidth < 100) return;

    let cancelled = false;
    const timer = setTimeout(
      async () => {
        try {
          const svgs = await renderScore(currentXml, currentWidth);
          if (cancelled) return;
          pages = svgs;
          status = "ready";
          hasRendered = true;
          onrender?.({ pages: svgs.length });
        } catch (err) {
          if (cancelled) return;
          error = err.message;
          status = "failed";
        }
      },
      // First render right away; later ones (resizes) after a pause.
      hasRendered ? RESIZE_DELAY_MS : 0,
    );
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  });
</script>

<div class="score" bind:clientWidth={width}>
  {#if status === "loading"}
    <p class="muted" role="status">Loading the score viewer…</p>
  {:else if status === "failed"}
    <p class="notice warn" role="alert">
      Couldn’t draw this score: {error}
    </p>
  {/if}
  {#each pages as svg, i (i)}
    <!-- Verovio's SVG of the user's own score (local app, text is escaped by Verovio). -->
    <div
      class="page"
      aria-label={`Page ${i + 1} of ${pages.length}`}
      role="img"
    >
      {@html svg}
    </div>
  {/each}
</div>

<style>
  .score {
    width: 100%;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .page :global(svg) {
    width: 100%;
    height: auto;
    display: block;
  }
  .page + .page {
    border-top: 1px dashed var(--row-border);
    padding-top: 8px;
  }
</style>
