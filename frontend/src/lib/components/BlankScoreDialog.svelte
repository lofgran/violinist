<!--
  BlankScoreDialog.svelte — "+ Add Music → Blank score": an empty violin part.

  Makes a song whose score has the chosen key, time signature and number
  of empty measures (whole-measure rests), ready to fill in with the
  Editor (Phase 2b). Defaults agreed 2026-12-06: C major, 4/4,
  16 measures, ♩ = 80, treble clef.

  Props:
    onclose   function   close the dialog
  State:
    form      object     title, composer, key_fifths, key_mode, time,
                         measures, tempo_bpm, tag_ids
    tags      Tag[]      for the tag picker
    saving    boolean
    error     string
-->
<script>
  import { onMount } from "svelte";
  import Dialog from "./Dialog.svelte";
  import TagPicker from "./TagPicker.svelte";
  import { createBlankSong, listTags } from "../api.js";
  import { navigate } from "../router.svelte.js";

  /** @type {{onclose: () => void}} */
  let { onclose } = $props();

  // Key names by number of sharps (+) / flats (-), like backend musicxml_io.py.
  // Index 0 = 7 flats … index 7 = none … index 14 = 7 sharps.
  const MAJOR = [
    "C♭",
    "G♭",
    "D♭",
    "A♭",
    "E♭",
    "B♭",
    "F",
    "C",
    "G",
    "D",
    "A",
    "E",
    "B",
    "F♯",
    "C♯",
  ];
  const MINOR = [
    "A♭",
    "E♭",
    "B♭",
    "F",
    "C",
    "G",
    "D",
    "A",
    "E",
    "B",
    "F♯",
    "C♯",
    "G♯",
    "D♯",
    "A♯",
  ];

  // Time signatures violinists meet most, as "beats/beat type".
  const TIMES = [
    "4/4",
    "3/4",
    "2/4",
    "2/2",
    "6/8",
    "3/8",
    "9/8",
    "12/8",
    "5/4",
  ];

  let form = $state({
    title: "",
    composer: "",
    key_fifths: 0,
    key_mode: "major",
    time: "4/4",
    measures: 16,
    tempo_bpm: 80,
    tag_ids: [],
  });
  let tags = $state([]);
  let saving = $state(false);
  let error = $state("");

  // Key list in the order players think of it: C, G, D, A, … then F, B♭, …
  let keyOptions = $derived(
    [0, 1, 2, 3, 4, 5, 6, 7, -1, -2, -3, -4, -5, -6, -7].map((fifths) => {
      const names = form.key_mode === "minor" ? MINOR : MAJOR;
      const marks =
        fifths === 0 ? "" : ` (${Math.abs(fifths)}${fifths > 0 ? "♯" : "♭"})`;
      return { fifths, label: `${names[fifths + 7]} ${form.key_mode}${marks}` };
    }),
  );

  onMount(async () => {
    tags = await listTags().catch(() => []);
  });

  async function create() {
    if (!form.title.trim()) {
      error = "Please give it a title.";
      return;
    }
    const [beats, beatType] = form.time.split("/").map(Number);
    saving = true;
    error = "";
    try {
      const song = await createBlankSong({
        title: form.title,
        composer: form.composer || null,
        key_fifths: Number(form.key_fifths),
        key_mode: form.key_mode,
        beats,
        beat_type: beatType,
        measures: Number(form.measures),
        tempo_bpm: Number(form.tempo_bpm),
        tag_ids: form.tag_ids,
      });
      onclose();
      navigate(`/song/${song.id}`);
    } catch (err) {
      error = err.message;
      saving = false;
    }
  }
</script>

<Dialog open title="Blank score" {onclose}>
  <p class="muted intro">
    An empty violin part (treble clef) to fill in with the Editor.
  </p>
  <form
    class="grid"
    onsubmit={(event) => {
      event.preventDefault();
      create();
    }}
  >
    <label class="field wide">
      Title
      <input class="input" required maxlength="200" bind:value={form.title} />
    </label>
    <label class="field wide">
      Composer
      <input class="input" maxlength="200" bind:value={form.composer} />
    </label>
    <label class="field">
      Key
      <select class="input" bind:value={form.key_fifths}>
        {#each keyOptions as key (key.fifths)}
          <option value={key.fifths}>{key.label}</option>
        {/each}
      </select>
    </label>
    <div class="field">
      Mode
      <div class="seg" role="group" aria-label="Major or minor">
        {#each ["major", "minor"] as mode (mode)}
          <button
            type="button"
            aria-pressed={form.key_mode === mode}
            onclick={() => (form.key_mode = mode)}
          >
            {mode}
          </button>
        {/each}
      </div>
    </div>
    <label class="field">
      Time
      <select class="input" bind:value={form.time}>
        {#each TIMES as time (time)}
          <option value={time}>{time}</option>
        {/each}
      </select>
    </label>
    <label class="field">
      Measures
      <input
        class="input"
        type="number"
        min="1"
        max="500"
        bind:value={form.measures}
      />
    </label>
    <label class="field">
      Tempo (♩ per minute)
      <input
        class="input"
        type="number"
        min="20"
        max="400"
        bind:value={form.tempo_bpm}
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
    <button type="submit" hidden>Create</button>
  </form>
  {#if error}<p class="notice warn" role="alert">{error}</p>{/if}

  {#snippet actions()}
    <button class="btn" onclick={onclose}>Cancel</button>
    <button class="btn dark" disabled={saving} onclick={create}>
      {saving ? "Creating…" : "Create"}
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
  .seg {
    display: flex;
    gap: 2px;
    padding: 3px;
    border-radius: 10px;
    background: var(--hover);
    height: 42px;
  }
  .seg button {
    flex: 1;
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
</style>
