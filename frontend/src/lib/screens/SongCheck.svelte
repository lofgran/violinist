<!--
  SongCheck.svelte — check a saved song against the scan it came from.
  Address: #/song/<id>/check (link on the Song screen of PDF/photo imports).

  Same spot slider as the Import screen's Check step, for after saving:
  ✓ Looks right / ✗ Wrong per spot. Fixing notes comes with the Editor
  (Phase 2b); until then this is where "Needs check" gets cleared.

  Lines can't be left out here (the song is saved); to change which lines
  belong to the piece, import it again.

  Note: the strips use the measure numbers stored when the song was
  saved. Once the Editor can add or delete measures (2b), it will update
  these numbers too.

  Props:
    route   object  this screen's entry from routes.js
    params  object  {id} of the song
  State:
    song    Song|null
    check   object|null   {source_file, pages, lines, flags} from the server
    xml     string|null   the song's score
    error   string
-->
<script>
  import { onMount } from "svelte";
  import CheckView from "../components/CheckView.svelte";
  import { navigate } from "../router.svelte.js";
  import {
    getScore,
    getSong,
    getSongCheck,
    songScanUrl,
    markKeys,
    updateSongCheck,
  } from "../api.js";

  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();

  let song = $state(null);
  let check = $state(null);
  let xml = $state(null);
  let error = $state("");

  onMount(async () => {
    try {
      [song, check, xml] = await Promise.all([
        getSong(params.id),
        getSongCheck(params.id),
        getScore(params.id),
      ]);
    } catch (err) {
      error =
        err.status === 404
          ? "This song wasn’t imported from a PDF or photos, so there is no scan to compare with."
          : `Couldn’t load it (${err.message}).`;
    }
  });

  /** Mark a measure OK (or undo). Saves right away. */
  /** ✓ / ✗ / un-mark some measures (from the slider or All lines). */
  async function mark(flags, state) {
    const { ok, wrong } = markKeys(
      check.flags.filter((f) => f.ok).map((f) => f.key),
      check.flags.filter((f) => f.wrong).map((f) => f.key),
      flags,
      state,
    );
    try {
      check = await updateSongCheck(song.id, ok, wrong);
    } catch (err) {
      error = err.message;
    }
  }

  let open = $derived(check ? check.flags.filter((f) => !f.ok).length : 0);
</script>

<div class="screen">
  <h1 class="sr-only">{route.title}</h1>
  <a class="back" href={`#/song/${params.id}`}>‹ {song?.title ?? "Song"}</a>
  {#if error}<p class="notice warn" role="alert">{error}</p>{/if}

  {#if check && xml}
    <p class="intro muted">
      From {check.source_file}, page{check.pages.length === 1 ? "" : "s"}
      {check.pages.join(", ")}.
      {#if open}
        <b>{open}</b> measure{open === 1 ? "" : "s"} still open or marked wrong: the
        song shows “Needs check” until each looks right (wrong ones get fixed in the
        Editor, Phase 2b).
      {:else}
        ✓ All checked: the song no longer shows “Needs check”.
      {/if}
    </p>
    <CheckView
      lines={check.lines}
      flags={check.flags}
      {xml}
      pageUrl={(page) => songScanUrl(params.id, page)}
      canExclude={false}
      onmark={mark}
      ondone={() => navigate(`/song/${params.id}`)}
      doneLabel="Back to the song ›"
    />
  {:else if !error}
    <p class="muted" role="status">Loading…</p>
  {/if}
</div>

<style>
  .back {
    font-size: 14px;
    text-decoration: none;
  }
  .intro {
    margin: 0;
    font-size: 13px;
    line-height: 1.5;
  }
</style>
