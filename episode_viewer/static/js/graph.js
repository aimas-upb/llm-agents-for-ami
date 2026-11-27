/**
 * graph.js: the ONE graph component of the viewer: a layered SVG node-and-edge diagram with
 * pan / zoom, a legend, a side panel with a node's facts, SVG and PNG export.
 *
 * It draws the backend's Graph envelope (backend_api.md, section 6). Today that is the home
 * context graph (`kind: "context"`); the plan and pipeline graphs have the same envelope and
 * will reuse this component. No library and no build step: the layout is graphlayout.js (stable,
 * layered, rooms as clusters), the drawing is plain SVG made here.
 *
 * What the reader sees:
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
import { composeSvg, download, EDGE_STYLES, KIND_COLORS, serializeSvg, SVG_CSS, svgEl, svgToPng } from "./graphexport.js";
import { layoutContext } from "./graphlayout.js";

const MIN_K = 0.08;
const MAX_K = 4;
const FIT_MAX_K = 1.3;
const FAR_K = 0.62;
const MID_K = 0.95;
const PILL_KINDS = new Set(["action", "variable"]);

const clip = (text, max) => (text.length > max ? `${text.slice(0, Math.max(1, max - 1))}…` : text);
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// -- drawing ----------------------------------------------------------------------------------

/** One node as an svg group: shape, label (a device also shows its class), tooltip. */
function nodeElement(node, r) {
  const sub = node.kind === "device" && r.h > 40 ? (node.facts.class_label || node.facts.class || "") : "";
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

/** One edge: its path, its label (once per rail for the device brackets) and a tooltip. */
function edgeElement(edge, seenRails) {
  const g = svgEl("g", { class: "gv-e", "data-label": edge.label, "data-s": edge.source, "data-t": edge.target });
  g.append(svgEl("title", {}, `${edge.label}: ${edge.source} -> ${edge.target}`),
    svgEl("path", { class: "gv-path", d: edge.d }));
  if (edge.rail) {
    if (seenRails.has(edge.rail)) return g;
    seenRails.add(edge.rail);
  }
  const attrs = { class: `gv-elabel${edge.rail ? " gv-rail-label" : ""}`, x: edge.lx, y: edge.ly,
    "text-anchor": edge.anchor || "start" };
  if (edge.rail) {
    // A rail label runs along the rail: upward (-90) left of a rail, downward (90) right of one.
    attrs.y = edge.ly + (edge.rot < 0 ? 14 : -14);
    attrs.transform = `rotate(${edge.rot} ${attrs.x} ${attrs.y})`;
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
 * `opts`: `intent` (index of the intent to show, null for all), `height` (px), `filename`
 * (base name of exports), `title` / `subtitle` (lines on top of an export).
 */
export function createGraph(graph, opts = {}) {
  const geo = layoutContext(graph);
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const intents = graph.intents || [];
  const st = { intent: opts.intent ?? null, dim: true, selected: null, hidden: new Set(),
    k: 1, x: 0, y: 0, pendingFit: "sent" };

  // 1. The svg: clusters, then edges, then nodes (so a node is always clickable).
  const clusterEls = new Map();
  const clusterG = svgEl("g", { class: "gv-clusters" });
  for (const c of geo.clusters) {
    const el = svgEl("rect", { class: "gv-cluster", x: c.x, y: c.y, width: c.w, height: c.h, rx: 10 });
    clusterEls.set(c.id, el);
    clusterG.append(el);
  }
  const seenRails = new Set();
  const edgeEls = geo.edges.map((e) => [e, edgeElement(e, seenRails)]);
  const edgeG = svgEl("g", { class: "gv-edges" }, edgeEls.map((pair) => pair[1]));
  const nodeEls = new Map();
  const nodeG = svgEl("g", { class: "gv-nodes" });
  for (const n of graph.nodes) {
    const r = geo.nodes.get(n.id);
    if (!r) continue;
    const el = nodeElement(n, r);
    nodeEls.set(n.id, el);
    nodeG.append(el);
  }
  const view = svgEl("g", { class: "gv-view" }, clusterG, edgeG, nodeG);
  const svg = svgEl("svg", { class: "gv-svg", width: "100%", height: "100%", role: "img",
    "aria-label": "home context graph" }, svgEl("style", {}, SVG_CSS), view);

  // 2. The pieces around it: toolbar, side panel.
  const side = h("aside", { class: "gv-side" });
  const stage = h("div", { class: "gv-stage", style: `height:${opts.height || 640}px` }, svg);
  const toolbar = h("div", { class: "gv-toolbar" });
  const root = h("div", { class: "gv" }, toolbar, h("div", { class: "gv-body" }, stage, side));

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
    const size = stageSize();
    if (size.w < 10 || size.h < 10) return;
    const box = fitBox(which);
    const margin = 28;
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
      st.x = drag.sx + dx;
      st.y = drag.sy + dy;
      applyTransform();
    }
  });
  svg.addEventListener("pointerup", () => {
    if (drag && !drag.moved) select(drag.node ? drag.node.dataset.id : null);
    drag = null;
  });
  new ResizeObserver(() => { if (st.pendingFit) fit(st.pendingFit); }).observe(stage);

  // -- side panel ---------------------------------------------------------------------------

  function legendSwatch(kind) {
    const pill = PILL_KINDS.has(kind);
    return svgEl("svg", { class: "gv-svg gv-swatch", width: 24, height: 14 },
      svgEl("g", { class: `gv-k-${kind}` }, svgEl("rect", { class: "gv-shape", x: 1, y: 1, width: 22, height: 12, rx: pill ? 6 : 2 })));
  }

  function legendPanel() {
    const kinds = new Set(graph.nodes.map((n) => n.kind));
    const labels = new Set(graph.edges.map((e) => e.label));
    const node = (graph.legend && graph.legend.node_kinds || []).filter((k) => kinds.has(k.kind));
    const edges = (graph.legend && graph.legend.edge_labels || []).filter((l) => labels.has(l));
    return h("section", { class: "gv-legend-panel" },
      h("h4", {}, "Legend"),
      h("div", { class: "gv-legend-grid" }, node.map((k) => h("span", { class: "gv-leg" }, legendSwatch(k.kind), k.label))),
      h("div", { class: "gv-legend-edges" }, edges.map((label) => {
        const [color, dash] = EDGE_STYLES[label] || ["#64748b", ""];
        const line = svgEl("svg", { width: 24, height: 10, class: "gv-swatch" },
          svgEl("line", { x1: 0, y1: 5, x2: 24, y2: 5, stroke: color, "stroke-width": 2, "stroke-dasharray": dash || null }));
        const box = h("input", { type: "checkbox", checked: true, title: "show or hide these edges", onchange: () => {
          if (box.checked) st.hidden.delete(label);
          else st.hidden.add(label);
          paint();
        } });
        return h("label", { class: "gv-leg gv-leg-edge" }, box, line, label);
      })),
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

  /** The side panel for a selected node: facts, where it was sent / used, its edges. */
  function nodePanel(node) {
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
    side.replaceChildren(legendPanel(), st.selected ? nodePanel(byId.get(st.selected))
      : h("p", { class: "gv-hint" }, "Click a node to see its facts here. Drag to pan, scroll to zoom."));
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
    const legend = [
      ...(graph.legend.node_kinds || []).filter((k) => kinds.has(k.kind)).map((k) => ({ type: "node", ...k })),
      ...(graph.legend.edge_labels || []).filter((l) => labels.has(l)).map((label) => ({ type: "edge", label })),
      { type: "state", label: "used by the structured goal", stroke: "#dc2626", fill: "#cffafe" },
    ];
    if (sentSet().dimming) legend.push({ type: "state", label: "not sent (dimmed)", stroke: "#0e7490", fill: "#cffafe", strokeWidth: 1.4, opacity: 0.25 });
    const clone = composeSvg({ content, width: geo.width, height: geo.height, legend,
      lines: [opts.title || "Home context graph", `${opts.subtitle || ""}${intentSuffix(70)}`] });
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
  const base = () => `${opts.filename || "home-context-graph"}${st.intent === null ? "" : `-intent${st.intent + 1}`}`;
  toolbar.append(
    button("+", "zoom in", () => zoomAt(1.3, ...centre())),
    button("−", "zoom out", () => zoomAt(1 / 1.3, ...centre())),
    button("Sent part", "zoom onto the part sent to the model", () => fit("sent")),
    button("Whole graph", "fit the whole home", () => fit("all")),
    h("label", { class: "inline" }, dimBox, " dim the rest"),
    roomButtons,
    h("span", { class: "spacer" }),
    button("SVG", "download the figure as SVG", () => download(`${base()}.svg`, new Blob([api.exportSvg()], { type: "image/svg+xml" }))),
    button("PNG", "download the figure as PNG", () => api.exportPng().then((blob) => download(`${base()}.png`, blob))));

  root.graphApi = api;
  api.el = root;
  select(null);
  fillRoomButtons();
  applyTransform();
  fit("sent");
  return { el: root, api };
}
