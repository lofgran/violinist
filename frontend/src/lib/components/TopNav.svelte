<!--
  TopNav.svelte — the bar across the top of every screen (matches the
  Library / Settings mockups).

  Left:  "Violinist" + tabs Library · Exercises · Log · Settings
  Right: Tune (new, not in mockup) · + Add Music ▾ (import / create menu,
         replaces the mockup's "+ Import music" and "+ New drill") · profile chip

  Props:
    activeTab  string        which tab is highlighted ("library" | "exercises" | "log" | "settings")
    profile    object|null   {name, initials} from the server; null while loading
  State: none
  Events: none (all buttons are plain links to hash routes)
-->
<script>
  import { TABS } from "../routes.js";
  import AddMusicMenu from "./AddMusicMenu.svelte";

  /** @type {{activeTab: string, profile: {name: string, initials: string} | null}} */
  let { activeTab, profile } = $props();

  // Shortcut hint shown on hover: "⌥1" ... "⌥4" (see shortcuts.js).
  const shortcutHint = (index) => `⌥${index + 1} or ⌘${index + 1}`;
</script>

<header class="topnav">
  <div class="left">
    <a class="brand" href="#/library">Violinist</a>
    <nav aria-label="Main">
      {#each TABS as tab, i (tab.key)}
        <a
          class="tab"
          class:active={tab.key === activeTab}
          href={tab.href}
          aria-current={tab.key === activeTab ? "page" : undefined}
          title={shortcutHint(i)}
        >
          {tab.label}
        </a>
      {/each}
    </nav>
  </div>

  <div class="right">
    <!-- Tune: quick jump to the tuner from anywhere (approved UX addition). -->
    <a class="btn tune" href="#/exercises/tuning" title="Tuning">
      <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
        <!-- tuning fork: two prongs + handle -->
        <path
          d="M9 3v8a3 3 0 0 0 6 0V3M12 14v7"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
      </svg>
      Tune
    </a>
    <AddMusicMenu />
    <a
      class="profile"
      href="#/log"
      aria-label={`Profile: ${profile?.name ?? "loading"}`}
    >
      <span class="avatar">{profile?.initials ?? "·"}</span>
      {profile?.name ?? ""} ▾
    </a>
  </div>
</header>

<style>
  .topnav {
    height: 64px;
    padding: 0 20px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    border-bottom: 1px solid var(--border);
    background: var(--surface);
    position: sticky;
    top: 0;
    z-index: 10;
  }
  .left,
  .right,
  nav {
    display: flex;
    align-items: center;
  }
  .left {
    gap: 18px;
  }
  nav {
    gap: 4px;
  }
  .right {
    gap: 8px;
  }
  .brand {
    font-size: 18px;
    font-weight: 800;
    letter-spacing: -0.3px;
    color: var(--ink);
    text-decoration: none;
  }
  .tab {
    height: 40px;
    padding: 0 16px;
    border-radius: 9px;
    display: flex;
    align-items: center;
    font-size: 15px;
    font-weight: 600;
    color: var(--ink);
    text-decoration: none;
  }
  .tab:hover {
    background: var(--hover);
  }
  .tab.active {
    background: var(--ink);
    color: var(--surface);
  }
  .profile {
    height: 40px;
    padding: 0 12px 0 4px;
    border-radius: 20px;
    border: 1px solid var(--input-border);
    display: flex;
    align-items: center;
    gap: 8px;
    text-decoration: none;
    color: var(--ink);
    font-size: 14px;
    font-weight: 600;
  }
  .avatar {
    width: 32px;
    height: 32px;
    border-radius: 16px;
    background: var(--accent);
    color: #fff;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 13px;
  }
  /* Narrow window: hide Tune (still reachable via Exercises) so the bar
     fits on one line. */
  @media (max-width: 900px) {
    .tune {
      display: none;
    }
  }
</style>
