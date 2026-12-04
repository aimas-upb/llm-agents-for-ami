/**
 * metricscatalog.js: the Metrics tab's run catalog (`#/metrics`): which runs exist, filtered by
 * suite and by any dimension, and the selection that the comparison views work on.
 *
 * Filters are multi-select chips: values of one dimension are alternatives (decoding = free OR
 * iri_trie_v2), different dimensions combine (AND). The four dimensions that most often separate
 * the arms are always visible, the rest sit in a fold. Each run row shows its headline pass rate with
 * its interval and n (the same cell the replay's index shows), its main settings, and a badge when
 * it is flagged (a partial run, or one with another episode set than the rest of its suite). Selecting
 * runs of both suites is allowed: the comparison view draws one panel per suite and never averages them.
 */

import { details, fill, h, note, table } from "./dom.js";
import { svgEl } from "./graphexport.js";
import { glossaryButton } from "./glossary.js";
import { FAMILY_NAMES, valueLabel } from "./names.js";
import { FLAG_WORDS, SUITES, SUITE_LABEL, catalogFilter, facetCounts, fmtCi, fmtN, fmtPct, groupBySuite } from "./metricsfmt.js";

/** The dimensions always visible as filters; the rest are behind "More dimensions". */
const MAIN_DIMENSIONS = ["suite", "decoding", "family", "hardware", "model.structuring"];

/** A mini dot-and-interval for a headline cell, 0 to 100% on a fixed 110 px axis (so rows compare). */
function miniDot(cell) {
  const x = (v) => 4 + v * 102;
  const svg = svgEl("svg", { class: "mini-dot", width: 110, height: 16, viewBox: "0 0 110 16", role: "img", "aria-label": `pass rate ${fmtPct(cell.value)}` },
    svgEl("line", { x1: 4, y1: 8, x2: 106, y2: 8, stroke: "#e1e0d9" }));
  if (cell.ci_low !== null && cell.ci_low !== undefined) svg.append(svgEl("line", { x1: x(cell.ci_low), y1: 8, x2: x(cell.ci_high), y2: 8, stroke: "#2a78d6", "stroke-width": 2 }));
  svg.append(svgEl("circle", { cx: x(cell.value), cy: 8, r: 4, fill: "#2a78d6", stroke: "#ffffff", "stroke-width": 1.5 }));
  return svg;
}

/** The headline cell of a run: the pass rate, its interval, n, and the mini dot. */
function headlineCell(item) {
  const cell = item.headline && item.headline.pass_rate;
  if (!cell) return h("span", { class: "dim" }, item.note || "no headline");
  return h("span", { class: "hl" }, miniDot(cell), " ", h("b", {}, fmtPct(cell.value)), " ", h("span", { class: "dim" }, `${fmtCi(cell.ci_low, cell.ci_high)} ${fmtN(cell.n)}`));
}

/**
 * Render the catalog into `root`. `catalog` is the backend's `/metrics/runs` answer; `state` is
 * `{filters: {key: [values]}, selected: [labels]}` and is changed in place; `hooks` has `onState()`
 * (the router writes the hash), `openRun(item)` and `compare(labels)`.
 */
export function renderCatalog(root, catalog, state, hooks) {
  const items = catalog.items;
  const filterBox = h("div", { class: "cat-filters" });
  const selBar = h("div", { class: "cat-selbar" });
  const tableBox = h("div", { class: "cat-table" });

  // 1. One filter group: a chip per value with its run count; pressing toggles it (multi-select).
  const group = (key) => {
    const values = facetCounts(items, key);
    const chips = values.map(([value, count]) => {
      const pressed = (state.filters[key] || []).includes(value);
      return h("button", { class: `chip-filter${pressed ? " on" : ""}`, "aria-pressed": pressed, "data-filter": key, "data-value": value,
        onclick: (event) => {
          const now = new Set(state.filters[key] || []);
          if (now.has(value)) now.delete(value); else now.add(value);
          state.filters[key] = [...now];
          event.currentTarget.classList.toggle("on", now.has(value));
          event.currentTarget.setAttribute("aria-pressed", String(now.has(value)));
          hooks.onState();
          drawTable();
        }, title: value }, key === "suite" ? SUITE_LABEL[value] || value : valueLabel(key, value), h("span", { class: "dim" }, ` ${count}`));
    });
    return h("div", { class: "cf-group" }, h("span", { class: "cf-name" }, key), h("div", { class: "cf-chips" }, chips));
  };
  const more = catalog.filter_keys.filter((k) => !MAIN_DIMENSIONS.includes(k));
  filterBox.append(h("div", { class: "cf-main" }, MAIN_DIMENSIONS.filter((k) => catalog.filter_keys.includes(k)).map(group)),
    details(`More dimensions (${more.length})`, () => h("div", { class: "cf-main" }, more.map(group))),
    h("div", { class: "cf-actions" }, h("button", { class: "btn btn-small", onclick: () => {
      state.filters = {};
      hooks.onState();
      renderCatalog(root, catalog, state, hooks);
    } }, "Clear filters")));

  // 2. The selection bar: how many runs per suite, and what can be done with them.
  const drawSelection = () => {
    const bySuite = groupBySuite(state.selected, items);
    const parts = SUITES.filter((s) => bySuite[s]).map((s) => `${bySuite[s].length} ${SUITE_LABEL[s]}`);
    fill(selBar, h("b", {}, `${state.selected.length} selected`), parts.length ? h("span", { class: "dim" }, ` (${parts.join(", ")})`) : null,
      h("span", { class: "spacer" }),
      h("button", { class: "btn btn-small", onclick: () => { state.selected = [...new Set([...state.selected, ...shown().map((i) => i.label)])]; hooks.onState(); drawTable(); } }, "Select all shown"),
      h("button", { class: "btn btn-small", onclick: () => { state.selected = []; hooks.onState(); drawTable(); } }, "Clear selection"),
      h("button", { class: "btn", disabled: state.selected.length < 1 ? true : null, "data-action": "compare", onclick: () => hooks.compare(state.selected) },
        state.selected.length === 1 ? "Open comparison (one run)" : "Compare selected"));
    if (Object.keys(bySuite).length > 1) selBar.append(h("div", { class: "cat-warn dim" }, "The selection spans both suites: the comparison shows one panel per suite and never averages them."));
  };
  const shown = () => catalogFilter(items, state.filters);

  // 3. The run table for the filtered runs.
  const drawTable = () => {
    const rows = shown();
    const body = rows.map((item) => {
      const checked = state.selected.includes(item.label);
      const box = h("input", { type: "checkbox", checked: checked ? true : null, "aria-label": `select ${item.label}`, "data-run": item.label, onchange: (event) => {
        state.selected = event.target.checked ? [...new Set([...state.selected, item.label])] : state.selected.filter((l) => l !== item.label);
        hooks.onState();
        drawSelection();
      } });
      const flags = item.flags.map((f) => h("span", { class: "badge b-warn", title: f.reason }, FLAG_WORDS[f.code] || f.code));
      const row = [box, h("span", {}, h("a", { href: `#/metrics/run/${item.suite}/${encodeURIComponent(item.label)}`, class: "run-link", "data-run-link": item.label,
        title: item.name, onclick: (event) => { event.preventDefault(); hooks.openRun(item); } }, item.name),
      h("div", { class: "dim run-label" }, `report label ${item.label}`)), SUITE_LABEL[item.suite], FAMILY_NAMES[item.family] || item.family,
      h("span", { class: "dim" }, item.description),
      headlineCell(item), h("span", {}, flags)];
      row.rowClass = item.flags.length ? "row-flagged" : "";
      return row;
    });
    fill(tableBox, h("p", { class: "dim cat-count" }, `${rows.length} of ${catalog.of} runs shown`),
      rows.length ? table(["", "experiment", "suite", "decoding", "description", "pass rate (95% interval, n)", "flags"], body, "tbl-catalog") : note("No run matches these filters.", "info"));
    drawSelection();
  };
  drawTable();
  fill(root, h("div", { class: "toolbar-row" }, h("h2", {}, "Runs"), glossaryButton("pass_rate"),
    h("span", { class: "dim" }, "Choose runs, then compare them. A row's name opens its own metrics.")), filterBox, selBar, tableBox);
}
