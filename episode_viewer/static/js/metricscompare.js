/**
 * metricscompare.js: comparing the selected runs, in three modes the UI names:
 *
 *  - "Side by side": every run next to the others, one value each, no averaging.
 *  - "Paired vs baseline": each run against a baseline you pick, on the episodes both scored:
 *    a gained / lost bar and matrix, McNemar's p (marked uncorrected), flips by category and error type.
 *  - "Grouped by dimension": you pick a setting (decoding, context, ...); one dot per run, grouped by
 *    the setting's value; a pooled effect appears only when the backend finds pairs of runs that differ
 *    in that setting alone, otherwise the backend's reason for refusing is shown.
 *
 * One panel per suite: HomeBench and SimuHome runs are never drawn on one chart or averaged (the backend
 * refuses a mixed request, so the view splits the selection and asks once per suite). Flagged runs
 * (partial, or another episode set than the rest of their suite) are left out by the backend unless
 * "Include flagged runs" is on; either way the view says which runs they are and why.
 *
 * The state (runs, mode, pickers) lives in the URL hash, so a comparison is a link.
 */

import { get } from "./api.js";
import { badge, clear, details, fill, h, note, table } from "./dom.js";
import { chartFrame, dotPlotFig } from "./charts.js";
import { analysesBlock, excludedNote, lazy } from "./metricsanalyses.js";
import { caseRows, floorLegend, flipBars, flipMatrix } from "./metricbuild.js";
import { openDrilldown } from "./drilldown.js";
import { glossaryButton } from "./glossary.js";
import { FLAG_WORDS, MODES, SUITE_LABEL, fmtCi, fmtDelta, fmtN, fmtNum, fmtP, fmtPct, fmtValue, groupBySuite, queryString } from "./metricsfmt.js";
import { flagBadges } from "./metrictables.js";
import { runName, runShort } from "./names.js";

const GROUPED_DIMENSIONS = ["decoding", "context", "prompt", "constraint", "repair", "query_context", "environment", "memory", "execution", "serving", "hardware",
  "models.structuring+profiling", "models.planning+response", "models.segmentation", "models.guarding"];
const CATEGORY_FACETS = ["case", "bucket", "hb_type", "query_type"];
const ERROR_FACETS = ["error_type", "primary_stage", "primary_code"];

/** A `<select>` with a label; `onChange(value)` runs on change. */
export function picker(label, options, value, onChange, { id = null, show = (o) => o } = {}) {
  const select = h("select", { "aria-label": label, "data-picker": id }, options.map((o) => h("option", { value: o, selected: o === value ? true : null }, show(o))));
  select.addEventListener("change", () => onChange(select.value));
  return h("label", { class: "pick" }, label, " ", select);
}

/** The flags of runs (from any response row) as one strip: run, badge, reason. Nothing when none is flagged. */
function flagStrip(rows) {
  const flagged = rows.filter((r) => r.flags && r.flags.length);
  if (!flagged.length) return null;
  return h("div", { class: "note note-warn flag-strip", "data-flagged": flagged.map((r) => r.run).join(",") },
    h("b", {}, "Flagged runs shown: "), flagged.map((r) => h("span", { class: "flag-item" }, h("b", { title: runName(r.run) }, runShort(r.run)), " ", ...flagBadges(r.flags, FLAG_WORDS), ` ${r.flags.map((f) => f.reason).join(" ")} `)),
    " Their numbers are on a different episode set than the others: hollow dots.");
}

// -- the headline dot plot with a case selector (side by side, grouped) --------------------------------------

/**
 * The headline dots of a suite's runs: the overall pass rate, or one case (feasible / mixed /
 * infeasible) with the do-nothing floor. `overall` is `[{run, flags, value, lo, hi, n, group}]`; the
 * case view reads the backend's by-case heatmap cells (one request, cached). HomeBench only has a
 * floor, so a SimuHome case view has none.
 */
function headlineDots(ctx, overall, floor, title) {
  const holder = h("div", {});
  const draw = async (view) => {
    const rows = [];
    if (view === "overall") {
      overall.forEach((r) => rows.push({ label: runShort(r.run), value: r.value, lo: r.lo, hi: r.hi, n: r.n, flagged: r.flags.length > 0, group: r.group,
        onClick: () => ctx.openRun(r.run) }));
    } else {
      const heat = await get(`/metrics/heatmap${queryString({ suite: ctx.suite, runs: ctx.runs, facet: "case", include_flagged: ctx.flagged })}`);
      for (const r of overall) {
        const row = heat.rows.find((x) => x.run === r.run);
        const c = row && row.cells[view];
        if (!c) continue;
        rows.push({ label: runShort(r.run), value: c.rate, lo: c.ci_low, hi: c.ci_high, n: c.scored, flagged: r.flags.length > 0, group: r.group, floor: floor ? floor.values[view] : null,
          tip: `${runName(r.run)} / ${view}: ${fmtPct(c.rate)} passed ${c.passed} of ${c.scored} scored (${c.n} episodes)`,
          onClick: () => openDrilldown({ title: `${runName(r.run)}: case = ${view}`, subtitle: SUITE_LABEL[ctx.suite], route: "drilldown", params: { run: r.run, suite: ctx.suite, facet: "case", value: view }, expected: c.n }) });
      }
    }
    const frame = chartFrame(dotPlotFig(rows, { floorLegend: floorLegend(floor) }), { id: `headline-${ctx.suite}-${view}`, title: `${title}${view === "overall" ? "" : `: ${view} requests`}`,
      subtitle: `${SUITE_LABEL[ctx.suite]}, ${rows.length} runs`, filename: `${ctx.suite}-${title.replace(/\W+/g, "-").toLowerCase()}-${view}`,
      footnote: view === "overall" ? "The do-nothing floor is stored per case, so it is shown in the case views, not on the overall rate. Click a dot to open that run's metrics." :
        (floor ? "Dashed line: what an agent that does nothing scores on this case (D40). Click a dot to list its episodes." : "SimuHome has no do-nothing floor in the dataset. Click a dot to list its episodes.") });
    const views = ["overall", "feasible", "mixed", "infeasible"];
    const bar = h("div", { class: "mini-tabs", role: "group", "aria-label": "headline view" }, views.map((v) => h("button", { class: `mini-tab${v === view ? " active" : ""}`, "data-case": v,
      onclick: () => { clear(holder).append(lazy(() => draw(v))); } }, v === "overall" ? "overall" : `${v} only`)));
    return [bar, frame.el];
  };
  holder.append(lazy(() => draw("overall")));
  return holder;
}

// -- side by side ----------------------------------------------------------------------------------------------

/** A column head for a run: its compact name, the report label under it, the full name as the tooltip. */
function runHead(label) {
  return h("span", { title: runName(label) }, runShort(label), h("br"), h("span", { class: "dim run-label" }, label));
}

/** The metrics table of a side-by-side response: a row per metric (by family), a column per run. */
function sideTable(data) {
  const order = data.metric_order;
  const cell = (row, m) => {
    const v = row.metrics[m.id];
    if (!v || v.value === null || v.value === undefined) return h("span", { class: "dim" }, "-");
    return h("span", { title: v.ci_low !== null && v.ci_low !== undefined ? fmtCi(v.ci_low, v.ci_high) : "no interval stored" }, h("b", {}, fmtValue(v.value, m.unit)),
      v.n !== null && v.n !== undefined ? h("span", { class: "dim" }, ` ${fmtN(v.n)}`) : null);
  };
  const wrap = h("div", { class: "scroll-x" });
  for (const family of [...new Set(order.map((m) => m.family))]) {
    const ms = order.filter((m) => m.family === family);
    wrap.append(h("h4", {}, family), table(["metric", ...data.rows.map((r) => runHead(r.run))], ms.map((m) => [h("span", { class: "m-name" }, m.name, glossaryButton(m.id)),
      ...data.rows.map((r) => cell(r, m))]), "tbl-side"));
  }
  return wrap;
}

/** Side by side for one suite. */
async function sidePanel(ctx) {
  const data = await get(`/metrics/compare/side-by-side${queryString({ suite: ctx.suite, runs: ctx.runs, include_flagged: ctx.flagged })}`);
  const overall = data.rows.map((r) => {
    const c = r.metrics.pass_rate;
    return { run: r.run, flags: r.flags, value: c.value, lo: c.ci_low, hi: c.ci_high, n: c.n };
  });
  return [excludedNote(data.excluded, ctx.include), flagStrip(data.rows),
    overall.length ? headlineDots(ctx, overall, data.floor, "Pass rate") : note("No run left to show.", "warn"),
    overall.length ? details(`All metrics side by side (${data.metric_order.length} metrics, ${data.rows.length} runs)`, () => sideTable(data)) : null];
}

// -- paired vs baseline -------------------------------------------------------------------------------------

/** The facts of each pair as a table (the numbers behind the bars). */
function pairTable(data) {
  return h("div", { class: "scroll-x" }, table(["run", "n common", "gained", "lost", "both", "neither", "baseline rate", "run rate", "change", "McNemar p", "differs in", "episode sets"],
    data.comparisons.map((c) => {
      const p = c.pair;
      return [runHead(c.run), fmtNum(p.n_common), p.gained, p.lost, p.both, p.neither, `${fmtPct(p.baseline_rate)} (${p.baseline_pass})`, `${fmtPct(p.run_rate)} (${p.run_pass})`,
        h("b", {}, fmtDelta(p.delta)), fmtP(p.mcnemar_text), p.differing_dimensions.join(", ") || "-",
        p.different_sets ? badge(`differ: ${p.only_in_baseline} only in ${runShort(p.baseline)}, ${p.only_in_run} only in ${runShort(c.run)}`, "b-warn") : "same"];
    }), "tbl-pairs"));
}

/** A note per pair whose runs have different episode sets: the pair is compared on the episodes both have, and the note says how many. */
function setNotes(data) {
  return data.comparisons.filter((c) => c.pair.different_sets).map((c) => note(
    `${runShort(data.baseline.run)} and ${runShort(c.run)} do not have the same episodes (${c.pair.only_in_baseline} only in ${runShort(data.baseline.run)}, ${c.pair.only_in_run} only in ${runShort(c.run)}): `
    + `this pair is compared on the ${fmtNum(c.pair.n_common)} episodes both scored, not on all of either run.`, "warn"));
}

/** One matrix block (a facet picker and the matrix); `facets` are those the pair has. */
function matrixBlock(title, facets, comparison, baseline, ctx) {
  const holder = h("div", { class: "matrix-block" });
  const available = facets.filter((f) => comparison.flips[f]);
  if (!available.length) return null;
  const onCell = (facet) => (value, direction) => {
    const row = comparison.flips[facet].find((f) => f.value === value);
    openDrilldown({ title: `${runName(comparison.run)} vs ${runName(baseline)}: ${direction}, ${facet.replace(/_/g, " ")} = ${value}`, subtitle: SUITE_LABEL[ctx.suite], route: "drilldown/pair", pair: true,
      params: { baseline, run: comparison.run, suite: ctx.suite, direction, facet, value }, expected: row[direction] });
  };
  const draw = (facet) => clear(holder).append(h("h4", {}, title), h("div", { class: "controls" }, picker("Split by", available, facet, draw, { id: `facet-${title}` })),
    flipMatrix(comparison, facet, baseline, onCell(facet)).el);
  draw(available[0]);
  return holder;
}

/** Paired vs baseline for one suite: baseline picker, bars, McNemar p, matrices by category and by error type. */
async function pairedPanel(ctx) {
  if (ctx.allRuns.length < 2) return [note("Paired mode compares runs with a baseline: select at least two runs of this suite.", "info")];
  const baseline = ctx.allRuns.includes(ctx.state.baseline[ctx.suite]) ? ctx.state.baseline[ctx.suite] : ctx.allRuns[0];
  ctx.state.baseline[ctx.suite] = baseline;
  const others = ctx.allRuns.filter((r) => r !== baseline);
  const data = await get(`/metrics/compare/paired${queryString({ baseline, runs: others, suite: ctx.suite, include_flagged: ctx.flagged, episodes: false })}`);
  const picked = ctx.state.compared[ctx.suite];
  const comparison = data.comparisons.find((c) => c.run === picked) || data.comparisons[0];
  const baselinePicker = picker("Baseline", ctx.allRuns, baseline, (v) => { ctx.state.baseline[ctx.suite] = v; ctx.hooks.onState(); ctx.redraw(); }, { id: `baseline-${ctx.suite}`, show: runShort });
  const out = [h("div", { class: "controls" }, baselinePicker, h("span", { class: "dim" }, "Gained = failed in the baseline, passed in the run; lost = the reverse; on the episodes both scored.")),
    excludedNote(data.excluded, ctx.include), flagStrip([{ run: data.baseline.run, flags: data.baseline.flags }, ...data.comparisons]), ...setNotes(data)];
  if (!data.comparisons.length) return [...out, note("No run left to compare with the baseline.", "warn")];
  const onBar = (c, direction) => openDrilldown({ title: `${runName(c.run)} vs ${runName(baseline)}: episodes ${direction}`, subtitle: SUITE_LABEL[ctx.suite], route: "drilldown/pair", pair: true,
    params: { baseline, run: c.run, suite: ctx.suite, direction }, expected: c.pair[direction] });
  out.push(flipBars(data.comparisons.map((c) => ({ ...c, run: c.run })), baseline, onBar).el, h("p", { class: "hint" }, data.note),
    details(`Numbers behind the bars (${data.comparisons.length} pairs)`, () => pairTable(data)));
  const runPicker = data.comparisons.length > 1 ? picker("Matrix for run", data.comparisons.map((c) => c.run), comparison.run, (v) => { ctx.state.compared[ctx.suite] = v; ctx.hooks.onState(); ctx.redraw(); }, { id: `compared-${ctx.suite}`, show: runShort }) : null;
  out.push(h("div", { class: "matrices" }, h("h3", {}, `Flips of ${runName(comparison.run)} against ${runName(baseline)}`), runPicker,
    matrixBlock("By category", CATEGORY_FACETS, comparison, baseline, ctx), matrixBlock("By error type", ERROR_FACETS, comparison, baseline, ctx)));
  return out;
}

// -- grouped by dimension ---------------------------------------------------------------------------------------

/** The pooled effect as a statement, its pairs, and the runs that could not be paired. */
function pooledBlock(data) {
  if (!data.pooled_effect) {
    return [note(`No pooled effect: ${data.refusal ? data.refusal.reason : "the data do not allow one"}${data.refusal ? ` (${data.refusal.code})` : ""}. The dots below are still the runs' own pass rates.`, "warn")];
  }
  const e = data.pooled_effect;
  return [h("div", { class: "pooled", "data-pooled": e.n_pairs }, h("b", {}, `Pooled effect of ${e.dimension}: `),
    `mean change ${fmtDelta(e.mean_delta)} over ${e.n_pairs} pairs of runs that differ in ${e.dimension} alone (control = ${e.baseline_value}); `,
    `${fmtNum(e.sums.n_common)} episode-pairs, gained ${fmtNum(e.sums.gained)}, lost ${fmtNum(e.sums.lost)}.`),
  note(`${e.reading}. Pooled p: ${e.pooled_p_note}.`, "info"),
  details(`The ${e.n_pairs} pairs behind the pooled effect`, () => h("div", { class: "scroll-x" }, table(["control", "arm", "arm value", "n common", "gained", "lost", "control rate", "arm rate", "change", "McNemar p"],
    e.pairs.map((p) => [runHead(p.control), runHead(p.arm), p.arm_value, fmtNum(p.n_common), p.gained, p.lost, fmtPct(p.control_rate), fmtPct(p.arm_rate), h("b", {}, fmtDelta(p.delta)), fmtP(p.mcnemar_text)]), "tbl-pairs")))];
}

/** Grouped by one dimension for one suite. */
async function groupedPanel(ctx) {
  const dimension = ctx.state.dimension[ctx.suite] || "decoding";
  const baseValue = ctx.state.baseValue[ctx.suite] || null;
  let data;
  try {
    data = await get(`/metrics/compare/grouped${queryString({ dimension, suite: ctx.suite, runs: ctx.runs, baseline_value: baseValue, include_flagged: ctx.flagged })}`);
  } catch (error) {
    return [picker("Dimension", GROUPED_DIMENSIONS, dimension, (v) => { ctx.state.dimension[ctx.suite] = v; ctx.state.baseValue[ctx.suite] = ""; ctx.hooks.onState(); ctx.redraw(); }), note(error.message, "bad")];
  }
  const controls = h("div", { class: "controls" },
    picker("Dimension", GROUPED_DIMENSIONS, dimension, (v) => { ctx.state.dimension[ctx.suite] = v; ctx.state.baseValue[ctx.suite] = ""; ctx.hooks.onState(); ctx.redraw(); }, { id: `dimension-${ctx.suite}` }),
    picker("Control value", data.levels, data.baseline_value, (v) => { ctx.state.baseValue[ctx.suite] = v; ctx.hooks.onState(); ctx.redraw(); }, { id: `control-${ctx.suite}` }),
    h("span", { class: "dim" }, `one dot per run, grouped by ${dimension}`));
  // Dots are ordered by level so each level is one band; flagged runs are hollow.
  const order = [...data.levels].sort((a, b) => (a === data.baseline_value ? -1 : b === data.baseline_value ? 1 : 0));
  const dots = order.flatMap((level) => data.dots.filter((d) => d.value === level)).map((d) => ({ run: d.run, flags: d.flags, value: d.pass_rate, lo: d.ci_low, hi: d.ci_high, n: d.scored,
    group: `${dimension} = ${d.value}${d.value === data.baseline_value ? " (control)" : ""}` }));
  return [controls, excludedNote(data.excluded, ctx.include), flagStrip(data.dots), ...pooledBlock(data),
    dots.length ? headlineDots(ctx, dots, data.floor, `Pass rate by ${dimension}`) : note("No run left to show.", "warn"),
    data.unpooled_runs.length ? details(`Runs not in the pooled effect (${data.unpooled_runs.length})`, () => table(["run", "value", "why"], data.unpooled_runs.map((u) => [runHead(u.run), u.value, u.reason]))) : null];
}

// -- the page -----------------------------------------------------------------------------------------------------

/**
 * Render the comparison into `root`. `state` (changed in place): `{runs, mode, flagged, baseline: {suite: run},
 * compared: {suite: run}, dimension: {suite: name}, baseValue: {suite: value}}`. `catalog` splits the runs by
 * suite. `hooks`: `onState()` (the router writes the hash), `openRun(suite, label)`, `toCatalog()`.
 */
export function renderCompare(root, catalog, state, hooks) {
  const bySuite = groupBySuite(state.runs, catalog.items);
  const mode = MODES.find((m) => m.id === state.mode) || MODES[0];
  const redraw = () => renderCompare(root, catalog, state, hooks);
  const chips = state.runs.map((label) => {
    const item = catalog.items.find((i) => i.label === label);
    return h("span", { class: "badge b-info", title: item ? `${item.name} [${label}]. ${item.description}` : "" }, item ? `${SUITE_LABEL[item.suite]}: ${item.short_name}` : label, item && item.flags.length ? " (flagged)" : "");
  });
  const modeTabs = h("div", { class: "mini-tabs mode-tabs", role: "tablist", "aria-label": "comparison mode" }, MODES.map((m) => h("button", { class: `mini-tab mode-tab${m.id === mode.id ? " active" : ""}`,
    role: "tab", "aria-selected": String(m.id === mode.id), "data-mode": m.id, title: m.hint, onclick: () => { state.mode = m.id; hooks.onState(); redraw(); } }, m.label)));
  const flaggedBox = h("input", { type: "checkbox", id: "chk-flagged", checked: state.flagged ? true : null, onchange: (e) => { state.flagged = e.target.checked; hooks.onState(); redraw(); } });
  const panels = Object.entries(bySuite).map(([suite, labels]) => {
    const ctx = { suite, runs: labels, allRuns: labels, flagged: state.flagged, state, hooks, redraw,
      include: () => { state.flagged = true; hooks.onState(); redraw(); }, openRun: (label) => hooks.openRun(suite, label) };
    const body = lazy(async () => {
      const mine = { side: sidePanel, paired: pairedPanel, grouped: groupedPanel }[mode.id];
      return [...(await mine(ctx)), analysesBlock(ctx)];
    });
    return h("section", { class: "suite-panel", "data-suite": suite }, h("h2", {}, SUITE_LABEL[suite], h("span", { class: "dim" }, `  ${labels.length} run${labels.length === 1 ? "" : "s"}`)), body);
  });
  fill(root, h("div", { class: "toolbar-row" }, h("h2", {}, "Compare runs"), h("div", { class: "chips" }, chips), h("span", { class: "spacer" }),
    h("button", { class: "btn btn-small", onclick: hooks.toCatalog }, "Change the selection")),
    modeTabs, h("div", { class: "controls" }, h("span", { class: "hint" }, mode.hint),
      h("label", { class: "flagged-toggle" }, flaggedBox, " Include flagged runs (partial, or another episode set than the rest of their suite)")),
    Object.keys(bySuite).length > 1 ? note("The selection has runs of both suites: each suite has its own panel below and the two are never averaged or drawn together.", "info") : null,
    panels.length ? panels : note("No run selected. Choose runs in the catalog first.", "warn"));
}
