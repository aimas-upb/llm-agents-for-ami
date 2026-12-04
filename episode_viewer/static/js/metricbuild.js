/**
 * metricbuild.js: turns backend responses into charts, in one place, so the per-run view and the
 * comparison view draw the same thing the same way.
 *
 * Nothing here computes a statistic: each function reads fields the backend returned (rates,
 * intervals, n, counts, the Pareto flag) and hands them to a chart in charts.js. The one
 * convention to know is the floor: the do-nothing floor is stored per case, so it is drawn on the
 * by-case pass-rate rows and nowhere else (a pooled floor would be a number this tab made up).
 */

import { chartFrame, flipBarsFig, flipMatrixFig, groupedBarsFig, heatmapFig, scatterFig, SERIES, stackedBarsFig } from "./charts.js";
import { inkFor } from "./chartlayout.js";
import { kindColors } from "./kinds.js";
import { fmtNum, fmtPct, fmtValue } from "./metricsfmt.js";
import { runName, runShort } from "./names.js";

// -- colours of kinds of thing (an entity keeps its colour wherever it appears) -----------------------------

/** Stage names in the fixed order that gives each its categorical slot (never re-assigned by rank). */
const STAGE_ORDER = ["segmentation", "structuring", "feasibility", "planning", "execution", "infrastructure", "other"];

/** The fill of a failure stage; a stage outside the list shares the last slot's neutral grey. */
export function stageColor(stage) {
  const at = STAGE_ORDER.indexOf(stage);
  return at >= 0 ? SERIES[at] : "#898781";
}

/** The ink for text laid on a fill: white on dark fills, near black on light ones. */
export function inkOn(fill) {
  return inkFor(fill);
}

/** Case order of the headline rows (the report scripts' order). */
export const CASE_ORDER = ["feasible", "mixed", "infeasible"];

// -- the headline: pass rate overall and by case, with the floor ---------------------------------------------

/**
 * The rows of a by-case pass-rate dot plot from `{case: cell}`; `floor` is the backend's
 * `{values: {case: rate}}` or null (SimuHome has none, so no line is drawn). `onCase(case, cell)` makes
 * a dot a drill-down.
 */
export function caseRows(cells, floor, onCase = null) {
  const names = [...CASE_ORDER.filter((c) => cells[c]), ...Object.keys(cells).filter((c) => !CASE_ORDER.includes(c))];
  return names.map((name) => {
    const c = cells[name];
    return { label: name, value: c.rate, lo: c.ci_low, hi: c.ci_high, n: c.scored, floor: floor ? floor.values[name] ?? null : null,
      tip: `${name}: ${fmtPct(c.rate)} passed ${c.passed} of ${c.scored} scored (${c.n} episodes${c.infra ? `, ${c.infra} infrastructure failures left out` : ""})`,
      onClick: onCase ? () => onCase(name, c) : null };
  });
}

/** The legend text that names the floor values, so the line is never an unexplained dashed line. */
export function floorLegend(floor) {
  if (!floor) return null;
  const v = floor.values;
  return `dashed line: do-nothing floor (${Object.entries(v).map(([k, x]) => `${k} ${fmtPct(x)}`).join(", ")})`;
}

// -- heatmap ------------------------------------------------------------------------------------------------

/** The heatmap response as a chart; `onCell(row, col, cell)` opens the drill-down of a cell. */
export function heatChart(data, onCell, opts = {}) {
  const rows = data.rows.map((r) => ({ label: runShort(r.run), flagged: Boolean(r.flags && r.flags.length) }));
  const cols = data.columns.map((c) => ({ value: c, label: c === "?" ? "? (no bucket)" : c }));
  const fig = heatmapFig(rows, cols, (ri, ci) => data.rows[ri].cells[data.columns[ci]] || null,
    (ri, ci, cell) => onCell(data.rows[ri].run, data.columns[ci], cell));
  return chartFrame(fig, { id: `heat-${data.facet}`, title: `Pass rate by ${data.facet.replace(/_/g, " ")}`, subtitle: `${data.suite}, one row per run`,
    filename: `heatmap-${data.suite}-${data.facet}`, footnote: opts.footnote || "Click a cell to list its episodes. Dashed outline: a flagged run." });
}

// -- failures ---------------------------------------------------------------------------------------------------

/** The error funnel (HomeBench): a bar per step, all on the first step's scale; each shows parts and share. */
export function funnelChart(data, runLabel) {
  const first = data.funnel[0].parts || 1;
  const rows = data.funnel.map((step, i) => ({ label: step.step, note: `${fmtNum(step.parts)} parts (${step.pct}%)`,
    parts: [{ key: step.step, value: step.parts, color: ["#9ec5f4", "#86b6ef", "#5598e7", "#3987e5", "#2a78d6", "#1c5cab", "#184f95"][Math.min(i, 6)],
      tip: `${step.step}: ${fmtNum(step.parts)} of ${fmtNum(first)} gold parts (${step.pct}%)` }] }));
  const fig = stackedBarsFig(rows, { scaleMax: first, legend: [{ type: "swatch", label: "parts that reached each step (n = gold parts); the steps are ordered, so the ramp is by order", fill: "#3987e5", stroke: "#3987e5" }] });
  const blame = data.blame ? Object.entries(data.blame).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(", ") : null;
  return chartFrame(fig, { id: `funnel-${runLabel}`, title: `Error funnel of ${runName(runLabel)} (HomeBench only)`, subtitle: "feasible gold parts, step by step",
    filename: `funnel-${runLabel}`, footnote: blame ? `Failing parts blamed on: ${blame}.` : null });
}

/** Stacked stage (or code) shares per run (HomeBench). `by` is "stage" or "code"; `onSegment(run, key, count)` drills down. */
export function stageCodeChart(data, by, onSegment) {
  const rows = data.runs.map((r) => {
    const items = by === "stage" ? r.stages : r.codes;
    const total = items.reduce((s, i) => s + (by === "stage" ? i.failing_episodes : i.failing_parts), 0);
    const parts = items.map((i) => {
      const count = by === "stage" ? i.failing_episodes : i.failing_parts;
      const key = by === "stage" ? i.stage : i.code;
      const color = stageColor(i.stage);
      return { key, value: count, color, ink: inkOn(color), text: `${key.replace(/^[a-z]+_/, "")} ${Math.round(100 * count / total)}%`,
        tip: `${runName(r.run)} / ${key}: ${count} failing ${by === "stage" ? "episodes" : "parts"} of ${total} (${fmtPct(count / total)})`,
        onClick: onSegment ? () => onSegment(r.run, by === "stage" ? { stage: i.stage } : { code: i.code, stage: i.stage }, i.failing_episodes) : null };
    });
    return { label: runShort(r.run), parts, note: `n=${fmtNum(total)} failing ${by === "stage" ? "episodes" : "parts"}` };
  });
  const seen = [...new Set(data.runs.flatMap((r) => (by === "stage" ? r.stages : r.codes).map((i) => i.stage)))];
  const fig = stackedBarsFig(rows, { legend: seen.map((s) => ({ type: "swatch", label: s, fill: stageColor(s), stroke: stageColor(s) })) });
  return chartFrame(fig, { id: `stackbars-${by}`, title: `Failures by primary ${by} (HomeBench only)`, subtitle: "each bar is 100% of that run's failures",
    filename: `failures-by-${by}-${data.suite}`, footnote: by === "stage" ? "Segment label: stage and share of failing episodes. Click a segment to list its episodes." :
      "Segment label: error code and share of failing parts (colour = its stage). Click a segment to list the episodes with that code." });
}

// -- cost -------------------------------------------------------------------------------------------------------

/** Cost against pass rate with the Pareto front; `onPoint(point)` opens the run. */
export function costChart(data, onPoint) {
  const fmt = data.cost_unit === "seconds" ? (v) => `${fmtNum(v)} s` : data.cost_unit === "hours" ? (v) => `${fmtNum(v)} h` : fmtNum;
  const fig = scatterFig(data.points, { costName: `${data.cost_name} (${data.cost_unit})`, costFormat: fmt, onPoint });
  return chartFrame(fig, { id: "cost-vs-success", title: "Cost against success", subtitle: `${data.cost_name}; ${data.points.length} runs`,
    filename: `cost-vs-success-${data.suite}`, footnote: "Pareto front: no other run is cheaper and at least as good with one strictly better. The interval is the 95% Wilson interval of the pass rate; n is the scored episodes." });
}

/** Stage seconds per run as stacked bars on one scale; the colour of a stage is the step-card colour of its kind. */
export function stageTimeChart(rows) {
  const keys = ["segmentation", "structuring", "planning", "execution", "other"];
  const max = Math.max(...rows.map((r) => keys.reduce((s, k) => s + (r.stage_seconds[k] || 0), 0)));
  const bars = rows.map((r) => {
    const total = keys.reduce((s, k) => s + (r.stage_seconds[k] || 0), 0);
    return { label: runShort(r.run), note: `${fmtValue(total, "seconds")} in stages, wall ${fmtValue(r.wall_mean_s, "seconds")}`,
      parts: keys.map((k) => ({ key: k, value: r.stage_seconds[k] || 0, color: kindColors(k).stroke, ink: "#ffffff",
        text: `${fmtNum(r.stage_seconds[k] || 0)} s`, tip: `${runName(r.run)} / ${k}: ${fmtValue(r.stage_seconds[k] || 0, "seconds")} per episode (mean)` })) };
  });
  const fig = stackedBarsFig(bars, { scaleMax: max, legend: keys.map((k) => ({ type: "swatch", label: k, fill: kindColors(k).stroke, stroke: kindColors(k).stroke })) });
  return chartFrame(fig, { id: "stage-time", title: "Time per stage", subtitle: "mean seconds per episode, all bars on one scale", filename: "time-per-stage",
    footnote: "Stage means as the dataset stores them; the stage sum can be below the wall time (discovery and waiting are not a stage)." });
}

/** Token means per run: total input and output, and the structuring share the dataset aggregates. */
export function tokenChart(rows) {
  const series = [{ key: "in", label: "input tokens, all steps", color: SERIES[0] }, { key: "sin", label: "input tokens, structuring only", color: SERIES[1] },
    { key: "out", label: "output tokens, all steps", color: SERIES[2] }, { key: "sout", label: "output tokens, structuring only", color: SERIES[3] }];
  const data = rows.map((r) => ({ label: runShort(r.run), bars: [{ series: "in", value: r.tokens.in_mean }, { series: "sin", value: r.tokens.structuring_in_mean },
    { series: "out", value: r.tokens.out_mean }, { series: "sout", value: r.tokens.structuring_out_mean }] }));
  return chartFrame(groupedBarsFig(data, series), { id: "stage-tokens", title: "Tokens per episode", subtitle: "means; only the structuring step is aggregated per stage",
    filename: "tokens-per-stage", footnote: "The dataset aggregates tokens per stage for structuring only; the other stages' tokens are per-episode columns, not shown." });
}

// -- decoding ----------------------------------------------------------------------------------------------------

/** One chart per section of a decoding method: a row per counter, a bar per run (at most 8, in selection order). */
export function decodingCharts(method) {
  const runs = method.runs.filter((r) => r.applies).slice(0, 8);
  const series = runs.map((r, i) => ({ key: r.run, label: runShort(r.run), color: SERIES[i] }));
  const names = [...new Set(runs.flatMap((r) => Object.keys(r.sections)))];
  return names.map((name) => {
    const keys = [...new Set(runs.flatMap((r) => (r.sections[name] || []).map((e) => e.key)))];
    const rows = keys.map((k) => ({ label: k, bars: runs.map((r) => ({ series: r.run, value: ((r.sections[name] || []).find((e) => e.key === k) || {}).value || 0 })) }));
    return chartFrame(groupedBarsFig(rows, series), { id: `decoding-${method.decoding}-${name}`, title: `${method.decoding}: ${name.replace(/_/g, " ")}`,
      subtitle: "counts over the run's episodes", filename: `decoding-${method.decoding}-${name}` });
  });
}

// -- paired -----------------------------------------------------------------------------------------------------

/** The flips of one compared run as diverging bars over all compared runs. `onCell(run, direction)` drills down. */
export function flipBars(comparisons, baselineLabel, onCell) {
  const rows = comparisons.map((c) => ({ label: runShort(c.run), gained: c.pair.gained, lost: c.pair.lost, delta: c.pair.delta, pText: c.pair.mcnemar_text, n: c.pair.n_common,
    flagged: Boolean(c.flags && c.flags.length), onGained: () => onCell(c, "gained"), onLost: () => onCell(c, "lost") }));
  return chartFrame(flipBarsFig(rows), { id: "flip-bars", title: `Gained and lost against ${runName(baselineLabel)}`, subtitle: "episodes both runs scored",
    filename: `flips-vs-${baselineLabel}`, footnote: "Click a bar to list the episodes; both runs' replays are linked. Change = run minus baseline. p is McNemar's exact test, uncorrected for the many pairs of the suite: do not read it as 'significant' on its own." });
}

/** The flips matrix of one facet of one comparison. `onCell(value, direction)` drills down. */
export function flipMatrix(comparison, facet, baselineLabel, onCell) {
  const rows = comparison.flips[facet].map((f) => ({ value: f.value, gained: f.gained, lost: f.lost }));
  return chartFrame(flipMatrixFig(rows, onCell), { id: `flip-matrix-${facet}`, title: `${runName(comparison.run)} vs ${runName(baselineLabel)}: flips by ${facet.replace(/_/g, " ")}`,
    subtitle: `${comparison.pair.n_common} common episodes`, filename: `flip-matrix-${comparison.run}-vs-${baselineLabel}-${facet}`,
    footnote: facet.startsWith("primary") || facet === "error_type" ? "Error type, stage and code are those of the failing side: the baseline's for a gained episode, the run's for a lost one." : null });
}
