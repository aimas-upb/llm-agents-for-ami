/**
 * metricsrun.js: the Metrics tab's per-run view (`#/metrics/run/<suite>/<run>`).
 *
 * The page opens on the headline, as the dataset's panel order (D40) says: score, official, parts
 * open; cost, decoding and errors collapsed. Inside a panel the headline chart is first and every
 * other number of the report scripts sits one fold below it, so nothing is missing and nothing is
 * a wall. One example, run `G2` (HomeBench): the score panel opens on a dot plot of the pass rate
 * overall and for feasible / mixed / infeasible requests, each with its Wilson interval and n and
 * the do-nothing floor as a dashed line on the three case rows; "All score metrics (2)" opens the
 * table; "Pass rate by bucket" opens a dot plot per facet whose dots drill down to the episodes.
 *
 * The error taxonomy panel is HomeBench only and says so in its heading, also for SimuHome (where
 * it explains why there is none and shows the funnel and error types the SimuHome records have).
 */

import { get } from "./api.js";
import { badge, clear, details, h, note } from "./dom.js";
import { chartFrame, dotPlotFig } from "./charts.js";
import { configPanel } from "./configpanel.js";
import { caseRows, floorLegend, funnelChart, stageCodeChart, stageTimeChart } from "./metricbuild.js";
import { openDrilldown } from "./drilldown.js";
import { bucketTable, flagBadges, kvTable, metricsTable, partsTable, sectionTables } from "./metrictables.js";
import { FLAG_WORDS, fmtNum, fmtPct, SUITE_LABEL } from "./metricsfmt.js";
import { runName } from "./names.js";

/** The panels that open expanded: the headline ones (score, official, parts). */
const OPEN_PANELS = new Set(["score", "official", "parts"]);

/** A titled panel block: a `details` whose summary names the panel and its badges. */
function panel(p, body, extra = []) {
  const summary = h("span", { class: "mp-sum" }, h("b", {}, p.title), ...extra);
  const el = details(summary, body, { open: OPEN_PANELS.has(p.id) && p.applicable, cls: `mpanel mpanel-${p.id}` });
  el.dataset.panel = p.id;
  return el;
}

/** A dot of a group row, by its backend cell. */
function groupRows(cells, onCell) {
  return cells.map((c) => ({ label: String(c.value), value: c.rate, lo: c.ci_low, hi: c.ci_high, n: c.scored,
    tip: `${c.value}: ${fmtPct(c.rate)} passed ${c.passed} of ${c.scored} scored (${c.n} episodes${c.infra ? `, ${c.infra} infrastructure failures left out` : ""})`,
    onClick: () => onCell(c) }));
}

/** The score panel: headline dot plot (overall, then by case with the floor), then the folds. */
function scorePanel(view, p, drillCell) {
  const byId = Object.fromEntries(p.metrics.map((m) => [m.id, m]));
  const body = h("div", {});
  // 1. The headline rows: the pass rate overall (no floor: the dataset stores it per case), the
  //    suite's second headline rate, then the by-case rows that carry the floor.
  const rows = [];
  const overall = byId.pass_rate;
  if (overall) rows.push({ group: "Overall (scored episodes)", label: overall.name, value: overall.value, lo: overall.ci_low, hi: overall.ci_high, n: overall.n });
  const second = byId.pass_rate_extra || byId.goal_rate;
  if (second) rows.push({ group: "Overall (scored episodes)", label: second.name, value: second.value, lo: second.ci_low, hi: second.ci_high, n: second.n });
  const cases = caseRows(Object.fromEntries((p.groups.case || []).map((c) => [c.value, c])), view.floor,
    (name, cell) => drillCell("case", name, cell));
  cases.forEach((r) => rows.push({ ...r, group: "By case" }));
  const frame = chartFrame(dotPlotFig(rows, { floorLegend: floorLegend(view.floor) }), { id: "headline-score", title: `${view.name}: pass rate`,
    subtitle: `${SUITE_LABEL[view.suite]}, ${view.completeness.scored} scored of ${view.completeness.present} episodes`, filename: `${view.run}-pass-rate`,
    footnote: view.floor ? "The floor is what an agent that does nothing would score on that case (D40); it is stored per case, so it is drawn on the case rows only." : "SimuHome has no do-nothing floor in the dataset." });
  body.append(frame.el, details(`All score metrics (${p.metrics.length})`, () => metricsTable(p.metrics)));
  // 2. The other facets, one dot plot each (a drill-down per dot).
  for (const [facet, cells] of Object.entries(p.groups).filter(([f]) => f !== "case")) {
    body.append(details(`Pass rate by ${facet.replace(/_/g, " ")} (${cells.length})`, () => chartFrame(dotPlotFig(groupRows(cells, (c) => drillCell(facet, c.value, c))),
      { id: `group-${facet}`, title: `${view.name}: pass rate by ${facet.replace(/_/g, " ")}`, subtitle: "click a dot to list its episodes", filename: `${view.run}-by-${facet}` }).el));
  }
  const sections = sectionTables(p.sections);
  if (sections.length) body.append(details(`Other score counts (${sections.length})`, () => h("div", { class: "kv-grid" }, sections)));
  return body;
}

/** The official panel (HomeBench): EM, precision, recall, F1 of the all bucket as dots, then the bucket table. */
function officialPanel(p) {
  const body = h("div", {});
  for (const reading of p.readings) {
    if (!reading.available) {
      body.append(note(`${reading.reading === "guard_aware" ? "Guard-aware reading" : reading.reading}: unavailable. ${reading.reason}`, "warn"));
      continue;
    }
    const all = reading.buckets.find((b) => b.bucket === "all") || reading.buckets[0];
    const rows = [
      { label: "exact match (EM)", value: all.em, lo: all.em_ci_low, hi: all.em_ci_high, n: all.n },
      { label: "precision", value: all.precision, lo: all.precision_ci_low, hi: all.precision_ci_high, n: all.pred },
      { label: "recall", value: all.recall, lo: all.recall_ci_low, hi: all.recall_ci_high, n: all.gold },
      { label: "F1", value: all.f1, lo: null, hi: null, n: null, valueText: `${fmtPct(all.f1)}  no interval, n not stored` },
    ];
    body.append(chartFrame(dotPlotFig(rows), { id: `official-${reading.reading}`, title: `Official HomeBench metrics (${reading.reading} reading)`,
      subtitle: `bucket "all": EM over ${fmtNum(all.n)} episodes, precision over ${fmtNum(all.pred)} predicted parts, recall over ${fmtNum(all.gold)} gold parts`,
      filename: `official-${reading.reading}` }).el,
    details(`Official metrics by bucket (${reading.buckets.length})`, () => bucketTable(reading.buckets)));
  }
  return body;
}

/** The parts panel (HomeBench): the part rates as dots (n = parts), then the by-case table and the metrics. */
function partsPanel(p) {
  const all = Object.fromEntries(p.by_case.filter((r) => r.case === "all").map((r) => [r.kind, r]));
  const rows = ["parts", "feasible", "infeasible"].filter((k) => all[k]).map((k) => ({ label: k === "parts" ? "all parts" : `${k} parts`, value: all[k].part_rate,
    lo: all[k].part_ci_low, hi: all[k].part_ci_high, n: all[k].parts_total }));
  return h("div", {}, chartFrame(dotPlotFig(rows), { id: "headline-parts", title: "Part rates", subtitle: "our definition: gold parts executed correctly, n = parts",
    filename: "part-rates" }).el, details(`Part rates by case (${p.by_case.length})`, () => partsTable(p.by_case)),
  details(`All part metrics (${p.metrics.length})`, () => metricsTable(p.metrics)));
}

/** The cost panel: stage time as one stacked bar, the metric table, the efficiency counts. */
function costPanel(view, p) {
  const m = Object.fromEntries(p.metrics.map((x) => [x.id, x.value]));
  const keys = ["segmentation", "structuring", "planning", "execution", "other"];
  const body = h("div", {}, note(`Means, medians and quantiles over the ${view.completeness.present} episodes present (the dataset stores no n beside a time).`, "info"));
  if (keys.every((k) => m[`stage_${k}_mean_s`] !== undefined)) {
    body.append(stageTimeChart([{ run: view.run, wall_mean_s: m.wall_mean_s, stage_seconds: Object.fromEntries(keys.map((k) => [k, m[`stage_${k}_mean_s`]])) }]).el);
  }
  body.append(details(`All cost metrics (${p.metrics.length})`, () => metricsTable(p.metrics)), ...sectionTables(p.sections));
  return body;
}

/** The decoding panel: what the constrained decoder did (zeros of a free run are not a measurement). */
function decodingPanel(p) {
  if (!p.applies) return note("Free decoding: there is no decoder, so its counters are zeros, not a measurement. They are not shown.", "info");
  const tables = sectionTables(p.sections);
  return h("div", {}, h("div", { class: "kv-grid" }, tables), tables.length ? null : note("No decoder counters stored for this run.", "info"));
}

/** The errors panel: HomeBench taxonomy (stages, codes, families, funnel) or the SimuHome explanation. */
function errorsPanel(view, p, drillRun) {
  const body = h("div", {}, note("The error taxonomy is HomeBench only: its stages and codes are defined on HomeBench's gold parts.", "info"));
  if (!p.taxonomy) {
    body.append(note(p.taxonomy_reason || "No taxonomy for this suite.", "warn"), ...sectionTables(p.sections));
    return body;
  }
  // 1. Stage shares of failing episodes as one stacked bar, clickable (drill-down by stage).
  const onSeg = (run, filter, expected) => drillRun(filter, `Failing ${filter.code ? `code ${filter.code}` : `stage ${filter.stage}`}`, expected);
  body.append(stageCodeChart({ suite: view.suite, runs: [{ run: view.run, stages: p.taxonomy.stages, codes: p.taxonomy.codes }] }, "stage", onSeg).el);
  body.append(details(`Failure codes (${p.taxonomy.codes.length})`, () => stageCodeChart({ suite: view.suite, runs: [{ run: view.run, stages: p.taxonomy.stages, codes: p.taxonomy.codes }] }, "code", onSeg).el));
  body.append(details(`Failure families (${p.taxonomy.families.length})`, () => kvTable(p.taxonomy.families.map((f) => ({ key: f.family, value: f.family_parts })), "parts per family")));
  // 2. The funnel is its own request; loaded when the fold opens.
  body.append(details("Error funnel and blame", () => {
    const holder = h("div", {}, note("Loading the funnel...", "info"));
    get(`/metrics/funnel/${view.suite}/${view.run}`)
      .then((data) => holder.replaceChildren(funnelChart(data, view.run).el))
      .catch((error) => holder.replaceChildren(note(`The funnel could not be loaded: ${error.message}`, "bad")));
    return holder;
  }));
  return body;
}

/** The facts of the run under its title: family, hardware, flags, completeness, and its settings. */
function runHeader(view) {
  const c = view.completeness;
  const settings = Object.entries(view.dimensions).map(([k, v]) => h("span", { class: "badge b-mute", title: k }, `${k}: ${v}`));
  return h("div", { class: "run-head" },
    h("div", { class: "chips" }, badge(SUITE_LABEL[view.suite], "b-info"), badge(view.family, "b-info"), ...flagBadges(view.flags, FLAG_WORDS)),
    h("p", {}, view.description),
    details("Full configuration of this experiment (models, decoding, settings, hardware, run.json)",
      () => configPanel(view.suite, view.folder.split("/").pop())),
    h("p", { class: "dim" }, `${fmtNum(c.present)} of ${fmtNum(c.expected)} episodes present, ${fmtNum(c.scored)} scored, ${fmtNum(c.passed)} passed, ${fmtNum(c.infra)} infrastructure failures, ${fmtNum(c.unscored)} unscored`),
    view.flags.length ? note(view.flags.map((f) => f.reason).join(" "), "warn") : null,
    details("Settings of this run (the dimensions it is compared on)", h("div", { class: "chips" }, settings)));
}

/** Render the per-run view into `root` for `{suite, run}`. */
export async function renderRun(root, { suite, run, onCompare }) {
  clear(root).append(note("Loading the run...", "info"));
  let view;
  try {
    view = await get(`/metrics/runs/${encodeURIComponent(suite)}/${encodeURIComponent(run)}`);
  } catch (error) {
    clear(root).append(note(`The run could not be loaded: ${error.message}`, "bad"));
    return;
  }
  // The drill-down helpers bind this run so every panel opens its episodes the same way.
  const drillRun = (filter, title, expected) => openDrilldown({ title, subtitle: `${runName(run)} (${SUITE_LABEL[suite]})`, route: "drilldown", params: { run, suite, ...filter }, expected });
  const drillCell = (facet, value, cell) => drillRun({ facet, value }, `${runName(run)}: ${facet.replace(/_/g, " ")} = ${value}`, cell.n);
  const panels = view.panels.map((p) => {
    const extra = [!p.applicable ? badge("not applicable", "b-mute") : null, p.homebench_only ? badge("HomeBench only", "b-info") : null];
    if (!p.applicable) return panel(p, note(p.reason, "info"), extra);
    const build = { score: () => scorePanel(view, p, drillCell), official: () => officialPanel(p), parts: () => partsPanel(p), cost: () => costPanel(view, p),
      decoding: () => decodingPanel(p), errors: () => errorsPanel(view, p, drillRun) }[p.id];
    return panel(p, build ? build : () => note("no view for this panel", "warn"), extra);
  });
  clear(root).append(h("div", { class: "toolbar-row" }, h("h2", {}, view.name, h("span", { class: "dim run-label" }, `  report label ${view.run}`)), h("span", { class: "spacer" }),
    h("button", { class: "btn", onclick: () => onCompare(view.run) }, "Compare this run...")), runHeader(view), ...panels);
}
