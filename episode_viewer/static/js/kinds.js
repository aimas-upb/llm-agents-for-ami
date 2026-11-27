/**
 * kinds.js: the one colour code for the kinds of step, shared by every panel that draws a step
 * (the step cards and their outline, the timing waterfall and its export), with its legend.
 *
 * A step kind keeps the same hue wherever it appears: structuring is orange on its card, in the
 * outline chip and as a bar of the waterfall. The hues are the ones the graph component uses for
 * its node kinds (graphexport.js KIND_COLORS), so the page reads as one system. Colour is never
 * the only carrier: the legend, the cards and the waterfall rows all name the kind in words.
 *
 * Importing this module also writes the CSS variables the cards use (`--kc` stroke, `--kf` fill
 * on every `.kind-<key>` element), so the palette is defined here and nowhere else.
 */

import { h } from "./dom.js";

/** The kinds, in pipeline order: key (a StepView `kind`), legend label, fill, stroke. */
export const STEP_KINDS = [
  { key: "segmentation", label: "segmentation", fill: "#e0e7ff", stroke: "#4338ca" },
  { key: "goal_context", label: "home context", fill: "#cffafe", stroke: "#0e7490" },
  { key: "structuring", label: "structuring", fill: "#ffedd5", stroke: "#c2410c" },
  { key: "planning", label: "planning", fill: "#f3e8ff", stroke: "#7e22ce" },
  { key: "execution", label: "execution", fill: "#dcfce7", stroke: "#15803d" },
  { key: "finish", label: "reply", fill: "#fce7f3", stroke: "#be185d" },
];

/** Not a step kind: the LLM call under a step, and what no kind claims (discovery, lookups). */
export const ELEMENT_KINDS = {
  llm: { key: "llm", label: "LLM call", fill: "#475569", stroke: "#1e293b" },
  other: { key: "other", label: "other", fill: "#f1f5f9", stroke: "#64748b" },
};

const BY_KEY = new Map(STEP_KINDS.map((k) => [k.key, k]));

/** The colours of a step kind (`other` for a kind with none, e.g. "env_query", "unknown"). */
export function kindColors(key) {
  return BY_KEY.get(key) || ELEMENT_KINDS.other;
}

/** The step kind a meter step name belongs to (`structuring.intent` is structuring, the guards
 *  and the profile lookup are part of planning, `response` is the reply). */
export function kindOfMeterStep(name) {
  const head = String(name).split(".")[0];
  if (head === "guarding" || head === "profiling") return "planning";
  if (head === "response") return "finish";
  if (head === "discovery" || head === "other") return "other";
  return BY_KEY.has(head) ? head : "other";
}

/** Write the per-kind CSS variables once (a `.kind-<key>` element gets `--kc` and `--kf`). */
function injectStyle() {
  if (document.getElementById("kind-palette")) return;
  const style = document.createElement("style");
  style.id = "kind-palette";
  const rules = [...STEP_KINDS, ELEMENT_KINDS.other].map((k) => `.kind-${k.key}{--kc:${k.stroke};--kf:${k.fill};}`);
  // the step kinds no colour claims (a home lookup, an unrecognised action) read as "other"
  rules.push(`.kind-env_query,.kind-unknown{--kc:${ELEMENT_KINDS.other.stroke};--kf:${ELEMENT_KINDS.other.fill};}`);
  style.textContent = rules.join("\n");
  document.head.append(style);
}
injectStyle();

/**
 * The legend as a row of swatches: one per step kind (or the `keys` given), in pipeline order.
 * `extra` adds entries after them ({label, fill, stroke}), e.g. the waterfall's LLM-call mark.
 */
export function kindLegend(keys = null, extra = []) {
  const kinds = keys ? STEP_KINDS.filter((k) => keys.includes(k.key)) : STEP_KINDS;
  return h("div", { class: "kind-legend", "aria-label": "colour of each kind of step" },
    h("span", { class: "dim" }, "Colour of a step card: "),
    [...kinds, ...extra].map((k) => h("span", { class: "kind-key", title: k.key },
      h("span", { class: "kind-swatch", style: `background:${k.fill};border-color:${k.stroke}` }), k.label)));
}
