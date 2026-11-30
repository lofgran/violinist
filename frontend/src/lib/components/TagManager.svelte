<!--
  TagManager.svelte — Settings card to rename, describe, reorder, add and
  delete tags. Changes save by themselves.

  Tags are shared by everyone using this Mac (the library is shared).
  Deleting a tag only removes the label; the songs stay.

  Props: none
  State:
    tags     Tag[]    from the server, in display order
    newName  string   text in the "Add a tag" box
    error    string   message if something failed (e.g. name taken)
-->
<script>
  import { onMount } from "svelte";
  import {
    createTag,
    deleteTag,
    listTags,
    reorderTags,
    updateTag,
  } from "../api.js";

  let tags = $state([]);
  let newName = $state("");
  let error = $state("");

  /**
   * Run a server call; show its error if it fails, then reload the list
   * (so counts, order and names always match the server).
   * @param {() => Promise<any>} call
   */
  async function run(call) {
    try {
      await call();
      error = "";
    } catch (err) {
      error = err.message;
    }
    tags = await listTags();
  }

  /** Save a renamed tag or a changed description when the box loses focus. */
  function saveField(tag, field, input) {
    const value = input.value.trim();
    if (value === (tag[field] ?? "")) return;
    if (field === "name" && !value) {
      input.value = tag.name; // a tag always needs a name
      return;
    }
    run(() => updateTag(tag.id, { [field]: value }));
  }

  /**
   * Move a tag up (-1) or down (+1) in the list.
   * @param {number} index  its position now
   * @param {number} step   -1 or +1
   */
  function move(index, step) {
    const ids = tags.map((t) => t.id);
    [ids[index], ids[index + step]] = [ids[index + step], ids[index]];
    run(() => reorderTags(ids));
  }

  /** Delete a tag, asking first if songs use it. */
  function remove(tag) {
    const used = tag.song_count + tag.archived_count;
    const question = used
      ? `Remove the tag “${tag.name}” from ${used} song${used === 1 ? "" : "s"}? The songs stay.`
      : `Delete the tag “${tag.name}”?`;
    if (confirm(question)) run(() => deleteTag(tag.id));
  }

  /** Add the typed tag at the end. */
  function add(event) {
    event.preventDefault();
    const name = newName.trim();
    if (!name) return;
    run(() => createTag({ name })).then(() => {
      if (!error) newName = "";
    });
  }

  /** Enter in a field = done (saves via blur). */
  function blurOnEnter(event) {
    if (event.key === "Enter") event.currentTarget.blur();
  }

  onMount(async () => {
    try {
      tags = await listTags();
    } catch (err) {
      error = err.message;
    }
  });
</script>

<section class="card panel" aria-labelledby="tags-title">
  <b id="tags-title" class="panel-title">Tags</b>
  <p class="hint">
    Group and filter the Library. A song can have several tags. Shared by
    everyone on this Mac.
  </p>
  {#if error}<p class="notice warn" role="alert">{error}</p>{/if}

  <ul>
    {#each tags as tag, i (tag.id)}
      <li>
        <div class="order">
          <button
            class="arrow"
            disabled={i === 0}
            aria-label={`Move ${tag.name} up`}
            onclick={() => move(i, -1)}
          >
            ↑
          </button>
          <button
            class="arrow"
            disabled={i === tags.length - 1}
            aria-label={`Move ${tag.name} down`}
            onclick={() => move(i, 1)}
          >
            ↓
          </button>
        </div>
        <div class="texts">
          <input
            class="input name"
            aria-label="Tag name"
            maxlength="40"
            value={tag.name}
            onblur={(e) => saveField(tag, "name", e.currentTarget)}
            onkeydown={blurOnEnter}
          />
          <input
            class="input desc"
            aria-label={`Description of ${tag.name}`}
            placeholder="Description (shown on hover)"
            maxlength="200"
            value={tag.description ?? ""}
            onblur={(e) => saveField(tag, "description", e.currentTarget)}
            onkeydown={blurOnEnter}
          />
        </div>
        <span class="count muted" title="songs (archived not counted)">
          {tag.song_count} song{tag.song_count === 1 ? "" : "s"}
        </span>
        <button
          class="btn small"
          aria-label={`Delete tag ${tag.name}`}
          onclick={() => remove(tag)}
        >
          Delete
        </button>
      </li>
    {/each}
  </ul>

  <form class="add" onsubmit={add}>
    <input
      class="input"
      placeholder="New tag, e.g. Duets"
      aria-label="New tag name"
      maxlength="40"
      bind:value={newName}
    />
    <button class="btn small" disabled={!newName.trim()}>Add tag</button>
  </form>
</section>

<style>
  .panel {
    padding: 14px 18px 16px;
  }
  .panel-title {
    font-size: 15px;
  }
  .hint {
    margin: 2px 0 10px;
    font-size: 12px;
    color: var(--muted);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  li {
    display: flex;
    gap: 10px;
    align-items: center;
    padding: 8px 0;
    border-top: 1px solid var(--row-border);
  }
  .order {
    display: flex;
    flex-direction: column;
  }
  .arrow {
    width: 28px;
    height: 22px;
    border: none;
    background: none;
    color: var(--ink);
    cursor: pointer;
    border-radius: 6px;
  }
  .arrow:hover:not(:disabled) {
    background: var(--hover);
  }
  .arrow:disabled {
    color: var(--row-border);
    cursor: default;
  }
  .texts {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }
  .name {
    height: 34px;
    font-weight: 600;
  }
  .desc {
    height: 30px;
    font-size: 12px;
  }
  .count {
    font-size: 12px;
    white-space: nowrap;
    min-width: 58px; /* "12 songs" fits; keeps rows lined up */
    text-align: right;
  }
  .add {
    display: flex;
    gap: 8px;
    padding-top: 10px;
    border-top: 1px solid var(--row-border);
  }
  .add .input {
    height: 36px;
  }
  .add .btn {
    white-space: nowrap;
  }
</style>
