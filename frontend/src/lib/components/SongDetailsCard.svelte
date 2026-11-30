<!--
  SongDetailsCard.svelte — edit a song's details and tags on its Song screen.

  Saves by itself (project.md §3: no Save button): text fields save when
  you leave them (or press Enter), tags save on each click. A small
  "Saved" / error line shows what happened.

  Props:
    song      Song       the song (from the server)
    tags      Tag[]      all tags, for the picker
    onsaved   function   (song: Song) => void, after each successful save
    oncreatetag function (tag: Tag) => void, a new tag was made in the picker
  State:
    status    string     "" | "saving" | "saved" | error message
-->
<script>
  import TagPicker from "./TagPicker.svelte";
  import { updateSong } from "../api.js";

  /** @type {{song: any, tags: any[], onsaved: (song: any) => void, oncreatetag: (tag: any) => void}} */
  let { song, tags, onsaved, oncreatetag } = $props();

  let status = $state("");

  // Text fields shown in the card: [song field, label, placeholder, max length].
  const TEXT_FIELDS = [
    ["title", "Title", "", 200],
    ["composer", "Composer", "", 200],
    ["source_note", "Source", "e.g. Book 2 · p.12", 200],
    ["key_signature", "Key", "e.g. D major", 40],
    ["time_signature", "Time", "e.g. 3/4", 20],
  ];

  /**
   * Send one change to the server.
   * @param {object} changes  e.g. {composer: "Gossec"}
   */
  async function save(changes) {
    status = "saving";
    try {
      onsaved(await updateSong(song.id, changes));
      status = "saved";
    } catch (err) {
      status = `Not saved: ${err.message}`;
    }
  }

  /**
   * A text field lost focus: save it if it changed.
   * @param {string} field
   * @param {HTMLInputElement} input
   */
  function saveText(field, input) {
    const value = input.value.trim();
    if (value === (song[field] ?? "")) return; // nothing changed
    if (field === "title" && !value) {
      input.value = song.title; // a song always needs a title
      status = "A title is required.";
      return;
    }
    save({ [field]: value });
  }

  /** Target tempo field lost focus. Blank = no target. @param {HTMLInputElement} input */
  function saveTempo(input) {
    const value = input.value === "" ? null : Number(input.value);
    if (value === song.target_tempo_bpm) return;
    save({ target_tempo_bpm: value });
  }

  /** Enter in a field = done (saves via blur). @param {KeyboardEvent} event */
  function blurOnEnter(event) {
    if (event.key === "Enter") /** @type {HTMLElement} */ (event.target).blur();
  }
</script>

<section class="card panel" aria-labelledby="details-title">
  <div class="head">
    <h2 id="details-title">Details</h2>
    <span
      class="status"
      role="status"
      class:bad={status.startsWith("Not") || status.startsWith("A title")}
    >
      {status === "saving"
        ? "Saving…"
        : status === "saved"
          ? "Saved ✓"
          : status}
    </span>
  </div>

  <div class="grid">
    {#each TEXT_FIELDS as [field, label, placeholder, max] (field)}
      <label
        class="field"
        class:wide={field === "title" || field === "source_note"}
      >
        {label}
        <input
          class="input"
          value={song[field] ?? ""}
          {placeholder}
          maxlength={max}
          onblur={(event) => saveText(field, event.currentTarget)}
          onkeydown={blurOnEnter}
        />
      </label>
    {/each}
    <label class="field">
      Target tempo (♩ per minute)
      <input
        class="input"
        type="number"
        min="20"
        max="400"
        step="1"
        value={song.target_tempo_bpm ?? ""}
        onblur={(event) => saveTempo(event.currentTarget)}
        onkeydown={blurOnEnter}
      />
    </label>
    <div class="field wide">
      Tags
      <TagPicker
        {tags}
        selected={song.tag_ids}
        onchange={(ids) => save({ tag_ids: ids })}
        oncreate={oncreatetag}
      />
    </div>
  </div>
</section>

<style>
  .panel {
    padding: 14px 18px 18px;
  }
  .head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 10px;
  }
  h2 {
    margin: 0;
    font-size: 15px;
  }
  .status {
    font-size: 12px;
    color: var(--accent);
  }
  .status.bad {
    color: var(--sharp);
  }
  .grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  .wide {
    grid-column: 1 / -1;
  }
</style>
