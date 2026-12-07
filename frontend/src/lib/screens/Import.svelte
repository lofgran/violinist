<!--
  Import.svelte — bring in a PDF or photos of sheet music (Phase 2a).
  Mockup: Import. Addresses: #/import (start) and #/import/<id> (one import).

  Steps (shown along the top, like the mockup):
    1 Upload        a PDF (a whole book is fine) or photos, one per page
    2 Pages         pick the pages of one piece (skipped for 1 page / photos)
    3 Read          homr reads them; progress bar per page and line. The
                    first import also downloads homr's models (~130 MB),
                    with its own progress bar.
    4 Songs found   "Found 2 songs on p.10": one row per song (a gap for
                    a title, a new page with a title, a final bar line).
                    Rename, join, split or skip here; "Check ›" opens one.
    5 Check         that song's problem spots in a slider, one at a time:
                    ● Original scan above ● App's reading, ✓ Looks right /
                    ✗ Wrong (auto-advances). The server already repaired what
                    it could (misread triplets and time signatures, beams).
    6 Details       title, composer, source, tags, my part → Save this song.
                    Back to Songs found with it ticked, next song highlighted;
                    the last one opens the song (or the Library).

  Reading runs on the server, so you can leave this screen and come back
  (the start screen lists unfinished imports).

  Props:
    route   object  this screen's entry from routes.js
    params  object  {id} for #/import/<id>, {} for #/import
  State:
    job        object|null  the import (from the server), refreshed while reading
    xml        string|null  music read so far (kept lines), for the Check step
    upload     object|null  {name, fraction} while files are being sent
    reader     object|null  {models_ready, download_mb}
    unfinished object[]     imports not saved yet (start screen)
    tags       Tag[]        for the tag picker
    form       object       title, composer, source_note, tag_ids, my_part_id
    titleEdits  object      typed song titles by source key of the song's
                            first measure (keys survive re-numbering after
                            a save or a split)
    active      number      which song is being checked / saved, 0-based
    stage       string      "songs" | "check" | "details" (steps 4–6)
    savedNote   string      "Saved “…”" after saving one song of several
    busy       string       "" | "starting" | "saving" | "updating"
    error      string       message to show
    dragging   boolean      files dragged over the start screen
-->
<script>
  import { onMount } from "svelte";
  import CheckView from "../components/CheckView.svelte";
  import PagePicker from "../components/PagePicker.svelte";
  import ProgressBar from "../components/ProgressBar.svelte";
  import ReadingProgress from "../components/ReadingProgress.svelte";
  import TagPicker from "../components/TagPicker.svelte";
  import {
    deleteImport,
    getImport,
    getImportScore,
    getReaderStatus,
    importPageUrl,
    listImports,
    listTags,
    markKeys,
    saveImport,
    startImport,
    stopImport,
    updateImport,
    uploadScan,
  } from "../api.js";
  import { addMusic, pickAndScan } from "../addMusic.svelte.js";
  import { isScanName } from "../files.js";
  import { formatWhen } from "../format.js";
  import { navigate } from "../router.svelte.js";

  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();

  let job = $state(null);
  let xml = $state(null);
  let upload = $state(null);
  let reader = $state(null);
  let unfinished = $state([]);
  let tags = $state([]);
  let form = $state({
    title: "",
    composer: "",
    source_note: "",
    tag_ids: [],
    my_part_id: null,
  });
  let titleEdits = $state({});
  let active = $state(0);
  let stage = $state("songs");
  let savedNote = $state("");
  let busy = $state("");
  let error = $state("");
  let dragging = $state(false);

  // How often to ask the server for progress while reading, in ms.
  const POLL_MS = 1000;
  const RUNNING = ["queued", "downloading", "reading"];

  // Which step is current (1-5), for the step bar.
  let step = $derived.by(() => {
    if (!job) return 1;
    if (job.state === "choosing" || job.state === "stopped") return 2;
    if (job.state === "failed") return 2;
    if (RUNNING.includes(job.state)) return 3;
    if (busy === "saving") return 6;
    return { songs: 4, check: 5, details: 6 }[stage];
  });
  const STEPS = [
    "Upload",
    "Choose pages",
    "Read music",
    "Songs found",
    "Check",
    "Details & save",
  ];

  let parts = $derived(job?.result?.metadata?.parts ?? []);
  let pieces = $derived(job?.result?.pieces ?? null);
  // Suggested places to split that are not in use yet ("possible").
  let offered = $derived(
    pieces
      ? pieces.suggested.filter((s) => !pieces.starts.includes(s.start_measure))
      : [],
  );

  // Songs in this import: [{first, last, key, title}], and the one shown.
  let songList = $derived(
    pieces && job?.result
      ? pieces.ranges.map(([first, last], i) => {
          const key = keyOf(first);
          return {
            first,
            last,
            key,
            title: titleEdits[key] ?? pieces.titles[i] ?? "",
          };
        })
      : [],
  );
  let current = $derived(songList[Math.min(active, songList.length - 1)]);

  // Lines of the current song. A left-out line (no measures) belongs with
  // the song of the line before it, so you can tick it back in there.
  let songLines = $derived.by(() => {
    if (!current) return [];
    const shown = [];
    let owner = 0; // first measure of the song the previous line was in
    for (const line of job.result.lines) {
      if (line.saved) continue;
      if (line.included) owner = songStartOf(line.first_measure);
      if (
        (line.included ? songStartOf(line.first_measure) : owner || 1) ===
        current.first
      )
        shown.push(line);
    }
    return shown;
  });
  let songFlags = $derived(
    current
      ? job.result.flags.filter(
          (f) => current.first <= f.measure && f.measure <= current.last,
        )
      : [],
  );

  /** First measure of the song a measure belongs to. */
  function songStartOf(measure) {
    const song = songList.find((s) => s.first <= measure && measure <= s.last);
    return song ? song.first : 1;
  }

  /** Type a title for the current song. */
  function setTitle(value, song = current) {
    titleEdits = { ...titleEdits, [song.key]: value };
  }

  /** Measures of a song still to check (open or marked ✗). */
  const toCheck = (song) =>
    job.result.flags.filter(
      (f) => song.first <= f.measure && f.measure <= song.last && !f.ok,
    ).length;

  /** Open song `index` at the Check step. */
  function openSong(index) {
    active = index;
    stage = "check";
    savedNote = "";
    window.scrollTo(0, 0);
  }

  /** Source key of the first measure of a measure number (for "breaks"). */
  function keyOf(measure) {
    for (const line of job.result.lines) {
      if (
        line.included &&
        line.first_measure <= measure &&
        measure <= line.last_measure
      )
        return line.source_keys[measure - line.first_measure];
    }
    return null;
  }

  /** Send the new list of song starts (measure numbers). */
  async function setStarts(starts) {
    busy = "updating";
    try {
      job = await updateImport(job.id, {
        breaks: starts.map(keyOf).filter(Boolean),
      });
      await loadScore(); // time signatures are voted per song
    } catch (err) {
      error = err.message;
    } finally {
      busy = "";
    }
  }

  /** "New song starts here" on a line, or Split / Join in the panel. */
  function setPieceStart(measure, on) {
    const starts = pieces.starts.filter((m) => m !== measure);
    setStarts(on ? [...starts, measure] : starts);
  }

  onMount(() => {
    let timer = null;
    (async () => {
      tags = await listTags().catch(() => []);
      if (params.id) {
        await refresh();
      } else {
        reader = await getReaderStatus().catch(() => null);
        unfinished = await listImports().catch(() => []);
      }
    })();
    // Poll while the server is reading; quiet otherwise.
    timer = setInterval(() => {
      if (job && RUNNING.includes(job.state)) refresh();
    }, POLL_MS);
    return () => clearInterval(timer);
  });

  // Files chosen in the "+ Add Music" menu or dropped on the Library wait
  // in addMusic.scanFiles; take them and upload (also when already here).
  $effect(() => {
    if (params.id || !addMusic.scanFiles.length) return;
    const files = addMusic.scanFiles;
    addMusic.scanFiles = [];
    sendFiles(files);
  });

  /** Upload files, then open the new import (replacing #/import in history). */
  async function sendFiles(files) {
    error = "";
    const pdf = files.find((f) => f.name.toLowerCase().endsWith(".pdf"));
    const chosen = pdf ? [pdf] : files.filter((f) => isScanName(f.name));
    if (!chosen.length) {
      error = "Choose a PDF, or photos (.jpg, .png) of the music.";
      return;
    }
    upload = {
      name: chosen.length === 1 ? chosen[0].name : `${chosen.length} photos`,
      fraction: 0,
    };
    try {
      const created = await uploadScan(chosen, (f) => (upload.fraction = f));
      upload = null;
      // One page (or photos): nothing to choose, start reading right away.
      if (created.page_count === 1 || created.source_type === "photos") {
        const all = Array.from({ length: created.page_count }, (_, i) => i + 1);
        await startImport(created.id, all);
      }
      location.replace(`#/import/${created.id}`);
    } catch (err) {
      upload = null;
      error = err.message;
    }
  }

  /** Reload the import from the server (and the music once it's read). */
  async function refresh() {
    const wasDone = job?.state === "done";
    try {
      job = await getImport(params.id);
    } catch (err) {
      error =
        err.status === 404
          ? "This import is gone (saved or discarded)."
          : `Couldn’t load the import (${err.message}).`;
      job = null;
      return;
    }
    if (job.state === "done" && !wasDone) {
      fillForm();
      await loadScore();
    }
  }

  /** Get the music read so far (kept lines). */
  async function loadScore() {
    xml = null; // strips show "Drawing…" until the new score arrives
    try {
      xml = await getImportScore(job.id);
    } catch (err) {
      error = `Couldn’t load the music (${err.message}).`;
    }
  }

  /** First time the reading is done: fill the details from what was read. */
  function fillForm() {
    const meta = job.result.metadata;
    const pages = job.pages;
    form.composer = form.composer || meta.composer || "";
    form.source_note =
      form.source_note ||
      `${job.filename} · ${pages.length === 1 ? `p.${pages[0]}` : `pp.${pages[0]}–${pages.at(-1)}`}`;
    form.my_part_id = form.my_part_id || meta.my_part_id;
  }

  /** Step 2 → 3: read the chosen pages. */
  async function start(pages) {
    busy = "starting";
    error = "";
    try {
      job = await startImport(job.id, pages);
      xml = null;
    } catch (err) {
      error = err.message;
    } finally {
      busy = "";
    }
  }

  async function stop() {
    try {
      job = await stopImport(job.id);
    } catch (err) {
      error = err.message;
    }
  }

  /** Tick / untick a line (rebuilds the music without it). */
  async function toggleLine(line, included) {
    const excluded = job.excluded_lines.filter(
      ([p, i]) => !(p === line.page && i === line.index),
    );
    if (!included) excluded.push([line.page, line.index]);
    busy = "updating";
    try {
      job = await updateImport(job.id, { excluded_lines: excluded });
      await loadScore();
    } catch (err) {
      error = err.message;
    } finally {
      busy = "";
    }
  }

  /** ✓ / ✗ / un-mark some measures (from the slider or All lines). */
  async function mark(flags, state) {
    const { ok, wrong } = markKeys(
      job.ok_keys,
      job.wrong_keys ?? [],
      flags,
      state,
    );
    try {
      job = await updateImport(job.id, { ok_keys: ok, wrong_keys: wrong });
    } catch (err) {
      error = err.message;
    }
  }

  /** Step 6: save the current song; back to Songs found if any are left. */
  async function save() {
    const title = current.title.trim();
    if (!title) {
      error = "Please give this song a title.";
      return;
    }
    busy = "saving";
    error = "";
    savedNote = "";
    const index = songList.indexOf(current);
    const savedBefore = job.saved_songs?.length ?? 0;
    try {
      const { songs, remaining } = await saveImport(job.id, {
        ...form,
        title,
        piece: index,
      });
      if (!remaining) {
        // Only song of the import: open it. Several saved: the Library.
        navigate(savedBefore ? "/library" : `/song/${songs[0].id}`);
        return;
      }
      savedNote = `Saved “${songs[0].title}”.`;
      job = await getImport(job.id);
      active = Math.min(index, job.result.pieces.ranges.length - 1);
      stage = "songs";
      await loadScore();
    } catch (err) {
      error = err.message;
    } finally {
      busy = "";
    }
  }

  /** Leave a song out (unticks its lines). */
  async function skipSong(index = active) {
    active = index;
    const lines = songLines.filter((l) => l.included);
    if (songList.length === 1) {
      // Last one left after saving others: the import is finished.
      await deleteImport(job.id).catch(() => {});
      navigate("/library");
      return;
    }
    busy = "updating";
    savedNote = "";
    try {
      job = await updateImport(job.id, {
        excluded_lines: [
          ...job.excluded_lines,
          ...lines.map((l) => [l.page, l.index]),
        ],
      });
      active = Math.min(active, job.result.pieces.ranges.length - 1);
      stage = "songs";
      await loadScore();
    } catch (err) {
      error = err.message;
    } finally {
      busy = "";
    }
  }

  async function discard() {
    try {
      await deleteImport(job.id);
      navigate("/library");
    } catch (err) {
      error = err.message;
    }
  }

  // Start screen: drop a PDF / photos anywhere.
  function onDrop(event) {
    if (params.id || !event.dataTransfer?.files?.length) return;
    event.preventDefault();
    dragging = false;
    sendFiles([...event.dataTransfer.files]);
  }
  function onDragOver(event) {
    if (params.id || !event.dataTransfer?.types.includes("Files")) return;
    event.preventDefault();
    dragging = true;
  }
</script>

<svelte:window
  ondragover={onDragOver}
  ondragleave={() => (dragging = false)}
  ondrop={onDrop}
/>

<div class="screen">
  <h1 class="sr-only">{route.title}</h1>

  <!-- Step bar (mockup: Upload → Recognize → Check + fix → Save) -->
  <ol class="steps" aria-label="Import steps">
    {#each STEPS as name, i (name)}
      {@const n = i + 1}
      <li
        class:done={n < step}
        class:now={n === step}
        aria-current={n === step ? "step" : undefined}
      >
        <span class="dot">{n < step ? "✓" : n}</span>
        {name}
      </li>
    {/each}
  </ol>

  {#if error}<p class="notice warn" role="alert">{error}</p>{/if}

  {#if upload}
    <!-- 1. Uploading -->
    <section class="card box">
      <h2>Uploading {upload.name}…</h2>
      <ProgressBar fraction={upload.fraction} label="Uploading" size="small" />
    </section>
  {:else if !params.id}
    <!-- 1. Start screen -->
    <section class="card box start" class:dragging>
      <h2>Import a PDF or photos</h2>
      <p class="muted">
        A PDF of a book or piece, or photos of the pages (one photo per page).
        The app reads the music with <b>homr</b>, then you check it line by line
        against the scan. Works best on clear, straight, printed music.
      </p>
      <div class="row">
        <button class="btn dark" onclick={pickAndScan}>
          Choose PDF or photos…
        </button>
        <span class="muted">…or drop them anywhere on this page.</span>
      </div>
      {#if reader && !reader.models_ready}
        <p class="notice info">
          The first import downloads the music reader (about {reader.download_mb}
          MB, once). A progress bar shows while it downloads.
        </p>
      {/if}
    </section>

    {#if unfinished.length}
      <section class="card box">
        <h2>Unfinished imports</h2>
        <ul class="unfinished">
          {#each unfinished as item (item.id)}
            <li>
              <a href={`#/import/${item.id}`}>{item.filename}</a>
              <span class="muted">
                {item.pages?.length
                  ? `pages ${item.pages.join(", ")} · `
                  : ""}{item.state}
                · {formatWhen(item.updated_at)}
              </span>
            </li>
          {/each}
        </ul>
      </section>
    {/if}
  {:else if !job}
    {#if !error}<p class="muted" role="status">Loading…</p>{/if}
  {:else if job.state === "choosing" || job.state === "stopped" || job.state === "failed"}
    <!-- 2. Choose pages -->
    {#if job.state !== "choosing" && job.error}
      <p class="notice warn" role="status">{job.error}</p>
    {/if}
    <PagePicker
      {job}
      seconds={job.seconds_per_page ?? 25}
      busy={busy === "starting"}
      onstart={start}
    />
    <div class="row end">
      <button class="btn" onclick={discard}>Discard this import</button>
    </div>
  {:else if RUNNING.includes(job.state)}
    <!-- 3. Reading -->
    <ReadingProgress {job} onstop={stop} />
  {:else if job.result && stage === "songs"}
    <!-- 4. Songs found -->
    <section class="card box songs" aria-labelledby="songs-title">
      <h2 id="songs-title">
        {#if job.saved_songs?.length}
          {songList.length} more song{songList.length === 1 ? "" : "s"} to import
        {:else}
          Found {songList.length} song{songList.length === 1 ? "" : "s"}
        {/if}
        <span class="muted">
          · {job.filename}, page{job.pages.length === 1 ? "" : "s"}
          {job.pages.join(", ")}
        </span>
      </h2>
      <p class="muted small">
        Check each song against the scan, then save it. Fix the split here first
        if a song is cut in two or two songs are joined.
        {#if Object.values(job.page_status).some((s) => s.status === "skipped")}
          Skipped (no music found): {Object.entries(job.page_status)
            .filter(([, s]) => s.status === "skipped")
            .map(([p]) => `p.${p}`)
            .join(", ")}.
        {/if}
      </p>
      {#if savedNote}
        <p class="notice info" role="status">{savedNote}</p>
      {/if}
      <ol class="song-list">
        {#each job.saved_songs ?? [] as saved (saved.id)}
          <li class="song-row saved">
            <span class="num">✓</span>
            <span class="song-title">{saved.title}</span>
            <span class="muted small">Saved</span>
            <a class="btn small" href={`#/song/${saved.id}`}>Open</a>
          </li>
        {/each}
        {#each songList as song, i (song.first)}
          {@const left = toCheck(song)}
          <li class="song-row" class:next={i === active}>
            <span class="num">{(job.saved_songs?.length ?? 0) + i + 1}</span>
            <input
              class="input song-title"
              aria-label={`Title of song ${i + 1}`}
              maxlength="200"
              placeholder="Title"
              value={song.title}
              oninput={(e) => setTitle(e.currentTarget.value, song)}
            />
            <span class="muted small">m.{song.first}–{song.last}</span>
            <span class="small" class:todo={left}>
              {left ? `${left} to check` : "✓ adds up"}
            </span>
            <span class="row-actions">
              {#if i > 0}
                <button
                  class="link-btn small"
                  onclick={() => setPieceStart(song.first, false)}
                  disabled={busy !== ""}
                  title="Join with the song above"
                >
                  Join ↑
                </button>
              {/if}
              <button
                class="link-btn small"
                onclick={() => skipSong(i)}
                disabled={busy !== "" ||
                  (songList.length === 1 && !job.saved_songs?.length)}
              >
                Skip
              </button>
              <button
                class="btn small"
                class:dark={i === active}
                onclick={() => openSong(i)}
              >
                Check ›
              </button>
            </span>
            {#each offered.filter((o) => song.first < o.start_measure && o.start_measure <= song.last) as item (item.start_measure)}
              <p class="small offer">
                Maybe a new song at m.{item.start_measure} ({item.reason}).
                <button
                  class="link-btn"
                  onclick={() => setPieceStart(item.start_measure, true)}
                  disabled={busy !== ""}
                >
                  Split here
                </button>
              </p>
            {/each}
          </li>
        {/each}
      </ol>
      <div class="row split">
        {#if !job.saved_songs?.length}
          <button
            class="btn small"
            onclick={() => (job = { ...job, state: "choosing" })}
          >
            ‹ Choose other pages
          </button>
        {/if}
        <button class="btn small" onclick={discard}>
          {job.saved_songs?.length ? "Discard the rest" : "Discard import"}
        </button>
      </div>
    </section>
  {:else if job.result && stage === "check"}
    <!-- 5. Check one song -->
    <div class="stage-head">
      <button class="btn small" onclick={() => (stage = "songs")}>
        ‹ Songs
      </button>
      <h2>
        {current.title || "Untitled"}
        <span class="muted">
          · song {songList.indexOf(current) + 1} of {songList.length} · m.{current.first}–{current.last}
        </span>
      </h2>
      <button class="btn small dark" onclick={() => (stage = "details")}>
        Details ›
      </button>
    </div>
    {#key current.first}
      <CheckView
        lines={songLines}
        flags={songFlags}
        {xml}
        pageUrl={(page) => importPageUrl(job.id, page)}
        pieceStarts={pieces?.starts ?? []}
        ontoggle={toggleLine}
        onpiece={(line, on) => setPieceStart(line.first_measure, on)}
        onmark={mark}
        ondone={() => (stage = "details")}
        doneLabel="Next: song details ›"
      />
    {/key}
  {:else if job.result}
    <!-- 6. Details & save -->
    <div class="stage-head">
      <button class="btn small" onclick={() => (stage = "check")}>
        ‹ Check
      </button>
      <h2>
        Details
        <span class="muted">
          · song {songList.indexOf(current) + 1} of {songList.length} · m.{current.first}–{current.last}
        </span>
      </h2>
    </div>
    <section class="card box details" aria-label="Song details">
      {#if songFlags.length}
        {@const wrong = songFlags.filter((f) => f.wrong).length}
        {@const open = songFlags.filter((f) => !f.ok && !f.wrong).length}
        <p class="check-sum small" class:todo={wrong || open}>
          {#if !wrong && !open}
            ✓ Every spot checked and looks right.
          {:else}
            {wrong
              ? `✗ ${wrong} measure${wrong === 1 ? "" : "s"} to fix`
              : ""}{wrong && open ? " · " : ""}{open
              ? `${open} not checked yet`
              : ""}: the song will show “Needs check” until they’re fixed
            (Editor, Phase 2b) or marked right.
          {/if}
        </p>
      {/if}
      <label class="field">
        Title
        <input
          class="input"
          maxlength="200"
          placeholder="e.g. Song of the Wind"
          value={current.title}
          oninput={(e) => setTitle(e.currentTarget.value)}
        />
      </label>
      <label class="field">
        Composer
        <input class="input" maxlength="200" bind:value={form.composer} />
      </label>
      <label class="field">
        Book / source
        <input
          class="input"
          maxlength="200"
          placeholder={`${job.filename} · p.${job.pages.join(", ")}`}
          bind:value={form.source_note}
        />
      </label>
      {#if parts.length > 1}
        <label class="field">
          My part
          <select class="input" bind:value={form.my_part_id}>
            {#each parts as part (part.id)}
              <option value={part.id}>{part.name}</option>
            {/each}
          </select>
        </label>
      {/if}
      <div class="field">
        Tags
        <TagPicker
          {tags}
          selected={form.tag_ids}
          onchange={(ids) => (form.tag_ids = ids)}
          oncreate={(tag) => (tags = [...tags, tag])}
        />
      </div>
      <p class="muted small">
        Composer, source and tags carry over to the next song.
      </p>
      <div class="row split">
        <button
          class="link-btn small"
          onclick={() => skipSong()}
          disabled={busy !== "" ||
            (songList.length === 1 && !job.saved_songs?.length)}
        >
          Don’t import this song
        </button>
        <button
          class="btn dark"
          disabled={busy !== "" || !job.result.kept_measures}
          onclick={save}
        >
          {busy === "saving"
            ? "Saving…"
            : songList.length > 1
              ? "Save this song"
              : "Save to library"}
        </button>
      </div>
    </section>
  {:else}
    <p class="notice warn">{job.error ?? "Nothing was read."}</p>
  {/if}
</div>

<style>
  /* --- 4. Songs found --- */
  .song-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .song-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    padding: 8px 10px;
    border: 1px solid var(--border);
    border-radius: var(--radius-btn);
  }
  .song-row.next {
    border-color: var(--ink);
  }
  .song-row.saved {
    background: var(--hover);
  }
  .song-row .num {
    width: 24px;
    height: 24px;
    flex: none;
    display: grid;
    place-items: center;
    border-radius: 50%;
    background: var(--hover);
    font-size: 12px;
    font-weight: 700;
  }
  .song-row.saved .num {
    background: var(--accent);
    color: var(--surface);
  }
  .song-row .song-title {
    flex: 1;
    min-width: 180px;
    font-weight: 600;
  }
  .song-row .offer {
    flex-basis: 100%;
    margin: 0 0 0 34px;
  }
  .row-actions {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .row-actions .link-btn {
    align-self: center; /* line up with the Check › button */
  }
  .todo {
    color: var(--sharp);
    font-weight: 600;
  }
  /* --- 5/6. Header above the Check and Details steps --- */
  .stage-head {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .stage-head h2 {
    margin: 0 auto 0 0;
    font-size: 18px;
  }
  .stage-head h2 .muted {
    font-size: 14px;
    font-weight: 400;
  }
  .details {
    max-width: 640px;
  }
  .check-sum {
    margin: 0;
    color: var(--accent);
    font-weight: 600;
  }
  .steps {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 8px 22px;
    align-items: center;
  }
  .steps li {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    font-weight: 600;
    color: var(--muted);
  }
  .steps li.now {
    color: var(--ink);
  }
  .dot {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: var(--hover);
    color: var(--muted);
    font-size: 13px;
  }
  .steps li.done .dot {
    background: var(--accent);
    color: var(--surface);
  }
  .steps li.now .dot {
    background: var(--ink);
    color: var(--surface);
  }
  .box {
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .box h2 {
    margin: 0;
    font-size: 16px;
  }
  .box p {
    margin: 0;
  }
  .start {
    max-width: 760px;
    border-style: dashed;
    border-width: 2px;
  }
  .start.dragging {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .row {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .row.end {
    justify-content: flex-end;
  }
  .row.split {
    justify-content: space-between;
  }
  .unfinished {
    margin: 0;
    padding-left: 18px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .unfinished span {
    font-size: 13px;
  }
  .small {
    font-size: 12px;
    line-height: 1.45;
  }
  .wide {
    width: 100%;
    justify-content: center;
  }
  select.input {
    padding-right: 8px;
  }
  .offer {
    margin: 0;
  }
  /* Small text-style button (inside panels). */
  .link-btn {
    align-self: flex-start;
    border: none;
    background: none;
    padding: 0;
    font: inherit;
    font-size: 12px;
    font-weight: 600;
    color: var(--accent);
    text-decoration: underline;
    cursor: pointer;
  }
</style>
