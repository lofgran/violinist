<!--
  PagePicker.svelte — choose which pages of a PDF to read.

  A method book can have 300 pages and one piece sits on one or two of
  them, so you pick the pages first: click a page, Shift-click another to
  take every page between, or type "9-10" in the box. Reading takes about
  20–30 s per page, so the button says roughly how long it will take.

  Small page pictures load as you scroll (the server makes each one the
  first time it is asked for).

  Props:
    job        object     the import (id, page_count, filename, pages)
    seconds    number     estimated seconds per page (for "about N min")
    busy       boolean    disable the button while starting
    onstart    function   (pages: number[]) => void
  State:
    selected   number[]   chosen pages, in page order
    typed      string     the "Pages" text box
    lastClick  number     page clicked last (for Shift-click ranges)
-->
<script>
  import { untrack } from "svelte";
  import { importThumbUrl } from "../api.js";

  /** @type {{job: any, seconds?: number, busy?: boolean, onstart: (pages: number[]) => void}} */
  let { job, seconds = 25, busy = false, onstart } = $props();

  // Start with the pages chosen last time, or page 1 of a 1-page file.
  // (untrack: only the job at the moment the picker opens counts.)
  const initial = untrack(() =>
    job.pages?.length ? [...job.pages] : job.page_count === 1 ? [1] : [],
  );
  let selected = $state(initial);
  let typed = $state(rangeText(initial));
  let lastClick = $state(null);

  let pageNumbers = $derived(
    Array.from({ length: job.page_count }, (_, i) => i + 1),
  );

  let estimate = $derived.by(() => {
    const total = selected.length * seconds;
    if (!total) return "";
    return total < 90
      ? `about ${Math.max(10, Math.round(total / 10) * 10)} s`
      : `about ${Math.round(total / 60)} min`;
  });

  /**
   * Click a page: toggle it. Shift-click: add every page from the last click.
   * @param {number} page
   * @param {MouseEvent} event
   */
  function clickPage(page, event) {
    if (event.shiftKey && lastClick != null) {
      const [a, b] = [Math.min(lastClick, page), Math.max(lastClick, page)];
      const range = pageNumbers.filter((n) => n >= a && n <= b);
      setSelected([...new Set([...selected, ...range])]);
    } else if (selected.includes(page)) {
      setSelected(selected.filter((n) => n !== page));
    } else {
      setSelected([...selected, page]);
    }
    lastClick = page;
  }

  /** Keep pages sorted and update the text box. @param {number[]} pages */
  function setSelected(pages) {
    selected = pages.sort((a, b) => a - b);
    typed = rangeText(selected);
  }

  /** The text box changed: "9-10, 12" -> [9, 10, 12] (bad parts ignored). */
  function readTyped() {
    const pages = new Set();
    for (const part of typed.split(",")) {
      const [from, to] = part.split(/[-–]/).map((s) => parseInt(s, 10));
      if (!from) continue;
      for (let n = from; n <= (to || from); n += 1) {
        if (n >= 1 && n <= job.page_count) pages.add(n);
      }
    }
    selected = [...pages].sort((a, b) => a - b);
    // Scroll the first chosen page into view (handy in a 300-page book).
    if (selected.length) {
      document
        .getElementById(`page-${selected[0]}`)
        ?.scrollIntoView({ block: "nearest" });
    }
  }

  /** [9, 10, 12] -> "9–10, 12". @param {number[]} pages */
  function rangeText(pages) {
    const parts = [];
    let start = null;
    pages.forEach((n, i) => {
      if (start == null) start = n;
      if (pages[i + 1] !== n + 1) {
        parts.push(start === n ? `${n}` : `${start}–${n}`);
        start = null;
      }
    });
    return parts.join(", ");
  }
</script>

<section class="card picker" aria-labelledby="pick-title">
  <div class="head">
    <div>
      <h2 id="pick-title">Choose the pages of one piece</h2>
      <p class="muted">
        {job.filename} · {job.page_count} page{job.page_count === 1 ? "" : "s"}.
        Click a page, Shift-click to take a range. Another piece on the same
        page can be left out in the next step.
      </p>
    </div>
    <label class="field typed">
      Pages
      <input
        class="input"
        placeholder="e.g. 9-10"
        bind:value={typed}
        onchange={readTyped}
        onkeydown={(e) => e.key === "Enter" && readTyped()}
      />
    </label>
  </div>

  <div class="grid" role="group" aria-label="Pages">
    {#each pageNumbers as page (page)}
      {@const on = selected.includes(page)}
      <button
        id={`page-${page}`}
        class="page"
        class:on
        aria-pressed={on}
        aria-label={`Page ${page}`}
        onclick={(event) => clickPage(page, event)}
      >
        <img
          src={importThumbUrl(job.id, page)}
          alt=""
          loading="lazy"
          width="120"
          height="170"
        />
        <span class="number">{on ? "✓ " : ""}{page}</span>
      </button>
    {/each}
  </div>

  <div class="foot">
    <span class="muted">
      {#if selected.length}
        {selected.length} page{selected.length === 1 ? "" : "s"} chosen · {estimate}
      {:else}
        No pages chosen yet.
      {/if}
    </span>
    <button
      class="btn dark"
      disabled={!selected.length || busy}
      onclick={() => onstart(selected)}
    >
      {busy
        ? "Starting…"
        : `Read ${selected.length || ""} page${selected.length === 1 ? "" : "s"}`}
    </button>
  </div>
</section>

<style>
  .picker {
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .head {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 16px;
    flex-wrap: wrap;
  }
  h2 {
    margin: 0 0 4px;
    font-size: 16px;
  }
  .head p {
    margin: 0;
    font-size: 13px;
    max-width: 640px;
  }
  .typed {
    width: 180px;
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(128px, 1fr));
    gap: 12px;
    max-height: 56vh;
    overflow-y: auto;
    padding: 4px;
  }
  .page {
    padding: 4px 4px 6px;
    border: 2px solid transparent;
    border-radius: 10px;
    background: var(--surface-alt);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 4px;
    cursor: pointer;
  }
  .page:hover {
    border-color: var(--input-border);
  }
  /* Chosen: teal border + check mark in the number (not color alone). */
  .page.on {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .page img {
    width: 100%;
    height: auto;
    aspect-ratio: 120 / 170;
    object-fit: contain;
    background: var(--surface);
    border-radius: 4px;
    box-shadow: 0 1px 3px rgba(27, 26, 24, 0.15);
  }
  .number {
    font-size: 13px;
    font-weight: 600;
  }
  .page.on .number {
    color: var(--accent);
  }
  .foot {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 14px;
  }
</style>
