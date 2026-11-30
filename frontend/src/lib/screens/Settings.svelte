<!--
  Settings.svelte — Settings screen. Phase 0 builds the Data card
  (library folder, Back up now) and the status pill; the other cards
  (Scoring, Pitch, Metronome, Microphone, Page turning) come with the
  features they control.

  Layout follows the Settings mockup: two columns of cards; Data card at
  the bottom right becomes the first card here since it is the only live one.

  Props:
    route   object  this screen's entry from routes.js
    params  object  none
  State:
    status      object|null   GET /api/status result
    loadError   string        message if the server could not be reached
    backingUp   boolean       true while a backup runs (button disabled)
    backupMsg   string        result line under the Backup row
-->
<script>
  import { getStatus, makeBackup } from "../api.js";

  /** @type {{route: object, params: Record<string, string>}} */
  let { route, params } = $props();

  let status = $state(null);
  let loadError = $state("");
  let backingUp = $state(false);
  let backupMsg = $state("");

  /** Load (or reload) the status pill data from the server. */
  async function loadStatus() {
    try {
      status = await getStatus();
      loadError = "";
    } catch (err) {
      loadError = `Could not reach the server (${err.message}).`;
    }
  }

  /** "Back up now": make a zip, then refresh "last backup". */
  async function backupNow() {
    backingUp = true;
    backupMsg = "";
    try {
      const info = await makeBackup();
      backupMsg = `Saved ${fileName(info.path)} (${formatSize(info.size_bytes)}).`;
      await loadStatus();
    } catch (err) {
      backupMsg = `Backup failed: ${err.message}`;
    } finally {
      backingUp = false;
    }
  }

  /**
   * Friendly time like the mockup: "today 9:12", "yesterday 18:40", "Nov 26 9:12".
   * @param {string} iso ISO-8601 timestamp from the server (UTC); shown in local time
   */
  function formatWhen(iso) {
    const when = new Date(iso);
    const time = when.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    const today = new Date();
    const yesterday = new Date(today);
    yesterday.setDate(today.getDate() - 1);
    if (when.toDateString() === today.toDateString()) return `today ${time}`;
    if (when.toDateString() === yesterday.toDateString()) return `yesterday ${time}`;
    return `${when.toLocaleDateString([], { month: "short", day: "numeric" })} ${time}`;
  }

  /** @param {number} bytes  @returns {string} e.g. "1.2 MB" */
  function formatSize(bytes) {
    if (bytes < 1_000_000) return `${Math.max(1, Math.round(bytes / 1000))} KB`;
    return `${(bytes / 1_000_000).toFixed(1)} MB`;
  }

  /** "/Users/me/Violinist/backups/x.zip" -> "x.zip" */
  const fileName = (path) => path.split("/").pop();

  /** "/Users/me/Violinist" -> "~/Violinist" (shorter, like the mockup). */
  const tildePath = (path) => path.replace(/^\/Users\/[^/]+/, "~");

  loadStatus();
</script>

<div class="screen">
  <div class="title-row">
    <h1>{route.title}</h1>
    <!-- Status pill (approved UX addition): is everything healthy? -->
    {#if loadError}
      <span class="pill bad" role="status">● Server not reachable</span>
    {:else if status}
      <span class="pill ok" role="status">
        ● Server OK · v{status.app_version} · schema {status.schema_version}
      </span>
    {/if}
  </div>

  {#if loadError}
    <p class="card error">{loadError} Start it with <code>scripts/run.sh</code>.</p>
  {/if}

  <div class="columns">
    <section class="card panel">
      <b class="panel-title">Data</b>
      <div class="row">
        <div class="label">
          <div class="name">Library folder</div>
          <div class="hint">songs, marks, recordings</div>
        </div>
        <code class="value" title={status?.data_dir}
          >{status ? tildePath(status.data_dir) : "…"}</code
        >
      </div>
      <div class="row">
        <div class="label">
          <div class="name">Database</div>
          <div class="hint">profile: {status?.profile.name ?? "…"}</div>
        </div>
        <code class="value" title={status?.db_path}
          >{status ? fileName(status.db_path) : "…"}</code
        >
      </div>
      <div class="row">
        <div class="label">
          <div class="name">Backup</div>
          <div class="hint">
            {#if status?.last_backup}
              last: {formatWhen(status.last_backup.created_at)}
            {:else if status}
              no backups yet
            {:else}
              …
            {/if}
          </div>
        </div>
        <div class="actions">
          <button class="btn small" onclick={backupNow} disabled={backingUp || !status}>
            {backingUp ? "Backing up…" : "Back up now"}
          </button>
          <button class="btn small" disabled title="Coming later">Restore…</button>
        </div>
      </div>
      {#if backupMsg}
        <p class="backup-msg" role="status">{backupMsg}</p>
      {/if}
      <p class="hint foot">
        Backups are zips in {status ? tildePath(status.data_dir) : "~/Violinist"}/backups.
        Time Machine also covers the folder.
      </p>
    </section>

    <section class="card panel later">
      <b class="panel-title">Scoring · Pitch · Metronome · Microphone · Page turning</b>
      <p class="muted">
        These settings are already saved with their defaults (±10¢ intonation, ±30 ms timing,
        A4 = 440 Hz, 1-bar count-in …). Controls to change them arrive with each feature: pitch +
        metronome in Phase 3, page turning in Phase 9.
      </p>
    </section>
  </div>
</div>

<style>
  .title-row {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  h1 {
    margin: 4px 0 0;
    font-size: 22px;
  }
  .pill {
    font-size: 12px;
    font-weight: 600;
    padding: 4px 10px;
    border-radius: 12px;
  }
  /* Text + dot, not color alone, carries the meaning. */
  .pill.ok {
    background: var(--accent-soft);
    color: var(--accent);
  }
  .pill.bad {
    background: var(--warn-soft);
    color: var(--sharp);
  }
  .error {
    margin: 0;
    padding: 12px 16px;
    background: var(--warn-soft);
    color: var(--sharp);
  }
  .columns {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
    align-items: start;
  }
  @media (max-width: 800px) {
    .columns {
      grid-template-columns: 1fr;
    }
  }
  .panel {
    padding: 14px 18px 8px;
  }
  .panel-title {
    font-size: 15px;
  }
  .row {
    display: flex;
    gap: 20px;
    align-items: center;
    padding: 14px 0;
    border-top: 1px solid var(--row-border);
    margin-top: 10px;
  }
  .row + .row {
    margin-top: 0;
  }
  .label {
    flex: 1;
  }
  .name {
    font-size: 14px;
    font-weight: 600;
  }
  .hint {
    font-size: 12px;
    color: var(--muted);
  }
  .value {
    font-size: 13px;
    padding: 6px 10px;
    border-radius: 8px;
    background: var(--surface-alt);
    border: 1px solid var(--row-border);
  }
  .actions {
    display: flex;
    gap: 8px;
  }
  .backup-msg {
    margin: 0 0 8px;
    font-size: 13px;
    color: var(--accent);
  }
  .foot {
    margin: 4px 0 8px;
  }
  .later p {
    font-size: 13px;
    line-height: 1.5;
  }
</style>
