<!--
  ProgressBar.svelte — a horizontal bar that fills from left to right.

  Screen readers hear it as a progress bar with its label and percent.
  With no fraction yet (e.g. waiting to start) it shows a slow moving
  stripe, so you can see the app is working.

  Props:
    fraction  number|null  0..1 done; null = "working, amount unknown"
    label     string       what is happening (read aloud; shown by the parent)
    size      string       "big" (main progress) | "small" (download, upload)
  State: none
-->
<script>
  /** @type {{fraction: number|null, label: string, size?: "big"|"small"}} */
  let { fraction, label, size = "big" } = $props();

  let percent = $derived(
    fraction == null
      ? null
      : Math.round(Math.min(1, Math.max(0, fraction)) * 100),
  );
</script>

<div
  class="track {size}"
  role="progressbar"
  aria-label={label}
  aria-valuemin="0"
  aria-valuemax="100"
  aria-valuenow={percent ?? undefined}
>
  {#if percent == null}
    <div class="fill unknown"></div>
  {:else}
    <div class="fill" style:width={`${percent}%`}></div>
  {/if}
</div>

<style>
  .track {
    width: 100%;
    height: 12px;
    border-radius: 6px;
    background: var(--hover);
    overflow: hidden;
  }
  .track.small {
    height: 8px;
  }
  .fill {
    height: 100%;
    border-radius: inherit;
    background: var(--accent);
    /* Smooth steps: progress arrives about once a second. */
    transition: width 0.8s ease;
  }
  /* Unknown amount: a short bar sliding back and forth. */
  .fill.unknown {
    width: 30%;
    animation: slide 1.6s ease-in-out infinite alternate;
  }
  @keyframes slide {
    from {
      transform: translateX(0);
    }
    to {
      transform: translateX(233%);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .fill {
      transition: none;
    }
    .fill.unknown {
      animation: none;
      width: 100%;
      opacity: 0.35;
    }
  }
</style>
