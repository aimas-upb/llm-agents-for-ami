/**
 * graph.js: the ONE graph component of the viewer: a layered SVG node-and-edge diagram with
 * pan / zoom, a legend, a side panel with a node's facts, SVG and PNG export.
 *
 * It draws the backend's Graph envelope (backend_api.md, section 6), all three kinds:
 *   - `context`   the home context graph (layout: graphlayout.js, rooms as clusters)
 *   - `plan`      goals -> guards -> actions with the order between goals (flowlayout.js)
 *   - `pipeline`  the strip segmentation -> context -> structuring -> planning -> execution ->
 *                 reply, one lane per intent, coloured by outcome (flowlayout.js)
 * The plan and pipeline kinds ("flow" graphs) share everything but the sent-part logic: nodes
 * show an outcome glyph and (pipeline) a time, edges have arrowheads, the side panel lists
 * state instead of "sent to the model", and `opts.onNodeClick` lets the page jump somewhere
 * when a node is clicked (the pipeline strip jumps to the step card). No library and no build
 * step: the layouts are stable and layered, the drawing is plain SVG made here.
 *
 * What the reader sees of a context graph:
 *   - the whole home, rooms as boxes, nodes coloured by kind, edges labelled
 *   - the part sent to the model for the chosen intent(s) at full strength, the rest dimmed,
 *     and the view opens zoomed onto that part ("Whole graph" shows everything)
 *   - the elements the structured goal used ringed in red, tagged with the goal (G1, ...)
 *   - a click on a node opens its facts, where it was sent / used, and its edges in the side
 *     panel (nothing expands in place)
 *
 * `createGraph(graph, opts)` returns `{el, api}`; `api` is what the panel and the screenshot
 * scenarios drive (setIntent, select, fit, exportSvg, exportPng).
 */

import { badge, clear, h } from "./dom.js";
import { ARROW_COLOR, composeSvg, download, EDGE_STYLES, OUTCOMES, outcomeGlyph, serializeSvg, SVG_CSS, svgEl, svgToPng } from "./graphexport.js";
import { layoutFlow } from "./flowlayout.js";
import { layoutContext } from "./graphlayout.js";

const MIN_K = 0.08;
const MAX_K = 4;
const FIT_MAX_K = 1.3;
const FAR_K = 0.62;
const MID_K = 0.95;
const PILL_KINDS = new Set(["action", "variable"]);

const clip = (text, max) => (text.length > max ? `${text.slice(0, Math.max(1, max - 1))}…` : text);
/** A long identifier (`device.affordance`) cut in the middle, so both ends stay readable. */
const clipMid = (text, max) => (text.length > max
  ? `${text.slice(0, Math.ceil((max - 1) * 0.62))}…${text.slice(-Math.floor((max - 1) * 0.38))}` : text);
const FLOW_KINDS = new Set(["plan", "pipeline"]);
const STAGE_TITLES = { segmentation: "Segmentation", context: "Home context", structuring: "Structuring",
  planning: "Planning", reply: "Reply to the user" };
let graphCount = 0;           // makes the arrowhead id unique per graph on a page
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// -- drawing ----------------------------------------------------------------------------------

/** "29.5 s", "7.50 s", "0.25 s", "0.2 ms": a duration the way the cards write it. */
export function fmtSeconds(seconds) {
  if (typeof seconds !== "number") return null;
  if (seconds >= 10) return `${seconds.toFixed(1)} s`;
  if (seconds >= 0.01) return `${seconds.toFixed(2)} s`;
  return `${(seconds * 1000).toFixed(seconds >= 0.0001 ? 1 : 2)} ms`;
}

/** `text` broken at spaces into at most `max` lines of `chars` characters; what does not fit
 *  goes on the last line, which is cut with an ellipsis. */
function wrap(text, chars, max) {
  const lines = [];
  let line = "";
  for (const word of text.split(" ")) {
    const next = line ? `${line} ${word}` : word;
    if (next.length > chars && line && lines.length < max - 1) {
      lines.push(line);
      line = word;
    } else line = next;
  }
  lines.push(line);
  return lines.map((l, i) => (i === lines.length - 1 ? clip(l, chars) : l));
}

/** `device.affordance` as [device, affordance] (a name without a dot has no affordance). */
function splitAction(label) {
  const dot = label.indexOf(".");
  return dot < 0 ? [label, ""] : [label.slice(0, dot), label.slice(dot + 1)];
}

/** The two text lines of a flow node: [primary, secondary] (secondary may be ""). */
function flowLines(node, kind) {
  const s = node.state || {};
  const f = node.facts || {};
  if (kind === "pipeline") {
    if (node.kind === "branch") return [node.label, ""];
    const word = s.outcome && s.outcome !== "ok" ? ` · ${(OUTCOMES[s.outcome] || {}).label || s.outcome}` : "";
    const time = `${fmtSeconds(s.seconds) || "not timed"}${word}`;
    if (node.kind !== "execution") return [STAGE_TITLES[node.kind] || node.label, time];
    const [device, affordance] = splitAction(node.label);
    return [device, affordance ? `${affordance} · ${time}` : time];
  }
  if (node.kind === "intent") return [node.label, ""];
  if (node.kind === "goal") return [node.label, [f.affordance_name, f.target_value_text].filter(Boolean).join(" = ")];
  if (node.kind === "guard") {
    const test = [f.type, f.operator || f.comparison, f.expected_value ?? f.target_value_text]
      .filter((v) => v !== undefined && v !== null).join(" ");
    return [node.label, f.role || test];
  }
  const result = { ok: "executed, ok", fail: "executed, failed", planned: "planned, not executed" }[s.outcome] || "";
  const [device, affordance] = splitAction(node.label);
  return [device, [affordance, f.status_code ? `${result} (${f.status_code})` : result].filter(Boolean).join(" · ")];
}

/** One flow node (plan or pipeline) as an svg group: box, up to two lines of text, outcome glyph. */
function flowNodeElement(node, r, kind) {
  const outcome = node.state.outcome;
  const header = node.kind === "branch" || node.kind === "intent";
  const [first, second] = flowLines(node, kind);
  const g = svgEl("g", { class: `gv-node gv-flow ${kind === "pipeline" ? "gv-pl" : "gv-pn"} gv-k-${node.kind}${outcome ? ` gv-o-${outcome}` : ""}`,
    "data-id": node.id, transform: `translate(${r.x},${r.y})` });
  const timed = kind === "pipeline" && node.kind !== "branch"
    ? `time: ${fmtSeconds(node.state.seconds) || "not timed"}${node.state.seconds_source ? ` (${node.state.seconds_source})` : ""}` : null;
  const tip = [`${node.kind}: ${node.label}`, outcome ? `outcome: ${(OUTCOMES[outcome] || {}).label || outcome}` : null, timed,
    node.facts && node.facts.detail ? String(node.facts.detail) : null].filter(Boolean).join("\n");
  g.append(svgEl("title", {}, tip), svgEl("rect", { class: "gv-shape", width: r.w, height: r.h, rx: header ? 6 : 8 }));
  // The primary text wraps over two lines on a goal or a guard (long sentences), else it is one
  // line (a device name is cut in the middle); the secondary line is always one.
  const chars = Math.floor((r.w - (outcome ? 34 : 16)) / (header ? 6.6 : 6.1));
  const wide = node.kind === "goal" || node.kind === "guard";
  const lines = wide ? wrap(first, chars, 2) : [node.kind === "execution" || node.kind === "action" ? clipMid(first, chars) : clip(first, chars)];
  const subs = second ? [clip(second, Math.floor((r.w - 20) / 5.4))] : [];
  const top = r.h / 2 - ((lines.length + subs.length - 1) * 14) / 2 + 4;
  lines.forEach((text, i) => g.append(svgEl("text", { class: header ? "" : "gv-t1", x: 10, y: top + i * 14 }, text)));
  subs.forEach((text, i) => g.append(svgEl("text", { class: "gv-sub", x: 10, y: top + (lines.length + i) * 14 }, text)));
  if (outcome) {
    const glyph = outcomeGlyph(outcome);
    glyph.setAttribute("transform", `translate(${r.w - 13},${header ? r.h / 2 : 13})`);
    g.append(glyph);
  }
  return g;
}

/** One node as an svg group: shape, label (a device also shows its class), tooltip. */
function nodeElement(node, r, kind) {
  if (FLOW_KINDS.has(kind)) return flowNodeElement(node, r, kind);
  const sub =node.kind === "device" && r.h > 40 ? (node.facts.class_label || node.facts.class || "") : "";
  const g = svgEl("g", { class: `gv-node gv-k-${node.kind}`, "data-id": node.id, transform: `translate(${r.x},${r.y})` });
  g.append(svgEl("title", {}, `${node.kind}: ${node.label}${sub ? ` (${sub})` : ""}`),
    svgEl("rect", { class: "gv-shape", width: r.w, height: r.h,
      rx: PILL_KINDS.has(node.kind) ? r.h / 2 : node.kind === "home" || node.kind === "room" ? 7 : 3 }));
  const chars = Math.floor((r.w - 16) / 6.1);
  if (sub) {
    g.append(svgEl("text", { x: 9, y: 19 }, clip(node.label, chars)),
      svgEl("text", { x: 9, y: 34, class: "gv-sub" }, clip(sub, Math.floor((r.w - 16) / 5.4))));
  } else {
    g.append(svgEl("text", { x: node.kind === "home" || node.kind === "room" ? r.w / 2 : 10, y: r.h / 2 + 4,
      "text-anchor": node.kind === "home" || node.kind === "room" ? "middle" : "start" }, clip(node.label, chars)));
  }
  return g;
}

/** One edge: its path, its label (once per rail for the device brackets, once per `once` key
 *  for the flow graphs) and a tooltip. `arrow` is the marker id of a flow graph, else null. */
function edgeElement(edge, seen, arrow) {
  const g = svgEl("g", { class: "gv-e", "data-label": edge.label, "data-s": edge.source, "data-t": edge.target });
  g.append(svgEl("title", {}, `${edge.label}: ${edge.source} -> ${edge.target}`),
    svgEl("path", { class: "gv-path", d: edge.d, "marker-end": arrow ? `url(#${arrow})` : null }));
  const dedupe = edge.rail || edge.once;
  if (dedupe) {
    if (seen.has(dedupe)) return g;
    seen.add(dedupe);
  }
  const attrs = { class: `gv-elabel${edge.rail ? " gv-rail-label" : ""}`, x: edge.lx, y: edge.ly,
    "text-anchor": edge.anchor || "start" };
  if (edge.rail) {
    // A rail label runs along the rail: upward (-90) left of a rail, downward (90) right of one.
    attrs.y = edge.ly + (edge.rot < 0 ? 14 : -14);
    attrs.transform = `rotate(${edge.rot} ${attrs.x} ${attrs.y})`;
  } else if (edge.vertical) {
    attrs.transform = `rotate(-90 ${edge.lx} ${edge.ly})`;
  }
  g.append(svgEl("text", attrs, edge.label));
  return g;
}

/** A value of a node's facts as a table cell: lists as chips, objects as compact JSON. */
function factValue(value) {
  if (value === null || value === undefined) return h("span", { class: "dim" }, "-");
  if (Array.isArray(value) && value.every((v) => v === null || typeof v !== "object")) {
    return h("span", { class: "chips" }, value.map((v) => h("span", { class: "chip" }, String(v))));
  }
  if (typeof value === "object") return h("pre", { class: "gv-json" }, JSON.stringify(value, null, 1));
  return h("span", {}, String(value));
}

// -- the component --------------------------------------------------------------------------

/**
 * Build the component for one graph.
 * `opts`: `intent` (index of the intent to show, null for all), `height` (px; the most a
 * strip may take when `aspect` is set), `filename` (base name of exports), `title` /
 * `subtitle` (lines on top of an export); for the flow graphs also `side` (false: no side
 * panel, a legend bar instead), `aspect` (the stage takes the graph's proportions, so a strip
 * fits its width exactly) and `onNodeClick(node)` (called when a node is clicked).
 */
export function createGraph(graph, opts = {}) {
  const kind = graph.kind || "context";
  const flow = FLOW_KINDS.has(kind);
  const showSide = opts.side !== false;
  const geo = flow ? layoutFlow(graph) : layoutContext(graph);
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const intents = graph.intents || [];
  const arrow = flow ? `gv-arrow-${(graphCount += 1)}` : null;
  const st = { intent: opts.intent ?? null, dim: true, selected: null, hidden: new Set(),
    k: 1, x: 0, y: 0, pendingFit: flow ? "all" : "sent" };

  // 1. The svg: clusters, then edges, then nodes (so a node is always clickable).
  const clusterEls = new Map();
  const clusterG = svgEl("g", { class: "gv-clusters" });
  for (const c of geo.clusters) {
    const el = svgEl("rect", { class: "gv-cluster", x: c.x, y: c.y, width: c.w, height: c.h, rx: 10 });
    clusterEls.set(c.id, el);
    clusterG.append(el);
  }
  const seenLabels = new Set();
  const edgeEls = geo.edges.map((e) => [e, edgeElement(e, seenLabels, arrow)]);
  const edgeG = svgEl("g", { class: "gv-edges" }, edgeEls.map((pair) => pair[1]));
  const nodeEls = new Map();
  const nodeG = svgEl("g", { class: "gv-nodes" });
  for (const n of graph.nodes) {
    const r = geo.nodes.get(n.id);
    if (!r) continue;
    const el = nodeElement(n, r, kind);
    nodeEls.set(n.id, el);
    nodeG.append(el);
  }
  // The arrowhead lives in the content group, so an export (a clone of it) carries it along.
  const defs = arrow ? svgEl("defs", {}, svgEl("marker", { id: arrow, markerWidth: 9, markerHeight: 9, refX: 8, refY: 4.5,
    orient: "auto", markerUnits: "userSpaceOnUse" }, svgEl("path", { d: "M0,0.5 L8.5,4.5 L0,8.5 z", fill: ARROW_COLOR }))) : null;
  const view = svgEl("g", { class: "gv-view" }, defs, clusterG, edgeG, nodeG);
  const svg = svgEl("svg", { class: "gv-svg", width: "100%", height: "100%", role: "img",
    "aria-label": { context: "home context graph", plan: "plan graph", pipeline: "pipeline strip" }[kind] || "graph" },
  svgEl("style", {}, SVG_CSS), view);

  // 2. The pieces around it: toolbar, side panel (or, without one, a legend bar under the stage).
  const side = h("aside", { class: "gv-side" });
  // With `aspect` the stage height follows its width (see sizeStage); CSS aspect-ratio is not
  // used because it turns the height limits into width limits.
  const stage = h("div", { class: "gv-stage", style: `height:${opts.aspect ? 260 : opts.height || 640}px` }, svg);
  const toolbar = h("div", { class: "gv-toolbar" });
  const legendBar = h("div", { class: "gv-legend-bar" });
  const root = h("div", { class: `gv gv-${kind}${showSide ? "" : " gv-noside"}` }, toolbar,
    h("div", { class: "gv-body" }, stage, showSide ? side : null), showSide ? null : legendBar);

  // -- state -> classes --------------------------------------------------------------------

  const active = () => new Set(st.intent === null ? intents.map((i) => i.index) : [st.intent]);
  const sentIn = (n, set) => (n.state.sent_in || []).some((i) => set.has(i));
  const usedIn = (n, set) => (n.state.used_in || []).filter((u) => set.has(u.intent));

  /** Which nodes are "sent" for the active intents, and whether dimming applies at all. */
  function sentSet() {
    const set = active();
    const sent = new Set(graph.nodes.filter((n) => n.kind !== "home" && sentIn(n, set)).map((n) => n.id));
    const dimming = st.dim && sent.size > 0 && sent.size < graph.nodes.filter((n) => n.kind !== "home").length;
    return { sent, dimming, set };
  }

  /** Re-apply dimming, rings, tags, selection and edge filters (no layout work). */
  function paint() {
    const { sent, dimming, set } = sentSet();
    for (const n of graph.nodes) {
      const el = nodeEls.get(n.id);
      if (!el) continue;
      const used = usedIn(n, set);
      el.classList.toggle("gv-dim", dimming && n.kind !== "home" && !sent.has(n.id));
      el.classList.toggle("gv-used", used.length > 0);
      el.classList.toggle("gv-sel", st.selected === n.id);
      el.querySelector(".gv-tag")?.remove();
      if (used.length) {
        const text = [...new Set(used.map((u) => u.by))].join(" ");
        const w = 10 + text.length * 6;
        const r = geo.nodes.get(n.id);
        el.append(svgEl("g", { class: "gv-tag", transform: `translate(${r.w - w + 4},-8)` },
          svgEl("rect", { width: w, height: 14, rx: 7 }), svgEl("text", { x: w / 2, y: 10, "text-anchor": "middle" }, text)));
      }
    }
    for (const [id, el] of clusterEls) {
      const kids = graph.nodes.filter((n) => n.cluster === id);
      const anySent = kids.some((n) => sent.has(n.id));
      el.classList.toggle("gv-sent", dimming && anySent);
      el.classList.toggle("gv-dim", dimming && !anySent);
    }
    for (const [e, el] of edgeEls) {
      const dimmed = dimming && [e.source, e.target].some((id) => {
        const n = byId.get(id);
        return n.kind !== "home" && !sent.has(id);
      });
      el.classList.toggle("gv-dim", dimmed);
      el.classList.toggle("gv-hidden", st.hidden.has(e.label));
      el.classList.toggle("gv-hot", st.selected !== null && (e.source === st.selected || e.target === st.selected));
    }
  }

  // -- pan and zoom ------------------------------------------------------------------------

  function applyTransform() {
    view.setAttribute("transform", `translate(${num(st.x)},${num(st.y)}) scale(${num(st.k)})`);
    svg.classList.toggle("gv-far", st.k < FAR_K);
    svg.classList.toggle("gv-mid", st.k >= FAR_K && st.k < MID_K);
  }
  const num = (v) => Math.round(v * 1000) / 1000;

  function stageSize() {
    const box = stage.getBoundingClientRect();
    return { w: box.width, h: box.height };
  }

  /** Zoom by `factor` keeping the stage point (cx, cy) fixed. */
  function zoomAt(factor, cx, cy) {
    st.touched = true;
    const k = clamp(st.k * factor, MIN_K, MAX_K);
    st.x = cx - (cx - st.x) * (k / st.k);
    st.y = cy - (cy - st.y) * (k / st.k);
    st.k = k;
    applyTransform();
  }

  /** The bounding box of what a fit shows: the sent part (with its room boxes) or everything. */
  function fitBox(which) {
    const whole = { x: 0, y: 0, w: geo.width, h: geo.height };
    if (which === "all") return whole;
    const room = geo.clusters.find((c) => c.id === which);
    if (room) return room;
    const { sent } = sentSet();
    if (!sent.size) return whole;
    const boxes = [];
    for (const id of sent) {
      const n = byId.get(id);
      const r = geo.nodes.get(id);
      if (r && n.kind !== "home") boxes.push(r);
    }
    const sentRooms = new Set([...sent].map((id) => byId.get(id).cluster).filter(Boolean));
    for (const c of geo.clusters) if (sentRooms.has(c.id)) boxes.push(c);
    const x0 = Math.min(...boxes.map((b) => b.x));
    const y0 = Math.min(...boxes.map((b) => b.y));
    return { x: x0, y: y0, w: Math.max(...boxes.map((b) => b.x + b.w)) - x0, h: Math.max(...boxes.map((b) => b.y + b.h)) - y0 };
  }

  /** Scale and centre the view on `fitBox(which)`; waits for a visible stage when needed. */
  function fit(which) {
    st.pendingFit = which;
    st.lastFit = which;
    st.touched = false;
    const size = stageSize();
    if (size.w < 10 || size.h < 10) return;
    const box = fitBox(which);
    const margin = flow ? 14 : 28;
    st.k = clamp(Math.min((size.w - 2 * margin) / box.w, (size.h - 2 * margin) / box.h, FIT_MAX_K), MIN_K, MAX_K);
    st.x = (size.w - box.w * st.k) / 2 - box.x * st.k;
    st.y = (size.h - box.h * st.k) / 2 - box.y * st.k;
    st.pendingFit = null;
    applyTransform();
  }

  /** Pan (not zoom) so a node is inside the stage, e.g. after a click in the side panel. */
  function reveal(id) {
    const r = geo.nodes.get(id);
    const size = stageSize();
    if (!r || size.w < 10) return;
    const sx = r.x * st.k + st.x;
    const sy = r.y * st.k + st.y;
    if (sx < 20 || sy < 20 || sx + r.w * st.k > size.w - 20 || sy + r.h * st.k > size.h - 20) {
      st.x = size.w / 2 - (r.x + r.w / 2) * st.k;
      st.y = size.h / 2 - (r.y + r.h / 2) * st.k;
      applyTransform();
    }
  }

  stage.addEventListener("wheel", (event) => {
    event.preventDefault();
    const box = stage.getBoundingClientRect();
    zoomAt(Math.exp(-event.deltaY * 0.0016), event.clientX - box.left, event.clientY - box.top);
  }, { passive: false });
  let drag = null;
  svg.addEventListener("pointerdown", (event) => {
    drag = { x: event.clientX, y: event.clientY, sx: st.x, sy: st.y, moved: false, node: event.target.closest(".gv-node") };
    svg.setPointerCapture(event.pointerId);
  });
  svg.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
    if (drag.moved) {
      st.touched = true;
      st.x = drag.sx + dx;
      st.y = drag.sy + dy;
      applyTransform();
    }
  });
  svg.addEventListener("pointerup", () => {
    if (drag && !drag.moved) {
      select(drag.node ? drag.node.dataset.id : null);
      if (drag.node && opts.onNodeClick) opts.onNodeClick(byId.get(drag.node.dataset.id));
    }
    drag = null;
  });
  // A flow graph keeps filling its stage when the layout settles or the window changes, until
  // the reader pans or zooms it.
  /** Give an `aspect` stage the height its width asks for (the graph's proportions, within limits). */
  function sizeStage() {
    const width = stage.getBoundingClientRect().width;
    if (!opts.aspect || width < 10) return;
    const want = clamp(Math.round(((width - 28) * geo.height) / geo.width + 28), 150, opts.height || 520);
    if (stage.style.height !== `${want}px`) stage.style.height = `${want}px`;
  }
  new ResizeObserver(() => {
    sizeStage();
    if (st.pendingFit) fit(st.pendingFit);
    else if (flow && !st.touched && st.lastFit) fit(st.lastFit);
  }).observe(stage);

  // -- side panel ---------------------------------------------------------------------------

  function legendSwatch(kind) {
    const pill = PILL_KINDS.has(kind);
    return svgEl("svg", { class: "gv-svg gv-swatch", width: 24, height: 14 },
      svgEl("g", { class: `gv-k-${kind}` }, svgEl("rect", { class: "gv-shape", x: 1, y: 1, width: 22, height: 12, rx: pill ? 6 : 2 })));
  }

  /** The outcomes the flow graph's nodes carry, in the legend's order. */
  function outcomesShown() {
    const present = new Set(graph.nodes.map((n) => n.state && n.state.outcome).filter(Boolean));
    return Object.keys(OUTCOMES).filter((name) => present.has(name));
  }

  function outcomeSwatch(name) {
    const glyph = outcomeGlyph(name);
    glyph.setAttribute("transform", "translate(9,8)");
    return svgEl("svg", { class: "gv-swatch", width: 18, height: 16 }, glyph);
  }

  /** The legend of a flow graph as one line of swatches: outcomes, then what a node shows. */
  function flowLegendBar() {
    const note = kind === "pipeline" ? "Time on a node: measured seconds; \"not timed\" where the record holds none. Click a node to jump to its step card."
      : "Click a node for its facts. Dashed outline: planned, not executed.";
    return [h("span", { class: "gv-legend-title" }, "Outcome:"),
      ...outcomesShown().map((name) => h("span", { class: "gv-leg" }, outcomeSwatch(name), OUTCOMES[name].label)),
      h("span", { class: "dim gv-legend-note" }, note)];
  }

  function legendPanel() {
    const kinds = new Set(graph.nodes.map((n) => n.kind));
    const labels = new Set(graph.edges.map((e) => e.label));
    const node = (graph.legend && graph.legend.node_kinds || []).filter((k) => kinds.has(k.kind));
    const edges = (graph.legend && graph.legend.edge_labels || []).filter((l) => labels.has(l));
    const edgeLegend = h("div", { class: "gv-legend-edges" }, edges.map((label) => {
      const [color, dash] = EDGE_STYLES[label] || ["#64748b", ""];
      const line = svgEl("svg", { width: 24, height: 10, class: "gv-swatch" },
        svgEl("line", { x1: 0, y1: 5, x2: 24, y2: 5, stroke: color, "stroke-width": 2, "stroke-dasharray": dash || null }));
      const box = h("input", { type: "checkbox", checked: true, title: "show or hide these edges", onchange: () => {
        if (box.checked) st.hidden.delete(label);
        else st.hidden.add(label);
        paint();
      } });
      return h("label", { class: "gv-leg gv-leg-edge" }, box, line, label);
    }));
    if (flow) {
      return h("section", { class: "gv-legend-panel" }, h("h4", {}, "Legend"),
        kind === "plan" ? h("div", { class: "gv-legend-grid" }, node.map((k) => h("span", { class: "gv-leg" }, legendSwatch(k.kind), k.label))) : null,
        h("div", { class: "gv-legend-grid" }, outcomesShown().map((name) => h("span", { class: "gv-leg" }, outcomeSwatch(name), OUTCOMES[name].label))),
        edgeLegend);
    }
    return h("section", { class: "gv-legend-panel" },
      h("h4", {}, "Legend"),
      h("div", { class: "gv-legend-grid" }, node.map((k) => h("span", { class: "gv-leg" }, legendSwatch(k.kind), k.label))),
      edgeLegend,
      h("div", { class: "gv-legend-state" },
        h("span", { class: "gv-leg" }, svgEl("svg", { class: "gv-swatch", width: 24, height: 14 },
          svgEl("rect", { x: 1, y: 1, width: 22, height: 12, rx: 2, fill: "#cffafe", stroke: "#dc2626", "stroke-width": 3 })),
        "used by the structured goal"),
        h("span", { class: "gv-leg" }, svgEl("svg", { class: "gv-swatch", width: 24, height: 14 },
          svgEl("rect", { x: 1, y: 1, width: 22, height: 12, rx: 2, fill: "#cffafe", stroke: "#0e7490", "stroke-width": 1.4, opacity: 0.2 })),
        "not sent to the model (dimmed)")));
  }

  /** Edges of `id`, grouped by direction and label, each end a link that selects it. */
  function connections(id) {
    const groups = new Map();
    for (const e of graph.edges) {
      if (e.source !== id && e.target !== id) continue;
      const out = e.source === id;
      const key = `${out ? "to" : "from"}|${e.label}`;
      if (!groups.has(key)) groups.set(key, { out, label: e.label, ids: [] });
      groups.get(key).ids.push(out ? e.target : e.source);
    }
    return [...groups.values()].map((g) => h("div", { class: "gv-conn" },
      h("span", { class: "dim" }, g.out ? `${g.label} → ` : `← ${g.label} `),
      g.ids.slice(0, 14).map((other) => h("a", { href: "#", class: "gv-link", onclick: (event) => {
        event.preventDefault();
        select(other);
        reveal(other);
      } }, byId.get(other).label)),
      g.ids.length > 14 ? h("span", { class: "dim" }, ` +${g.ids.length - 14} more`) : null));
  }

  /** The side panel of a flow node: its facts, its state (outcome, time, step) and its edges. */
  function flowNodePanel(node) {
    const s = node.state || {};
    const rows = Object.entries(node.facts || {}).map(([k, v]) => h("tr", {}, h("th", {}, k.replace(/_/g, " ")), h("td", {}, factValue(v))));
    const state = [["outcome", s.outcome ? (OUTCOMES[s.outcome] || {}).label || s.outcome : null],
      ["time", s.seconds !== undefined ? `${fmtSeconds(s.seconds) || "not timed"}${s.seconds_source ? ` (${s.seconds_source})` : ""}` : null],
      ["step card", s.step_id || null]].filter(([, v]) => v !== null);
    return h("section", { class: "gv-node-panel" },
      h("div", { class: "gv-node-title" }, badge(node.kind, "b-kind"), h("b", {}, node.label)),
      h("code", { class: "gv-id" }, node.id),
      state.length ? h("table", { class: "gv-facts" }, h("tbody", {}, state.map(([k, v]) => h("tr", {}, h("th", {}, k), h("td", {}, String(v)))))) : null,
      rows.length ? h("table", { class: "gv-facts" }, h("tbody", {}, rows)) : h("p", { class: "dim" }, "No further facts for this node."),
      opts.onNodeClick && s.step_id ? h("button", { class: "btn btn-small", onclick: () => opts.onNodeClick(node) }, "Open step card") : null,
      h("h4", {}, "Edges"),
      connections(node.id));
  }

  /** The side panel for a selected node: facts, where it was sent / used, its edges. */
  function nodePanel(node) {
    if (flow) return flowNodePanel(node);
    const set = active();
    const rows = Object.entries(node.facts || {}).map(([k, v]) => h("tr", {}, h("th", {}, k.replace(/_/g, " ")), h("td", {}, factValue(v))));
    const sent = (node.state.sent_in || []).map((i) => intents.find((x) => x.index === i)).filter(Boolean);
    const used = node.state.used_in || [];
    return h("section", { class: "gv-node-panel" },
      h("div", { class: "gv-node-title" }, badge(node.kind, "b-kind"), h("b", {}, node.label)),
      h("code", { class: "gv-id" }, node.id),
      rows.length ? h("table", { class: "gv-facts" }, h("tbody", {}, rows)) : h("p", { class: "dim" }, "No further facts for this node."),
      h("h4", {}, "In the model's context"),
      sent.length ? h("ul", { class: "gv-ul" }, sent.map((i) => h("li", {},
        `sent for intent ${i.index + 1}`, set.has(i.index) ? "" : " (not selected)", h("span", { class: "dim" }, `: ${clip(i.intent_text, 60)}`))))
        : h("p", { class: "dim" }, node.kind === "home" ? "The home itself is not part of a context." : "Not sent to the model for any intent."),
      used.length ? h("div", {}, h("h4", {}, "Used by the structured goal"), h("ul", { class: "gv-ul" }, used.map((u) =>
        h("li", {}, `${u.by} (${u.role}) named this ${u.element}`, h("span", { class: "dim" }, ` for intent ${u.intent + 1}`))))) : null,
      h("h4", {}, "Edges"),
      connections(node.id));
  }

  function select(id) {
    st.selected = id && byId.has(id) ? id : null;
    if (showSide) {
      side.replaceChildren(legendPanel(), st.selected ? nodePanel(byId.get(st.selected))
        : h("p", { class: "gv-hint" }, "Click a node to see its facts here. Drag to pan, scroll to zoom."));
    }
    paint();
  }

  // -- export ---------------------------------------------------------------------------------

  /** "; intent N: text" for the chosen intent, "" for all (read at export time, so it follows the chips). */
  function intentSuffix(max) {
    const chosen = intents.find((i) => i.index === st.intent);
    return chosen ? `; intent ${chosen.index + 1}: ${clip(chosen.intent_text, max)}` : "";
  }

  /** The figure as an svg element: title lines, the whole graph, the legend. */
  function exportRoot() {
    const content = view.cloneNode(true);
    content.querySelectorAll(".gv-sel").forEach((el) => el.classList.remove("gv-sel"));
    const kinds = new Set(graph.nodes.map((n) => n.kind));
    const labels = new Set(graph.edges.filter((e) => !st.hidden.has(e.label)).map((e) => e.label));
    const edgeItems = (graph.legend.edge_labels || []).filter((l) => labels.has(l)).map((label) => ({ type: "edge", label }));
    const nodeItems = (graph.legend.node_kinds || []).filter((k) => kinds.has(k.kind)).map((k) => ({ type: "node", ...k }));
    const legend = flow
      ? [...(kind === "plan" ? nodeItems : []), ...outcomesShown().map((name) => ({ type: "outcome", outcome: name, label: OUTCOMES[name].label })), ...edgeItems]
      : [...nodeItems, ...edgeItems, { type: "state", label: "used by the structured goal", stroke: "#dc2626", fill: "#cffafe" }];
    if (!flow && sentSet().dimming) legend.push({ type: "state", label: "not sent (dimmed)", stroke: "#0e7490", fill: "#cffafe", strokeWidth: 1.4, opacity: 0.25 });
    const defaultTitle = { context: "Home context graph", plan: "Plan graph", pipeline: "Pipeline" }[kind] || "Graph";
    const clone = composeSvg({ content, width: geo.width, height: geo.height, legend,
      lines: [opts.title || defaultTitle, `${opts.subtitle || ""}${flow ? "" : intentSuffix(70)}`] });
    // The export always shows its labels (the live view hides them when zoomed out).
    clone.classList.remove("gv-far", "gv-mid");
    return clone;
  }

  const api = {
    el: null, geo, graph, state: st,
    setIntent(index) {
      st.intent = index;
      select(st.selected);
      fillRoomButtons();
      fit("sent");
    },
    select, fit, reveal,
    exportSvg: () => serializeSvg(exportRoot()),
    async exportPng() {
      const root = exportRoot();
      return svgToPng(serializeSvg(root), Number(root.getAttribute("width")), Number(root.getAttribute("height")));
    },
  };

  // -- toolbar ------------------------------------------------------------------------------

  const button = (label, title, onclick) => h("button", { class: "btn btn-small", title, onclick }, label);
  const centre = () => { const s = stageSize(); return [s.w / 2, s.h / 2]; };
  const dimBox = h("input", { type: "checkbox", checked: true, onchange: () => { st.dim = dimBox.checked; paint(); } });
  const roomButtons = h("span", { class: "gv-rooms" });
  /** One "zoom to this room" button per room that holds a sent node (a sent part over several
   *  rooms is too small to read at once; the layout itself never moves). */
  function fillRoomButtons() {
    const { sent } = sentSet();
    const rooms = graph.nodes.filter((n) => n.kind === "room" && geo.clusters.some((c) => c.id === n.id)
      && graph.nodes.some((m) => m.cluster === n.id && sent.has(m.id)));
    clear(roomButtons);
    if (rooms.length > 1) roomButtons.append(h("span", { class: "dim" }, "Zoom to: "),
      ...rooms.map((r) => h("button", { class: "btn btn-small", "data-room": r.id, title: `zoom onto ${r.label}`,
        onclick: () => fit(r.id) }, r.label)));
  }
  const base = () => `${opts.filename || (flow ? `${kind}-graph` : "home-context-graph")}${st.intent === null ? "" : `-intent${st.intent + 1}`}`;
  const exportButtons = [
    button("SVG", "download the figure as SVG", () => download(`${base()}.svg`, new Blob([api.exportSvg()], { type: "image/svg+xml" }))),
    button("PNG", "download the figure as PNG", () => api.exportPng().then((blob) => download(`${base()}.png`, blob)))];
  if (flow) {
    toolbar.append(
      button("+", "zoom in", () => zoomAt(1.3, ...centre())),
      button("−", "zoom out", () => zoomAt(1 / 1.3, ...centre())),
      button("Fit", "fit the whole diagram", () => fit("all")),
      h("span", { class: "spacer" }), ...exportButtons);
    legendBar.append(...flowLegendBar());
  } else {
    toolbar.append(
      button("+", "zoom in", () => zoomAt(1.3, ...centre())),
      button("−", "zoom out", () => zoomAt(1 / 1.3, ...centre())),
      button("Sent part", "zoom onto the part sent to the model", () => fit("sent")),
      button("Whole graph", "fit the whole home", () => fit("all")),
      h("label", { class: "inline" }, dimBox, " dim the rest"),
      roomButtons,
      h("span", { class: "spacer" }), ...exportButtons);
  }

  root.graphApi = api;
  api.el = root;
  select(null);
  fillRoomButtons();
  applyTransform();
  fit(flow ? "all" : "sent");
  return { el: root, api };
}
