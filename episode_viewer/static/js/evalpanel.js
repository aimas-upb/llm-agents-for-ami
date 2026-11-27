/**
 * evalpanel.js: the Evaluation, Timing and Raw tabs of an episode.
 *
 *   Evaluation  the score, outcome and error type, gold against predicted, and the per-goal
 *               checks (HomeBench: gold and predicted action tokens; SimuHome: required
 *               actions and goals), whatever the suite's `.eval.json` holds
 *   Timing      a waterfall of the steps and LLM calls on one time axis (nested steps under
 *               their parent, SVG/PNG export), then the tables, from the record's `meter` (not
 *               part of the step views, so read from `/raw?part=record`)
 *   Raw         any stored file as JSON: the fallback for a run or an episode the step
 *               views cannot draw
 */

import { episodePath, get } from "./api.js";
import { badge, clear, details, fmtInt, fmtSec, h, heading, jsonTree, note, table, valueNode } from "./dom.js";
import { buildWaterfall } from "./waterfall.js";
import { renderWaterfall } from "./waterfallview.js";

const CLASS_BADGE = { ok: "b-ok", wrong_value: "b-bad", wrong_timing: "b-warn", missing: "b-bad" };

// -- evaluation -----------------------------------------------------------------------------------------

/** A list of strings as a column of code lines (gold or predicted action tokens). */
function tokenList(tokens) {
  if (!tokens || !tokens.length) return h("span", { class: "dim" }, "(none)");
  return h("ul", { class: "tokens" }, tokens.map((t) => h("li", {}, h("code", {}, t))));
}

/** HomeBench: the gold action tokens against the predicted ones, and the counts behind them. */
function homebenchBlock(hb) {
  const rows = [["exact match", hb.em ? badge("yes", "b-ok") : badge("no", "b-bad")],
    ["true positives / predicted / gold", `${hb.tp} / ${hb.pred} / ${hb.gold}`],
    ["refused", String(hb.refused)], ["clarified", String(hb.clarified)],
    ["unresolved", String(hb.unresolved)]];
  return h("div", {},
    heading("Gold vs predicted"),
    h("div", { class: "two-col" },
      h("div", {}, h("h4", {}, "Gold"), tokenList(hb.gold_tokens)),
      h("div", {}, h("h4", {}, "Predicted"), tokenList(hb.predicted_tokens))),
    hb.unmapped && hb.unmapped.length ? h("div", {}, h("b", {}, "Unmapped: "), tokenList(hb.unmapped)) : null,
    table(["measure", "value"], rows, "tbl-kv"));
}

/** SimuHome: the actions the episode had to call, and the goals it had to reach. */
function simuhomeBlock(raw) {
  return h("div", {},
    raw.required_actions ? h("div", {}, heading("Required actions"),
      table(["tool", "parameters", "invoked"], raw.required_actions.map((a) => [
        h("b", {}, a.tool), valueNode(a.params), a.invoked ? badge("yes", "b-ok") : badge("no", "b-bad")]), "tbl-kv")) : null,
    raw.goals ? h("div", {}, heading("Goals"),
      table(["goal", "room", "device", "reached", "read"], raw.goals.map((g) => [
        g.goal, g.room, g.device ?? "-", g.ok ? badge("yes", "b-ok") : badge("no", "b-bad"),
        g.read === undefined ? "-" : String(g.read)]), "tbl-kv")) : null);
}

/** The per-goal checks of the breakdown; its columns are whatever keys the checks carry. */
function checksTable(breakdown) {
  const checks = (breakdown && breakdown.checks) || [];
  if (!checks.length) return null;
  const keys = [...new Set(checks.flatMap((c) => Object.keys(c)))];
  return h("div", {}, heading("Checks per goal"),
    table(keys, checks.map((c) => keys.map((k) => k === "class"
      ? badge(String(c[k]), CLASS_BADGE[c[k]] || "b-mute") : valueNode(c[k])))));
}

/** The Evaluation tab. */
export function renderEvaluation(view) {
  const ev = view.evaluation;
  if (!ev) return note("This episode has no readable evaluation file (see load errors).", "warn");
  const root = h("div", { class: "eval" });
  // 1. The headline numbers.
  root.append(h("div", { class: "eval-top" },
    h("div", { class: `score ${ev.score === 1 ? "score-ok" : ev.score === 0 ? "score-bad" : ""}` },
      ev.score === null || ev.score === undefined ? "-" : String(ev.score), h("small", {}, "score")),
    h("div", {}, h("div", {}, h("b", {}, "outcome: "), ev.outcome || "-"),
      h("div", {}, h("b", {}, "error type: "), ev.error_type ? badge(ev.error_type, "b-bad") : badge("none", "b-ok")),
      h("div", {}, h("b", {}, "check: "), ev.check || "-"),
      ev.detail ? h("div", {}, h("b", {}, "detail: "), String(ev.detail)) : null)));
  // 2. Gold against predicted, by suite, then the per-goal checks and the counts.
  const raw = ev.raw || {};
  if (raw.homebench) root.append(homebenchBlock(raw.homebench));
  else if (view.header.meta && view.header.meta.gold) {
    root.append(heading("Gold"), h("pre", { class: "block" }, String(view.header.meta.gold)));
  }
  if (view.suite === "simuhome" || raw.required_actions) root.append(simuhomeBlock(raw));
  const checks = checksTable(ev.breakdown);
  if (checks) root.append(checks);
  if (ev.breakdown) {
    const b = ev.breakdown;
    root.append(h("div", { class: "chips" }, badge(`total ${b.total}`, "b-info"), badge(`ok ${b.ok}`, "b-ok"),
      badge(`wrong value ${b.wrong_value}`, b.wrong_value ? "b-bad" : "b-mute"),
      badge(`wrong timing ${b.wrong_timing}`, b.wrong_timing ? "b-warn" : "b-mute"),
      badge(`missing ${b.missing}`, b.missing ? "b-bad" : "b-mute"),
      badge(`success ${b.success}`, "b-info")));
  }
  root.append(details("Evaluation file (JSON)", () => jsonTree(raw, 1)));
  return root;
}

// -- timing --------------------------------------------------------------------------------------------

/** What distinguishes one meter step row from another of the same step name. */
function stepDetail(step) {
  const keys = ["kind", "text", "route", "mode", "goals"].filter((k) => step[k] !== undefined);
  return keys.map((k) => `${k}: ${step[k]}`).join(", ");
}

/** The LLM calls of a captured run as the waterfall takes them: with the measured start the
 *  trace holds, and the intent text of the card that owns a structuring call. An uncaptured
 *  run returns [] (its calls come from the meter, which has no start times). */
function capturedCalls(view) {
  const calls = [];
  for (const step of view.steps || []) {
    for (const call of step.llm_calls || []) calls.push({ call, owner: step.kind === "structuring" ? step.intent_text : null });
  }
  for (const call of view.unattached_calls || []) calls.push({ call, owner: null });
  return calls.filter(({ call }) => typeof call.started === "number").map(({ call, owner }) => ({
    step: call.step, seconds: call.seconds, started: call.started, model: call.model, ok: call.ok, label: call.label, owner,
    tokens_in: (call.usage || {}).tokens_in, tokens_out: (call.usage || {}).tokens_out }));
}

/** The Timing tab, from the record's meter: a waterfall on one time axis (steps, nested steps
 *  inside their parent, LLM calls under their step), then the tables behind it. */
export function renderTiming(view) {
  const root = h("div", { class: "timing" });
  root.append(h("span", { class: "dim" }, "Loading the meter..."));
  get(`${episodePath(view.suite, view.run, view.episode)}/raw?part=record`).then((response) => {
    clear(root);
    const meter = response.data && response.data.meter;
    if (!meter) { root.append(note("The record has no meter.", "warn")); return; }
    const steps = meter.steps || [];
    const calls = meter.calls || [];
    const sum = (key) => calls.reduce((total, c) => total + (c[key] || 0), 0);
    const captured = capturedCalls(view);
    const measured = captured.length > 0;
    const layout = buildWaterfall({ steps, calls: measured ? captured : calls, measured,
      discovery: view.header.discovery_seconds, wall: view.header.wall_seconds });
    // 1. Totals. A nested step is not added to anything: only the top-level steps sum up.
    root.append(h("div", { class: "chips" },
      badge(`wall ${fmtSec(view.header.wall_seconds)}`, "b-info"),
      badge(`discovery ${fmtSec(view.header.discovery_seconds)}`, "b-mute"),
      badge(`top-level steps ${fmtSec(layout.topSeconds)}`, "b-info", "the sum of the steps that are not nested in another one"),
      badge(`${calls.length} LLM calls`, "b-info"),
      badge(`${fmtSec(sum("seconds"))} in LLM calls`, "b-mute", "calls of concurrent intents overlap, so this can exceed the wall time"),
      badge(`${fmtInt(sum("tokens_in"))} tokens in`, "b-info"),
      badge(`${fmtInt(sum("tokens_out"))} tokens out`, "b-info")));
    // 2. The waterfall, and how its positions were obtained.
    root.append(heading("Timeline", "Steps on one time axis, nested steps under their parent (not added to a total), LLM calls as marks under their step."));
    root.append(note(measured
      ? "Start times are measured: the capture records when each LLM call started, and a step starts at its first call."
      : "This run has no capture, so the record holds durations but no start times. Top-level steps are placed one after another in the record's order; a nested step is dashed because its position is an assumption (it starts with its parent). Lengths are always the measured seconds.", measured ? "info" : "warn"));
    const figure = renderWaterfall(layout, { title: `Timing: ${view.episode}`, filename: `${view.episode}-timing`,
      subtitle: `${view.suite} / ${view.run} / ${view.episode}; wall ${fmtSec(view.header.wall_seconds)}; ${measured ? "measured start times (capture)" : "positions reconstructed from the order of the steps"}` });
    root.append(figure.el);
    if (layout.cachedSteps) {
      root.append(note(`${layout.cachedSteps} step${layout.cachedSteps === 1 ? " was" : "s were"} replayed from the bench's step cache: it took no time in this run and is left out of the picture.`, "info"));
    }
    if (layout.loose.length) {
      root.append(note(`${layout.loose.length} LLM call${layout.loose.length === 1 ? "" : "s"} could not be matched to a step row and ${layout.loose.length === 1 ? "is" : "are"} left out of the picture (see the table).`, "warn"));
    }
    // 3. The tables behind the picture.
    const max = Math.max(0, ...steps.map((s) => s.seconds || 0));
    root.append(details("Seconds per step (table)", () => table(["step", "detail", "seconds", ""],
      steps.map((s) => [h("b", {}, s.step), stepDetail(s), fmtSec(s.seconds), bar(s.seconds, max)]), "tbl-timing")));
    root.append(heading("LLM calls (meter)"), calls.length
      ? table(["step", "model", "ok", "seconds", "tokens in", "tokens out"], calls.map((c) => [
        c.step, c.model, c.ok ? badge("ok", "b-ok") : badge("failed", "b-bad"), fmtSec(c.seconds), fmtInt(c.tokens_in), fmtInt(c.tokens_out)]), "tbl-timing")
      : note("No LLM calls were metered.", "info"));
    if (meter.summary) root.append(details("Meter summary per step (JSON)", () => jsonTree(meter.summary, 2)));
  }).catch((error) => { clear(root); root.append(note(`The meter could not be loaded: ${error.message}`, "bad")); });
  return root;
}

/** A bar as wide as `value` is of `max`. */
function bar(value, max) {
  const width = max > 0 ? Math.max(1, Math.round((100 * (value || 0)) / max)) : 0;
  return h("span", { class: "bar" }, h("span", { class: "bar-fill", style: `width:${width}%` }));
}

// -- raw -----------------------------------------------------------------------------------------------

/** The Raw tab: every stored file of the episode as JSON, loaded on demand. A fallback
 *  episode already carries its record and evaluation in the view. */
export function renderRaw(view) {
  const root = h("div", { class: "raw" });
  if (view.mode === "fallback") {
    root.append(note(`Raw view: ${view.fallback_reason}.`, "warn"));
    const raw = view.raw || {};
    root.append(heading("Record"), raw.record ? jsonTree(raw.record, 1) : note("no readable record", "warn"),
      heading("Evaluation"), raw.evaluation ? jsonTree(raw.evaluation, 1) : note("no readable evaluation", "warn"));
  }
  const parts = ["record", "evaluation", "run", ...(view.trace && view.trace.present ? ["trace"] : [])];
  const out = h("div", {});
  const select = h("select", {}, parts.map((p) => h("option", { value: p }, p)));
  const load = () => {
    clear(out).append(h("span", { class: "dim" }, "Loading..."));
    get(`${episodePath(view.suite, view.run, view.episode)}/raw?part=${select.value}`).then((r) => {
      clear(out);
      if (r.error) out.append(note(`${r.file} does not parse: ${r.error}`, "bad"));
      out.append(h("p", { class: "hint" }, r.file), jsonTree(r.data, 1));
    }).catch((error) => clear(out).append(note(error.message, "warn")));
  };
  root.append(h("div", { class: "controls" }, h("label", { class: "inline" }, "Stored file: ", select),
    h("button", { class: "btn btn-small", onclick: load }, "Show")), out);
  if (view.load_errors && view.load_errors.length) {
    root.append(heading("Load errors"), h("ul", {}, view.load_errors.map((e) => h("li", {}, e))));
  }
  return root;
}
