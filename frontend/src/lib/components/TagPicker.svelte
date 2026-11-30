<!--
  TagPicker.svelte — choose tags for a song by clicking chips; add a new tag inline.

  Used in the import dialog, the song-entry dialog and the Song screen's
  Details card. A song can have any number of tags.

  Props:
    tags       Tag[]      every tag, in display order (from api.listTags)
    selected   number[]   ids of the chosen tags
    onchange   function   (ids: number[]) => void, called with the new list
    oncreate   function   (tag: Tag) => void, optional: a new tag was made,
                          so the parent can add it to its `tags` list
  State:
    adding     boolean    the "new tag" input is showing
    newName    string     text typed for the new tag
    error      string     message if creating failed (e.g. name taken)
-->
<script>
  import { createTag } from "../api.js";

  /** @type {{tags: import("../api.js").Tag[], selected: number[], onchange: (ids: number[]) => void, oncreate?: (tag: any) => void}} */
  let { tags, selected, onchange, oncreate } = $props();

  let adding = $state(false);
  let newName = $state("");
  let error = $state("");

  /** Turn one tag on or off. @param {number} id */
  function toggle(id) {
    onchange(
      selected.includes(id)
        ? selected.filter((t) => t !== id)
        : [...selected, id],
    );
  }

  /** Create the typed tag, then select it. */
  async function addTag() {
    const name = newName.trim();
    if (!name) return;
    try {
      const tag = await createTag({ name });
      oncreate?.(tag);
      onchange([...selected, tag.id]);
      newName = "";
      adding = false;
      error = "";
    } catch (err) {
      error = err.message;
    }
  }

  /** Enter = create, Esc = give up. @param {KeyboardEvent} event */
  function onKeydown(event) {
    if (event.key === "Enter") {
      event.preventDefault(); // don't submit a surrounding form
      addTag();
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation(); // don't also close the dialog
      adding = false;
      error = "";
    }
  }
</script>

<div class="picker" role="group" aria-label="Tags">
  {#each tags as tag (tag.id)}
    <button
      type="button"
      class="chip"
      aria-pressed={selected.includes(tag.id)}
      title={tag.description ?? ""}
      onclick={() => toggle(tag.id)}
    >
      {#if selected.includes(tag.id)}<span aria-hidden="true">✓</span>{/if}
      {tag.name}
    </button>
  {/each}

  {#if adding}
    <!-- svelte-ignore a11y_autofocus (focus the box the user just asked for) -->
    <input
      class="input new"
      placeholder="New tag name"
      aria-label="New tag name"
      maxlength="40"
      autofocus
      bind:value={newName}
      onkeydown={onKeydown}
    />
    <button type="button" class="btn small" onclick={addTag}>Add</button>
  {:else}
    <button type="button" class="chip dashed" onclick={() => (adding = true)}>
      + New tag
    </button>
  {/if}
</div>
{#if error}<p class="notice warn" role="alert">{error}</p>{/if}

<style>
  .picker {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
  }
  .dashed {
    border-style: dashed;
    color: var(--muted);
  }
  .new {
    width: 180px;
    height: 36px;
  }
</style>
