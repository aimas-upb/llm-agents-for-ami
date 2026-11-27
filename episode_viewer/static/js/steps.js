/**
 * steps.js: the step timeline of one episode.
 *
 * Each StepView (backend_api.md, section 4.1) becomes one card in display order, with the
 * step's input and output as stored and, by kind, what the step produced:
 *
 *   segmentation   the intents the request was split into
 *   structuring    the structuring panel (structuring.js) per method
 *   planning       the plan: route, source, outcome, explanation, and the plan as a graph
 *                  (goals -> guards -> actions; the tree's JSON is one tab away)
 *   execution      the action: name, url, parameters, status code
 *   goal_context   the Home context step: its output, and a Graph fold with the home as a
 *                  node-and-edge graph and the part sent for this intent highlighted
 *   finish         the reply to the user
 *
 * Each card, its outline chip and the timing waterfall share one colour per kind of step
 * (kinds.js), with a legend above the outline.
 *
 * and, for a captured run, the step's LLM calls with their prompts and replies
 * (prompts.js). Anything the card does not know how to draw stays reachable through the
 * raw JSON of the record's own entry, folded at the bottom of the card.
 */

import { badge, details, fmtSec, h, jsonTree, note, table, valueNode } from "./dom.js";
import { renderPlanGraph, renderPipelineStrip } from "./flowpanel.js";
import { renderContextGraph } from "./graphpanel.js";
import { renderCalls } from "./prompts.js";
import { ELEMENT_KINDS, kindLegend, STEP_KINDS } from "./kinds.js";
import { renderStructuring } from "./structuring.js";

// -- kind-specific parts ----------------------------------------------------------------------

/** The intents a segmentation step produced: text, type, qualifiers and the model's reason. */
function intentsTable(intents) {
  if (!intents || !intents.length) return note("No intents.", "warn");
  return table(["intent", "type", "qualifiers", "reason"], intents.map((i) => [
    i.text,
    badge(i.type || "?", "b-info"),
    h("span", { class: "chips" }, (i.qualifiers || []).map((q) => badge(q, "b-mute"))),
    h("span", { class: "dim" }, i.reason || ""),
  ]));
}

/** The plan as a graph (goals -> guards -> actions, the default view) with the plan tree's JSON
 *  one tab away; when the graph cannot be drawn the JSON tab opens instead. */
function planViews(view, step, plan) {
  const graphPane = renderPlanGraph(view, step, () => show("json"));
  const panes = { graph: graphPane };
  if (plan.tree) panes.json = h("div", { hidden: true }, jsonTree(plan.tree, 2));
  const tabs = h("div", { class: "mini-tabs" });
  const show = (name) => {
    if (!panes[name]) return;
    for (const [key, pane] of Object.entries(panes)) pane.hidden = key !== name;
    for (const tab of tabs.querySelectorAll(".mini-tab")) tab.classList.toggle("active", tab.dataset.tab === name);
  };
  const labels = { graph: "Plan graph", json: "Plan tree (JSON)" };
  // A plan with no tree (impossible, an error) has only the graph: no tabs to choose between.
  if (Object.keys(panes).length > 1) {
    for (const key of Object.keys(panes)) {
      tabs.append(h("button", { class: `mini-tab${key === "graph" ? " active" : ""}`, "data-tab": key, onclick: () => show(key) }, labels[key]));
    }
  }
  return h("div", { class: "plan-views" }, tabs.children.length ? tabs : null, ...Object.values(panes));
}

/** The plan of a planning step. `plan` can be null when the record has none for the step. */
function planBlock(view, step) {
  const plan = (step.data || {}).plan;
  if (!plan) return note("The record holds no plan for this step.", "warn");
  const root = h("div", { class: "plan" });
  root.append(h("div", { class: "chips" },
    plan.route ? badge(`route: ${plan.route}`, "b-info") : null,
    plan.source ? badge(`source: ${plan.source}`, "b-mute") : null,
    plan.outcome ? badge(`outcome: ${plan.outcome}`, plan.outcome === "plan" ? "b-ok" : "b-warn") : null,
    plan.impossible ? badge("impossible", "b-bad") : null,
    ...(plan.devices || []).map((d) => badge(d, "b-mute", "device the plan touches"))));
  if (plan.explanation) root.append(h("p", { class: "quote" }, plan.explanation));
  root.append(planViews(view, step, plan));
  return root;
}

/** The executed action: name, url, parameters, status code and whether it succeeded. */
function actionBlock(action) {
  if (!action) return note("The record holds no executed action for this step.", "warn");
  return table(["action", "url", "parameters", "status", "result"], [[
    h("b", {}, action.name || ""),
    h("code", { class: "url" }, action.url || ""),
    valueNode(action.parameters),
    action.status_code === undefined ? "-" : String(action.status_code),
    action.success ? badge("success", "b-ok") : badge("failed", "b-bad"),
  ]]);
}

/** What a step of this kind produced, or null when the card has nothing extra to draw. */
function kindBlock(view, step) {
  switch (step.kind) {
    case "segmentation": return intentsTable((step.data || {}).intents);
    case "planning": return planBlock(view, step);
    case "execution": return actionBlock((step.data || {}).action);
    case "finish": return step.data && step.data.response
      ? h("p", { class: "quote reply-text" }, step.data.response) : null;
    default: return null;
  }
}

// -- input and output ---------------------------------------------------------------------------------

/** One side of a step's input/output: a string as text, anything else as a JSON tree. */
function ioValue(value) {
  if (value === null || value === undefined || value === "") return h("span", { class: "dim" }, "(empty)");
  if (typeof value === "string") return h("pre", { class: "block" }, value);
  return jsonTree(value, 1);
}

/** Is the stored output string only another spelling of the parsed tree? The backend parses it
 *  with a JSON parser, so a string the browser's parser reads too holds nothing the tree
 *  lacks; one it cannot read (NaN, say) is kept, because there the text is the evidence. */
function isPlainJson(text) {
  try { JSON.parse(text); return true; } catch (_) { return false; }
}

/** Input and output side by side. The output is shown parsed when the backend parsed it
 *  (`output_json`); the stored string stays one fold away only when it holds more than the tree. */
function ioBlock(step) {
  const parsed = step.output_json !== null && step.output_json !== undefined;
  const output = parsed
    ? h("div", {}, jsonTree(step.output_json, 1),
      typeof step.output === "string" && isPlainJson(step.output) ? null
        : details("stored string", () => h("pre", { class: "block" }, String(step.output))))
    : ioValue(step.output);
  return h("div", { class: "io" },
    h("div", {}, h("h4", {}, "Input"), ioValue(step.input)),
    h("div", {}, h("h4", {}, "Output"), output));
}

// -- the card ------------------------------------------------------------------------------------------

/** One step card: header line, summary, input/output, the kind's own block, the structuring
 *  panel, the captured calls, warnings and the raw entry. */
function stepCard(view, step) {
  const card = h("article", { class: `step kind-${step.kind}`, id: step.id });
  // 1. The header line: position, kind, title, time.
  card.append(h("header", { class: "step-head" },
    h("span", { class: "step-no" }, String(step.index + 1)),
    badge(step.kind, "b-kind"),
    h("strong", { class: "step-title" }, step.title),
    step.seconds === null ? null : h("span", { class: "dim" }, fmtSec(step.seconds))));
  if (step.summary) card.append(h("p", { class: "summary" }, step.summary));
  if (step.thought) card.append(h("p", { class: "thought" }, step.thought));
  // 2. What the step produced, drawn by kind; then its input and output as stored.
  const produced = kindBlock(view, step);
  if (produced) card.append(produced);
  if (step.structuring) card.append(renderStructuring(step.structuring));
  if (step.kind === "goal_context") {
    card.append(details("Graph: the home and the part sent for this intent",
      () => renderContextGraph(view, { stepId: step.id, intentText: step.intent_text }), { cls: "gv-fold" }));
  }
  card.append(ioBlock(step));
  // 3. The captured calls (prompts and replies), when the run has a trace.
  const calls = renderCalls(view, step.llm_calls, undefined, step);
  if (calls) card.append(calls);
  // 4. Problems joining the step to the record, and the record's own entry.
  for (const warning of step.warnings || []) card.append(note(warning, "warn"));
  card.append(details("Raw record entry (JSON)", () => jsonTree(step.raw, 1)));
  return card;
}

/** The legend of the step colours, for the kinds this episode has (a kind with no colour of its
 *  own, such as a home lookup, is "other"). */
function stepLegend(steps) {
  const present = new Set(steps.map((s) => s.kind));
  const known = STEP_KINDS.map((k) => k.key).filter((k) => present.has(k));
  const hasOther = [...present].some((k) => !STEP_KINDS.some((s) => s.key === k));
  return kindLegend(known, hasOther ? [ELEMENT_KINDS.other] : []);
}

/** A row of chips that jump to each step card: the timeline's outline. */
function stepIndex(steps) {
  return h("nav", { class: "step-index" }, steps.map((s) => h("a", { href: `#${s.id}`, class: `idx-chip kind-${s.kind}`,
    title: s.title, onclick: (event) => {
      event.preventDefault();
      document.getElementById(s.id).scrollIntoView({ behavior: "smooth", block: "start" });
    } }, `${s.index + 1} ${s.kind}`)));
}

// -- public --------------------------------------------------------------------------------------------

/** The Steps tab of an episode: the outline, then one card per step; calls the trace holds
 *  but no step could take come last. */
export function renderSteps(view) {
  const root = h("div", { class: "steps" });
  if (view.mode === "fallback") {
    root.append(note(`This episode opens as raw JSON: ${view.fallback_reason}. See the Raw tab.`, "warn"));
  }
  if (view.steps.length) root.append(renderPipelineStrip(view), stepLegend(view.steps), stepIndex(view.steps));
  root.append(h("div", { class: "timeline-steps" }, view.steps.map((s) => stepCard(view, s))));
  const loose = renderCalls(view, view.unattached_calls,
    `LLM calls that fit no step (${(view.unattached_calls || []).length})`);
  if (loose) root.append(loose);
  return root;
}
