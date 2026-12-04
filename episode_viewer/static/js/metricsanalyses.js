/**
 * metricsanalyses.js: the secondary analyses under a comparison: pass-rate heatmap, cost against
 * success, time and tokens per stage, decoding diagnostics, and the failure funnel and stage / code
 * bars. They are collapsed by default (the headline of the comparison mode comes first) and each
 * loads its data when it is opened.
 *
 * They answer for the runs of ONE suite, as chosen in the comparison; the caller draws one block
 * per suite. Flagged runs are left out unless the comparison includes them (the backend does the
 * leaving out and names the runs; `excludedNote` repeats that above each chart).
 */

import { get } from "./api.js";
import { details, fill, h, note } from "./dom.js";
import { SUITE_LABEL, queryString } from "./metricsfmt.js";
import { runName, runShort } from "./names.js";
import { costChart, decodingCharts, funnelChart, heatChart, stageCodeChart, stageTimeChart, tokenChart } from "./metricbuild.js";
import { openDrilldown } from "./drilldown.js";

/** A node that shows "Loading..." and is replaced by what `build()` resolves to (a node or a list of them). */
export function lazy(build) {
  const holder = h("div", { class: "lazy" }, note("Loading...", "info"));
  Promise.resolve().then(build).then((out) => fill(holder, out))
    .catch((error) => fill(holder, note(`Could not load this: ${error.message}`, "bad")));
  return holder;
}

/** The runs a response left out as a note (flagged runs), with the reason of each. */
export function excludedNote(excluded, onInclude) {
  if (!excluded || !excluded.length) return null;
  return h("div", { class: "note note-warn excluded-note", "data-excluded": excluded.map((e) => e.run).join(",") },
    h("b", {}, `${excluded.length} flagged run${excluded.length === 1 ? "" : "s"} left out: `),
    excluded.map((e) => `${runShort(e.run)} (${e.reasons.map((r) => r.reason).join("; ")}) `),
    onInclude ? h("button", { class: "btn btn-small", onclick: onInclude }, "Include flagged runs") : null);
}

/** A picker `<select>` with the given options; `onChange(value)` runs on change. */
function picker(label, options, value, onChange, show = (o) => o) {
  const select = h("select", { "aria-label": label }, options.map((o) => h("option", { value: o, selected: o === value ? true : null }, show(o))));
  select.addEventListener("change", () => onChange(select.value));
  return h("label", { class: "pick" }, label, " ", select);
}

/** Heatmap of pass rate by a facet; a cell drills down to its episodes. */
function heatSection(ctx) {
  const holder = h("div", {});
  const draw = (facet) => holder.replaceChildren(lazy(async () => {
    const data = await get(`/metrics/heatmap${queryString({ suite: ctx.suite, runs: ctx.runs, facet, include_flagged: ctx.flagged })}`);
    const frame = heatChart(data, (run, value, cell) => openDrilldown({ title: `${runName(run)}: ${data.facet.replace(/_/g, " ")} = ${value}`, subtitle: SUITE_LABEL[ctx.suite],
      route: "drilldown", params: { run, suite: ctx.suite, facet: data.facet, value }, expected: cell.n }));
    return [excludedNote(data.excluded, ctx.include), h("div", { class: "controls" }, picker("Category", data.facets, data.facet, draw)), frame.el];
  }));
  draw(null);
  return holder;
}

/** Cost against pass rate with the Pareto front; the cost measure is a picker. */
function costSection(ctx) {
  const holder = h("div", {});
  const costs = ["wall_mean_s", "wall_median_s", "wall_p95_s", "wall_hours", "llm_calls_mean", "tokens_in_mean", "tokens_out_mean", "structuring_call_mean_s"];
  const draw = (cost) => holder.replaceChildren(lazy(async () => {
    const data = await get(`/metrics/cost-vs-success${queryString({ suite: ctx.suite, runs: ctx.runs, cost, include_flagged: ctx.flagged })}`);
    return [excludedNote(data.excluded, ctx.include), h("div", { class: "controls" }, picker("Cost measure", costs, data.cost, draw)), costChart(data, (p) => ctx.openRun(p.run)).el];
  }));
  draw("wall_mean_s");
  return holder;
}

/** Time per stage (stacked bars) and tokens per episode. */
function stageSection(ctx) {
  return lazy(async () => {
    const data = await get(`/metrics/stage-cost${queryString({ suite: ctx.suite, runs: ctx.runs, include_flagged: ctx.flagged })}`);
    return [excludedNote(data.excluded, ctx.include), stageTimeChart(data.rows).el, tokenChart(data.rows).el, note(data.tokens_by_stage.note, "info")];
  });
}

/** Decoding diagnostics: a fold per method with one chart per counter section. */
function decodingSection(ctx) {
  return lazy(async () => {
    const data = await get(`/metrics/decoding${queryString({ suite: ctx.suite, runs: ctx.runs, include_flagged: ctx.flagged })}`);
    const methods = data.methods.filter((m) => m.decoding !== "free");
    const free = data.methods.find((m) => m.decoding === "free");
    return [excludedNote(data.excluded, ctx.include),
      free ? note(`Free decoding (${free.runs.map((r) => runShort(r.run)).join("; ")}) has no decoder, so its counters are zeros and are not drawn.`, "info") : null,
      methods.length ? methods.map((m) => details(`${m.decoding} (${m.runs.length} run${m.runs.length === 1 ? "" : "s"}: ${m.runs.map((r) => runShort(r.run)).join("; ")})`,
        () => h("div", {}, decodingCharts(m).map((c) => c.el)), { open: methods.length === 1 })) : note("No constrained-decoding run in this selection.", "info")];
  });
}

/** Failure stages and codes as stacked bars, and the funnel of one chosen run (HomeBench only). */
function failureSection(ctx) {
  if (ctx.suite !== "homebench") {
    return note("The error taxonomy is HomeBench only. SimuHome's funnel and error types are in each run's Errors panel.", "info");
  }
  const drill = (run, filter, expected) => openDrilldown({ title: `${runName(run)}: failing ${filter.code ? `code ${filter.code}` : `stage ${filter.stage}`}`, subtitle: "HomeBench",
    route: "drilldown", params: { run, suite: ctx.suite, ...filter }, expected });
  const funnelBox = h("div", {});
  const funnelFor = (run) => funnelBox.replaceChildren(lazy(async () => funnelChart(await get(`/metrics/funnel/${ctx.suite}/${run}`), run).el));
  return lazy(async () => {
    const data = await get(`/metrics/stage-codes${queryString({ suite: ctx.suite, runs: ctx.runs, include_flagged: ctx.flagged })}`);
    const runs = data.runs.map((r) => r.run);
    if (runs.length) funnelFor(runs[0]);
    return [excludedNote(data.excluded, ctx.include), stageCodeChart(data, "stage", drill).el, details("Failure codes per run", () => stageCodeChart(data, "code", drill).el),
      runs.length ? h("div", {}, h("h4", {}, "Error funnel of one run"), h("div", { class: "controls" }, picker("Run", runs, runs[0], funnelFor, runShort)), funnelBox) : null];
  });
}

/**
 * The block of secondary analyses for one suite's runs. `ctx`: `{suite, runs, flagged, include(), openRun(label)}`.
 * Every analysis is a closed fold; the first one (the heatmap) is the usual next question after a headline.
 */
export function analysesBlock(ctx) {
  const fold = (title, build) => details(title, build, { cls: "analysis" });
  return h("div", { class: "analyses", "data-suite": ctx.suite }, h("h3", {}, "More analyses of these runs"),
    fold("Pass rate heatmap: run by category", () => heatSection(ctx)), fold("Cost against success, with the Pareto front", () => costSection(ctx)),
    fold("Time and tokens per stage", () => stageSection(ctx)), fold("Decoding diagnostics per method", () => decodingSection(ctx)),
    fold(`Failures by stage and code${ctx.suite === "homebench" ? " (HomeBench only)" : ""}`, () => failureSection(ctx)));
}
