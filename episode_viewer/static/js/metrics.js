/**
 * metrics.js: the Metrics tab's page: what the hash names (`#/metrics...`) and which view to draw.
 *
 * Three views share one state that lives in the URL, so every view is a link:
 *
 *     #/metrics                                  the run catalog (filters and the selection)
 *     #/metrics/run/homebench/G2                 one run's metrics, panel by panel
 *     #/metrics/compare?runs=G2,H2&mode=paired   the selected runs compared
 *     #/metrics/matrix?suite=homebench&rows=...  two settings as a grid: runs done, gaps, impossible cells
 *
 * Choosing something inside a view (a filter chip, a picker, a mode) updates the hash with
 * `replaceState` (no history entry, no re-render of the whole page); opening a run or the comparison
 * sets `location.hash`, which main.js turns into `showMetrics()`. One example: ticking G2 and H2 in the
 * catalog writes `?sel=G2,H2`; "Compare selected" goes to `#/metrics/compare?runs=G2,H2&mode=side`;
 * the browser's back button returns to the catalog with the same filters and selection.
 *
 * The tab only GETs `/api/metrics/...` (the offline dataset); when no dataset is built it says so and
 * names the build command instead of drawing empty charts.
 */

import { get } from "./api.js";
import { badge, clear, fill, h, note } from "./dom.js";
import { loadGlossary, openGlossary } from "./glossary.js";
import { setRunNames } from "./names.js";
import { renderCatalog } from "./metricscatalog.js";
import { renderCompare } from "./metricscompare.js";
import { matrixDefaults, renderMatrix } from "./metricsmatrix.js";
import { renderRun } from "./metricsrun.js";
import { MODES, formatMap, list, metricsHash, parseMap, parseMetricsHash } from "./metricsfmt.js";

const $ = (id) => document.getElementById(id);

// What the tab remembers while the page is open (leaving to a replay and coming back keeps it).
const mem = {
  filters: {}, selected: [],
  compare: { runs: [], mode: "side", flagged: false, baseline: {}, compared: {}, dimension: {}, baseValue: {} },
  matrix: matrixDefaults(),
  lastHash: "#/metrics", catalog: null, status: null,
};

// -- state <-> hash -------------------------------------------------------------------------------------------

/** The catalog's hash parameters: `f.<dimension>=a,b` per filter and `sel=` for the selection. */
function catalogParams() {
  const params = {};
  for (const [key, values] of Object.entries(mem.filters)) if (values.length) params[`f.${key}`] = values.join(",");
  if (mem.selected.length) params.sel = mem.selected.join(",");
  return params;
}

/** The comparison's hash parameters. */
function compareParams() {
  const c = mem.compare;
  return { runs: c.runs, mode: c.mode, flagged: c.flagged ? "1" : null, bl: formatMap(c.baseline), cmp: formatMap(c.compared), dim: formatMap(c.dimension), bv: formatMap(c.baseValue) };
}

/** The matrix's hash parameters: the suite, the two settings and `f.<setting>=a,b` per filter. */
function matrixParams() {
  const m = mem.matrix;
  const params = { suite: m.suite, rows: m.rows, cols: m.cols };
  for (const [key, values] of Object.entries(m.filters)) if (values.length) params[`f.${key}`] = values.join(",");
  return params;
}

/** Load the memory from a hash that carries parameters (a bare hash keeps what was remembered). */
function loadParams(route) {
  const p = route.params;
  if (route.view === "catalog" && Object.keys(p).length) {
    mem.filters = {};
    for (const [key, value] of Object.entries(p)) if (key.startsWith("f.")) mem.filters[key.slice(2)] = list(value);
    mem.selected = list(p.sel);
  }
  if (route.view === "matrix" && Object.keys(p).length) {
    const defaults = matrixDefaults();
    mem.matrix = { suite: p.suite || defaults.suite, rows: p.rows || defaults.rows, cols: p.cols || defaults.cols, filters: {} };
    for (const [key, value] of Object.entries(p)) if (key.startsWith("f.")) mem.matrix.filters[key.slice(2)] = list(value);
  }
  if (route.view === "compare" && p.runs) {
    mem.compare = { runs: list(p.runs), mode: MODES.some((m) => m.id === p.mode) ? p.mode : "side", flagged: p.flagged === "1",
      baseline: parseMap(p.bl), compared: parseMap(p.cmp), dimension: parseMap(p.dim), baseValue: parseMap(p.bv) };
  }
}

/** Write the current view's state into the hash without adding a history entry or re-rendering. */
function syncHash(view) {
  const hash = view === "compare" ? metricsHash({ view, params: compareParams() })
    : view === "matrix" ? metricsHash({ view, params: matrixParams() }) : metricsHash({ view: "catalog", params: catalogParams() });
  mem.lastHash = hash;
  history.replaceState(null, "", hash);
}

/** The hash of the last Metrics view (the top bar's Metrics link returns there). */
export function lastMetricsHash() {
  return mem.lastHash;
}

// -- the shell ---------------------------------------------------------------------------------------------------

/** The dataset's identity under the tab title: version, build time, commit, and an honest dirty-tree badge. */
function statusLine(status) {
  return h("div", { class: "chips ds-status", "data-built": String(status.built) },
    badge(`dataset ${status.dataset_version}`, "b-info"), badge(`${status.runs} runs`, "b-mute", Object.entries(status.suites).map(([s, n]) => `${n} ${s}`).join(", ")),
    badge(`built ${String(status.built_at).slice(0, 10)}`, "b-mute"), badge(`commit ${String(status.commit).slice(0, 8)}`, "b-mute"),
    status.dirty ? badge("built from a dirty tree", "b-warn", "the code that built this dataset had uncommitted changes") : null,
    status.partial_runs && status.partial_runs.length ? badge(`${status.partial_runs.length} partial runs`, "b-warn") : null);
}

/** The Runs / Compare / Matrix navigation inside the tab. */
function tabNav(view) {
  const tab = (id, label, go) => h("button", { class: `tab${view === id ? " active" : ""}`, "data-metrics-tab": id, onclick: go }, label);
  return h("div", { class: "tabs metrics-tabs", role: "tablist" },
    tab("catalog", "Runs", () => { location.hash = metricsHash({ view: "catalog", params: catalogParams() }); }),
    tab("compare", `Compare${mem.compare.runs.length ? ` (${mem.compare.runs.length})` : ""}`, () => { location.hash = metricsHash({ view: "compare", params: compareParams() }); }),
    tab("matrix", "Matrix", () => { location.hash = metricsHash({ view: "matrix", params: matrixParams() }); }),
    view === "run" ? tab("run", "One run", () => {}) : null);
}

/** Show the Metrics tab for the route in the hash. */
export async function showMetrics() {
  const root = $("metrics-root");
  root.hidden = false;
  root.removeAttribute("data-ready");
  const route = parseMetricsHash(location.hash);
  loadParams(route);
  document.title = "Metrics - Episode Replay Viewer";
  // 1. Is there a dataset? Without one there is nothing to draw: say how to build it.
  let status;
  try {
    status = await get("/metrics/status");
  } catch (error) {
    clear(root).append(note(`The metrics could not be reached: ${error.message}`, "bad"));
    return;
  }
  if (!status.built) {
    fill(root, h("h2", {}, "Metrics"), note(`No experiment dataset is built. ${status.message || ""}`, "warn"),
      status.build_command ? h("pre", { class: "block" }, status.build_command) : null);
    root.dataset.ready = "1";
    return;
  }
  // 2. The catalog and the glossary (both small, cached by the api module).
  try {
    mem.catalog = await get("/metrics/runs");
    setRunNames(mem.catalog.items);
    await loadGlossary();
  } catch (error) {
    clear(root).append(note(`The dataset could not be read: ${error.message}`, "bad"));
    return;
  }
  const body = h("div", { class: "metrics-body" });
  fill(root, h("div", { class: "toolbar-row" }, h("h2", {}, "Metrics"), statusLine(status)), tabNav(route.view), body);
  const hooks = {
    onState: () => syncHash(route.view),
    openRun: (suite, label) => { location.hash = metricsHash({ view: "run", suite, run: label }); },
    toCatalog: () => { location.hash = metricsHash({ view: "catalog", params: catalogParams() }); },
  };
  // 3. The view.
  if (route.view === "run" && route.suite && route.run) {
    await renderRun(body, { suite: route.suite, run: route.run, onCompare: (label) => {
      mem.compare.runs = [...new Set([label, ...mem.selected])];
      location.hash = metricsHash({ view: "compare", params: compareParams() });
    } });
  } else if (route.view === "matrix") {
    await renderMatrix(body, mem.catalog, mem.matrix, { onState: hooks.onState, openRun: hooks.openRun });
  } else if (route.view === "compare") {
    if (!mem.compare.runs.length) mem.compare.runs = [...mem.selected];
    renderCompare(body, mem.catalog, mem.compare, hooks);
  } else {
    renderCatalog(body, mem.catalog, mem, { onState: hooks.onState, openRun: (item) => hooks.openRun(item.suite, item.label),
      compare: (labels) => { mem.compare.runs = [...labels]; location.hash = metricsHash({ view: "compare", params: compareParams() }); } });
  }
  root.dataset.ready = "1";
}

/** Hide the Metrics tab (a replay route is shown instead). */
export function hideMetrics() {
  $("metrics-root").hidden = true;
}

/** Wire the glossary button of the top bar (the one thing in the top bar the tab owns). */
export function wireTopBar() {
  $("btn-glossary").addEventListener("click", async () => {
    try {
      await loadGlossary();
      openGlossary();
    } catch (error) {
      $("metrics-root").prepend(note(`The glossary could not be loaded: ${error.message}`, "bad"));
    }
  });
}
