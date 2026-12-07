<!--
  SplitSongDialog.svelte — split one song into two at a measure.

  For music that was saved as one song but holds two pieces (e.g. a
  Suzuki page imported before pieces were split automatically). The app
  suggests where: right after a final bar line in the middle of the score.

  This song keeps measures 1 … N-1 (its old score is kept as a version);
  a new song gets N … end, with the same composer, source, tags and
  "my part". Lesson notes stay here.

  Props:
    song      Song       the song to split
    onclose   function   close without splitting
    ondone    function   ({first, second}) => void after a split
  State:
    info      object|null  {measures, suggested} from the server
    start     number       first measure of the new song
    title     string       new song's title
    saving    boolean
    error     string
-->
<script>
  import { onMount } from "svelte";
  import Dialog from "./Dialog.svelte";
  import { getSplitSuggestions, splitSong } from "../api.js";

  /** @type {{song: any, onclose: () => void, ondone: (result: any) => void}} */
  let { song, onclose, ondone } = $props();

  let info = $state(null);
  let start = $state(2);
  let title = $state("");
  let saving = $state(false);
  let error = $state("");

  let valid = $derived(info && start >= 2 && start <= info.measures);

  onMount(async () => {
    try {
      info = await getSplitSuggestions(song.id);
      start =
        info.suggested[0]?.start_measure ?? Math.ceil(info.measures / 2) + 1;
    } catch (err) {
      error = err.message;
    }
  });

  async function split() {
    if (!title.trim()) {
      error = "Please give the new song a title.";
      return;
    }
    saving = true;
    error = "";
    try {
      ondone(await splitSong(song.id, Number(start), title));
    } catch (err) {
      error = err.message;
      saving = false;
    }
  }
</script>

<Dialog open title="Split song" {onclose}>
  {#if !info && !error}
    <p class="muted" role="status">Looking for where the pieces meet…</p>
  {:else if info}
    {#if info.suggested.length}
      <div class="suggest" role="group" aria-label="Suggested places">
        <span class="muted">Suggested:</span>
        {#each info.suggested as item (item.start_measure)}
          <button
            class="chip"
            aria-pressed={Number(start) === item.start_measure}
            title={item.reason}
            onclick={() => (start = item.start_measure)}
          >
            new song from m.{item.start_measure}
          </button>
        {/each}
      </div>
    {:else}
      <p class="muted small">
        No final bar line found in the middle, so pick the measure yourself.
      </p>
    {/if}
    <div class="grid">
      <label class="field">
        New song starts at measure
        <input
          class="input"
          type="number"
          min="2"
          max={info.measures}
          bind:value={start}
        />
      </label>
      <label class="field">
        New song’s title
        <input class="input" maxlength="200" bind:value={title} />
      </label>
    </div>
    {#if valid}
      <p class="small">
        <b>{song.title}</b> keeps m.1–{start - 1}.
        <b>{title || "The new song"}</b>
        gets m.{start}–{info.measures} (renumbered from 1). The current score is kept
        as a version.
      </p>
    {:else}
      <p class="notice warn small">
        Pick a measure from 2 to {info.measures}.
      </p>
    {/if}
  {/if}
  {#if error}<p class="notice warn" role="alert">{error}</p>{/if}

  {#snippet actions()}
    <button class="btn" onclick={onclose}>Cancel</button>
    <button class="btn dark" disabled={!valid || saving} onclick={split}>
      {saving ? "Splitting…" : "Split"}
    </button>
  {/snippet}
</Dialog>

<style>
  .suggest {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    font-size: 13px;
  }
  .grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .small {
    margin: 0;
    font-size: 13px;
    line-height: 1.5;
  }
</style>
