<!--
  CheckView.svelte — compare the music read from a scan with the scan.

  Used by the Import screen ("Check" step, one song at a time) and by
  "Check scan" on a saved song. Mockup: Import ("Check + fix").

  Two views (switch at the top):
    Spots (default)  a slider, one problem spot at a time: just the
                     measures in question (next-door ones together),
                     ● Original scan above ● App's reading. Two big
                     buttons: ✓ Looks right / ✗ Wrong. After either, a
                     short flash, then it slides to the next spot still
                     open. Dots along the top show every spot (✓ / ✗ /
                     open) and jump to it. When none are open, a "Done"
                     card offers the next step (ondone).
    All lines        every line, scan above read; here you can untick a
                     line or say "New song starts here".

    ┌ 3 to check · 1 ✓ · 1 ✗                    [Spots (5) | All lines (7)] ┐
    │ ‹  Spot 2 of 5   (✓ m.3) (● m.7) (○ m.9) (✗ m.12) (○ m.15)        ›  │
    │ ● ORIGINAL SCAN  [crop]                                                │
    │ ● APP'S READING  [drawing]                                             │
    │            [✗ Wrong  X]   [✓ Looks right  ⏎]                          │
    └────────────────────────────────────────────────────────────────────────┘

  ✗ Wrong marks the measures "to fix": the song keeps "Needs check", and
  the Editor (Phase 2b) will open right here to fix them.

  Keyboard (spots view, not while typing): Enter = ✓ Looks right,
  X = ✗ Wrong, ← / → = previous / next spot.

  Props:
    lines        ScanLine[]   every line found (kept and left out)
    flags        BeatFlag[]   measures to check (in kept lines)
    xml          string|null  the score (kept lines); null while reloading
    pageUrl      function     (page: number) => picture address
    canExclude   boolean      lines can be unticked (Import) or not (saved song)
    pieceStarts  number[]|null  measures where a new song starts (Import), null = no piece controls
    ontoggle     function     (line, included: boolean) => void
    onpiece      function     (line, starts: boolean) => void
    onmark       function     (flags, state: "ok"|"wrong"|"open") => void
    ondone       function|null  () => void, the "Done" card's button
    doneLabel    string       its text, e.g. "Next: song details ›"
    aside        snippet      optional right-hand panel
  State:
    view         string       "spots" | "lines"
    at           number       index of the spot shown
    dir          number       +1 / -1: which way the slide comes in
    flash        string       "" | "ok" | "wrong": the brief confirm flash
    wholePage    number|null  page shown in the "Page" dialog
-->
<script>
  import { untrack } from "svelte";
  import { fly } from "svelte/transition";
  import Dialog from "./Dialog.svelte";
  import LineStrip from "./LineStrip.svelte";

  /** @type {{lines: any[], flags: any[], xml: string|null, pageUrl: (page: number) => string, canExclude?: boolean, pieceStarts?: number[]|null, ontoggle?: (line: any, included: boolean) => void, onpiece?: (line: any, starts: boolean) => void, onmark: (flags: any[], state: string) => void, ondone?: (() => void)|null, doneLabel?: string, aside?: any}} */
  let {
    lines,
    flags,
    xml,
    pageUrl,
    canExclude = true,
    pieceStarts = null,
    ontoggle,
    onpiece,
    onmark,
    ondone = null,
    doneLabel = "Done",
    aside,
  } = $props();

  // How long the ✓ / ✗ flash shows before sliding on, in ms.
  const FLASH_MS = 450;

  // Start on problem spots when there are any (untrack: only at first show).
  let view = $state(untrack(() => (flags.length ? "spots" : "lines")));
  let at = $state(0);
  let dir = $state(1);
  let flash = $state("");
  let wholePage = $state(null);

  const lineKey = (line) => `${line.page}:${line.index}`;

  /** Flags that fall in measures a..b. */
  const flagsBetween = (a, b) =>
    flags.filter((f) => f.measure >= a && f.measure <= b);

  /** Flags in a (kept) line. */
  const flagsIn = (line) =>
    line.included ? flagsBetween(line.first_measure, line.last_measure) : [];

  /**
   * Problem spots: per line, flagged measures that are next to each other
   * become one spot, showing just those measures (no context around them:
   * the "Page" button shows the whole page when more is needed).
   * @returns {{key: string, line: any, first: number, last: number, flags: any[]}[]}
   */
  let spots = $derived.by(() => {
    const result = [];
    for (const line of lines) {
      const measures = [...new Set(flagsIn(line).map((f) => f.measure))].sort(
        (a, b) => a - b,
      );
      let group = [];
      const close = () => {
        if (!group.length) return;
        const first = group[0];
        const last = group.at(-1);
        result.push({
          key: `${lineKey(line)}:${first}`,
          line,
          first,
          last,
          flags: flagsBetween(first, last),
        });
        group = [];
      };
      for (const m of measures) {
        if (group.length && m - group.at(-1) > 1) close();
        group.push(m);
      }
      close();
    }
    return result;
  });

  /** "ok" (all ✓), "wrong" (any ✗) or "open" for a spot. */
  const stateOf = (spot) =>
    spot.flags.some((f) => f.wrong)
      ? "wrong"
      : spot.flags.every((f) => f.ok)
        ? "ok"
        : "open";

  let spot = $derived(spots[Math.min(at, spots.length - 1)] ?? null);
  let verdict = $derived(spot ? stateOf(spot) : "open");
  let counts = $derived({
    open: spots.filter((s) => stateOf(s) === "open").length,
    ok: spots.filter((s) => stateOf(s) === "ok").length,
    wrong: spots.filter((s) => stateOf(s) === "wrong").length,
  });

  /** Show spot `index` (sliding in from the right or left). */
  function show(index) {
    if (index < 0 || index >= spots.length || index === at) return;
    dir = index > at ? 1 : -1;
    at = index;
  }

  /**
   * ✓ / ✗ for the spot shown: tell the parent, flash, then slide to the
   * next spot still open (after this one, wrapping round). Pressing the
   * same button again un-marks it.
   * @param {"ok"|"wrong"} verdict
   */
  function mark(verdict) {
    if (!spot || flash) return;
    const undo = stateOf(spot) === verdict;
    onmark(spot.flags, undo ? "open" : verdict);
    if (undo) return;
    flash = verdict;
    const from = at;
    setTimeout(() => {
      flash = "";
      // The parent updated `flags`, so `spots` holds the new states.
      for (let step = 1; step < spots.length; step++) {
        const next = (from + step) % spots.length;
        if (stateOf(spots[next]) === "open") return show(next);
      }
    }, FLASH_MS);
  }

  /** Spots view keys: Enter ✓, X ✗, ←/→ move (not while typing). */
  function onKeydown(event) {
    if (view !== "spots" || !spot || event.metaKey || event.ctrlKey) return;
    const tag = event.target?.tagName;
    if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) return;
    if (event.key === "Enter" && tag !== "BUTTON" && tag !== "A") {
      event.preventDefault();
      mark("ok");
    } else if (event.key === "x" || event.key === "X") {
      mark("wrong");
    } else if (event.key === "ArrowRight") {
      show(at + 1);
    } else if (event.key === "ArrowLeft") {
      show(at - 1);
    }
  }

  // Line boxes on the page shown in the dialog, as % for CSS.
  let pageBoxes = $derived(
    wholePage == null
      ? []
      : lines
          .filter((line) => line.page === wholePage && line.box)
          .map((line) => ({
            line,
            style: `left:${line.box[0] * 100}%;top:${line.box[1] * 100}%;width:${(line.box[2] - line.box[0]) * 100}%;height:${(line.box[3] - line.box[1]) * 100}%`,
          })),
  );
</script>

<svelte:window onkeydown={onKeydown} />

<div class="check" class:solo={!aside}>
  <div class="main">
    <div class="card bar">
      <span class="summary">
        {#if spots.length}
          <b>{counts.open} to check</b>
          {#if counts.ok}<span class="tally ok"> · ✓ {counts.ok}</span>{/if}
          {#if counts.wrong}<span class="tally wrong">
              · ✗ {counts.wrong}
            </span>{/if}
        {:else}
          <b>Every measure adds up.</b>
          <span class="muted">
            “All lines” shows everything that was read.
          </span>
        {/if}
      </span>
      <div class="seg" role="group" aria-label="What to show">
        <button
          aria-pressed={view === "spots"}
          onclick={() => (view = "spots")}
        >
          Spots ({spots.length})
        </button>
        <button
          aria-pressed={view === "lines"}
          onclick={() => (view = "lines")}
        >
          All lines ({lines.length})
        </button>
      </div>
    </div>

    {#if view === "spots"}
      {#if spot}
        <section class="card slider" aria-label="Problem spots">
          <div class="slider-top">
            <button
              class="nav"
              onclick={() => show(at - 1)}
              disabled={at === 0}
              aria-label="Previous spot (←)"
            >
              ‹
            </button>
            <span class="count">Spot {at + 1} of {spots.length}</span>
            <div class="dots" role="group" aria-label="All spots">
              {#each spots as s, i (s.key)}
                {@const state = stateOf(s)}
                <button
                  class="dot {state}"
                  class:on={i === at}
                  onclick={() => show(i)}
                  aria-current={i === at ? "true" : undefined}
                  aria-label={`Spot ${i + 1}, m.${s.first}${state === "ok" ? ", looks right" : state === "wrong" ? ", wrong" : ""}`}
                >
                  {state === "ok" ? "✓" : state === "wrong" ? "✗" : "○"} m.{s.first}{s.last >
                  s.first
                    ? `–${s.last}`
                    : ""}
                </button>
              {/each}
            </div>
            <button
              class="nav"
              onclick={() => show(at + 1)}
              disabled={at >= spots.length - 1}
              aria-label="Next spot (→)"
            >
              ›
            </button>
          </div>

          <div class="stage">
            {#key spot.key}
              <div in:fly={{ x: 80 * dir, duration: 220 }}>
                <LineStrip
                  line={spot.line}
                  flags={spot.flags}
                  first={spot.first}
                  last={spot.last}
                  {xml}
                  pageUrl={pageUrl(spot.line.page)}
                  markable={false}
                  onpage={() => (wholePage = spot.line.page)}
                />
              </div>
            {/key}
            {#if flash}
              <div class="flash {flash}" aria-hidden="true">
                {flash === "ok" ? "✓ Looks right" : "✗ Marked to fix"}
              </div>
            {/if}
          </div>

          <div
            class="verdict"
            role="group"
            aria-label="Does the reading match the scan?"
          >
            <span class="status {verdict}" role="status">
              {#if verdict === "ok"}
                ✓ Marked: looks right
              {:else if verdict === "wrong"}
                ✗ Marked wrong: fix it in the Editor (Phase 2b)
              {:else}
                Does the app’s reading match the scan?
              {/if}
            </span>
            <button
              class="big wrong"
              aria-pressed={verdict === "wrong"}
              onclick={() => mark("wrong")}
            >
              ✗ Wrong <kbd>X</kbd>
            </button>
            <button
              class="big ok"
              aria-pressed={verdict === "ok"}
              onclick={() => mark("ok")}
            >
              ✓ Looks right <kbd>⏎</kbd>
            </button>
          </div>
        </section>
      {/if}

      {#if !counts.open}
        <section class="card done" role="status">
          <b>
            {spots.length
              ? `All ${spots.length} spot${spots.length === 1 ? "" : "s"} checked`
              : "Nothing to check: every measure adds up"}
          </b>
          {#if spots.length}
            <span class="muted">
              ✓ {counts.ok} look right{counts.wrong
                ? ` · ✗ ${counts.wrong} to fix (the song will show “Needs check”)`
                : ""}
            </span>
          {/if}
          {#if ondone}
            <button class="btn dark" onclick={ondone}>{doneLabel}</button>
          {/if}
        </section>
      {/if}
    {:else}
      {#each lines as line (lineKey(line))}
        <LineStrip
          {line}
          flags={flagsIn(line)}
          {xml}
          pageUrl={pageUrl(line.page)}
          {canExclude}
          pieceStart={pieceStarts
            ? pieceStarts.includes(line.first_measure)
            : null}
          oninclude={(included) => ontoggle?.(line, included)}
          onpiece={(starts) => onpiece?.(line, starts)}
          onok={(flag, ok) => onmark([flag], ok ? "ok" : "open")}
          onpage={() => (wholePage = line.page)}
        />
      {/each}
      {#if ondone}
        <div class="lines-done">
          <button class="btn dark" onclick={ondone}>{doneLabel}</button>
        </div>
      {/if}
    {/if}
  </div>

  {#if aside}
    <aside class="aside">{@render aside()}</aside>
  {/if}
</div>

<Dialog
  open={wholePage != null}
  title={`Page ${wholePage ?? ""}`}
  width={760}
  onclose={() => (wholePage = null)}
>
  {#if wholePage != null}
    <div class="whole">
      <img src={pageUrl(wholePage)} alt={`Page ${wholePage}`} />
      {#each pageBoxes as box (lineKey(box.line))}
        <div
          class="outline"
          class:out={!box.line.included}
          style={box.style}
          title={`Line ${box.line.index + 1}${box.line.included ? "" : " (left out)"}`}
        ></div>
      {/each}
    </div>
    <p class="muted legend">Teal boxes: lines found. Dashed: left out.</p>
  {/if}
  {#snippet actions()}
    <button class="btn" onclick={() => (wholePage = null)}>Close</button>
  {/snippet}
</Dialog>

<style>
  .check {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 340px;
    gap: 14px;
    align-items: start;
  }
  .check.solo {
    grid-template-columns: minmax(0, 1fr);
  }
  .tally.ok {
    color: var(--accent);
    font-weight: 600;
  }
  .tally.wrong {
    color: var(--sharp);
    font-weight: 600;
  }
  /* --- Spot slider --- */
  .slider {
    padding: 12px 14px 14px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .slider-top {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .count {
    font-weight: 700;
    font-size: 14px;
    white-space: nowrap;
  }
  .nav {
    width: 34px;
    height: 34px;
    flex: none;
    border: 1px solid var(--border);
    border-radius: 50%;
    background: var(--surface);
    font-size: 20px;
    line-height: 1;
    color: var(--ink);
    cursor: pointer;
  }
  .nav:disabled {
    opacity: 0.35;
    cursor: default;
  }
  .dots {
    flex: 1;
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    min-width: 0;
  }
  .dot {
    padding: 3px 9px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--surface);
    font: inherit;
    font-size: 12px;
    color: var(--muted);
    cursor: pointer;
  }
  .dot.ok {
    border-color: var(--accent);
    color: var(--accent);
  }
  .dot.wrong {
    border-color: var(--sharp);
    color: var(--sharp);
  }
  .dot.on {
    outline: 2px solid var(--ink);
    outline-offset: 1px;
    color: var(--ink);
    font-weight: 700;
  }
  .stage {
    position: relative;
    overflow: hidden;
  }
  /* Big confirm over the spot for a moment after ✓ / ✗. */
  .flash {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    font-size: 28px;
    font-weight: 800;
    border-radius: var(--radius-card);
    animation: flash 450ms ease-out;
  }
  .flash.ok {
    background: color-mix(in srgb, var(--accent-soft) 85%, transparent);
    color: var(--accent);
  }
  .flash.wrong {
    background: color-mix(in srgb, var(--surface) 85%, transparent);
    color: var(--sharp);
  }
  @keyframes flash {
    from {
      opacity: 0;
      transform: scale(0.97);
    }
    30% {
      opacity: 1;
      transform: scale(1);
    }
  }
  .verdict {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    padding-top: 10px;
    border-top: 1px solid var(--border);
  }
  .status {
    margin-right: auto;
    font-size: 14px;
    font-weight: 600;
  }
  .status.ok {
    color: var(--accent);
  }
  .status.wrong {
    color: var(--sharp);
  }
  .big {
    min-width: 170px;
    height: 44px;
    padding: 0 18px;
    border-radius: var(--radius-btn);
    font: inherit;
    font-size: 15px;
    font-weight: 700;
    cursor: pointer;
  }
  .big kbd {
    margin-left: 8px;
    font: inherit;
    font-size: 12px;
    opacity: 0.7;
  }
  .big.ok {
    border: 2px solid var(--accent);
    background: var(--accent);
    color: var(--surface);
  }
  .big.wrong {
    border: 2px solid var(--sharp);
    background: var(--surface);
    color: var(--sharp);
  }
  /* Pressed = this spot's current answer. */
  .big.ok[aria-pressed="true"] {
    box-shadow: 0 0 0 3px var(--accent-soft);
  }
  .big.wrong[aria-pressed="true"] {
    background: var(--sharp);
    color: var(--surface);
  }
  .done {
    padding: 14px 16px;
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    border: 2px solid var(--accent);
  }
  .done .btn {
    margin-left: auto;
  }
  .lines-done {
    display: flex;
    justify-content: flex-end;
  }
  .main {
    display: flex;
    flex-direction: column;
    gap: 10px;
    min-width: 0;
  }
  .bar {
    position: sticky;
    top: 8px;
    z-index: 2;
    padding: 8px 12px;
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    box-shadow: 0 4px 12px rgba(27, 26, 24, 0.06);
  }
  .summary {
    margin-right: auto;
    font-size: 14px;
  }
  /* Two-button switch, like the Song / Practice / Review switch. */
  .seg {
    display: flex;
    gap: 2px;
    padding: 3px;
    border-radius: 10px;
    background: var(--hover);
  }
  .seg button {
    height: 30px;
    padding: 0 12px;
    border: none;
    border-radius: 8px;
    background: transparent;
    font: inherit;
    font-size: 13px;
    font-weight: 600;
    color: var(--ink);
    cursor: pointer;
  }
  .seg button[aria-pressed="true"] {
    background: var(--ink);
    color: var(--surface);
  }
  .seg button:disabled {
    opacity: 0.5;
    cursor: default;
  }
  .aside {
    position: sticky;
    top: 8px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .whole {
    position: relative;
  }
  .whole img {
    width: 100%;
    display: block;
  }
  .outline {
    position: absolute;
    border: 2px solid var(--accent);
    border-radius: 4px;
  }
  .outline.out {
    border-style: dashed;
    border-color: var(--muted);
  }
  .legend {
    margin: 0;
    font-size: 12px;
  }
  @media (max-width: 1000px) {
    .check {
      grid-template-columns: 1fr;
    }
    .aside {
      position: static;
    }
  }
</style>
