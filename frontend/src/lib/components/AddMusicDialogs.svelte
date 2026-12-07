<!--
  AddMusicDialogs.svelte — shows whichever "Add Music" dialog is open.

  Mounted once in App.svelte so the dialogs work from any screen. Which
  one is open lives in addMusic.svelte.js (set by the top-bar menu, the
  Library drop zone, or the empty-library buttons).

  Props: none
  State: none (reads addMusic)
-->
<script>
  import BlankScoreDialog from "./BlankScoreDialog.svelte";
  import ImportDialog from "./ImportDialog.svelte";
  import SongEntryDialog from "./SongEntryDialog.svelte";
  import { addMusic, closeAddMusic } from "../addMusic.svelte.js";
</script>

{#if addMusic.dialog === "import" && addMusic.file}
  <!-- {#key}: a new file starts a fresh dialog -->
  {#key addMusic.file}
    <ImportDialog file={addMusic.file} onclose={closeAddMusic} />
  {/key}
{:else if addMusic.dialog === "entry"}
  <SongEntryDialog onclose={closeAddMusic} />
{:else if addMusic.dialog === "blank"}
  <BlankScoreDialog onclose={closeAddMusic} />
{/if}
