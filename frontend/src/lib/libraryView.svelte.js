/**
 * libraryView.svelte.js — the Library's search, filter, sort and grouping choices.
 *
 * Kept outside Library.svelte so they survive going to a Song and back
 * (the screen component is rebuilt on every visit). They live only in
 * memory for this browser session: the spec forbids browser storage
 * (project.md §1.3), and they are quick to set again. If you want them
 * remembered across restarts, they can become profile settings later.
 */

/**
 * @type {{
 *   query: string,
 *   filter: string,
 *   sort: "recent" | "title" | "added",
 *   groupByTag: boolean,
 *   showArchived: boolean,
 *   collapsed: string[],
 * }}
 *   query         search text
 *   filter        "all" | "tag:<id>" | "untagged" | "needs-check" | "highlights"
 *   sort          "recent" = last opened first, "title" = A–Z, "added" = newest first
 *   groupByTag    show sections per tag instead of one list
 *   showArchived  include archived songs (dimmed)
 *   collapsed     keys of folded sections when grouped, e.g. ["tag:3", "untagged"]
 */
export const libraryView = $state({
  query: "",
  filter: "all",
  sort: "recent",
  groupByTag: false,
  showArchived: false,
  collapsed: [],
});

/** Put search and filter back to "show everything" (keeps sort/grouping). */
export function clearLibraryFilters() {
  libraryView.query = "";
  libraryView.filter = "all";
}
