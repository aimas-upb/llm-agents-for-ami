/**
 * graphexport.js: the graph's look (one stylesheet shared by the page and the exports) and
 * its SVG / PNG export for slides.
 *
 * The stylesheet is embedded INSIDE the svg element, so an exported .svg is self-contained: it
 * opens the same in a browser, Inkscape or PowerPoint with no page CSS around it. The export is
 * composed from the live content group: a title block on top, the whole graph (not just the
 * part in view, with the dimming and edge filters as they are now), and a legend at the bottom.
 * PNG is that same svg drawn on a canvas, 2x where the size allows.
 */

const NS = "http://www.w3.org/2000/svg";

/** Fill and stroke per node kind: hue tells the kind, shape (pill / box) backs it up. */
export const KIND_COLORS = {
  home: ["#e5e7eb", "#374151"], room: ["#dbeafe", "#1d4ed8"], device: ["#cffafe", "#0e7490"],
  action: ["#ffedd5", "#c2410c"], property: ["#f3e8ff", "#7e22ce"],
  environment: ["#dcfce7", "#15803d"], variable: ["#fce7f3", "#be185d"],
  // the plan graph (the pipeline strip is coloured by outcome instead, see OUTCOMES)
  intent: ["#e5e7eb", "#374151"], goal: ["#dbeafe", "#1d4ed8"], guard: ["#fef9c3", "#a16207"],
};

/**
 * What a flow node (plan or pipeline graph) reports as `state.outcome`: a fill and stroke, and a
 * word for the legend. The outcome is also drawn as a small glyph (see `outcomeGlyph`), so the
 * colour is never the only carrier.
 */
export const OUTCOMES = {
  ok: { label: "ok", fill: "#dcfce7", stroke: "#15803d" },
  warn: { label: "warning", fill: "#fef3c7", stroke: "#b45309" },
  fail: { label: "failed", fill: "#fee2e2", stroke: "#b91c1c" },
  impossible: { label: "impossible", fill: "#ede9fe", stroke: "#6d28d9" },
  planned: { label: "planned, not executed", fill: "#f1f5f9", stroke: "#475569" },
  skipped: { label: "skipped", fill: "#f1f5f9", stroke: "#64748b" },
};

/** Stroke and dash per edge label. */
export const EDGE_STYLES = {
  "contains": ["#64748b", ""], "has action": ["#c2410c", ""], "has property": ["#7e22ce", ""],
  "has environment": ["#15803d", ""], "has variable": ["#15803d", ""],
  "acts upon": ["#7e22ce", "4 3"], "affects variable": ["#be185d", "5 3"], "observed by": ["#0e7490", "5 3"],
  // the plan graph: a goal's predicates (by role), its plan, the order between goals
  "guard": ["#a16207", ""], "trigger": ["#a16207", ""], "scope": ["#a16207", ""],
  "recurrence": ["#a16207", ""], "termination": ["#a16207", ""], "filter": ["#a16207", ""],
  "plan": ["#475569", ""], "then": ["#475569", ""],
  "after_goal": ["#1d4ed8", "6 3"], "with_goal": ["#1d4ed8", "2 3"],
  // the pipeline strip
  "intent": ["#475569", ""], "context": ["#475569", ""], "goals": ["#475569", ""],
  "actions": ["#475569", ""], "result": ["#475569", ""],
};

/** The arrowhead colour of the flow graphs (one for all edges: a marker cannot follow its edge). */
export const ARROW_COLOR = "#475569";

const EDGE_CSS = Object.entries(EDGE_STYLES).map(([label, [color, dash]]) =>
  `.gv-svg .gv-e[data-label="${label}"] .gv-path{stroke:${color};${dash ? `stroke-dasharray:${dash};` : ""}}`
  + `.gv-svg .gv-e[data-label="${label}"] .gv-elabel{fill:${color};}`).join("\n");

const KIND_CSS = Object.entries(KIND_COLORS).map(([kind, [fill, stroke]]) =>
  `.gv-svg .gv-k-${kind} .gv-shape{fill:${fill};stroke:${stroke};}`).join("\n");

const OUTCOME_CSS = Object.entries(OUTCOMES).map(([name, { fill, stroke }]) =>
  `.gv-svg .gv-pl.gv-o-${name} .gv-shape{fill:${fill};stroke:${stroke};stroke-width:1.8;}`).join("\n");

/** The svg's stylesheet (also used by the legend swatches in the side panel). */
export const SVG_CSS = `
.gv-svg{font-family:"Segoe UI",system-ui,-apple-system,Arial,sans-serif;font-size:11px;}
.gv-svg .gv-cluster{fill:#f8fafc;stroke:#94a3b8;stroke-width:1.2;stroke-dasharray:5 4;}
.gv-svg .gv-cluster.gv-sent{fill:#eff6ff;stroke:#3b82f6;stroke-dasharray:none;}
.gv-svg .gv-cluster.gv-dim{opacity:.4;}
.gv-svg .gv-shape{stroke-width:1.4;}
.gv-svg .gv-node{cursor:pointer;}
.gv-svg .gv-node text{fill:#111827;pointer-events:none;}
.gv-svg .gv-node .gv-sub{fill:#4b5563;font-size:9.5px;}
.gv-svg .gv-k-home text,.gv-svg .gv-k-room text,.gv-svg .gv-k-branch text,.gv-svg .gv-k-intent text{font-weight:700;}
.gv-svg .gv-flow .gv-shape{fill:#fff;stroke:#64748b;}
.gv-svg .gv-flow .gv-t1{font-size:11.5px;font-weight:600;}
.gv-svg .gv-k-branch .gv-shape{fill:#f1f5f9;stroke:#94a3b8;}
.gv-svg .gv-pn.gv-o-fail .gv-shape{stroke:#b91c1c;stroke-width:2.4;}
.gv-svg .gv-pn.gv-o-impossible .gv-shape{stroke:#6d28d9;stroke-width:2.4;}
.gv-svg .gv-pn.gv-o-warn .gv-shape{stroke:#b45309;stroke-width:2.4;}
.gv-svg .gv-pn.gv-o-planned .gv-shape,.gv-svg .gv-pl.gv-o-planned .gv-shape,.gv-svg .gv-pl.gv-o-skipped .gv-shape{stroke-dasharray:4 3;}

.gv-svg .gv-node.gv-dim{opacity:.26;}
.gv-svg .gv-node.gv-used .gv-shape{stroke:#dc2626;stroke-width:3;}
.gv-svg .gv-node.gv-sel .gv-shape{stroke:#111827;stroke-width:3.2;}
.gv-svg .gv-tag rect{fill:#dc2626;}
.gv-svg .gv-tag text{fill:#fff;font-size:9px;font-weight:700;}
.gv-svg .gv-path{fill:none;stroke:#64748b;stroke-width:1.3;}
.gv-svg .gv-e.gv-dim{opacity:.12;}
.gv-svg .gv-e[data-label="affects variable"] .gv-path,.gv-svg .gv-e[data-label="observed by"] .gv-path{opacity:.4;stroke-width:.9;}
.gv-svg .gv-e.gv-hot{opacity:1;}
.gv-svg .gv-e.gv-hot .gv-path{stroke-width:2.6;opacity:1;}
.gv-svg .gv-e.gv-hidden{display:none;}
.gv-svg .gv-elabel{font-size:8.5px;paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round;}
.gv-svg.gv-far .gv-elabel{display:none;}
.gv-svg.gv-mid .gv-rail-label{display:none;}
.gv-svg .gv-e.gv-dim .gv-elabel{display:none;}
.gv-svg .gv-title{font-size:15px;font-weight:700;fill:#111827;}
.gv-svg .gv-subtitle{font-size:11.5px;fill:#4b5563;}
.gv-svg .gv-legend text{font-size:10.5px;fill:#1f2937;}
${KIND_CSS}
${OUTCOME_CSS}
${EDGE_CSS}
.gv-svg .gv-flow.gv-node.gv-sel .gv-shape{stroke:#111827;stroke-width:3.2;}
`;

/** Make an svg-namespace element: `svgEl("rect", {x: 1}, child, ...)`. */
export function svgEl(tag, attrs = {}, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value !== null && value !== undefined && value !== false) el.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false) {
      el.append(child.nodeType ? child : document.createTextNode(String(child)));
    }
  }
  return el;
}

// -- the outcome glyph -------------------------------------------------------------------------------

/**
 * A 14 px badge for `outcome`, centred on (0, 0) (the caller positions it): a filled disc with a
 * check (ok), a cross (failed), an exclamation mark (warning), a slashed ring (impossible), or a
 * hollow disc (planned / skipped). Colours are attributes, so it needs no stylesheet.
 */
export function outcomeGlyph(outcome) {
  const { stroke } = OUTCOMES[outcome] || OUTCOMES.skipped;
  const hollow = outcome === "planned" || outcome === "skipped" || !OUTCOMES[outcome];
  const g = svgEl("g", { class: "gv-glyph" },
    svgEl("circle", { r: 7, fill: hollow ? "#ffffff" : stroke, stroke, "stroke-width": 1.6 }));
  const line = (d) => svgEl("path", { d, fill: "none", stroke: hollow ? stroke : "#ffffff", "stroke-width": 1.8,
    "stroke-linecap": "round", "stroke-linejoin": "round" });
  if (outcome === "ok") g.append(line("M-3.2,0.2 L-1,2.6 L3.4,-2.6"));
  else if (outcome === "fail") g.append(line("M-2.6,-2.6 L2.6,2.6 M2.6,-2.6 L-2.6,2.6"));
  else if (outcome === "warn") g.append(line("M0,-3.8 L0,0.6"), svgEl("circle", { cy: 3.1, r: 1, fill: "#ffffff" }));
  else if (outcome === "impossible") g.append(svgEl("circle", { r: 3.6, fill: "none", stroke: "#ffffff", "stroke-width": 1.5 }),
    line("M-3.2,3.2 L3.2,-3.2"));
  else if (outcome === "skipped") g.append(line("M-3,0 L3,0"));
  else g.append(svgEl("circle", { r: 1.7, fill: stroke }));
  return g;
}

// -- the legend as svg --------------------------------------------------------------------------

/** One legend entry as svg at (x, y); returns {el, width}. `item` is {type, ...} (graph.js). */
function legendEntry(item, x, y) {
  const g = svgEl("g", { transform: `translate(${x},${y})` });
  let width;
  if (item.type === "node") {
    const [fill, stroke] = KIND_COLORS[item.kind] || ["#fff", "#000"];
    const pill = item.kind === "action" || item.kind === "variable";
    g.append(svgEl("rect", { width: 20, height: 12, rx: pill ? 6 : 2, fill, stroke, "stroke-width": 1.4 }),
      svgEl("text", { x: 26, y: 10 }, item.label));
    width = 26 + item.label.length * 6 + 14;
  } else if (item.type === "outcome") {
    const glyph = outcomeGlyph(item.outcome);
    glyph.setAttribute("transform", "translate(10,6)");
    g.append(glyph, svgEl("text", { x: 26, y: 10 }, item.label));
    width = 26 + item.label.length * 6 + 14;
  } else if (item.type === "edge") {
    const [color, dash] = EDGE_STYLES[item.label] || ["#64748b", ""];
    g.append(svgEl("line", { x1: 0, y1: 6, x2: 20, y2: 6, stroke: color, "stroke-width": 1.6,
      "stroke-dasharray": dash || null }), svgEl("text", { x: 26, y: 10 }, item.label));
    width = 26 + item.label.length * 6 + 14;
  } else {
    g.append(svgEl("rect", { width: 20, height: 12, rx: 2, fill: item.fill || "#fff", stroke: item.stroke,
      "stroke-width": item.strokeWidth || 3, opacity: item.opacity ?? 1 }),
    svgEl("text", { x: 26, y: 10 }, item.label));
    width = 26 + item.label.length * 6 + 14;
  }
  return { el: g, width };
}

// -- compose --------------------------------------------------------------------------------------

/**
 * The exportable svg element: `content` (a clone of the graph's content group), its size,
 * the title lines and the legend items. Wraps the legend into rows no wider than the figure.
 */
export function composeSvg({ content, width, height, lines, legend }) {
  const margin = 24;
  const totalW = Math.max(width + 2 * margin, 820);
  const headerH = 14 + lines.length * 19 + 8;
  // 1. The legend rows, wrapped to the figure width.
  const legendG = svgEl("g", { class: "gv-legend" });
  let x = 0;
  let row = 0;
  for (const item of legend) {
    const entry = legendEntry(item, 0, 0);
    if (x + entry.width > totalW - 2 * margin && x > 0) {
      x = 0;
      row += 1;
    }
    entry.el.setAttribute("transform", `translate(${x},${row * 20})`);
    legendG.append(entry.el);
    x += entry.width;
  }
  const legendH = (row + 1) * 20 + 16;
  // 2. Stack: title block, graph, legend.
  const totalH = headerH + height + margin + legendH;
  const root = svgEl("svg", { xmlns: NS, class: "gv-svg gv-export", width: totalW, height: totalH,
    viewBox: `0 0 ${totalW} ${totalH}` });
  root.append(svgEl("style", {}, SVG_CSS), svgEl("rect", { width: totalW, height: totalH, fill: "#ffffff" }));
  lines.forEach((text, i) => root.append(svgEl("text", { x: margin, y: 26 + i * 19,
    class: i === 0 ? "gv-title" : "gv-subtitle" }, text)));
  content.removeAttribute("transform");
  const offsetX = margin + Math.max(0, (totalW - 2 * margin - width) / 2);
  root.append(svgEl("g", { transform: `translate(${offsetX},${headerH})` }, content));
  legendG.setAttribute("transform", `translate(${margin},${headerH + height + margin / 2})`);
  root.append(legendG);
  return root;
}

/** The svg element as a standalone document string. */
export function serializeSvg(root) {
  return `<?xml version="1.0" encoding="UTF-8"?>\n${new XMLSerializer().serializeToString(root)}`;
}

/** Draw an svg document string on a canvas and return it as a PNG Blob (2x when it fits). */
export async function svgToPng(svgText, width, height) {
  const scale = Math.max(0.25, Math.min(2, 8000 / Math.max(width, height), Math.sqrt(60e6 / (width * height))));
  const url = URL.createObjectURL(new Blob([svgText], { type: "image/svg+xml;charset=utf-8" }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve, reject) => canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("the canvas gave no PNG"))), "image/png"));
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** Save `blob` through the browser's download (a click on a temporary link). */
export function download(name, blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
