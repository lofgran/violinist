<!--
  SongEntryDialog.svelte — "Add Music → Song entry…": a song with details
  only. Music can be attached later on its Song screen (MusicXML now,
  PDF/scan in Phase 2, blank score with the editor).

  Useful for: pieces you have on paper but haven't imported yet, so you
  can tag them and keep lesson notes now.

  Props:
    onclose  function   close the dialog
  State:
    tags     Tag[]      all tags for the picker
    form     object     {title, composer, source_note, tag_ids}
    saving   boolean    request in flight
    error    string     message to show
-->
<script>
  import { onMount } from "svelte";
  import Dialog from "./Dialog.svelte";
  import TagPicker from "./TagPicker.svelte";
  import { createSongEntry, listTags } from "../api.js";
  import { navigate } from "../router.svelte.js";

  /** @type {{onclose: () => void}} */
  let { onclose } = $props();

  let tags = $state([]);
  let form = $state({ title: "", composer: "", source_note: "", tag_ids: [] });
  let saving = $state(false);
  let error = $state("");

  onMount(async () => {
    try {
      tags = await listTags();
    } catch (err) {
      error = err.message;
    }
  });

  /** Create the entry, then open its Song screen. */
  async function save() {
    if (!form.title.trim()) {
      error = "Please give it a title.";
      return;
    }
    saving = true;
    error = "";
    try {
      const song = await createSongEntry(form);
      onclose();
      navigate(`/song/${song.id}`);
    } catch (err) {
      error = err.message;
      saving = false;
    }
  }
</script>

<Dialog open title="New song entry" {onclose}>
  <p class="muted intro">
    Add the details now and attach the music later from its page.
  </p>
  <form
    class="grid"
    onsubmit={(event) => {
      event.preventDefault();
      save();
    }}
  >
    <label class="field wide">
      Title
      <!-- svelte-ignore a11y_autofocus (first field of a dialog the user just opened) -->
      <input
        class="input"
        required
        maxlength="200"
        autofocus
        bind:value={form.title}
      />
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
    <button type="submit" hidden>Add</button>
  </form>
  {#if error}<p class="notice warn" role="alert">{error}</p>{/if}

  {#snippet actions()}
    <button class="btn" onclick={onclose}>Cancel</button>
    <button class="btn dark" disabled={saving} onclick={save}>
      {saving ? "Adding…" : "Add to library"}
    </button>
  {/snippet}
</Dialog>

<style>
  .intro {
    margin: -6px 0 0;
    font-size: 13px;
  }
  .grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .wide {
    grid-column: 1 / -1;
  }
</style>
