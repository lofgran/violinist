<!--
  App.svelte — the app shell: top bar + whichever screen the address shows.

  How screens are chosen:
    router.svelte.js reads "#/..." from the address bar and finds the
    matching entry in routes.js. `SCREENS` below maps that entry's
    `screen` key to a component. To add a screen: add a route in
    routes.js, a component in lib/screens/, and one line in SCREENS.

  Also:
    - loads the current profile for the nav chip
    - checks the server once at start; shows a banner if it is down
    - installs ⌘/⌥ 1–4 tab shortcuts
    - keeps the browser tab title in step with the screen
    - hosts the "Add Music" dialogs (import / song entry) for every screen

  Props: none
  State:
    profile        object|null  {name, initials} for the nav chip
    serverDown     boolean      true if /api/health failed at start
-->
<script>
  import { onMount } from "svelte";
  import { checkHealth, getCurrentProfile } from "./lib/api.js";
  import { router } from "./lib/router.svelte.js";
  import { installShortcuts } from "./lib/shortcuts.js";
  import TopNav from "./lib/components/TopNav.svelte";
  import AddMusicDialogs from "./lib/components/AddMusicDialogs.svelte";

  import Library from "./lib/screens/Library.svelte";
  import Song from "./lib/screens/Song.svelte";
  import Practice from "./lib/screens/Practice.svelte";
  import Review from "./lib/screens/Review.svelte";
  import Editor from "./lib/screens/Editor.svelte";
  import Import from "./lib/screens/Import.svelte";
  import SongCheck from "./lib/screens/SongCheck.svelte";
  import NewDrill from "./lib/screens/NewDrill.svelte";
  import Exercises from "./lib/screens/Exercises.svelte";
  import Tone from "./lib/screens/exercises/Tone.svelte";
  import Tuning from "./lib/screens/exercises/Tuning.svelte";
  import Rhythm from "./lib/screens/exercises/Rhythm.svelte";
  import Log from "./lib/screens/Log.svelte";
  import Settings from "./lib/screens/Settings.svelte";
  import NotFound from "./lib/screens/NotFound.svelte";

  /** routes.js `screen` key -> component */
  const SCREENS = {
    library: Library,
    song: Song,
    practice: Practice,
    review: Review,
    editor: Editor,
    import: Import,
    songCheck: SongCheck,
    newDrill: NewDrill,
    exercises: Exercises,
    tone: Tone,
    tuning: Tuning,
    rhythm: Rhythm,
    log: Log,
    settings: Settings,
  };

  let profile = $state(null);
  let serverDown = $state(false);

  // Current screen component (null = no route matched -> NotFound).
  let Screen = $derived(
    router.match ? SCREENS[router.match.route.screen] : null,
  );

  // Browser tab title, e.g. "Settings · Violinist".
  $effect(() => {
    document.title = router.match
      ? `${router.match.route.title} · Violinist`
      : "Violinist";
  });

  onMount(() => {
    const removeShortcuts = installShortcuts();
    (async () => {
      serverDown = !(await checkHealth());
      if (!serverDown) profile = await getCurrentProfile();
    })();
    return removeShortcuts;
  });
</script>

<TopNav activeTab={router.match?.route.tab ?? ""} {profile} />

{#if serverDown}
  <div class="banner" role="alert">
    Can’t reach the Violinist server. Start it with <code>scripts/run.sh</code>,
    then reload.
  </div>
{/if}

<main>
  {#if Screen}
    <!-- {#key} remounts the screen when the address changes (e.g. song 3 -> song 4). -->
    {#key router.path}
      <Screen route={router.match.route} params={router.match.params} />
    {/key}
  {:else}
    <NotFound path={router.path} />
  {/if}
</main>

<!-- Import / Song entry dialogs, opened from the top-bar "+ Add Music" menu. -->
<AddMusicDialogs />

<style>
  .banner {
    padding: 10px 20px;
    background: var(--warn-soft);
    color: var(--sharp);
    font-weight: 600;
    border-bottom: 1px solid var(--border);
  }
</style>
