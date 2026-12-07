<!--
  Menu.svelte — a button that opens a dropdown list of actions.

  Used for "+ Add Music", "Export ▾" and "⋯" (more) on the Song screen.

  Keyboard (standard menu-button pattern):
    Enter / Space / ↓ on the button  open, focus first item (↑ = last item)
    ↑ ↓  Home End                    move between items
    Enter / Space                    choose
    Esc                              close, back to the button
    Tab                              close and move on
  Clicking outside closes it too.

  Props:
    label        string     button text, e.g. "+ Add Music"
    items        array      in order; each is EITHER
                              {section: "Import"}   a small grey heading
                            OR an action:
                              {label: "MusicXML file…",
                               hint?: ".musicxml · .mxl",   grey text on the right
                               disabled?: boolean,          shown but not choosable
                               danger?: boolean,            red text (Delete…)
                               onselect?: () => void}
    buttonClass  string     classes for the button, e.g. "btn dark" (default "btn")
    align        string     "left" (default) or "right": which edge the list lines up with
    ariaLabel    string     optional accessible name if the label is just a symbol ("⋯")
  State:
    open         boolean    list showing
  Events: none (each item's onselect runs when chosen)
-->
<script>
  import { tick } from "svelte";

  /** @type {{label: string, items: any[], buttonClass?: string, align?: "left"|"right", ariaLabel?: string}} */
  let {
    label,
    items,
    buttonClass = "btn",
    align = "left",
    ariaLabel = undefined,
  } = $props();

  let open = $state(false);
  /** @type {HTMLElement} */ let root;
  /** @type {HTMLButtonElement} */ let button;

  // Unique id links the button to its list for screen readers.
  const menuId = `menu-${Math.random().toString(36).slice(2, 9)}`;

  /** The list's choosable items (disabled ones are skipped by the arrow keys). */
  function enabledItems() {
    return [
      ...root.querySelectorAll('[role="menuitem"]:not([aria-disabled="true"])'),
    ];
  }

  /**
   * Show the list and put focus on its first (or last) item.
   * @param {boolean} focusLast  true when opened with ↑
   */
  async function openMenu(focusLast = false) {
    open = true;
    await tick(); // wait until Svelte has drawn the list
    const list = enabledItems();
    (focusLast ? list.at(-1) : list[0])?.focus();
  }

  /** @param {boolean} refocus  return focus to the button (false when tabbing away) */
  function closeMenu(refocus = true) {
    open = false;
    if (refocus) button?.focus();
  }

  /** Run an item's action (unless it is disabled). */
  function choose(item) {
    if (item.disabled) return;
    closeMenu();
    item.onselect?.();
  }

  /** @param {KeyboardEvent} event */
  function onButtonKeydown(event) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      openMenu();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      openMenu(true);
    }
  }

  /** Arrow keys etc. while focus is inside the list. @param {KeyboardEvent} event */
  function onListKeydown(event) {
    const list = enabledItems();
    const index = list.indexOf(document.activeElement);
    const moves = {
      ArrowDown: (index + 1) % list.length,
      ArrowUp: (index - 1 + list.length) % list.length,
      Home: 0,
      End: list.length - 1,
    };
    if (event.key in moves) {
      event.preventDefault();
      list[moves[event.key]]?.focus();
    } else if (event.key === "Escape") {
      event.preventDefault();
      closeMenu();
    } else if (event.key === "Tab") {
      closeMenu(false);
    }
  }

  // While open: a click anywhere outside the menu closes it.
  $effect(() => {
    if (!open) return;
    const onPointerDown = (event) => {
      if (!root.contains(event.target)) closeMenu(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  });
</script>

<div class="menu-root" bind:this={root}>
  <button
    bind:this={button}
    class={buttonClass}
    aria-haspopup="menu"
    aria-expanded={open}
    aria-controls={menuId}
    aria-label={ariaLabel}
    onclick={() => (open ? closeMenu() : openMenu())}
    onkeydown={onButtonKeydown}
  >
    {label}
  </button>

  {#if open}
    <div
      id={menuId}
      class="list card"
      class:right={align === "right"}
      role="menu"
      aria-label={ariaLabel ?? label}
      tabindex="-1"
      onkeydown={onListKeydown}
    >
      {#each items as item, i (i)}
        {#if item.section}
          <div class="section" role="presentation">{item.section}</div>
        {:else}
          <button
            class="item"
            class:danger={item.danger}
            role="menuitem"
            tabindex="-1"
            aria-disabled={item.disabled ? "true" : undefined}
            onclick={() => choose(item)}
          >
            <span class="label">{item.label}</span>
            {#if item.hint}
              <span class={item.disabled ? "badge" : "hint"}>{item.hint}</span>
            {/if}
          </button>
        {/if}
      {/each}
    </div>
  {/if}
</div>

<style>
  .item.danger .label {
    color: var(--sharp); /* same as the Delete forever button */
  }
  .menu-root {
    position: relative;
    display: inline-flex;
  }
  .list {
    position: absolute;
    top: calc(100% + 6px);
    left: 0;
    z-index: 20;
    min-width: 220px;
    padding: 6px;
    display: flex;
    flex-direction: column;
    box-shadow: 0 8px 24px rgba(27, 26, 24, 0.12);
  }
  .list.right {
    left: auto;
    right: 0;
  }
  .section {
    padding: 8px 10px 4px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--muted);
  }
  .section:not(:first-child) {
    margin-top: 4px;
    border-top: 1px solid var(--row-border);
    padding-top: 10px;
  }
  .item {
    min-height: 40px;
    padding: 0 10px;
    border: none;
    background: none;
    border-radius: 8px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    font: inherit;
    font-size: 14px;
    color: var(--ink);
    text-align: left;
    white-space: nowrap; /* one line per action, never wrapped */
    cursor: pointer;
  }
  .item:hover:not([aria-disabled="true"]),
  .item:focus-visible {
    background: var(--hover);
    outline: none;
  }
  .item[aria-disabled="true"] {
    color: var(--muted);
    cursor: default;
  }
  .hint {
    font-size: 12px;
    color: var(--muted);
  }
</style>
