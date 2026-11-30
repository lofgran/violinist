<!--
  NotFound.svelte — shown when the address (#/...) matches no screen.

  Props:
    path  string  the unknown path, e.g. "/sonng/3"
-->
<script>
  /** @type {{path: string}} */
  let { path } = $props();
</script>

<div class="screen">
  <section class="card box">
    <h1>No screen at “{path}”</h1>
    <a href="#/library">Go to Library</a>
  </section>
</div>

<style>
  .box {
    max-width: 640px;
    margin: 48px auto;
    padding: 28px 32px;
  }
  h1 {
    margin: 0 0 8px;
    font-size: 20px;
  }
</style>
