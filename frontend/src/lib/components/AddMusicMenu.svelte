<!--
  AddMusicMenu.svelte — the "+ Add Music" dropdown in the top bar.

  Two short sections instead of sub-menus (easier to scan and click).
  Labels are short and plain; the grey hint fits on the same line:
    IMPORT   MusicXML file   .mxl · .musicxml      Phase 1
             PDF or photos   app reads the notes   Phase 2a (homr)
    CREATE   Empty song      add music later       details now (title, tags…)
             Blank score     write the notes       empty violin part, filled
                                                   in with the Editor (2b)
             Scale drill     Phase 7, greyed (scales, arpeggios or both)

  Greyed items stay visible so you can see what is coming. When a phase
  lands, remove `disabled` and add `onselect`.

  Props: none
  State: none (opening dialogs goes through addMusic.svelte.js)
-->
<script>
  import Menu from "./Menu.svelte";
  import {
    pickAndImport,
    pickAndScan,
    startBlank,
    startEntry,
  } from "../addMusic.svelte.js";

  // Short, plain labels; the grey hint says what you get (one line each).
  const items = [
    { section: "Import" },
    {
      label: "MusicXML file",
      hint: ".mxl · .musicxml",
      onselect: pickAndImport,
    },
    {
      label: "PDF or photos",
      hint: "app reads the notes",
      onselect: pickAndScan,
    },
    { section: "Create" },
    { label: "Empty song", hint: "add music later", onselect: startEntry },
    { label: "Blank score", hint: "write the notes", onselect: startBlank },
    { label: "Scale drill", hint: "Phase 7", disabled: true },
  ];
</script>

<Menu label="+ Add Music" buttonClass="btn dark" align="right" {items} />
