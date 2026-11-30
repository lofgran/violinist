<!--
  Exercises.svelte — hub for the exercise screens (approved UX addition;
  the mockups jump straight to Tone).

  One card per exercise: name, what it trains, when it gets built.
  Each card is a link, so the whole card is clickable and keyboard-focusable.

  Props:
    route   object  this screen's entry from routes.js
    params  object  none
  State: none
-->
<script>
  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();

  const exercises = [
    {
      href: "#/exercises/tuning",
      name: "Tuning",
      what: "Open strings against A4, then check the fifths.",
      phase: 3,
    },
    {
      href: "#/exercises/tone",
      name: "Tone",
      what: "Long tones with per-beat feedback and a vibrato drill.",
      phase: 7,
    },
    {
      href: "#/exercises/rhythm",
      name: "Rhythm + clap",
      what: "Clap, tap or open string to a pattern from a song or the library.",
      phase: 7,
    },
  ];
</script>

<div class="screen">
  <h1>{route.title}</h1>
  <div class="grid">
    {#each exercises as ex (ex.href)}
      <a class="card tile" href={ex.href}>
        <b>{ex.name}</b>
        <span class="muted">{ex.what}</span>
        <span class="phase">Phase {ex.phase}</span>
      </a>
    {/each}
  </div>
</div>

<style>
  h1 {
    margin: 4px 0 0;
    font-size: 22px;
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    gap: 14px;
  }
  .tile {
    padding: 18px;
    display: flex;
    flex-direction: column;
    gap: 6px;
    color: var(--ink);
    text-decoration: none;
    min-height: 120px;
  }
  .tile:hover {
    border-color: var(--accent);
    color: var(--ink);
  }
  .tile b {
    font-size: 16px;
  }
  .phase {
    margin-top: auto;
    font-size: 12px;
    font-weight: 600;
    color: var(--accent);
  }
</style>
