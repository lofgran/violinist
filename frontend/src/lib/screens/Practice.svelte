<!--
  Practice.svelte — Practice screen (placeholder until its build phase).

  Mockup: Main. What it will do: see `blurb` in routes.js.

  Props:
    route   object  this screen's entry from routes.js (title, phase, blurb)
    params  object  {id} from the address, e.g. #/song/3 -> {id: "3"}
  State: none yet
-->
<script>
  import ComingSoon from "../components/ComingSoon.svelte";

  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();
</script>

<div class="screen">
  <ComingSoon
    title={route.title}
    phase={route.phase}
    blurb={route.blurb}
    mockup="Main"
  />
</div>
