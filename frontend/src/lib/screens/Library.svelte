<!--
  Library.svelte — home screen: every song, searchable, filterable by tag,
  optionally grouped by tag. Mockup: Library (with the Phase 1 changes
  agreed 2026-11-29: Continue on top, tag chips with counts, group by tag,
  archive toggle, empty state, drag-and-drop import).

  Layout, top to bottom:
    Continue card    last song you opened (hidden until you open one)
    Toolbar          search ("/" jumps here) · sort · Group by tag · Show archived
    Chips            All · one per tag with a count · Untagged · Needs check
                     (chips with 0 songs hide, so the row stays short)
    Song table       Title (+ composer) · Tags · Source · Last opened
                     or, grouped, one foldable section per tag

  Drop a .musicxml / .mxl file anywhere on this screen to import it, or a
  PDF / photos to have the app read the music (Import screen).

  Search, filter and sorting all happen here in the browser on the full
  list from GET /api/songs (fast for hundreds of songs).

  Props:
    route   object  this screen's entry from routes.js
    params  object  none
  State:
    songs      Song[]   everything from the server (archived included)
    tags       Tag[]    all tags in display order
    loading    boolean  first load running
    loadError  string   message if the server could not be reached
    dragging   boolean  a file is being dragged over the window
    dropError  string   message if a dropped file isn't MusicXML, a PDF or a photo
    (search/filter/sort/grouping live in libraryView.svelte.js)
-->
<script>
  import { onMount } from "svelte";
  import { listImports, listSongs, listTags } from "../api.js";
  import { formatDay } from "../format.js";
  import { isMusicXmlName, isScanName } from "../files.js";
  import {
    pickAndImport,
    startEntry,
    pickAndScan,
    startImport,
    startScanImport,
  } from "../addMusic.svelte.js";
  import {
    clearLibraryFilters,
    libraryView as view,
  } from "../libraryView.svelte.js";

  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();

  let songs = $state([]);
  let tags = $state([]);
  let loading = $state(true);
  let loadError = $state("");
  // PDF/photo imports not saved yet (Phase 2a): shown as a banner with links.
  let unfinishedImports = $state([]);
  let dragging = $state(false);
  let dropError = $state("");

  // The search box element ($state because it only exists once songs load).
  /** @type {HTMLInputElement | undefined} */ let searchBox = $state();

  // How many tags to show in a row before "+N" (keeps rows one line tall).
  const MAX_ROW_TAGS = 3;

  // ---- derived lists (recomputed automatically when inputs change) ----

  /** tag id -> tag, for quick name lookups */
  let tagById = $derived(new Map(tags.map((t) => [t.id, t])));

  /** Songs in play: active ones, plus archived when "Show archived" is on. */
  let pool = $derived(
    view.showArchived ? songs : songs.filter((s) => !s.archived),
  );

  /** Pool narrowed by the search box. */
  let searched = $derived.by(() => {
    const words = view.query.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return pool;
    return pool.filter((song) => {
      // Every word must appear somewhere: title, composer, source, key or a tag.
      const text = [
        song.title,
        song.composer,
        song.source_note,
        song.key_signature,
        ...song.tag_ids.map((id) => tagById.get(id)?.name),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return words.every((w) => text.includes(w));
    });
  });

  /**
   * Filter chips with counts (of the searched songs). Chips with no songs
   * are hidden unless selected, so the row only shows useful choices.
   */
  let chips = $derived.by(() => {
    const list = [{ key: "all", label: "All", count: searched.length }];
    for (const tag of tags) {
      list.push({
        key: `tag:${tag.id}`,
        label: tag.name,
        title: tag.description ?? "",
        count: searched.filter((s) => s.tag_ids.includes(tag.id)).length,
      });
    }
    list.push(
      {
        key: "untagged",
        label: "Untagged",
        count: searched.filter((s) => !s.tag_ids.length).length,
      },
      {
        key: "needs-check",
        label: "Needs check",
        count: searched.filter((s) => s.needs_check).length,
      },
      {
        key: "highlights",
        label: "Has highlights",
        count: searched.filter((s) => s.highlight_count > 0).length,
      },
    );
    return list.filter(
      (c) => c.key === "all" || c.count > 0 || c.key === view.filter,
    );
  });

  /** Searched songs, narrowed by the chosen chip, then sorted. */
  let shown = $derived.by(() => {
    const f = view.filter;
    const list = searched.filter((s) => {
      if (f === "all") return true;
      if (f === "untagged") return !s.tag_ids.length;
      if (f === "needs-check") return s.needs_check;
      if (f === "highlights") return s.highlight_count > 0;
      return s.tag_ids.includes(Number(f.slice(4))); // "tag:3" -> 3
    });
    return list.sort(compareBy[view.sort]);
  });

  /** Sections for "Group by tag": one per tag in tag order, then Untagged. */
  let groups = $derived.by(() => {
    const sections = tags
      .map((tag) => ({
        key: `tag:${tag.id}`,
        label: tag.name,
        songs: shown.filter((s) => s.tag_ids.includes(tag.id)),
      }))
      .filter((g) => g.songs.length);
    const untagged = shown.filter((s) => !s.tag_ids.length);
    if (untagged.length)
      sections.push({ key: "untagged", label: "Untagged", songs: untagged });
    return sections;
  });

  /** Most recently opened active song, for the Continue card. */
  let continueSong = $derived(
    songs
      .filter((s) => !s.archived && s.last_opened_at)
      .sort((a, b) => b.last_opened_at.localeCompare(a.last_opened_at))[0],
  );

  /** Sort functions for the Sort menu. ISO times sort correctly as text. */
  const compareBy = {
    recent: (a, b) =>
      (b.last_opened_at ?? "").localeCompare(a.last_opened_at ?? "") ||
      b.created_at.localeCompare(a.created_at),
    title: (a, b) =>
      a.title.localeCompare(b.title, undefined, { sensitivity: "base" }),
    added: (a, b) => b.created_at.localeCompare(a.created_at),
  };

  // ---- loading ----

  async function load() {
    try {
      [songs, tags] = await Promise.all([listSongs(), listTags()]);
      // Not awaited with the rest: a nice-to-have, never worth an error.
      listImports()
        .then((list) => (unfinishedImports = list))
        .catch(() => {});
      loadError = "";
    } catch (err) {
      loadError = `Could not load the library (${err.message}).`;
    } finally {
      loading = false;
    }
  }

  // ---- small helpers used in the markup ----

  /** Text for the Source column. */
  function sourceText(song) {
    if (song.source_note) return song.source_note;
    if (song.source_kind === "musicxml") return "MusicXML file";
    if (song.source_kind === "pdf" || song.source_kind === "scan")
      return "Scan";
    return "";
  }

  /** Fold or unfold a section when grouped. @param {string} key */
  function toggleSection(key) {
    view.collapsed = view.collapsed.includes(key)
      ? view.collapsed.filter((k) => k !== key)
      : [...view.collapsed, key];
  }

  // ---- keyboard: "/" jumps to search (like many apps) ----

  /** @param {KeyboardEvent} event */
  function onKeydown(event) {
    if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey)
      return;
    const target = /** @type {HTMLElement} */ (event.target);
    // Typing "/" inside a text box should type a slash, not jump.
    if (target.closest("input, textarea, select, [contenteditable], dialog"))
      return;
    event.preventDefault();
    searchBox?.focus();
  }

  // ---- drag a file onto the window to import it ----
  // Browsers send dragenter/dragleave for every child element crossed, so
  // count them: the drag has left the window when the count returns to 0.

  let dragDepth = 0;

  /** True if the drag carries files (not text or a link). */
  const hasFiles = (event) => event.dataTransfer?.types.includes("Files");

  function onDragEnter(event) {
    if (!hasFiles(event)) return;
    event.preventDefault();
    dragDepth += 1;
    dragging = true;
  }
  function onDragOver(event) {
    if (!hasFiles(event)) return;
    event.preventDefault(); // required, or the browser won't allow a drop
    event.dataTransfer.dropEffect = "copy";
  }
  function onDragLeave(event) {
    if (!hasFiles(event)) return;
    dragDepth -= 1;
    if (dragDepth <= 0) {
      dragDepth = 0;
      dragging = false;
    }
  }
  function onDrop(event) {
    if (!hasFiles(event)) return;
    event.preventDefault(); // stop the browser opening the file itself
    dragDepth = 0;
    dragging = false;
    const files = [...event.dataTransfer.files];
    const file = files.find((f) => isMusicXmlName(f.name));
    if (!file) {
      // No MusicXML: a PDF, or photos (one per page), go to the Import screen.
      const scans = files.filter((f) => isScanName(f.name));
      const pdf = scans.find((f) => f.name.toLowerCase().endsWith(".pdf"));
      if (pdf) return startScanImport([pdf]);
      if (scans.length) return startScanImport(scans);
      dropError =
        "That file can’t be imported. Drop a MusicXML file (.musicxml, .mxl), a PDF, or photos (.jpg, .png).";
      return;
    }
    dropError =
      files.length > 1
        ? `Importing ${file.name}. Drop other files one at a time.`
        : "";
    startImport(file);
  }

  onMount(() => {
    load();
  });
</script>

<svelte:window
  onkeydown={onKeydown}
  ondragenter={onDragEnter}
  ondragover={onDragOver}
  ondragleave={onDragLeave}
  ondrop={onDrop}
/>

<div class="screen">
  <h1 class="sr-only">{route.title}</h1>

  {#if loadError}
    <p class="notice warn" role="alert">{loadError}</p>
  {/if}
  {#if dropError}
    <p class="notice warn" role="status">{dropError}</p>
  {/if}
  {#if unfinishedImports.length}
    <p class="notice info imports" role="status">
      <b>Unfinished import{unfinishedImports.length === 1 ? "" : "s"}:</b>
      {#each unfinishedImports.slice(0, 3) as item, i (item.id)}
        {#if i > 0}·{/if}
        <a href={`#/import/${item.id}`}>{item.filename}</a>
        <span class="state">
          ({item.state === "done" ? "ready to check" : item.state})
        </span>
      {/each}
      {#if unfinishedImports.length > 3}
        · <a href="#/import">{unfinishedImports.length - 3} more</a>
      {/if}
    </p>
  {/if}

  {#if loading}
    <p class="muted" role="status">Loading your library…</p>
  {:else if !songs.length && !loadError}
    <!-- Empty state: first run -->
    <section class="card empty">
      <h2>Your library is empty</h2>
      <p class="muted">
        Add a MusicXML file (<b>.musicxml</b> or <b>.mxl</b>) exported from
        MuseScore, Finale, Sibelius or Dorico, or downloaded from a site like
        IMSLP. Or let the app read a <b>PDF</b> or <b>photos</b> of your music. Or
        add a song entry now and attach the music later.
      </p>
      <div class="empty-actions">
        <button class="btn dark" onclick={pickAndImport}>
          Import MusicXML file…
        </button>
        <button class="btn" onclick={pickAndScan}>PDF or photos…</button>
        <button class="btn" onclick={startEntry}>Add song entry…</button>
      </div>
      <p class="muted drop-hint">…or drop a file anywhere on this page.</p>
    </section>
  {:else if songs.length}
    {#if continueSong}
      <section class="card continue" aria-label="Continue">
        <b>Continue</b>
        <span class="continue-text">
          {continueSong.title}
          <span class="muted">
            · opened {formatDay(continueSong.last_opened_at)}
          </span>
          {#if continueSong.last_measure}
            <span class="muted">· m.{continueSong.last_measure}</span>
          {/if}
        </span>
        <!-- Goes to Practice once it exists (Phase 4). -->
        <a class="btn dark" href={`#/song/${continueSong.id}`}>Open song</a>
      </section>
    {/if}

    <div class="toolbar">
      <label class="search">
        <span class="sr-only">Search</span>
        <input
          bind:this={searchBox}
          class="input"
          type="search"
          placeholder="Search title, composer, book, tag   ( / )"
          bind:value={view.query}
        />
      </label>
      <label class="sort">
        <span class="sr-only">Sort</span>
        <select class="input" bind:value={view.sort}>
          <option value="recent">Last opened</option>
          <option value="title">Title A–Z</option>
          <option value="added">Recently added</option>
        </select>
      </label>
      <button
        class="chip"
        aria-pressed={view.groupByTag}
        onclick={() => (view.groupByTag = !view.groupByTag)}
      >
        Group by tag
      </button>
      <button
        class="chip"
        aria-pressed={view.showArchived}
        onclick={() => (view.showArchived = !view.showArchived)}
      >
        Show archived
      </button>
    </div>

    <div class="chips" role="group" aria-label="Filter">
      {#each chips as chip (chip.key)}
        <button
          class="chip"
          aria-pressed={view.filter === chip.key}
          title={chip.title}
          onclick={() => (view.filter = chip.key)}
        >
          {chip.label}
          <span class="count">{chip.count}</span>
        </button>
      {/each}
    </div>

    {#if !shown.length}
      <section class="card empty small">
        <p>No songs match{view.query ? ` “${view.query}”` : ""}.</p>
        <button class="btn small" onclick={clearLibraryFilters}>
          Clear search and filter
        </button>
      </section>
    {:else if view.groupByTag}
      {#each groups as group (group.key)}
        {@const open = !view.collapsed.includes(group.key)}
        <section class="card table">
          <h2 class="group-head">
            <button
              aria-expanded={open}
              onclick={() => toggleSection(group.key)}
            >
              <span class="caret" aria-hidden="true">{open ? "▾" : "▸"}</span>
              {group.label}
              <span class="muted">· {group.songs.length}</span>
            </button>
          </h2>
          {#if open}
            {@render header()}
            {#each group.songs as song (song.id)}
              {@render row(song)}
            {/each}
          {/if}
        </section>
      {/each}
    {:else}
      <section class="card table">
        {@render header()}
        {#each shown as song (song.id)}
          {@render row(song)}
        {/each}
      </section>
    {/if}
  {/if}
</div>

{#if dragging}
  <div class="drop-overlay" aria-hidden="true">
    <div class="drop-box">Drop to import MusicXML, a PDF or photos</div>
  </div>
{/if}

<!-- Column headings, shared by the flat list and each group. -->
{#snippet header()}
  <div class="grid head" aria-hidden="true">
    <span>Title</span><span>Tags</span><span>Source</span><span>
      Last opened
    </span>
  </div>
{/snippet}

<!-- One song row; the whole row is a link to its Song screen. -->
{#snippet row(song)}
  <a class="grid row" class:archived={song.archived} href={`#/song/${song.id}`}>
    <span class="title-cell">
      <span class="title">{song.title}</span>
      {#if song.composer}<span class="muted composer">
          {song.composer}
        </span>{/if}
    </span>
    <span class="tags-cell">
      {#each song.tag_ids.slice(0, MAX_ROW_TAGS) as id (id)}
        <span class="tag-label">{tagById.get(id)?.name}</span>
      {/each}
      {#if song.tag_ids.length > MAX_ROW_TAGS}
        <span class="muted">+{song.tag_ids.length - MAX_ROW_TAGS}</span>
      {/if}
    </span>
    <span class="source-cell">
      {#if song.archived}<span class="tag-label">Archived</span>{/if}
      {#if song.needs_check}<span class="check">needs check</span>{/if}
      <span class="muted">{sourceText(song)}</span>
      {#if !song.has_score}<span class="muted no-music">no music yet</span>{/if}
    </span>
    <span class="muted">{formatDay(song.last_opened_at)}</span>
  </a>
{/snippet}

<style>
  /* --- Continue card (moved to the top: the most-used action) --- */
  .continue {
    padding: 12px 18px;
    display: flex;
    gap: 14px;
    align-items: center;
  }
  .continue-text {
    font-size: 14px;
    min-width: 0;
  }
  .continue .btn {
    margin-left: auto;
  }

  /* --- Toolbar + chips --- */
  .toolbar {
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
  }
  .search {
    flex: 1 1 280px;
    display: flex;
  }
  .sort select {
    width: auto;
    height: 36px;
    padding: 0 10px;
    font-size: 13px;
    font-weight: 600;
  }
  .chips {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
  }

  /* --- Table (CSS grid, same column widths for header and rows) --- */
  .table {
    overflow: hidden;
  }
  .grid {
    display: grid;
    grid-template-columns:
      minmax(0, 3fr)
      minmax(0, 2.2fr)
      minmax(0, 2fr)
      minmax(0, 1fr);
    gap: 12px;
    align-items: center;
    padding: 10px 18px;
  }
  .head {
    font-size: 12px;
    font-weight: 600;
    color: var(--muted);
    background: var(--surface-alt);
  }
  .row {
    padding: 12px 18px;
    border-top: 1px solid var(--row-border);
    color: var(--ink);
    text-decoration: none;
    font-size: 13px;
  }
  .row:hover {
    background: var(--surface-alt);
    color: var(--ink);
  }
  .row.archived .title {
    color: var(--muted);
  }
  .title-cell,
  .source-cell {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }
  .source-cell {
    flex-direction: row;
    flex-wrap: wrap;
    gap: 4px 8px;
    align-items: center;
  }
  .title {
    font-size: 15px;
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .composer {
    font-size: 12px;
  }
  .tags-cell {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    align-items: center;
  }
  .check {
    color: var(--sharp);
    font-weight: 600;
  }
  .no-music {
    font-style: italic;
  }

  /* --- Group headings --- */
  .group-head {
    margin: 0;
    font-size: 15px;
  }
  .group-head button {
    width: 100%;
    padding: 12px 18px;
    border: none;
    background: none;
    font: inherit;
    font-weight: 700;
    color: var(--ink);
    text-align: left;
    display: flex;
    gap: 8px;
    align-items: center;
    cursor: pointer;
  }
  .caret {
    width: 12px;
  }

  /* --- Empty states --- */
  .empty {
    max-width: 640px;
    margin: 40px auto;
    padding: 28px 32px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .empty h2 {
    margin: 0;
    font-size: 22px;
  }
  .empty p {
    margin: 0;
    line-height: 1.5;
  }
  .empty.small {
    margin: 0;
    max-width: none;
    padding: 18px;
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
  }
  .empty-actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }
  .imports .state {
    font-size: 12px;
  }
  .drop-hint {
    font-size: 13px;
  }

  /* --- Drag-and-drop overlay --- */
  .drop-overlay {
    position: fixed;
    inset: 0;
    z-index: 30;
    background: rgba(11, 107, 107, 0.12);
    display: flex;
    align-items: center;
    justify-content: center;
    pointer-events: none; /* the window still receives the drop */
  }
  .drop-box {
    padding: 28px 40px;
    border: 2px dashed var(--accent);
    border-radius: var(--radius-card);
    background: var(--surface);
    color: var(--accent);
    font-size: 18px;
    font-weight: 700;
  }

  /* Narrow window: hide the Tags and Source columns. */
  @media (max-width: 760px) {
    .grid {
      grid-template-columns: minmax(0, 1fr) auto;
    }
    .grid > :nth-child(2),
    .grid > :nth-child(3) {
      display: none;
    }
  }
</style>
