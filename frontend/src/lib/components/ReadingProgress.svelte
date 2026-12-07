<!--
  ReadingProgress.svelte — what the music reader is doing right now.

  Shown while an import is queued, downloading homr's models (first
  import only) or reading pages. The parent polls the server about once
  a second and passes the fresh job in.

    ┌ Reading page 2 of 3 (p. 10) ──────────────── about 40 s left ┐
    │ ████████████░░░░░░░░░░░░                                       │
    │ Reading line 4 of 7                                            │
    │ [p.9 ✓] [p.10 …] [p.11]                         [Stop]         │
    └────────────────────────────────────────────────────────────────┘

  Props:
    job     object    the import (state, progress, pages, page_status)
    onstop  function  () => void, stop reading
  State: none
-->
<script>
  import ProgressBar from "./ProgressBar.svelte";
  import { importThumbUrl } from "../api.js";

  /** @type {{job: any, onstop: () => void}} */
  let { job, onstop } = $props();

  let progress = $derived(job.progress);

  let timeLeft = $derived.by(() => {
    const s = progress?.seconds_left;
    if (s == null) return "";
    if (s < 15) return "almost done";
    if (s < 90) return `about ${Math.round(s / 5) * 5} s left`;
    return `about ${Math.round(s / 60)} min left`;
  });

  /**
   * Status of one page for its little card.
   * @param {number} page
   * @returns {{text: string, kind: string}}
   */
  function pageState(page) {
    const status = job.page_status?.[String(page)];
    if (status?.status === "done") return { text: "✓ read", kind: "done" };
    if (status?.status === "skipped")
      return { text: status.reason || "skipped", kind: "skipped" };
    if (progress?.label?.includes(`(p. ${page})`))
      return { text: "reading…", kind: "now" };
    return { text: "waiting", kind: "waiting" };
  }
</script>

<section
  class="card reading"
  aria-labelledby="reading-title"
  aria-live="polite"
>
  {#if progress?.download}
    <div class="download">
      <p class="line">
        <b>{progress.download.label}</b>
      </p>
      <ProgressBar
        fraction={progress.download.fraction}
        label="Downloading the music reader"
        size="small"
      />
      <p class="muted note">
        Only the first time. After this, reading starts right away.
      </p>
    </div>
  {/if}

  <div class="line">
    <h2 id="reading-title">
      {progress?.label ?? "Starting the music reader…"}
    </h2>
    <span class="muted">{timeLeft}</span>
  </div>
  <ProgressBar
    fraction={job.state === "reading" ? (progress?.fraction ?? 0) : null}
    label={progress?.label ?? "Starting"}
  />
  <p class="muted detail">{progress?.detail || " "}</p>

  <ol class="pages" aria-label="Pages">
    {#each job.pages as page (page)}
      {@const state = pageState(page)}
      <li class="page {state.kind}">
        <img src={importThumbUrl(job.id, page)} alt="" width="48" height="68" />
        <span>
          <b>p. {page}</b>
          <span class="status">{state.text}</span>
        </span>
      </li>
    {/each}
  </ol>

  <div class="foot">
    <span class="muted">
      You can leave this screen; the reading goes on. Unfinished imports are
      listed at the top of the Library.
    </span>
    <button class="btn" onclick={onstop}>Stop</button>
  </div>
</section>

<style>
  .reading {
    padding: 18px 20px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .line {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 12px;
    margin: 0;
  }
  h2 {
    margin: 0;
    font-size: 17px;
  }
  .detail {
    margin: 0;
    font-size: 13px;
    min-height: 1.4em;
  }
  .download {
    padding: 12px 14px;
    border-radius: var(--radius-btn);
    background: var(--accent-soft);
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .download .note {
    margin: 0;
    font-size: 12px;
  }
  .pages {
    list-style: none;
    margin: 4px 0 0;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .page {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 10px 6px 6px;
    border: 1px solid var(--row-border);
    border-radius: 10px;
    background: var(--surface-alt);
    font-size: 13px;
    max-width: 260px;
  }
  .page img {
    border-radius: 3px;
    background: var(--surface);
    object-fit: contain;
  }
  .page > span {
    display: flex;
    flex-direction: column;
  }
  .status {
    color: var(--muted);
    font-size: 12px;
  }
  .page.now {
    border-color: var(--accent);
  }
  .page.now .status,
  .page.done .status {
    color: var(--accent);
    font-weight: 600;
  }
  .page.skipped .status {
    color: #8a3d08;
  }
  .foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    margin-top: 4px;
  }
  .foot span {
    font-size: 12px;
  }
</style>
