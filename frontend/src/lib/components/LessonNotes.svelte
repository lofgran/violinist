<!--
  LessonNotes.svelte — the Song screen's "Lesson notes" card (mockup: Song).

  Shows notes newest lesson first, as "Nov 24 · teacher" + the text.
  "+ Add note" opens a small form (date defaults to today, author to
  Teacher). Each note has Edit (changes save when you leave a field) and
  Delete (asks first).

  Props:
    songId    number    which song
  State:
    notes     LessonNote[]  from the server
    adding    boolean       the add form is open
    draft     object        {date, author, text} being added
    editingId number|null   note open for editing
    error     string        message if something failed
-->
<script>
  import { onMount } from "svelte";
  import {
    addLessonNote,
    deleteLessonNote,
    listLessonNotes,
    updateLessonNote,
  } from "../api.js";
  import { formatLessonDate, todayYmd } from "../format.js";

  /** @type {{songId: number}} */
  let { songId } = $props();

  // Choices for "who said it". Free text is stored, so more can be added later.
  const AUTHORS = ["Teacher", "Me"];

  let notes = $state([]);
  let adding = $state(false);
  let draft = $state(emptyDraft());
  let editingId = $state(null);
  let error = $state("");

  /** A fresh add-form: today, Teacher, no text. */
  function emptyDraft() {
    return { date: todayYmd(), author: "Teacher", text: "" };
  }

  async function load() {
    try {
      notes = await listLessonNotes(songId);
    } catch (err) {
      error = err.message;
    }
  }

  /** Save the add form as a new note. */
  async function addNote() {
    if (!draft.text.trim()) return;
    try {
      await addLessonNote(songId, draft);
      draft = emptyDraft();
      adding = false;
      error = "";
      await load();
    } catch (err) {
      error = err.message;
    }
  }

  /**
   * Save one changed field of a note being edited.
   * @param {object} note  the note
   * @param {"date"|"author"|"text"} field
   * @param {string} value
   */
  async function saveField(note, field, value) {
    if (value === note[field]) return;
    if (field === "text" && !value.trim()) {
      error = "A note can’t be empty. Use Delete to remove it.";
      return;
    }
    try {
      Object.assign(note, await updateLessonNote(note.id, { [field]: value }));
      error = "";
    } catch (err) {
      error = err.message;
    }
  }

  /** Delete a note after asking. @param {object} note */
  async function removeNote(note) {
    if (!confirm(`Delete the note from ${formatLessonDate(note.date)}?`))
      return;
    try {
      await deleteLessonNote(note.id);
      notes = notes.filter((n) => n.id !== note.id);
      editingId = null;
    } catch (err) {
      error = err.message;
    }
  }

  /** After editing a date, re-sort so the list stays newest-first. */
  async function finishEditing() {
    editingId = null;
    await load();
  }

  onMount(load);
</script>

<section class="card panel" aria-labelledby="notes-title">
  <div class="head">
    <h2 id="notes-title">Lesson notes</h2>
    {#if !adding}
      <button class="btn small" onclick={() => (adding = true)}>
        + Add note
      </button>
    {/if}
  </div>

  {#if error}<p class="notice warn" role="alert">{error}</p>{/if}

  {#if adding}
    <form
      class="note-form"
      onsubmit={(event) => {
        event.preventDefault();
        addNote();
      }}
    >
      <div class="row">
        <label class="field">
          Lesson date
          <input class="input" type="date" required bind:value={draft.date} />
        </label>
        <label class="field">
          From
          <select class="input" bind:value={draft.author}>
            {#each AUTHORS as who (who)}<option>{who}</option>{/each}
          </select>
        </label>
      </div>
      <label class="field">
        Note
        <!-- svelte-ignore a11y_autofocus (the user just clicked "+ Add note") -->
        <textarea
          class="input"
          rows="3"
          autofocus
          placeholder="e.g. Shift in m.13: slide on 2nd finger, arrive early and listen."
          bind:value={draft.text}></textarea>
      </label>
      <div class="buttons">
        <button
          type="button"
          class="btn small"
          onclick={() => {
            adding = false;
            draft = emptyDraft();
          }}
        >
          Cancel
        </button>
        <button
          type="submit"
          class="btn small dark"
          disabled={!draft.text.trim()}
        >
          Save note
        </button>
      </div>
    </form>
  {/if}

  {#if !notes.length && !adding}
    <p class="muted empty">
      No notes yet. After a lesson, jot down what your teacher said about this
      piece.
    </p>
  {/if}

  {#each notes as note (note.id)}
    <article class="note">
      {#if editingId === note.id}
        <div class="row">
          <label class="field">
            Lesson date
            <input
              class="input"
              type="date"
              value={note.date}
              onchange={(e) => saveField(note, "date", e.currentTarget.value)}
            />
          </label>
          <label class="field">
            From
            <select
              class="input"
              value={note.author ?? "Teacher"}
              onchange={(e) => saveField(note, "author", e.currentTarget.value)}
            >
              {#each AUTHORS as who (who)}<option>{who}</option>{/each}
            </select>
          </label>
        </div>
        <label class="field">
          Note
          <textarea
            class="input"
            rows="3"
            value={note.text}
            onblur={(e) => saveField(note, "text", e.currentTarget.value)}
          ></textarea>
        </label>
        <div class="buttons">
          <button class="btn small" onclick={() => removeNote(note)}>
            Delete
          </button>
          <button class="btn small dark" onclick={finishEditing}>Done</button>
        </div>
      {:else}
        <div class="meta muted">
          {formatLessonDate(note.date)} · {(note.author ?? "").toLowerCase()}
          <button class="edit" onclick={() => (editingId = note.id)}>
            Edit<span class="sr-only">
              note from {formatLessonDate(note.date)}
            </span>
          </button>
        </div>
        <p class="text">{note.text}</p>
      {/if}
    </article>
  {/each}
</section>

<style>
  .panel {
    padding: 14px 18px 8px;
  }
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: 10px;
  }
  h2 {
    margin: 0;
    font-size: 15px;
  }
  .note-form,
  .note {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px 0;
    border-top: 1px solid var(--row-border);
  }
  .row {
    display: flex;
    gap: 10px;
  }
  .row .field {
    flex: 1;
  }
  .buttons {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
  }
  .meta {
    font-size: 13px;
    display: flex;
    gap: 10px;
    align-items: baseline;
  }
  .edit {
    margin-left: auto;
    border: none;
    background: none;
    padding: 4px 6px;
    font: inherit;
    font-size: 12px;
    color: var(--accent);
    cursor: pointer;
  }
  .text {
    margin: 0;
    font-size: 15px;
    line-height: 1.5;
    white-space: pre-wrap; /* keep the line breaks you typed */
  }
  .empty {
    margin: 0;
    padding: 12px 0 14px;
    border-top: 1px solid var(--row-border);
    font-size: 13px;
  }
</style>
