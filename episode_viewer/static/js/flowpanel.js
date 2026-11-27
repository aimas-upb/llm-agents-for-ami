/**
 * flowpanel.js: the plan graph and the pipeline strip as the page uses them. Both draw the
 * backend's `plan` / `pipeline` graph (backend_api.md, sections 6.2 and 6.3) with the same
 * component as the home context graph (graph.js); this file only owns what is not drawing:
 * the fetch, which plan belongs to which planning card, and the jump from a strip node to its
 * step card.
 *
 *   renderPipelineStrip(view)        top of the Steps tab: segmentation -> context -> structuring
 *                                    -> planning -> execution -> reply, one lane per intent,
 *                                    coloured by outcome, time on each node, a click jumps to
 *                                    the matching step card
 *   renderPlanGraph(view, step, cb)  the planning card's plan as goals -> guards -> actions
 *                                    (the card keeps the plan tree's JSON one tab away)
 */

import { episodePath, get } from "./api.js";
import { clear, h, note } from "./dom.js";
import { createGraph, fmtSeconds } from "./graph.js";

const inflight = new Map();

/** The plan and pipeline graphs of an episode: one request shared by every panel that asks
 *  (the strip and each planning card), kept for the session by api.js. */
function flowGraphs(view) {
  const path = `${episodePath(view.suite, view.run, view.episode)}/graph?parts=plan,pipeline`;
  if (!inflight.has(path)) {
    const request = get(path);
    inflight.set(path, request);
    request.catch(() => inflight.delete(path));
  }
  return inflight.get(path);
}

const norm = (text) => String(text || "").split(/\s+/).filter(Boolean).join(" ");

/** Scroll to the step card `stepId` and flash it, so the eye finds it after a long scroll. */
export function jumpToStep(stepId) {
  const card = document.getElementById(stepId);
  if (!card) return false;
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  card.classList.remove("step-flash");
  void card.offsetWidth;                      // restart the animation on a second click
  card.classList.add("step-flash");
  setTimeout(() => card.classList.remove("step-flash"), 2000);
  return true;
}

// -- the pipeline strip -----------------------------------------------------------------------

/**
 * The pipeline strip of an episode, for the top of the Steps tab. Returns a section that fills
 * in when the graph arrives; an episode that opens raw gets a short note instead.
 */
export function renderPipelineStrip(view) {
  const body = h("div", {}, h("span", { class: "dim" }, "Loading the pipeline..."));
  const root = h("section", { class: "flow-strip" },
    h("div", { class: "flow-strip-head" }, h("strong", {}, "Pipeline:"),
      h("span", { class: "dim" }, " segmentation, context, structuring, planning, execution, reply: one lane per intent. Click a node to jump to its step card.")),
    body);
  flowGraphs(view).then((data) => {
    const graph = data.pipeline;
    if (!graph || !graph.available) {
      clear(body).append(note(`No pipeline strip for this episode: ${graph ? graph.reason : "the backend sent none"}.`, "warn"));
      return;
    }
    const wall = fmtSeconds(graph.wall_seconds);
    const built = createGraph(graph, { side: false, aspect: true, height: 560, filename: `${view.episode}-pipeline`,
      title: `Pipeline: ${graph.branches} intent${graph.branches === 1 ? "" : "s"}, from segmentation to the reply`,
      subtitle: `${view.suite} / ${view.run} / ${view.episode}${wall ? `; wall time ${wall}` : ""}`,
      onNodeClick: (node) => { if (node.state && node.state.step_id) jumpToStep(node.state.step_id); } });
    clear(body).append(built.el);
  }).catch((error) => clear(body).append(note(`The pipeline strip could not be loaded: ${error.message}`, "bad")));
  return root;
}

// -- the plan graph ---------------------------------------------------------------------------

/** The text of the intent a planning step is about (the plan's own, else the step's). */
function planText(step) {
  const plan = (step.data || {}).plan || {};
  return norm((plan.intent || {}).text_intent || step.intent_text);
}

/** Does a plan graph intent node (its label is the intent text cut to 80 characters) match `text`? */
function labelMatches(label, text) {
  return label.endsWith("...") ? text.startsWith(label.slice(0, -3)) : text === label;
}

/** The intent node of the plan a planning step shows: the n-th planning step of an intent text
 *  takes the n-th plan of that text (the rule the backend uses for the pipeline branches). */
function planRootFor(view, step, graph) {
  const text = planText(step);
  const same = view.steps.filter((s) => s.kind === "planning" && planText(s) === text);
  const roots = graph.nodes.filter((n) => n.kind === "intent" && labelMatches(n.label, text));
  return roots[Math.max(0, same.indexOf(step))] || null;
}

/** The part of a plan graph that belongs to one plan: its nodes and the edges between them. */
function onePlan(graph, root) {
  const nodes = graph.nodes.filter((n) => n.cluster === root.id);
  const ids = new Set(nodes.map((n) => n.id));
  return { ...graph, nodes, edges: graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) };
}

/**
 * The plan graph of a planning step's plan. Returns an element that fills in when the graph
 * arrives; when there is nothing to draw, it says why and calls `onUnavailable` (the card then
 * shows the plan tree's JSON instead).
 */
export function renderPlanGraph(view, step, onUnavailable = () => {}) {
  const body = h("div", {}, h("span", { class: "dim" }, "Loading the plan graph..."));
  const fail = (text, kind) => {
    clear(body).append(note(text, kind));
    onUnavailable();
  };
  flowGraphs(view).then((data) => {
    const graph = data.plan;
    if (!graph || !graph.available) return fail(`No plan graph for this episode: ${graph ? graph.reason : "the backend sent none"}.`, "warn");
    const root = planRootFor(view, step, graph);
    if (!root) return fail("This step's plan could not be matched to a plan of the graph.", "warn");
    const built = createGraph(onePlan(graph, root), { aspect: true, height: 560, filename: `${view.episode}-plan-${root.id}`,
      title: `Plan graph: ${root.label}`, subtitle: `${view.suite} / ${view.run} / ${view.episode}` });
    clear(body).append(built.el);
    return undefined;
  }).catch((error) => fail(`The plan graph could not be loaded: ${error.message}`, "bad"));
  return h("div", { class: "plan-graph" }, body);
}
