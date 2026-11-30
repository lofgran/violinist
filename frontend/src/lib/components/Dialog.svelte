<!--
  Dialog.svelte — a centered pop-up window over the page (modal).

  Uses the browser's built-in <dialog> element, which already handles
  the hard parts: keeps keyboard focus inside, Esc closes, the page
  behind can't be clicked, and screen readers announce it.

  Props:
    open      boolean    show it (true) or not
    title     string     heading at the top
    onclose   function   called when it closes (Esc, Cancel, or open -> false)
    width     number     max width in px (default 560)
    children  snippet    the body
    actions   snippet    buttons along the bottom (optional)
  State: none
-->
<script>
  /** @type {{open: boolean, title: string, onclose?: () => void, width?: number, children: any, actions?: any}} */
  let { open, title, onclose, width = 560, children, actions } = $props();

  /** @type {HTMLDialogElement} */ let dialog;

  // Unique id so the heading names this dialog (several can exist at once).
  const titleId = `dialog-title-${Math.random().toString(36).slice(2, 9)}`;

  // Keep the real <dialog> in step with the `open` prop.
  $effect(() => {
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  });
</script>

<!-- "close" fires for Esc and for dialog.close(); tell the parent either way. -->
<dialog
  bind:this={dialog}
  style:max-width={`${width}px`}
  aria-labelledby={titleId}
  onclose={() => onclose?.()}
>
  <h2 id={titleId}>{title}</h2>
  <div class="body">{@render children()}</div>
  {#if actions}
    <div class="actions">{@render actions()}</div>
  {/if}
</dialog>

<style>
  dialog {
    width: calc(100vw - 40px);
    padding: 22px 24px 20px;
    border: 1px solid var(--border);
    border-radius: var(--radius-card);
    color: var(--ink);
    background: var(--surface);
    box-shadow: 0 16px 48px rgba(27, 26, 24, 0.2);
  }
  dialog::backdrop {
    background: rgba(27, 26, 24, 0.35);
  }
  h2 {
    margin: 0 0 14px;
    font-size: 19px;
  }
  .body {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .actions {
    margin-top: 18px;
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    flex-wrap: wrap;
  }
</style>
