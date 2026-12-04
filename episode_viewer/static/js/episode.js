/**
 * episode.js: the opened episode: its header and its tabs.
 *
 * The header carries what a reader must not miss before trusting anything below it:
 *
 *   - the RE-RUN label, for an episode that was run again on the laptop with prompt capture
 *     (`header.rerun`): its steps, replies and score are not the fep run's, and it says so
 *   - the code badge: the commit the episode ran with and whether the worktree was dirty
 *     (uncommitted changes), with the dirty files one fold away
 *   - whether the prompts were captured, and whether that capture is complete
 *
 * Under it, five tabs: Steps (the timeline), Home, Evaluation, Timing, Raw. A tab's panel is
 * built the first time it is opened.
 */

import { badge, details, fmtSec, h, note } from "./dom.js";
import { renderEvaluation, renderRaw, renderTiming } from "./evalpanel.js";
import { renderHome } from "./home.js";
import { FAMILY_NAMES } from "./names.js";
import { renderSteps } from "./steps.js";

export const TABS = [
  ["steps", "Steps", renderSteps],
  ["home", "Home", renderHome],
  ["evaluation", "Evaluation", renderEvaluation],
  ["timing", "Timing", renderTiming],
  ["raw", "Raw JSON", renderRaw],
];

// -- header pieces -------------------------------------------------------------------------------------

/** The prominent re-run label, or null for an episode of a normal (fep / ecai) run. */
function rerunBanner(view) {
  const rerun = view.header.rerun || (view.trace && view.trace.rerun);
  if (!rerun) return null;
  return h("div", { class: "rerun-banner" },
    h("strong", {}, "re-run (not identical to the fep run)"),
    h("span", {}, ` This episode was run again${rerun.of ? ` as a re-run of ${rerun.of}` : ""}; its steps, replies and score `
      + "may differ from the run it repeats, so do not read its result as that run's row."));
}

/** The commit and worktree badges of the code the episode ran with. */
function codeBadges(view) {
  const code = view.header.code || (view.trace && view.trace.code) || {};
  const out = [];
  if (code.commit) out.push(badge(`commit ${code.commit}`, "b-info", "git commit the run recorded"));
  if (code.dirty === true) {
    const total = code.dirty_files_total ?? (code.dirty_files || []).length;
    out.push(badge(`dirty worktree: ${total} file${total === 1 ? "" : "s"} changed`, "b-warn",
      "the run started with uncommitted changes, so the commit alone does not identify the code"));
  } else if (code.dirty === false) out.push(badge("clean worktree", "b-ok"));
  else if (code.commit) out.push(badge("worktree state not recorded", "b-mute", "run.json keeps the commit only"));
  return out;
}

/** The dirty files of the worktree as a fold, when the capture recorded them. */
function dirtyFiles(view) {
  const code = view.header.code || {};
  if (!code.dirty_files || !code.dirty_files.length) return null;
  const total = code.dirty_files_total ?? code.dirty_files.length;
  return details(`Files changed in the worktree (${total}${total > code.dirty_files.length ? `, first ${code.dirty_files.length} listed` : ""})`,
    () => h("pre", { class: "block" }, code.dirty_files.join("\n")));
}

/** One line on prompt capture: calls captured, and a warning when the trace is incomplete. */
function traceBadges(view) {
  const trace = view.trace || {};
  if (!trace.present) return [badge("no prompt capture", "b-mute", "this record keeps no prompts or replies")];
  const cap = trace.capture || {};
  const out = [badge(`prompts captured: ${trace.calls} calls`, "b-ok")];
  if (cap.complete === false) out.push(badge("capture incomplete: calls are missing", "b-bad"));
  if (trace.calls_unattached) out.push(badge(`${trace.calls_unattached} calls fit no step`, "b-warn"));
  return out;
}

/** The header card: names, the badges above, the user's request and the timing line. */
function headerCard(view, nav, experiment, onConfig) {
  const hd = view.header;
  const ev = view.evaluation;
  return h("section", { class: "ep-header" },
    rerunBanner(view),
    h("div", { class: "ep-title" },
      h("h2", {}, hd.episode),
      h("span", { class: "dim" }, `${hd.suite} / ${hd.run}`),
      experiment && onConfig ? h("button", { class: "btn btn-small", "data-action": "config", title: "all the settings this episode's run ran with", onclick: onConfig }, "experiment configuration") : null,
      h("span", { class: "spacer" }),
      nav.prev ? h("button", { class: "btn btn-small", onclick: nav.prev }, "previous") : null,
      nav.next ? h("button", { class: "btn btn-small", onclick: nav.next }, "next") : null),
    experiment ? h("div", { class: "ep-experiment", "data-experiment": experiment.run }, h("span", { class: "dim" }, "experiment: "), h("b", {}, experiment.name),
      experiment.label ? h("span", { class: "dim" }, `  (report label ${experiment.label})`) : null) : null,
    h("div", { class: "chips" },
      badge(FAMILY_NAMES[hd.family] || hd.family, "b-info", `shape family ${hd.family}`), hd.query_type ? badge(hd.query_type, "b-mute") : null,
      hd.case ? badge(hd.case, "b-mute") : null,
      badge(`outcome: ${hd.outcome ?? "-"}`, "b-mute"),
      ev ? badge(`score ${ev.score ?? "-"}`, ev.score === 1 ? "b-ok" : ev.score === 0 ? "b-bad" : "b-mute") : badge("not scored", "b-warn"),
      ev && ev.error_type ? badge(ev.error_type, "b-bad") : null,
      view.mode === "fallback" ? badge("raw view", "b-warn") : null),
    h("div", { class: "chips" }, codeBadges(view), traceBadges(view)),
    dirtyFiles(view),
    hd.query ? h("p", { class: "query" }, h("span", { class: "dim" }, "request: "), hd.query) : null,
    hd.error ? note(`The episode ended with an error${hd.error_step ? ` at ${hd.error_step}` : ""}: ${hd.error}`, "bad") : null,
    h("p", { class: "dim" }, `wall ${fmtSec(hd.wall_seconds)}, discovery ${fmtSec(hd.discovery_seconds)}`),
    ...view.warnings.map((w) => note(w, "warn")),
    ...view.load_errors.map((w) => note(`load error: ${w}`, "bad")));
}

// -- public --------------------------------------------------------------------------------------------------

/**
 * The whole episode view. `opts`: `tab` (which tab opens), `onTab(id)` (told when the user
 * switches), `prev` / `next` (callbacks, or null at the ends of the list).
 */
export function renderEpisode(view, opts) {
  const root = h("div", { class: "episode-view", "data-ready": "1" });
  root.append(headerCard(view, { prev: opts.prev, next: opts.next }, opts.experiment, opts.onConfig));
  // 1. The tab bar and one panel per tab, built on first use.
  const bar = h("div", { class: "tabs", role: "tablist" });
  const panels = new Map();
  const holder = h("div", { class: "tab-panel" });
  const open = (id, byUser = false) => {
    for (const b of bar.children) b.classList.toggle("active", b.dataset.tab === id);
    if (!panels.has(id)) panels.set(id, TABS.find((t) => t[0] === id)[2](view));
    holder.replaceChildren(panels.get(id));
    holder.dataset.tab = id;
    // Only a click is remembered as the reader's tab; the automatic first open is not.
    if (byUser && opts.onTab) opts.onTab(id);
  };
  for (const [id, label] of TABS) {
    bar.append(h("button", { class: "tab", "data-tab": id, role: "tab", onclick: () => open(id, true) }, label));
  }
  root.append(bar, holder);
  // 2. A raw-mode episode opens on the Raw tab: the Steps tab has nothing to draw.
  const wanted = TABS.some((t) => t[0] === opts.tab) ? opts.tab : null;
  open(wanted || (view.mode === "fallback" ? "raw" : "steps"));
  return root;
}
