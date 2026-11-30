<!--
  ImportDialog.svelte — check a MusicXML file's details, pick tags, import.

  Steps:
    1. Sends the file to /api/import/preview (nothing saved yet).
    2. Shows what was read (title, composer, key, time, tempo, measures,
       parts) with editable Title / Composer / Source and a tag picker.
    3. Warns if the same file or title is already in the library, with a
       link to the existing song.
    4. "Import" saves it and opens the new Song screen.

  Props:
    file     File       the chosen or dropped MusicXML file
    onclose  function   close the dialog (no import)
  State:
    stage    string     "reading" | "ready" | "saving" | "failed"
    error    string     message to show (bad file, server error)
    preview  object     /api/import/preview result
    tags     Tag[]      all tags for the picker
    form     object     {title, composer, source_note, tag_ids} as edited
-->
<script>
  import { onMount } from "svelte";
  import Dialog from "./Dialog.svelte";
  import TagPicker from "./TagPicker.svelte";
  import { importSong, listTags, previewImport } from "../api.js";
  import { navigate } from "../router.svelte.js";
  import { formatTempo } from "../format.js";

  /** @type {{file: File, onclose: () => void}} */
  let { file, onclose } = $props();

  let stage = $state("reading");
  let error = $state("");
  let preview = $state(null);
  let tags = $state([]);
  let form = $state({ title: "", composer: "", source_note: "", tag_ids: [] });

  // One line of facts read from the file, e.g. "D major · 4/4 · ♩ = 72 · 32 measures".
  let facts = $derived.by(() => {
    if (!preview) return "";
    const m = preview.metadata;
    return [
      m.key_signature,
      m.time_signature,
      formatTempo(m.tempo_bpm),
      `${m.measure_count} measure${m.measure_count === 1 ? "" : "s"}`,
    ]
      .filter(Boolean)
      .join(" · ");
  });

  let parts = $derived(preview?.metadata.part_names ?? []);

  onMount(async () => {
    try {
      [preview, tags] = await Promise.all([previewImport(file), listTags()]);
      form.title = preview.metadata.title ?? "";
      form.composer = preview.metadata.composer ?? "";
      stage = "ready";
    } catch (err) {
      error = err.message;
      stage = "failed";
    }
  });

  /** Save the song, then open it. */
  async function save() {
    if (!form.title.trim()) {
      error = "Please give it a title.";
      return;
    }
    stage = "saving";
    error = "";
    try {
      const song = await importSong(file, form);
      onclose();
      navigate(`/song/${song.id}`);
    } catch (err) {
      error = err.message;
      stage = "ready";
    }
  }

  /** Open a song that is already in the library instead of importing. */
  function openExisting(id) {
    onclose();
    navigate(`/song/${id}`);
  }
</script>

<Dialog open title="Import MusicXML" {onclose}>
  <p class="file muted">{[file.name, facts].filter(Boolean).join(" · ")}</p>

  {#if stage === "reading"}
    <p class="muted" role="status">Reading the file…</p>
  {:else if stage === "failed"}
    <p class="notice warn" role="alert">{error}</p>
  {:else}
    {#if preview.duplicates.length}
      <div class="notice warn" role="status">
        <b>Already in your library:</b>
        {#each preview.duplicates as dup, i (dup.id)}
          {#if i > 0},
          {/if}
          <button class="link" onclick={() => openExisting(dup.id)}>
            {dup.title}
          </button>
          ({dup.reason}{dup.archived ? ", archived" : ""})
        {/each}
      </div>
    {/if}
    {#if parts.length > 1}
      <p class="notice info">
        This file has {parts.length} parts ({parts.join(", ")}). The whole score
        will show; choosing just your part comes later.
      </p>
    {/if}

    <form
      class="grid"
      onsubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <label class="field wide">
        Title
        <input class="input" required maxlength="200" bind:value={form.title} />
      </label>
      <label class="field">
        Composer
        <input class="input" maxlength="200" bind:value={form.composer} />
      </label>
      <label class="field">
        Source
        <input
          class="input"
          maxlength="200"
          placeholder="e.g. Book 2 · p.12"
          bind:value={form.source_note}
        />
      </label>
      <div class="field wide">
        Tags
        <TagPicker
          {tags}
          selected={form.tag_ids}
          onchange={(ids) => (form.tag_ids = ids)}
          oncreate={(tag) => (tags = [...tags, tag])}
        />
      </div>
      <!-- Hidden submit button so Enter in a text box imports. -->
      <button type="submit" hidden>Import</button>
    </form>
    {#if error}<p class="notice warn" role="alert">{error}</p>{/if}
  {/if}

  {#snippet actions()}
    <button class="btn" onclick={onclose}>Cancel</button>
    {#if stage === "ready" || stage === "saving"}
      <button class="btn dark" disabled={stage === "saving"} onclick={save}>
        {stage === "saving"
          ? "Importing…"
          : preview.duplicates.length
            ? "Import anyway"
            : "Import"}
      </button>
    {/if}
  {/snippet}
</Dialog>

<style>
  .file {
    margin: -6px 0 0;
    font-size: 13px;
    overflow-wrap: anywhere;
  }
  .grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .wide {
    grid-column: 1 / -1;
  }
  .link {
    border: none;
    background: none;
    padding: 0;
    font: inherit;
    font-weight: 600;
    color: inherit;
    text-decoration: underline;
    cursor: pointer;
  }
</style>
