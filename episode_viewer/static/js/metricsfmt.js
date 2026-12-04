/**
 * metricsfmt.js: the Metrics tab's pure logic (no DOM, so it is tested under node): how a value
 * is written, the tab's URL hash, the catalog filters, and the grouping of a selection by suite.
 *
 * The tab never computes a statistic. Everything here is formatting, selecting or joining things
 * the backend (`/api/metrics/...`) already returned from the built dataset. One example of the
 * flow: the hash `#/metrics/compare?runs=G2,H2,S-G2&mode=paired` parses to the view `compare`,
 * `groupBySuite(["G2","H2","S-G2"], catalog)` splits it into a HomeBench panel (G2, H2) and a
 * SimuHome panel (S-G2), and each panel asks the backend about its own suite only (the backend
 * refuses a selection that spans both).
 */

export const SUITES = ["homebench", "simuhome"];
export const SUITE_LABEL = { homebench: "HomeBench", simuhome: "SimuHome" };

/** The three comparison modes, by the names the UI shows (backend path in `path`). */
export const MODES = [
  { id: "side", label: "Side by side", path: "side-by-side",
    hint: "every selected run next to the others, one value each, no averaging" },
  { id: "paired", label: "Paired vs baseline", path: "paired",
    hint: "each run against one baseline on the episodes both scored: gained, lost, McNemar p" },
  { id: "grouped", label: "Grouped by dimension", path: "grouped",
    hint: "runs grouped by one setting (decoding, context, ...); one dot per run; a pooled effect only when the data allow it" },
];

// -- numbers ------------------------------------------------------------------------------------------

/** A fraction as a percentage ("43.8%"); "-" for nothing. */
export function fmtPct(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return `${(100 * value).toFixed(digits)}%`;
}

/** A plain number with enough digits to read: integers with separators, others to 3 significant. */
export function fmtNum(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  const v = Number(value);
  if (Number.isInteger(v)) return v.toLocaleString("en-US");
  if (Math.abs(v) >= 1000) return Math.round(v).toLocaleString("en-US");
  if (Math.abs(v) >= 100) return v.toFixed(0);
  if (Math.abs(v) >= 10) return v.toFixed(1);
  return v.toFixed(2);
}

/**
 * A metric value written by its unit (the glossary's `unit` text): a fraction is a percentage,
 * seconds and hours get their suffix, anything else is a plain number with the unit after it.
 */
export function fmtValue(value, unit) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  const u = String(unit || "");
  if (u.startsWith("fraction")) return fmtPct(value);
  if (u === "seconds") return `${fmtNum(value)} s`;
  if (u === "hours") return `${fmtNum(value)} h`;
  return fmtNum(value);
}

/** "n=393" (or "n not stored" when the dataset holds no n for the number). */
export function fmtN(n) {
  return n === null || n === undefined ? "n not stored" : `n=${Number(n).toLocaleString("en-US")}`;
}

/** The 95% interval of a proportion as "[38.9%, 48.7%]"; "" when the dataset has none. */
export function fmtCi(lo, hi) {
  if (lo === null || lo === undefined || hi === null || hi === undefined) return "";
  return `[${fmtPct(lo)}, ${fmtPct(hi)}]`;
}

/** McNemar's p as the backend wrote it ("0.324", "<0.001"), always marked uncorrected. */
export function fmtP(text) {
  if (text === null || text === undefined) return "p not stored";
  return text.startsWith("<") ? `p ${text} (uncorrected)` : `p = ${text} (uncorrected)`;
}

/** A signed difference of two rates in percentage points: "+2.4 pp". */
export function fmtDelta(delta) {
  if (delta === null || delta === undefined) return "-";
  const pp = 100 * delta;
  return `${pp > 0 ? "+" : ""}${pp.toFixed(1)} pp`;
}

// -- query strings and URLs ---------------------------------------------------------------------------

/** A query string from an object: null, "" and empty arrays are left out, arrays are comma-joined. */
export function queryString(params) {
  const out = new URLSearchParams();
  for (const [key, value] of Object.entries(params || {})) {
    if (value === null || value === undefined || value === "" || value === false) continue;
    if (Array.isArray(value)) {
      if (value.length) out.set(key, value.join(","));
    } else out.set(key, value === true ? "true" : String(value));
  }
  const text = out.toString();
  return text ? `?${text}` : "";
}

/** The replay hash of a backend replay URL (`/api/experiments/<suite>/<folder>/episodes/<ep>`). */
export function replayHash(url) {
  const m = /\/experiments\/([^/]+)\/([^/]+)\/episodes\/([^/?#]+)/.exec(url || "");
  return m ? `#/${m[1]}/${m[2]}/${m[3]}` : null;
}

// -- the tab's hash -----------------------------------------------------------------------------------

/** True when the hash belongs to the Metrics tab (`#/metrics`, `#/metrics/...`). */
export function isMetricsHash(hash) {
  return /^#\/metrics(\/|\?|$)/.test(hash || "");
}

/**
 * The Metrics route in a hash: `{view, suite, run, params}`. Views: `catalog` (the default),
 * `run` (`#/metrics/run/<suite>/<run>`) and `compare` (`#/metrics/compare?runs=...&mode=...`).
 * `params` is a plain object of the query; list-valued keys are split by `list()`.
 */
export function parseMetricsHash(hash) {
  const [path, query = ""] = String(hash || "").replace(/^#\/?/, "").split("?");
  const [, view = "catalog", suite = null, run = null] = path.split("/").map((p) => (p ? decodeURIComponent(p) : p));
  const params = {};
  for (const [key, value] of new URLSearchParams(query)) params[key] = value;
  return { view: view || "catalog", suite: suite || null, run: run || null, params };
}

/** The hash of a Metrics route (the inverse of `parseMetricsHash`). */
export function metricsHash({ view = "catalog", suite = null, run = null, params = {} }) {
  const parts = ["metrics"];
  if (view !== "catalog") parts.push(view);
  if (view === "run") parts.push(suite, run);
  return `#/${parts.filter(Boolean).map(encodeURIComponent).join("/")}${queryString(params)}`;
}

/** A comma-separated hash value as a list ("" and null are the empty list). */
export function list(value) {
  return value ? String(value).split(",").filter(Boolean) : [];
}

/** A `suite:value,suite:value` hash value as an object (one picker value per suite panel). */
export function parseMap(value) {
  const out = {};
  for (const pair of list(value)) {
    const at = pair.indexOf(":");
    if (at > 0) out[pair.slice(0, at)] = pair.slice(at + 1);
  }
  return out;
}

/** The inverse of `parseMap`: `{homebench: "G2"}` becomes `homebench:G2`. */
export function formatMap(map) {
  return Object.entries(map || {}).filter(([, v]) => v).map(([k, v]) => `${k}:${v}`).join(",");
}

// -- the catalog ----------------------------------------------------------------------------------------

/** The value of a filter key on a catalog item: `suite` is top-level, any other key a dimension. */
function itemValue(item, key) {
  return key === "suite" ? item.suite : (item.dimensions || {})[key];
}

/**
 * The catalog items that pass the filters: `filters` is `{key: [values]}`; a key with no values
 * does not filter, values of one key are alternatives (OR), keys combine (AND). This is the
 * backend's own rule for `/api/metrics/runs?decoding=a,b&suite=...`, kept here so the catalog
 * filters instantly; a test compares the two on the fixture dataset.
 */
export function catalogFilter(items, filters) {
  return items.filter((item) => Object.entries(filters || {}).every(([key, values]) =>
    !values || !values.length || values.includes(String(itemValue(item, key)))));
}

/** The values of `key` over `items` with their run counts, most frequent first. */
export function facetCounts(items, key) {
  const counts = new Map();
  for (const item of items) {
    const value = String(itemValue(item, key));
    counts.set(value, (counts.get(value) || 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

/**
 * The runs split by suite: `{suite: [labels]}` for the suites that have at least one run, in the
 * suite order of the tab. A label the catalog does not know is dropped (a stale link).
 */
export function groupBySuite(labels, items) {
  const bySuite = new Map(items.map((item) => [item.label, item.suite]));
  const out = {};
  for (const suite of SUITES) {
    const mine = labels.filter((label) => bySuite.get(label) === suite);
    if (mine.length) out[suite] = mine;
  }
  return out;
}

/** The flag codes of an item as short words for a badge. */
export const FLAG_WORDS = { partial: "partial run", different_episode_set: "different episode set" };

/** Whether a catalog item or row carries a flag (partial or a different episode set). */
export function isFlagged(item) {
  return Boolean(item && item.flags && item.flags.length);
}

// -- the experiment matrix ------------------------------------------------------------------------------

/** What each state of a matrix cell is called on the page (the backend's four states). */
export const MATRIX_STATES = {
  done: "done", flagged: "flagged", not_run: "not run", impossible: "impossible",
};

/** A setting as a reader names it: `model.structuring` is "structuring model", `structuring_serving` "structuring server". */
export function axisLabel(axis) {
  if (axis.startsWith("model.")) return `${axis.slice(6)} model`;
  return { structuring_serving: "structuring server", query_context: "query context", hardware: "hardware" }[axis] || axis;
}

/**
 * How one matrix cell reads: `{text, title, cls}`. A done cell shows the pass rate of its runs (the
 * range when several runs share the cell, never an average) with the run count; a flagged cell shows
 * the rate of its flagged runs behind a "~" (not comparable); a gap says "not run" and a forbidden
 * cell "n/a" with the rule in the title. `cls` carries the state, so the state is never only a colour.
 */
export function matrixCell(cell) {
  const runs = cell.runs || [];
  const rateOf = (r) => (r.pass_rate && r.pass_rate.value !== null && r.pass_rate.value !== undefined ? r.pass_rate.value : null);
  const lines = runs.map((r) => `${r.short_name || r.run} [${r.run}]: ${fmtPct(rateOf(r))}${r.flags.length ? ` (${r.flags.map((f) => f.code).join(", ")})` : ""}`);
  if (cell.state === "impossible") return { text: "n/a", title: cell.reason || "not possible", cls: "mx-impossible" };
  if (cell.state === "not_run") return { text: "not run", title: "allowed by the registry's rules, no run in the dataset", cls: "mx-not_run" };
  // 1. The runs the number is about: the clean ones in a done cell, all of them in a flagged one.
  const clean = runs.filter((r) => !r.flags.length);
  const shown = (cell.state === "done" ? clean : runs).map(rateOf).filter((v) => v !== null);
  const lo = Math.min(...shown);
  const hi = Math.max(...shown);
  const rate = !shown.length ? "-" : lo === hi ? fmtPct(lo) : `${fmtPct(lo)} to ${fmtPct(hi)}`;
  // 2. How many runs, and how many of them are left out of the number.
  const extra = cell.state === "done" && clean.length < runs.length ? ` (+${runs.length - clean.length} flagged)` : "";
  const counted = cell.state === "done" ? clean.length : runs.length;
  const count = `${counted > 1 ? ` x${counted}` : ""}${extra}`;
  const merged = (cell.hidden_differences || []).map((d) => `${axisLabel(d.dimension)}: ${d.values.join(", ")}`);
  const title = [...lines, merged.length ? `runs merged here differ in ${merged.join("; ")}` : null].filter(Boolean).join("\n");
  return { text: `${cell.state === "flagged" ? "~" : ""}${rate}${count}`, title, cls: `mx-${cell.state}` };
}
