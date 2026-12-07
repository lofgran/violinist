<!--
  ComingSoon.svelte — placeholder card for a screen that is not built yet.

  Shows the screen name, which build phase fills it in, what it will do,
  and a link to its mockup so you can picture the finished screen.

  Props:
    title    string   screen name, e.g. "Review"
    phase    number|string  build phase from build_order.md, e.g. 5 or "2b"
    blurb    string   one line on what the screen will do
    mockup   string   optional mockup artboard name, e.g. "Review"
                      (link: project mockups #artboard-<name>)
  Slots: children (optional extra content under the text)
-->
<script>
  // Mockup canvas (owner's private link, project.md §4).
  const MOCKUP_URL = "https://claude.ai/artifact/8GvD43vbpvQdHUoi9dWaT4";

  /** @type {{title: string, phase: number|string, blurb: string, mockup?: string, children?: any}} */
  let { title, phase, blurb, mockup = "", children } = $props();
</script>

<section class="card coming-soon">
  <span class="badge">Coming in Phase {phase}</span>
  <h1>{title}</h1>
  <p class="muted">{blurb}</p>
  {#if mockup}
    <a
      href={`${MOCKUP_URL}#artboard-${mockup}`}
      target="_blank"
      rel="noreferrer"
    >
      See the {title} mockup ↗
    </a>
  {/if}
  {#if children}
    <div class="extra">{@render children()}</div>
  {/if}
</section>

<style>
  .coming-soon {
    max-width: 640px;
    margin: 48px auto;
    padding: 28px 32px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    align-items: flex-start;
  }
  h1 {
    margin: 0;
    font-size: 24px;
  }
  p {
    margin: 0;
    font-size: 15px;
    line-height: 1.5;
  }
  .badge {
    font-size: 12px;
    font-weight: 700;
    padding: 4px 10px;
    border-radius: 12px;
    background: var(--accent-soft);
    color: var(--accent);
  }
  .extra {
    margin-top: 8px;
    width: 100%;
  }
</style>
