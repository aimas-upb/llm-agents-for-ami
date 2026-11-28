/**
 * glossary.js: the metric glossary, one click from anywhere in the Metrics tab.
 *
 * The glossary is the dataset's own `glossary.json` (served by `/api/metrics/glossary`): for each
 * metric a definition, formula, unit, direction and "what caps or inflates it". Every metric name
 * in the tab carries a small "?" button (`glossaryButton`) and the top bar has a Glossary button;
 * both open the same drawer, on the metric clicked or on the search box. One example: the "?"
 * next to "Episode pass rate" opens the drawer on `pass_rate`, whose entry also carries the
 * do-nothing floor, so the reader meets the floor where the number is.
 */

import { get } from "./api.js";
import { clear, h, note } from "./dom.js";
import { fmtPct } from "./metricsfmt.js";
import { openDrawer } from "./drawer.js";

let entries = new Map();      // metric id -> entry
let families = [];            // [{id, title, count}] in the glossary's own (D40) order
let floorInfo = null;

/** Load the glossary once (the api cache keeps it); returns the id -> entry map. */
export async function loadGlossary() {
  const data = await get("/metrics/glossary");
  entries = new Map(data.metrics.map((m) => [m.id, m]));
  families = data.families;
  floorInfo = data.floor;
  return entries;
}

/** Whether the glossary has an entry for `id` (so a "?" button is worth drawing). */
export function hasEntry(id) {
  return entries.has(id);
}

/** The direction in words: what a better value looks like. */
function directionText(direction) {
  return { higher: "higher is better", lower: "lower is better", neutral: "neither direction is better (a count)" }[direction] || direction;
}

/** The floor of an entry as text ("feasible 10.7%, mixed 2.3%, infeasible 100.0%"). */
function floorText(floor) {
  return Object.entries(floor).map(([k, v]) => `${k} ${fmtPct(v)}`).join(", ");
}

/** The card of one entry: definition, formula, unit, direction, applicability, caveats, floor. */
function entryCard(entry) {
  const row = (label, value, cls = "") => (value ? h("div", { class: "gl-row" }, h("dt", {}, label), h("dd", { class: cls }, value)) : null);
  return h("div", { class: "gl-card", "data-metric": entry.id },
    h("h3", {}, entry.name), h("code", { class: "dim" }, entry.id),
    h("dl", {}, row("Definition", entry.definition), row("Formula", entry.formula, "val"), row("Unit", entry.unit),
      row("Direction", directionText(entry.direction)), row("Applies to", entry.suites === "both" ? "HomeBench and SimuHome" : entry.suites),
      row("What caps or inflates it", entry.caps_inflates),
      entry.floor ? row("Do-nothing floor (D40)", `${floorText(entry.floor)}. ${floorInfo ? floorInfo.draw_on : ""}`.trim()) : null));
}

/** The list of entries, grouped by family in the glossary's order, filtered by `query`. */
function entryList(query, select) {
  const q = query.trim().toLowerCase();
  const matches = (m) => !q || [m.id, m.name, m.definition].some((t) => String(t).toLowerCase().includes(q));
  const box = h("div", { class: "gl-list" });
  for (const family of families) {
    const mine = [...entries.values()].filter((m) => m.family === family.id && matches(m));
    if (!mine.length) continue;
    const list = h("div", { class: "gl-items" }, mine.map((m) => h("button", { class: "gl-item", "data-metric": m.id, onclick: () => select(m.id) },
      h("span", {}, m.name), h("span", { class: "dim" }, m.suites === "both" ? "" : m.suites))));
    const fold = h("details", { class: "fold", open: Boolean(q) }, h("summary", {}, `${family.title} (${mine.length})`), list);
    box.append(fold);
  }
  if (!box.children.length) box.append(note("No metric matches that text.", "info"));
  return box;
}

/**
 * Open the glossary drawer, on `metricId` when given (its card first, the full searchable list
 * below). An id the glossary does not know is said so rather than silently ignored.
 */
export function openGlossary(metricId = null) {
  const card = h("div", { class: "gl-selected" });
  const list = h("div", {});
  const search = h("input", { type: "search", class: "gl-search", placeholder: "search the metrics (name, id, definition)", "aria-label": "search the glossary" });
  const select = (id) => {
    clear(card);
    const entry = entries.get(id);
    card.append(entry ? entryCard(entry) : note(`The glossary has no entry for "${id}".`, "warn"));
    card.scrollIntoView?.({ block: "nearest" });
  };
  const refill = () => clear(list).append(entryList(search.value, select));
  search.addEventListener("input", refill);
  if (metricId) select(metricId);
  else card.append(note("Pick a metric below, or search. Every number in the tab has its own ? button.", "info"));
  refill();
  openDrawer("glossary", "Metric glossary", h("div", {}, card, search, list),
    { subtitle: `${entries.size} metrics, from the dataset's glossary.json` });
}

/** The small "?" button that opens the glossary on `id`; nothing when the glossary lacks the id. */
export function glossaryButton(id) {
  if (!hasEntry(id)) return null;
  return h("button", { class: "gl-btn", title: `what is this? (${id})`, "aria-label": `glossary: ${entries.get(id).name}`,
    "data-metric": id, onclick: (event) => { event.stopPropagation(); openGlossary(id); } }, "?");
}
