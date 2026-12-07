<!--
  Song.svelte — one song: score preview, details + tags, lesson notes.
  Mockup: Song. Address: #/song/<id>.

  Layout (like the mockup):
    Header   ‹ Library · title · Song | Practice | Review tabs ·
             Edit score · Export ▾ · ⋯ (attach/replace score, archive, delete)
    Left     Score card (Verovio, all pages) · Lesson notes
    Right    Details (edit, tags) · Recordings & highlights (Phase 4)

  Opening this screen tells the server, so the Library's "Last opened"
  and Continue card stay current.

  Archived songs show a banner with Unarchive and Delete forever.

  PDF/photo imports (Phase 2a) with measures still to check show a
  "Needs check" banner linking to #/song/<id>/check. Scores with 2+ parts
  get "My part" (saved on the song) and a My part / All parts switch.
  "Delete…" (⋯ menu, any song) and "Delete forever" (archived banner) ask first.

  Props:
    route   object  this screen's entry from routes.js
    params  object  {id} from the address, e.g. #/song/3 -> {id: "3"}
  State:
    song          Song|null    the song (null while loading)
    tags          Tag[]        all tags
    xml           string|null  the score's MusicXML (null = no music yet)
    pageCount     number       pages drawn by Verovio
    loadError     string       message if loading failed (e.g. not found)
    actionError   string       message if an action (archive, attach) failed
    confirmDelete boolean      "Delete forever?" dialog open
    partView      string       "mine" | "all" (scores with 2+ parts; not saved)
    splitting     boolean      "Split song" dialog open
    splitDone     object|null  {second: Song} after a split, for the notice
-->
<script>
  import { onMount } from "svelte";
  import Dialog from "../components/Dialog.svelte";
  import LessonNotes from "../components/LessonNotes.svelte";
  import Menu from "../components/Menu.svelte";
  import ScoreView from "../components/ScoreView.svelte";
  import SongDetailsCard from "../components/SongDetailsCard.svelte";
  import SplitSongDialog from "../components/SplitSongDialog.svelte";
  import {
    deleteSong,
    exportUrl,
    getScore,
    getSong,
    listTags,
    markOpened,
    replaceScore,
    updateSong,
  } from "../api.js";
  import { pickAndScan } from "../addMusic.svelte.js";
  import { chooseMusicXmlFile } from "../files.js";
  import { formatTempo } from "../format.js";
  import { navigate } from "../router.svelte.js";
  import { countMeasures, keepParts, listParts } from "../score/render.js";

  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();

  let song = $state(null);
  let tags = $state([]);
  let xml = $state(null);
  let pageCount = $state(0);
  let loadError = $state("");
  let actionError = $state("");
  let confirmDelete = $state(false);
  let partView = $state("mine");
  let splitting = $state(false);
  let splitDone = $state(null);

  // Parts in the score; "my part" = the saved choice, else the first part.
  let parts = $derived(xml ? listParts(xml) : []);
  let myPart = $derived(
    parts.find((p) => p.id === song?.my_part_id)?.id ?? parts[0]?.id,
  );
  // What the score card draws: only my part, or everything.
  let shownXml = $derived(
    xml && parts.length > 1 && partView === "mine"
      ? keepParts(xml, [myPart])
      : xml,
  );
  let fromScan = $derived(
    song?.source_kind === "pdf" || song?.source_kind === "scan",
  );

  // Score card's grey summary: "3 pages · 32 measures · D major · ♩ = 72 target".
  let scoreFacts = $derived.by(() => {
    if (!song) return "";
    const facts = [];
    if (pageCount) facts.push(`${pageCount} page${pageCount === 1 ? "" : "s"}`);
    if (xml) {
      const measures = countMeasures(xml);
      facts.push(`${measures} measure${measures === 1 ? "" : "s"}`);
    }
    if (song.key_signature) facts.push(song.key_signature);
    if (song.target_tempo_bpm)
      facts.push(`${formatTempo(song.target_tempo_bpm)} target`);
    return facts.join(" · ");
  });

  // "Export ▾" menu. Downloads work by visiting the export address: the
  // server answers "save as file", so the page itself doesn't change.
  let exportItems = $derived([
    {
      label: "MusicXML (.musicxml)",
      hint: song?.has_score ? "opens in any notation app" : "no music yet",
      disabled: !song?.has_score,
      onselect: () => (window.location.href = exportUrl(song.id, "musicxml")),
    },
    {
      label: "Compressed MusicXML (.mxl)",
      hint: song?.has_score ? "smaller file" : "no music yet",
      disabled: !song?.has_score,
      onselect: () => (window.location.href = exportUrl(song.id, "mxl")),
    },
    { label: "Marked PDF", hint: "Phase 6", disabled: true },
  ]);

  // "⋯" menu: less common actions, short labels (no hints: they wrapped).
  let moreItems = $derived([
    ...(fromScan
      ? [
          {
            label: "Check scan",
            onselect: () => navigate(`/song/${song.id}/check`),
          },
        ]
      : []),
    ...(song?.has_score
      ? [{ label: "Split song", onselect: () => (splitting = true) }]
      : []),
    {
      label: song?.has_score ? "Replace score" : "Attach music",
      onselect: attachScore,
    },
    song?.archived
      ? { label: "Unarchive", onselect: () => setArchived(false) }
      : { label: "Archive", onselect: () => setArchived(true) },
    { label: "Delete…", danger: true, onselect: () => (confirmDelete = true) },
  ]);

  async function load() {
    try {
      [song, tags] = await Promise.all([getSong(params.id), listTags()]);
    } catch (err) {
      loadError =
        err.status === 404 || err.status === 422
          ? "This song isn’t in your library."
          : `Could not load the song (${err.message}).`;
      return;
    }
    if (song.has_score) {
      try {
        xml = await getScore(song.id);
      } catch (err) {
        actionError = `Could not load the score (${err.message}).`;
      }
    }
    // Not awaited: "last opened" is nice to have, never worth an error.
    markOpened(song.id).catch(() => {});
  }

  /** Pick a MusicXML file and attach it (or replace the current score). */
  async function attachScore() {
    const file = await chooseMusicXmlFile();
    if (!file) return;
    actionError = "";
    try {
      song = await replaceScore(song.id, file);
      pageCount = 0;
      xml = await getScore(song.id);
    } catch (err) {
      actionError = err.message;
    }
  }

  /** After a split: show the shorter score here and a link to the new song. */
  async function afterSplit(result) {
    splitting = false;
    splitDone = result;
    song = result.first;
    pageCount = 0;
    xml = await getScore(song.id);
  }

  /** Save which part is "mine" (Practice and Review follow it). */
  async function setMyPart(partId) {
    actionError = "";
    try {
      song = await updateSong(song.id, { my_part_id: partId });
    } catch (err) {
      actionError = err.message;
    }
  }

  /** Archive (hide from Library) or bring back. @param {boolean} archived */
  async function setArchived(archived) {
    actionError = "";
    try {
      song = await updateSong(song.id, { archived });
    } catch (err) {
      actionError = err.message;
    }
  }

  /** Delete forever (after the dialog), then back to the Library. */
  async function deleteForever() {
    try {
      await deleteSong(song.id);
      confirmDelete = false;
      navigate("/library");
    } catch (err) {
      confirmDelete = false;
      actionError = err.message;
    }
  }

  onMount(load);
</script>

{#if loadError}
  <div class="screen">
    <section class="card missing">
      <h1>{loadError}</h1>
      <a href="#/library">‹ Back to the Library</a>
    </section>
  </div>
{:else if !song}
  <div class="screen"><p class="muted" role="status">Loading…</p></div>
{:else}
  <header class="song-head">
    <div class="title-block">
      <a class="back" href="#/library">‹ Library</a>
      <h1>{song.title}</h1>
      {#if song.composer}<span class="muted composer">
          {song.composer}
        </span>{/if}
    </div>

    <!-- Song / Practice / Review switcher (Practice: Phase 4, Review: Phase 5). -->
    <nav class="modes" aria-label="Song views">
      <a class="mode active" aria-current="page" href={`#/song/${song.id}`}>
        Song
      </a>
      <a class="mode" href={`#/practice/${song.id}`}>Practice</a>
      <a class="mode" href={`#/review/${song.id}`}>Review</a>
    </nav>

    <div class="actions">
      <a
        class="btn"
        href={`#/editor/${song.id}`}
        title="Score editor arrives in Phase 2b"
      >
        Edit score
      </a>
      <Menu label="Export ▾" align="right" items={exportItems} />
      <Menu
        label="⋯"
        ariaLabel="More actions"
        align="right"
        items={moreItems}
      />
    </div>
  </header>

  <div class="screen">
    {#if song.archived}
      <div class="notice warn archived" role="status">
        <span>
          <b>Archived.</b> Hidden from the Library; notes and files are kept.
        </span>
        <button class="btn small" onclick={() => setArchived(false)}>
          Unarchive
        </button>
        <button class="btn small" onclick={() => (confirmDelete = true)}>
          Delete forever…
        </button>
      </div>
    {/if}
    {#if actionError}<p class="notice warn" role="alert">{actionError}</p>{/if}
    {#if splitDone}
      <div class="notice info check" role="status">
        <span>
          Split done. The rest is now
          <a href={`#/song/${splitDone.second.id}`}>
            {splitDone.second.title}
          </a>. The score before the split is kept as a version.
        </span>
      </div>
    {/if}
    {#if song.needs_check}
      <div class="notice warn check" role="status">
        <span>
          <b>Needs check.</b> Some measures read from the scan don’t add up. Compare
          them with the scan, then mark them OK (or fix them in the Editor, Phase
          2b).
        </span>
        <a class="btn small" href={`#/song/${song.id}/check`}> Check scan </a>
      </div>
    {/if}

    <div class="columns">
      <div class="column">
        <section class="card panel" aria-labelledby="score-title">
          <div class="panel-head">
            <h2 id="score-title">Score</h2>
            <span class="muted facts">{scoreFacts}</span>
          </div>
          {#if xml && parts.length > 1}
            <div class="parts">
              <div class="seg" role="group" aria-label="Parts shown">
                <button
                  aria-pressed={partView === "mine"}
                  onclick={() => (partView = "mine")}
                >
                  My part
                </button>
                <button
                  aria-pressed={partView === "all"}
                  onclick={() => (partView = "all")}
                >
                  All parts
                </button>
              </div>
              <label class="my-part">
                My part
                <select
                  class="input"
                  value={myPart}
                  onchange={(e) => setMyPart(e.currentTarget.value)}
                >
                  {#each parts as part (part.id)}
                    <option value={part.id}>{part.name}</option>
                  {/each}
                </select>
              </label>
            </div>
          {/if}
          {#if xml}
            <ScoreView
              xml={shownXml}
              onrender={(info) => (pageCount = info.pages)}
            />
          {:else}
            <div class="no-score">
              <p class="muted">
                No music yet. Attach a MusicXML file (.musicxml or .mxl), or
                import a PDF or photos (saved as a new song; copy your notes
                over, then archive this entry).
              </p>
              <div class="no-score-actions">
                <button class="btn dark" onclick={attachScore}>
                  Attach MusicXML…
                </button>
                <button class="btn" onclick={pickAndScan}>
                  PDF or photos…
                </button>
              </div>
            </div>
          {/if}
        </section>

        <LessonNotes songId={song.id} />
      </div>

      <div class="column">
        <SongDetailsCard
          {song}
          {tags}
          onsaved={(updated) => (song = updated)}
          oncreatetag={(tag) => (tags = [...tags, tag])}
        />

        <section class="card panel later" aria-labelledby="rec-title">
          <div class="panel-head">
            <h2 id="rec-title">Recordings & highlights</h2>
            <span class="badge">Phase 4</span>
          </div>
          <p class="muted">
            Teacher recordings, your playthroughs and highlighted measures show
            here once recording and marking arrive.
          </p>
        </section>
      </div>
    </div>
  </div>

  {#if splitting}
    <SplitSongDialog
      {song}
      onclose={() => (splitting = false)}
      ondone={afterSplit}
    />
  {/if}

  <Dialog
    open={confirmDelete}
    title={`Delete “${song.title}” forever?`}
    onclose={() => (confirmDelete = false)}
  >
    <p class="confirm-text">
      This removes its score, older score versions, marks and recordings from
      this Mac. Lesson notes are kept as general notes. It can’t be undone here,
      but your backups still have it.
      {#if !song.archived}
        To just hide it from the Library, use Archive instead.
      {/if}
    </p>
    {#snippet actions()}
      <button class="btn" onclick={() => (confirmDelete = false)}>
        Cancel
      </button>
      <button class="btn danger" onclick={deleteForever}>Delete forever</button>
    {/snippet}
  </Dialog>
{/if}

<style>
  /* --- Header (mockup: Song) --- */
  .song-head {
    padding: 12px 20px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    gap: 16px;
    align-items: center;
  }
  .title-block {
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .back {
    font-size: 14px;
    text-decoration: none;
  }
  h1 {
    margin: 0;
    font-size: 22px;
    overflow-wrap: anywhere;
  }
  .composer {
    font-size: 13px;
  }
  .modes {
    display: flex;
    gap: 2px;
    padding: 4px;
    border-radius: 12px;
    background: var(--hover);
  }
  .mode {
    height: 40px;
    padding: 0 22px;
    border-radius: 9px;
    display: flex;
    align-items: center;
    font-size: 15px;
    font-weight: 600;
    color: var(--ink);
    text-decoration: none;
  }
  .mode.active {
    background: var(--ink);
    color: var(--surface);
  }
  .actions {
    display: flex;
    gap: 8px;
    justify-content: flex-end;
  }

  /* --- Body --- */
  .archived {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .archived span {
    margin-right: auto;
  }
  .columns {
    display: grid;
    grid-template-columns: minmax(0, 1.6fr) minmax(320px, 1fr);
    gap: 14px;
    align-items: start;
  }
  .column {
    display: flex;
    flex-direction: column;
    gap: 14px;
    min-width: 0;
  }
  .panel {
    padding: 14px 18px 18px;
  }
  .panel-head {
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
  .facts {
    font-size: 13px;
    text-align: right;
  }
  .no-score {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 10px;
    padding: 8px 0;
  }
  .no-score p,
  .later p {
    margin: 0;
    font-size: 13px;
    line-height: 1.5;
  }
  .missing {
    max-width: 560px;
    margin: 48px auto;
    padding: 24px 28px;
  }
  .missing h1 {
    font-size: 20px;
    margin-bottom: 8px;
  }
  .confirm-text {
    margin: 0;
    line-height: 1.5;
  }
  .check {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .check span {
    margin-right: auto;
  }
  .no-score-actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }
  .parts {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 10px;
    flex-wrap: wrap;
  }
  .seg {
    display: flex;
    gap: 2px;
    padding: 3px;
    border-radius: 10px;
    background: var(--hover);
  }
  .seg button {
    height: 32px;
    padding: 0 14px;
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
  .my-part {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    font-weight: 600;
    color: var(--muted);
  }
  .my-part .input {
    width: auto;
    height: 36px;
  }

  /* Destructive button: orange outline + text (not color alone: the label says it). */
  .btn.danger {
    border-color: var(--sharp);
    color: var(--sharp);
    font-weight: 600;
  }

  /* Narrow window: stack the header and the two columns. */
  @media (max-width: 900px) {
    .song-head {
      grid-template-columns: 1fr;
    }
    .actions {
      justify-content: flex-start;
    }
    .columns {
      grid-template-columns: 1fr;
    }
  }
</style>
