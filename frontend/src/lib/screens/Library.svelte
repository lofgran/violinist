<!--
  Library.svelte — home screen: songs + drills (placeholder in Phase 0).

  Phase 1 replaces the placeholder with the song list from the mockup
  (search, filters, table, Continue bar). Until then it links to the
  other empty screens so you can click through the whole app shell.

  Props:
    route   object  this screen's entry from routes.js
    params  object  none
  State: none
-->
<script>
  import ComingSoon from "../components/ComingSoon.svelte";

  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();

  // "demo" stands in for a real song id until songs exist (Phase 1).
  const previews = [
    { label: "Song page", href: "#/song/demo", phase: 1 },
    { label: "Practice", href: "#/practice/demo", phase: 4 },
    { label: "Review", href: "#/review/demo", phase: 5 },
    { label: "Score editor", href: "#/editor/demo", phase: 2 },
  ];
</script>

<div class="screen">
  <ComingSoon title={route.title} phase={route.phase} blurb={route.blurb} mockup="Library">
    <div class="previews">
      <span class="muted">Song screens (empty for now):</span>
      {#each previews as p (p.href)}
        <a class="btn small" href={p.href}>{p.label} <span class="muted">· P{p.phase}</span></a>
      {/each}
    </div>
  </ComingSoon>
</div>

<style>
  .previews {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    padding-top: 12px;
    border-top: 1px solid var(--row-border);
  }
</style>
