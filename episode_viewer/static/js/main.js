/**
 * main.js: the viewer's page: the selectors on the left and the opened episode on the right.
 *
 * Navigation goes through the URL hash and nothing else, so every view is a link:
 *
 *     #/homebench/fep.trie-v2-m1/hb1_feasible_seed_2269?tab=steps
 *      suite     experiment        episode                tab
 *
 * Choosing a suite, an experiment or an episode only changes the hash; `route()` reads the
 * hash and loads whatever it names (experiment list, episode list, episode view). One example:
 * clicking an episode row sets `#/homebench/<run>/<episode>`, the hashchange event fires,
 * `route()` sees the same suite and run and only opens the episode.
 *
 * The page never writes anything or starts a run: it only GETs the backend (api.js).
 */

import { episodePath, get, listEpisodes } from "./api.js";
import { badge, clear, h, note } from "./dom.js";
import { configPanel } from "./configpanel.js";
import { renderEpisode } from "./episode.js";
import { hideMetrics, lastMetricsHash, showMetrics, wireTopBar } from "./metrics.js";
import { isMetricsHash } from "./metricsfmt.js";
import { FAMILY_NAMES } from "./names.js";

const PAGE_SIZE = 200;
const $ = (id) => document.getElementById(id);

// What is loaded and shown now. `ticket` numbers each route() so a slow answer for a view
// the user already left does not overwrite the current one; `listTicket` does the same for
// the episode list, which a filter change reloads without leaving the route.
// `tab` is null until the URL or the user names one; an episode then opens on its own default
// (Steps, or Raw JSON for an episode the step views cannot draw).
// `lastReplay` is the hash of the last replay view, so the top bar's Replay link returns to it
// after a visit to the Metrics tab.
const state = { suite: null, run: null, episode: null, tab: null, items: [], total: 0,
  ticket: 0, listTicket: 0, runs: [], lastReplay: null };

// -- the hash ------------------------------------------------------------------------------------------

/** The route in the hash: {suite, run, episode, tab}; missing parts are null. */
function parseHash() {
  const [path, query = ""] = location.hash.replace(/^#/, "").split("?");
  const [, suite = null, run = null, episode = null] = path.split("/").map((p) => (p ? decodeURIComponent(p) : p));
  return { suite: suite || null, run: run || null, episode: episode || null,
    tab: new URLSearchParams(query).get("tab") };
}

/** The hash of a route (with the tab when one was chosen). */
function hashFor({ suite, run, episode, tab }) {
  const parts = [suite, run, episode].filter(Boolean).map(encodeURIComponent);
  return `#/${parts.join("/")}${tab && episode ? `?tab=${tab}` : ""}`;
}

/** Go to a route by changing the hash (which triggers `route()`). */
function go(route) {
  location.hash = hashFor({ tab: state.tab, ...route });
}

// -- experiments ------------------------------------------------------------------------------------------

/** The experiment select, grouped by decoding method (re-runs, which carry prompts, in their own group).
 *  Each option leads with the experiment's name; the report label (G2, ...) or the folder follows. */
function fillRuns(runs, selected) {
  const select = $("sel-run");
  clear(select).append(h("option", { value: "" }, "(choose an experiment)"));
  const groups = new Map();
  for (const run of runs) {
    const key = run.rerun_of ? "Re-runs (not identical to the fep run)" : FAMILY_NAMES[run.family] || run.family;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(run);
  }
  for (const [name, rows] of groups) {
    select.append(h("optgroup", { label: name }, rows.map((r) => h("option", { value: r.run, selected: r.run === selected, title: `${r.name} (folder ${r.run})` },
      `${r.name}  [${r.label || r.run}, ${r.counts.records} episodes${r.mode === "raw" ? ", raw" : ""}${r.duplicate_of ? ", copy" : ""}]`))));
  }
}

/** The facts about the chosen experiment, under its select. */
function showRunInfo(run) {
  const box = clear($("run-info"));
  if (!run) return;
  box.append(h("div", { class: "run-name" }, run.name),
    h("div", { class: "chips" }, run.label ? badge(`report label ${run.label}`, "b-info", "the id this run has in the Metrics tab and in the written reports") : null,
      badge(FAMILY_NAMES[run.family] || run.family, "b-info"),
      run.commit ? badge(`commit ${run.commit}`, "b-mute") : null,
      run.headline ? badge(`success ${(100 * run.headline.success_rate).toFixed(1)}% of ${run.headline.n_scored}`, "b-ok") : null),
    h("div", { class: "dim" }, `files: ${run.counts.records} records, ${run.counts.evals} evals, ${run.counts.traces} traces (run.json lists ${run.counts.listed})`));
  box.append(h("button", { class: "btn btn-small", "data-action": "config", onclick: () => go({ suite: state.suite, run: run.run }) }, "Full configuration"));
  if (run.mode === "raw") box.append(note(`Opens as raw JSON: ${run.raw_reason}.`, "warn"));
  if (run.kind_note && !run.rerun_of && !run.duplicate_of) box.append(note(run.kind_note, "warn"));
  if (run.rerun_of) box.append(note(`Re-run of ${run.rerun_of}: not identical to the fep run.`, "warn"));
  if (run.duplicate_of) box.append(note(`A byte copy of ${run.duplicate_of}.`, "info"));
}

// -- episode filters and list ----------------------------------------------------------------------------------

/** Fill a filter select from a facet ({value: count}); `keep` is the value to select again. */
function fillFacet(select, facet, keep) {
  clear(select).append(h("option", { value: "" }, "any"));
  for (const [value, count] of Object.entries(facet || {})) {
    select.append(h("option", { value, selected: value === keep }, `${value} (${count})`));
  }
}

/** The query string of the current filters. */
function filterParams(offset) {
  const params = new URLSearchParams({ limit: PAGE_SIZE, offset });
  const set = (name, value) => { if (value) params.set(name, value); };
  set("outcome", $("flt-outcome").value);
  set("error_type", $("flt-error").value);
  set("query_type", $("flt-qtype").value);
  const score = $("flt-score").value;
  if (score !== "") { params.set("min_score", score); params.set("max_score", score); }
  if ($("flt-trace").checked) params.set("has_trace", "true");
  return params;
}

/** Draw the rows loaded so far, the count line and the "load more" button. */
function drawList() {
  const list = clear($("ep-list"));
  for (const item of state.items) {
    const score = item.score === null || item.score === undefined ? "-" : String(item.score);
    list.append(h("button", { class: `ep-row${item.episode === state.episode ? " active" : ""}`, "data-episode": item.episode,
      onclick: () => go({ suite: state.suite, run: state.run, episode: item.episode }) },
      h("span", { class: "ep-name" }, item.episode),
      h("span", { class: "ep-meta" },
        badge(score, item.score === 1 ? "b-ok" : item.score === 0 ? "b-bad" : "b-mute"),
        h("span", { class: "dim" }, item.outcome || "-"),
        item.error_type ? h("span", { class: "dim" }, `/ ${item.error_type}`) : null,
        item.has_trace ? badge("prompts", "b-info") : null)));
  }
  $("ep-count").textContent = state.run ? `${state.items.length} of ${state.total} episodes` : "";
  $("ep-more").hidden = state.items.length >= state.total;
}

/** Load the episode list of the current run with the current filters (more = next page). */
async function loadEpisodes(more = false) {
  if (!state.run) { state.items = []; state.total = 0; drawList(); return; }
  const [ticket, listTicket] = [state.ticket, ++state.listTicket];
  const data = await listEpisodes(state.suite, state.run, filterParams(more ? state.items.length : 0));
  if (ticket !== state.ticket || listTicket !== state.listTicket) return;
  state.items = more ? state.items.concat(data.items) : data.items;
  state.total = data.total;
  drawList();
}

/** The filters' options come from the whole run (one unfiltered request), not from the
 *  filtered list, so choosing an outcome does not empty the other selects. */
async function loadFacets() {
  $("flt-score").value = "";
  $("flt-trace").checked = false;
  for (const id of ["flt-outcome", "flt-error", "flt-qtype"]) fillFacet($(id), {}, "");
  if (!state.run) return;
  const ticket = state.ticket;
  const { facets } = await listEpisodes(state.suite, state.run, new URLSearchParams({ limit: 1 }));
  if (ticket !== state.ticket) return;
  fillFacet($("flt-outcome"), facets.outcome, "");
  fillFacet($("flt-error"), facets.error_type, "");
  fillFacet($("flt-qtype"), facets.query_type, "");
}

// -- the episode -----------------------------------------------------------------------------------------------

/** Open the episode named by the route in the main column. */
async function openEpisode() {
  const target = $("episode");
  // An experiment without an episode shows its full configuration; nothing chosen shows the hint.
  $("empty").hidden = Boolean(state.episode || state.run);
  clear(target);
  if (!state.episode) {
    if (state.run) {
      target.append(configPanel(state.suite, state.run));
      document.title = `${state.run} - Episode Replay Viewer`;
    }
    return;
  }
  const ticket = state.ticket;
  target.append(h("div", { class: "empty" }, "Loading the episode..."));
  try {
    const view = await get(episodePath(state.suite, state.run, state.episode));
    if (ticket !== state.ticket) return;
    // The neighbours in the list as it is now: previous / next episode of the same run.
    const at = state.items.findIndex((i) => i.episode === state.episode);
    const neighbour = (offset) => (at >= 0 && state.items[at + offset]
      ? () => go({ suite: state.suite, run: state.run, episode: state.items[at + offset].episode }) : null);
    const experiment = state.runs.find((r) => r.run === state.run);
    clear(target).append(renderEpisode(view, {
      tab: state.tab, prev: neighbour(-1), next: neighbour(1), experiment,
      onConfig: () => go({ suite: state.suite, run: state.run }),
      onTab: (id) => { state.tab = id; history.replaceState(null, "", hashFor({ ...state })); },
    }));
    document.title = `${state.episode} - Episode Replay Viewer`;
    window.scrollTo({ top: 0 });
  } catch (error) {
    if (ticket === state.ticket) clear(target).append(note(`The episode could not be loaded: ${error.message}`, "bad"));
  }
}

// -- routing ------------------------------------------------------------------------------------------------

/** Show the Metrics tab or the replay: the layout and the top bar follow the hash. */
function showView(metrics) {
  document.querySelector(".layout").hidden = metrics;
  $("btn-glossary").hidden = !metrics;
  $("nav-metrics").classList.toggle("active", metrics);
  $("nav-replay").classList.toggle("active", !metrics);
}

/** Load whatever the hash names, loading only what changed since the last route. */
async function route() {
  // 0. The Metrics tab has its own routes (`#/metrics...`); it owns the page while it is shown.
  if (isMetricsHash(location.hash)) {
    state.ticket += 1;     // a replay request still in flight must not draw into the hidden page
    showView(true);
    await showMetrics();
    return;
  }
  hideMetrics();
  showView(false);
  state.lastReplay = location.hash;
  const wanted = parseHash();
  const ticket = ++state.ticket;
  const suiteChanged = wanted.suite !== state.suite || !state.runs.length;
  const runChanged = suiteChanged || wanted.run !== state.run;
  const episodeChanged = runChanged || wanted.episode !== state.episode || wanted.tab !== state.tab;
  Object.assign(state, { suite: wanted.suite, run: wanted.run, episode: wanted.episode, tab: wanted.tab });
  $("sel-suite").value = state.suite || $("sel-suite").options[0].value;

  // 1. The experiments of the suite (when the suite or the duplicates switch changed).
  if (suiteChanged && state.suite) {
    const data = await get(`/experiments?suite=${encodeURIComponent(state.suite)}&include_duplicates=${$("chk-dupes").checked}`);
    if (ticket !== state.ticket) return;
    state.runs = data.items;
  }
  if (suiteChanged) fillRuns(state.runs, state.run);
  $("sel-run").value = state.run || "";
  // 2. The experiment's facts, filters and episode list.
  if (runChanged) {
    showRunInfo(state.runs.find((r) => r.run === state.run));
    await loadFacets();
    await loadEpisodes();
    if (ticket !== state.ticket) return;
  } else drawList();
  // 3. The episode.
  if (episodeChanged) await openEpisode();
}

// -- start ----------------------------------------------------------------------------------------------------

/** Wire the selectors and filters, fill the suite select and open the route in the hash. */
async function init() {
  const health = await get("/health");
  $("sel-suite").append(...health.suites.map((s) => h("option", { value: s }, s)));
  $("sel-suite").addEventListener("change", () => { state.runs = []; go({ suite: $("sel-suite").value }); });
  $("sel-run").addEventListener("change", () => go({ suite: state.suite, run: $("sel-run").value || null }));
  $("chk-dupes").addEventListener("change", () => { state.runs = []; route(); });
  for (const id of ["flt-outcome", "flt-error", "flt-score", "flt-qtype", "flt-trace"]) {
    $(id).addEventListener("change", () => loadEpisodes());
  }
  $("ep-more").addEventListener("click", () => loadEpisodes(true));
  // The two views of the top bar return to where each one was left.
  $("nav-replay").addEventListener("click", (event) => { event.preventDefault(); location.hash = state.lastReplay || `#/${health.suites[0]}`; });
  $("nav-metrics").addEventListener("click", (event) => { event.preventDefault(); location.hash = lastMetricsHash(); });
  wireTopBar();
  window.addEventListener("hashchange", route);
  if (!location.hash.startsWith("#/")) location.hash = `#/${health.suites[0]}`;
  else await route();
}

init().catch((error) => {
  clear($("main")).append(note(`The viewer could not start: ${error.message}`, "bad"));
});
