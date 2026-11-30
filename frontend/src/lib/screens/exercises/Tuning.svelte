<!--
  Tuning.svelte — Tuning screen (placeholder until its build phase).

  Mockup: Tuning. What it will do: see `blurb` in routes.js.

  Props:
    route   object  this screen's entry from routes.js (title, phase, blurb)
    params  object  route parameters (none for this screen)
  State: none yet
-->
<script>
  import ComingSoon from "../../components/ComingSoon.svelte";

  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();
</script>

<div class="screen">
  <ComingSoon
    title={route.title}
    phase={route.phase}
    blurb={route.blurb}
    mockup="Tuning"
  />
</div>
