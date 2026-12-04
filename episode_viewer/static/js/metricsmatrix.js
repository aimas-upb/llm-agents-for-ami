/**
 * metricsmatrix.js: the Metrics tab's experiment matrix (`#/metrics/matrix`): two settings of the
 * experiment as the rows and the columns of a grid, every cell a pair of values, drawn from what the
 * dataset holds. It answers "which combinations did we run, which did we not, and which cannot exist".
 *
 * A cell is one of four states, each written in words as well as drawn (never only a colour):
 *
 *  - done: at least one complete run; the cell shows its pass rate (a range when several runs share it);
 *  - flagged: runs exist, but all partial or on another episode set, so the number is "~" and not comparable;
 *  - not run: the registry's rules allow the combination and no run has it (a gap to fill);
 *  - impossible: the rules forbid it (a gpt model cannot run GENRE); the reason is in the cell's title.
 *
 * What the grid merges is always on the page: the settings that vary among the runs but are on neither
 * axis (a cell holds every run with its two values, whatever else they ran with), the settings an axis
 * value fixes completely (a row cannot be read apart from them), where each axis's values come from, and
 * the excluded folders that are in no cell. One suite at a time: HomeBench and SimuHome are never mixed.
 *
 * The state lives in the hash (`?suite=&rows=&cols=&f.<setting>=a,b`), so a matrix is a link. Clicking a
 * cell lists its runs under the grid, each with its interval and a link to its metrics.
 */

import { get } from "./api.js";
import { details, fill, h, note, table } from "./dom.js";
import { picker } from "./metricscompare.js";
import { FLAG_WORDS, MATRIX_STATES, SUITES, SUITE_LABEL, axisLabel, facetCounts, fmtCi, fmtN, fmtPct, matrixCell, queryString } from "./metricsfmt.js";
import { flagBadges } from "./metrictables.js";
import { valueLabel } from "./names.js";

/** The matrix the hash names, with the defaults for a bare `#/metrics/matrix`. */
export function matrixDefaults() {
  return { suite: "homebench", rows: "model.structuring", cols: "decoding", filters: {} };
}

/** The settings of a catalog that a matrix can use: its filter keys without the two that are not settings. */
function settingsOf(catalog) {
  return catalog.filter_keys.filter((key) => key !== "suite" && key !== "family");
}

/** A list of `setting: value, value` as one line of text. */
function listing(map) {
  return Object.entries(map).map(([axis, values]) => `${axisLabel(axis)} (${values.map((v) => valueLabel(axis, v)).join(", ")})`).join("; ");
}

// -- the caveats under the grid -----------------------------------------------------------------------------

/** Everything the grid does not show on its face: merged settings, tied axes, where values come from, unplaced folders. */
function caveats(data) {
  const blocks = [];
  const merged = Object.keys(data.collapsed);
  blocks.push(merged.length
    ? note(`Merged in every cell: ${listing(data.collapsed)}. A cell holds every run with its two values whatever else it ran with; fix one of these settings with a filter above to separate them.`, "info")
    : note("No other setting varies among these runs: nothing is merged in a cell.", "info"));
  for (const axis of [data.rows_axis, data.cols_axis]) {
    const tied = data.coupled[axis] || [];
    if (tied.length) {
      blocks.push(note(`Every value of ${axisLabel(axis)} fixes ${tied.map(axisLabel).join(", ")} completely, so a ${axisLabel(axis)} cannot be read apart from them: a difference between two of its values is a difference in those settings too.`, "warn"));
    }
  }
  const observed = [data.rows_axis, data.cols_axis].filter((axis) => data.universe[axis].source === "observed");
  if (observed.length) {
    blocks.push(note(`${observed.map(axisLabel).join(" and ")}: the values listed are the ones some run has. A value nobody tried is not a row or a column, so it cannot show as a gap here.`, "warn"));
  }
  if (data.excluded_unplaced.count) {
    blocks.push(details(`${data.excluded_unplaced.count} excluded folders are in no cell`, () => h("div", {}, h("p", { class: "hint" }, data.excluded_unplaced.note),
      table(["folder", "why it is left out"], data.excluded_unplaced.items.map((x) => [h("code", {}, x.folder), x.reason])))));
  }
  return h("div", { class: "mx-caveats" }, blocks);
}

// -- the grid -----------------------------------------------------------------------------------------------------

/** The legend and the counts: how many cells are in each state. */
function summary(data) {
  const c = data.counts;
  return h("div", { class: "mx-summary", "data-counts": JSON.stringify(c) },
    Object.keys(MATRIX_STATES).map((state) => h("span", { class: `mx-key mx-${state}` }, `${MATRIX_STATES[state]}: ${c[state]}`)),
    h("span", { class: "dim" }, ` of ${c.cells} cells`));
}

/** The runs of one cell, with their intervals and links, under the grid. */
function cellDetail(data, row, cell, hooks) {
  const head = `${axisLabel(data.rows_axis)} = ${valueLabel(data.rows_axis, row)}, ${axisLabel(data.cols_axis)} = ${valueLabel(data.cols_axis, cell.column)}`;
  const state = h("p", {}, h("b", {}, MATRIX_STATES[cell.state]), cell.reason ? `: ${cell.reason}` : "");
  const runs = cell.runs.length ? table(["run", "pass rate", "95% interval", "n", ""], cell.runs.map((r) => {
    const p = r.pass_rate;
    return [h("span", { title: r.name }, r.short_name || r.run, h("br"), h("span", { class: "dim run-label" }, r.run), " ", flagBadges(r.flags, FLAG_WORDS)),
      p ? h("b", {}, fmtPct(p.value)) : "-", p ? fmtCi(p.ci_low, p.ci_high) : "", p ? fmtN(p.n) : "",
      h("button", { class: "btn", onclick: () => hooks.openRun(data.suite, r.run) }, "open metrics")];
  }), "tbl-matrix-runs") : null;
  const merged = cell.hidden_differences.length ? note(`The runs in this cell differ in ${listing(Object.fromEntries(cell.hidden_differences.map((d) => [d.dimension, d.values])))}.`, "warn") : null;
  return h("div", { class: "mx-detail", "data-cell": `${row}|${cell.column}` }, h("h4", {}, head), state, runs, merged);
}

/** The grid itself: a header of column values, a row per row value, a button per cell. */
function grid(data, onPick) {
  const head = h("tr", {}, h("th", { class: "mx-corner" }, `${axisLabel(data.rows_axis)} / ${axisLabel(data.cols_axis)}`),
    data.rows[0].cells.map((c) => h("th", { scope: "col", title: c.column }, valueLabel(data.cols_axis, c.column))));
  const body = data.rows.map((row) => h("tr", {}, h("th", { scope: "row", title: row.value }, valueLabel(data.rows_axis, row.value)),
    row.cells.map((cell) => {
      const view = matrixCell(cell);
      const open = cell.runs.length || cell.reason;
      return h("td", { class: `mx-cell ${view.cls}`, "data-state": cell.state },
        h("button", { class: "mx-btn", title: view.title, disabled: open ? null : true, onclick: () => onPick(row.value, cell) }, view.text));
    })));
  return h("div", { class: "scroll-x" }, h("table", { class: "mx-grid", "data-rows": data.rows_axis, "data-cols": data.cols_axis }, h("thead", {}, head), h("tbody", {}, body)));
}

// -- the page ---------------------------------------------------------------------------------------------------

/**
 * Render the matrix into `root`. `catalog` is the backend's `/metrics/runs` answer (its runs give the
 * filter choices); `state` is `{suite, rows, cols, filters}` and is changed in place; `hooks` has
 * `onState()` (the router writes the hash) and `openRun(suite, label)`.
 */
export async function renderMatrix(root, catalog, state, hooks) {
  const settings = settingsOf(catalog);
  const controls = h("div", { class: "mx-controls" });
  const out = h("div", { class: "mx-out", "data-matrix": "" });
  fill(root, h("div", { class: "sec-head" }, h("h3", {}, "Experiment matrix"),
    h("p", { class: "hint" }, "Two settings as rows and columns: which combinations have a run, which are a gap, which cannot exist. One suite at a time; a cell holds every run with its two values.")), controls, out);

  // 1. Every change of a control rewrites the hash and draws again.
  const change = (patch) => {
    Object.assign(state, patch);
    for (const axis of [state.rows, state.cols]) delete state.filters[axis];   // a filter on an axis would remove rows
    hooks.onState();
    draw();
  };
  // 2. The controls: the suite, the two settings, and a filter per other setting that varies in the suite.
  const drawControls = () => {
    const items = catalog.items.filter((item) => item.suite === state.suite);
    const suiteTabs = h("div", { class: "mini-tabs", role: "group", "aria-label": "suite" }, SUITES.map((suite) =>
      h("button", { class: `mini-tab${suite === state.suite ? " active" : ""}`, "data-suite": suite, onclick: () => change({ suite, filters: {} }) }, SUITE_LABEL[suite])));
    const pick = (label, key) => picker(label, settings, state[key], (value) => change(value === (key === "rows" ? state.cols : state.rows) ? { [key]: value, [key === "rows" ? "cols" : "rows"]: state[key] } : { [key]: value }),
      { id: key, show: axisLabel });
    const filters = settings.filter((axis) => axis !== state.rows && axis !== state.cols).map((axis) => {
      const values = facetCounts(items, axis);
      if (values.length < 2 && !(state.filters[axis] || []).length) return null;
      return h("div", { class: "cf-group", "data-filter-group": axis }, h("span", { class: "cf-name" }, axisLabel(axis)),
        h("div", { class: "cf-chips" }, values.map(([value, count]) => {
          const on = (state.filters[axis] || []).includes(value);
          return h("button", { class: `chip-filter${on ? " on" : ""}`, "aria-pressed": on, "data-filter": axis, "data-value": value, onclick: () => {
            const now = new Set(state.filters[axis] || []);
            if (on) now.delete(value); else now.add(value);
            change({ filters: { ...state.filters, [axis]: [...now] } });
          } }, valueLabel(axis, value), " ", h("span", { class: "dim" }, count));
        })));
    });
    fill(controls, suiteTabs, h("div", { class: "controls" }, pick("Rows", "rows"), pick("Columns", "cols")),
      filters.some(Boolean) ? h("div", { class: "cat-filters" }, h("p", { class: "hint" }, "Filter a setting to fix it for every cell (the rows and columns stay)."), h("div", { class: "cf-main" }, filters)) : null);
  };
  // 3. The matrix of the current state: the grid, the cell detail, then everything the grid merges.
  const draw = async () => {
    drawControls();
    let data;
    try {
      data = await get(`/metrics/matrix${queryString({ suite: state.suite, rows: state.rows, cols: state.cols, ...state.filters })}`);
    } catch (error) {
      fill(out, note(error.message, "bad"));
      return;
    }
    const detail = h("div", { class: "mx-detail-box" });
    const onPick = (row, cell) => fill(detail, cellDetail(data, row, cell, hooks));
    fill(out, summary(data), grid(data, onPick), detail, caveats(data), h("p", { class: "hint" }, data.notes[0]));
  };
  await draw();
}
