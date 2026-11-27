/**
 * waterfallview.js: the Timing tab's waterfall, drawn as svg from a layout (waterfall.js).
 *
 * One row per step on a shared time axis; a nested step (one `structuring.intent` per intent
 * inside `structuring`) is an indented row under its parent, and a step's LLM calls are thin
 * marks in a lane under its bar. A bar is coloured by the kind of step (kinds.js, the same code
 * as the step cards). A dashed bar is a position the record does not hold (see waterfall.js);
 * its length is always the measured seconds.
 *
 * The figure exports as SVG and PNG through the same composer as the graphs (graphexport.js):
 * title, the figure, a legend, the stylesheet inside the file.
 */

import { h } from "./dom.js";
import { composeSvg, download, serializeSvg, svgEl, svgToPng } from "./graphexport.js";
import { ELEMENT_KINDS, kindColors, kindOfMeterStep } from "./kinds.js";
import { niceStep } from "./waterfall.js";

const LABEL_W = 250;           // the row labels
const PLOT_W = 700;            // the time axis
const PAD_R = 36;
const AXIS_H = 26;
const ROW_H = 20;
const CALL_H = 9;              // the lane of LLM calls under a bar

const clip = (text, n) => (text.length > n ? `${text.slice(0, n - 1)}…` : text);
const secs = (v) => (v < 0.01 && v > 0 ? "<0.01 s" : v < 10 ? `${v.toFixed(2)} s` : `${v.toFixed(1)} s`);

/** The text of a row's tooltip: the facts of the step and where its position comes from. */
function rowTip(row, kind) {
  const place = { measured: "start measured (first LLM call of the capture)", order: "start from the order of the steps",
    assumed: "start not recorded: placed at the start of its parent" }[row.placement];
  return [`${row.name}${row.detail ? ` (${row.detail})` : ""}`, `${secs(row.seconds)} from ${row.start.toFixed(2)} s`,
    `kind: ${kind.label}`, place, row.calls.length ? `${row.calls.length} LLM call${row.calls.length === 1 ? "" : "s"}` : null]
    .filter(Boolean).join("\n");
}

/** The text of a call's tooltip. */
function callTip(call) {
  const tokens = call.tokens_in !== undefined || call.tokens_out !== undefined
    ? `tokens in ${call.tokens_in ?? "-"}, out ${call.tokens_out ?? "-"}` : null;
  return [`LLM call: ${call.model || "?"}${call.label ? ` (${call.label})` : ""}`,
    `${secs(Number(call.seconds) || 0)} from ${call.started.toFixed(2)} s${call.placement === "order" ? " (start not recorded: after the previous call of the row)" : ""}`,
    tokens, call.ok === false ? "failed" : null].filter(Boolean).join("\n");
}

/** The rows to draw, flattened in display order, with the extra "discovery" row first. */
function flatten(layout) {
  const rows = [];
  if (layout.discovery > 0) {
    rows.push({ id: "discovery", name: "discovery", detail: "exploring the home before the pipeline", depth: 0, seconds: layout.discovery,
      start: 0, placement: "measured", calls: [], kindKey: "other" });
  }
  for (const row of layout.rows) {
    rows.push({ ...row, kindKey: kindOfMeterStep(row.name) });
    for (const child of row.children) rows.push({ ...child, kindKey: kindOfMeterStep(child.name) });
  }
  return rows;
}

/** The svg of the waterfall and its size: `{content, width, height, kinds}`. */
function drawContent(layout) {
  const rows = flatten(layout);
  const total = Math.max(layout.total, 0.001);
  const x = (t) => LABEL_W + (t / total) * PLOT_W;
  const content = svgEl("g", { class: "tw-content" });
  const body = svgEl("g", {});
  // 1. The rows: label, stripe, bar, calls. y grows with the row heights.
  let y = AXIS_H;
  for (const row of rows) {
    const kind = kindColors(row.kindKey);
    const rowH = ROW_H + (row.calls.length ? CALL_H + 2 : 0);
    if (rows.indexOf(row) % 2 === 0) body.append(svgEl("rect", { x: 0, y, width: LABEL_W + PLOT_W + PAD_R, height: rowH, fill: "#f8fafc" }));
    const label = svgEl("text", { x: 8 + row.depth * 16, y: y + 14, fill: "#111827", "font-size": 11.5, "font-weight": row.depth ? 400 : 700 },
      clip(row.name, 24), svgEl("tspan", { fill: "#6b7280", "font-weight": 400, "font-size": 10 }, row.detail ? `  ${clip(row.detail.replace(/^(kind: \w+, )?text: /, ""), 34)}` : ""));
    label.append(svgEl("title", {}, rowTip(row, kind)));
    body.append(label);
    const w = Math.max(1.5, (row.seconds / total) * PLOT_W);
    const bar = svgEl("rect", { class: `tw-bar tw-${row.placement}`, x: x(row.start), y: y + 3, width: w, height: ROW_H - 7, rx: 2,
      fill: kind.fill, stroke: kind.stroke, "stroke-width": 1.4, "stroke-dasharray": row.placement === "assumed" ? "4 3" : null },
    svgEl("title", {}, rowTip(row, kind)));
    body.append(bar);
    const inside = w > 52;
    body.append(svgEl("text", { x: inside ? x(row.start) + w - 4 : x(row.start) + w + 4, y: y + 13.5, "font-size": 10.5, fill: "#374151",
      "text-anchor": inside ? "end" : "start" }, secs(row.seconds)));
    for (const call of row.calls) {
      body.append(svgEl("rect", { class: "tw-call", x: x(call.started), y: y + ROW_H - 3, width: Math.max(1.2, ((Number(call.seconds) || 0) / total) * PLOT_W),
        height: CALL_H, fill: call.ok === false ? "#b91c1c" : ELEMENT_KINDS.llm.fill, stroke: "#ffffff", "stroke-width": 0.6 },
      svgEl("title", {}, callTip(call))));
    }
    y += rowH;
  }
  const height = y + 4;
  // 2. The axis and its gridlines (drawn first, so the bars sit on them), then the wall-time mark.
  const grid = svgEl("g", {});
  const step = niceStep(total);
  for (let t = 0; t <= total + 1e-9; t += step) {
    grid.append(svgEl("line", { x1: x(t), y1: AXIS_H - 4, x2: x(t), y2: height, stroke: "#e2e8f0", "stroke-width": 1 }),
      svgEl("text", { x: x(t), y: 14, "text-anchor": "middle", "font-size": 10, fill: "#6b7280" }, `${Number(t.toFixed(6))} s`));
  }
  content.append(grid, body);
  return { content, width: LABEL_W + PLOT_W + PAD_R, height, kinds: [...new Set(rows.map((r) => r.kindKey))],
    hasAssumed: rows.some((r) => r.placement === "assumed"), hasCalls: rows.some((r) => r.calls.length) };
}

/**
 * The waterfall of `layout` (from `buildWaterfall`): `{el, api}` where `api.exportSvg()` and
 * `api.exportPng()` are what the toolbar buttons call. `opts`: `title`, `subtitle`, `filename`.
 */
export function renderWaterfall(layout, opts = {}) {
  const fig = drawContent(layout);
  const view = svgEl("svg", { class: "gv-svg tw-svg", viewBox: `0 0 ${fig.width} ${fig.height}`, width: "100%",
    style: `max-width:${fig.width * 1.25}px`, role: "img", "aria-label": "timing waterfall" }, fig.content);
  const legend = () => [
    ...fig.kinds.map((key) => ({ type: "swatch", ...kindColors(key), strokeWidth: 1.4 })),
    ...(fig.hasCalls ? [{ type: "swatch", ...ELEMENT_KINDS.llm, strokeWidth: 1.4 }] : []),
    ...(fig.hasAssumed ? [{ type: "swatch", label: "dashed: start not recorded", fill: "#ffffff", stroke: "#64748b", strokeWidth: 1.4 }] : []),
  ];
  const exportRoot = () => composeSvg({ content: fig.content.cloneNode(true), width: fig.width, height: fig.height, legend: legend(),
    lines: [opts.title || "Timing waterfall", opts.subtitle || ""] });
  const api = {
    layout,
    exportSvg: () => serializeSvg(exportRoot()),
    async exportPng() {
      const root = exportRoot();
      return svgToPng(serializeSvg(root), Number(root.getAttribute("width")), Number(root.getAttribute("height")));
    },
  };
  const button = (label, title, onclick) => h("button", { class: "btn btn-small", title, onclick }, label);
  const base = opts.filename || "timing-waterfall";
  const toolbar = h("div", { class: "gv-toolbar" }, h("span", { class: "dim" }, "Export the waterfall:"), h("span", { class: "spacer" }),
    button("SVG", "download the figure as SVG", () => download(`${base}.svg`, new Blob([api.exportSvg()], { type: "image/svg+xml" }))),
    button("PNG", "download the figure as PNG", () => api.exportPng().then((blob) => download(`${base}.png`, blob))));
  const el = h("div", { class: "tw" }, toolbar, h("div", { class: "tw-stage" }, view),
    h("div", { class: "kind-legend" }, h("span", { class: "dim" }, "Legend: "),
      ...legend().map((item) => h("span", { class: "kind-key" },
        h("span", { class: "kind-swatch", style: `background:${item.fill};border-color:${item.stroke}${item.label.startsWith("dashed") ? ";border-style:dashed" : ""}` }),
        item.label))));
  el.graphApi = api;
  return { el, api };
}
