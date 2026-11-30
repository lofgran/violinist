<!--
  AddMusicMenu.svelte — the "+ Add Music" dropdown in the top bar.

  Two short sections instead of sub-menus (easier to scan and click):
    IMPORT   MusicXML file…           works now (Phase 1)
             PDF or scan…             Phase 2 (Audiveris), shown greyed
    CREATE   Song entry…              works now: details today, music later
             Scale & arpeggio drill…  Phase 7, greyed (one generator; pick
                                      scale, arpeggio or both inside it)
             Blank score…             Phase 2 (needs the editor), greyed

  Greyed items stay visible so you can see what is coming. When a phase
  lands, remove `disabled` and add `onselect`.

  Props: none
  State: none (opening dialogs goes through addMusic.svelte.js)
-->
<script>
  import Menu from "./Menu.svelte";
  import { pickAndImport, startEntry } from "../addMusic.svelte.js";

  const items = [
    { section: "Import" },
    {
      label: "MusicXML file…",
      hint: ".musicxml · .mxl",
      onselect: pickAndImport,
    },
    { label: "PDF or scan…", hint: "Phase 2", disabled: true },
    { section: "Create" },
    {
      label: "Song entry…",
      hint: "details now, music later",
      onselect: startEntry,
    },
    { label: "Scale & arpeggio drill…", hint: "Phase 7", disabled: true },
    { label: "Blank score…", hint: "Phase 2", disabled: true },
  ];
</script>

<Menu label="+ Add Music" buttonClass="btn dark" align="right" {items} />
