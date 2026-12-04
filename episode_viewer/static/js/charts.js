/**
 * charts.js: the Metrics tab's charts as svg, and the frame that gives each one its title,
 * legend and SVG / PNG export.
 *
 * Every chart is two steps: a `...Fig()` function draws the marks and returns a figure
 * `{content, width, height, legend}` (a `<g>` and its size), and `chartFrame(fig, opts)` wraps
 * it in the page: toolbar, responsive svg, legend. The export is the v2 one (graphexport.js
 * `composeSvg`: title block, the figure, a legend, the stylesheet inside the file), so an
 * exported chart opens on its own in a browser or a slide. Colours are attributes on the
 * marks, never classes, for the same reason.
 *
 * Reading rules the figures follow (they are what makes a chart honest, not decoration):
 * a dot always has its interval and its n written next to it; a rate axis starts at 0; the
 * do-nothing floor is a dashed line and only on the pass-rate charts that are drawn per case;
 * a flagged run is a hollow dot, never a different colour alone; identity is by position and
 * label (20 runs cannot have 20 colours), colour only encodes the kind of thing (stage, gained
 * or lost, a rate's magnitude); a clickable mark has a 24 px hit area and a keyboard focus.
 */

import { h } from "./dom.js";
import { composeSvg, download, serializeSvg, svgEl, svgToPng } from "./graphexport.js";
import { clip, divergingBar, linearScale, niceTicks, paretoSteps, placeLabels, stackLayout, textWidth,
  heatColor, rateDomain } from "./chartlayout.js";
import { fmtCi, fmtDelta, fmtN, fmtNum, fmtP, fmtPct } from "./metricsfmt.js";
import { runShort } from "./names.js";

// -- the palette (the viewer's reference palette, validated slots in fixed order) ----------------------

export const INK = "#0b0b0b";
export const INK2 = "#52514e";
export const MUTED = "#898781";
export const GRID = "#e1e0d9";
export const AXIS = "#c3c2b7";
export const SURFACE = "#ffffff";
export const BLUE = "#2a78d6";
export const BLUE_DARK = "#184f95";
export const RED = "#e34948";
export const RED_DARK = "#8c1d1d";
export const NEUTRAL = "#f0efec";
/** Categorical slots 1 to 8, in the fixed order (a 9th series is folded, never a new hue). */
export const SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"];

const FONT = 11;

// -- helpers shared by the figures ---------------------------------------------------------------------

/** A text element in the chart's ink (text never wears a data colour). */
function text(x, y, content, { size = FONT, anchor = "start", fill = INK, weight = 400 } = {}) {
  return svgEl("text", { x, y, "font-size": size, "text-anchor": anchor, fill, "font-weight": weight }, content);
}

/**
 * Make `el` a mark: a tooltip (native svg title, the text is the whole number set of the mark),
 * and, when `onClick` is given, a pointer, a keyboard focus and Enter / Space to activate.
 * `hit` is an invisible larger element that carries the click when the mark itself is small.
 */
function mark(el, { tip = null, onClick = null } = {}) {
  if (tip) el.append(svgEl("title", {}, tip));
  if (onClick) {
    el.classList.add("mc-click");
    el.setAttribute("tabindex", "0");
    el.setAttribute("role", "button");
    el.addEventListener("click", onClick);
    el.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onClick(event); }
    });
  }
  return el;
}

/** A row-label text clipped to `n` characters, with the full label as its tooltip. */
function rowLabel(x, y, label, n) {
  const el = text(x, y, clip(label, n), { anchor: "end", weight: 600 });
  el.append(svgEl("title", {}, label));
  return el;
}

/**
 * The row-label gutter of a chart: at least `min` px, as wide as the longest label needs (bold, about 6.2 px a
 * character), at most 340 px; `chars` is how many characters then fit before a label is clipped (its tooltip
 * keeps the whole text). The rows carry run names, which are longer than the labels they replaced.
 */
export function gutter(labels, min) {
  const width = Math.min(340, Math.max(min, Math.ceil(Math.max(0, ...labels.map((l) => String(l).length)) * 6.2) + 18));
  return { width, chars: Math.floor((width - 14) / 6.2) };
}

/** The x axis of a rate or value chart: hairline gridlines, tick labels at the top, a baseline. */
function xAxis(content, x, ticks, top, bottom, format) {
  for (const t of ticks) {
    content.append(svgEl("line", { x1: x(t), y1: top, x2: x(t), y2: bottom, stroke: GRID, "stroke-width": 1 }),
      text(x(t), top - 6, format(t), { size: 10, anchor: "middle", fill: MUTED }));
  }
  content.append(svgEl("line", { x1: x(ticks[0]), y1: top, x2: x(ticks[0]), y2: bottom, stroke: AXIS, "stroke-width": 1 }));
}

// -- dot plot with intervals ----------------------------------------------------------------------------

const DOT = { label: 230, plot: 440, text: 270, row: 26, group: 22, axis: 26 };

/**
 * A dot plot with 95% interval bars. `rows`: `{label, value, lo, hi, n, floor, flagged, group, onClick,
 * tip, valueText}`; a row with a `group` different from the previous row's starts a titled band.
 * `floor` (a rate) draws the do-nothing floor as a dashed line across that row. The right-hand
 * text always shows the value, the interval (when the dataset has one) and n.
 * `opts`: `domain` (default 0..1 rate), `format` (axis text), `floorLegend`.
 */
export function dotPlotFig(rows, opts = {}) {
  // The axis must hold the floors too: a floor line outside the axis would be drawn over the text column.
  const domain = opts.domain || rateDomain(rows.flatMap((r) => [r.value, r.hi, r.floor]));
  const format = opts.format || ((t) => fmtPct(t, 0));
  const { width: L, chars } = gutter(rows.map((r) => r.label), DOT.label);
  const x = linearScale(domain, [L, L + DOT.plot]);
  const width = L + DOT.plot + DOT.text;
  const content = svgEl("g", {});
  const body = svgEl("g", {});
  // 1. The rows, top to bottom; a new group adds a heading band.
  let y = DOT.axis;
  let group = null;
  rows.forEach((row) => {
    if (row.group !== undefined && row.group !== group) {
      group = row.group;
      body.append(text(8, y + 15, group, { size: 11.5, weight: 700, fill: INK2 }));
      y += DOT.group;
    }
    const cy = y + DOT.row / 2;
    body.append(rowLabel(L - 10, cy + 4, row.label, chars));
    if (row.floor !== null && row.floor !== undefined) {
      body.append(svgEl("line", { x1: x(row.floor), y1: y + 1, x2: x(row.floor), y2: y + DOT.row - 1, stroke: INK2,
        "stroke-width": 1.8, "stroke-dasharray": "4 3" }, svgEl("title", {}, `do-nothing floor ${fmtPct(row.floor)}`)));
    }
    const g = svgEl("g", { class: "mc-dot" });
    if (row.lo !== null && row.lo !== undefined && row.hi !== null && row.hi !== undefined) {
      g.append(svgEl("line", { x1: x(row.lo), y1: cy, x2: x(row.hi), y2: cy, stroke: BLUE, "stroke-width": 2, "stroke-linecap": "round" }),
        svgEl("line", { x1: x(row.lo), y1: cy - 4, x2: x(row.lo), y2: cy + 4, stroke: BLUE, "stroke-width": 2 }),
        svgEl("line", { x1: x(row.hi), y1: cy - 4, x2: x(row.hi), y2: cy + 4, stroke: BLUE, "stroke-width": 2 }));
    }
    // A flagged run is a hollow dot: colour is never the only signal.
    g.append(svgEl("circle", { cx: x(row.value), cy, r: 5.5, fill: row.flagged ? SURFACE : BLUE, stroke: row.flagged ? BLUE : SURFACE,
      "stroke-width": 2 }));
    g.append(svgEl("circle", { cx: x(row.value), cy, r: 12, fill: "transparent" }));
    mark(g, { tip: row.tip || `${row.label}: ${row.valueText || fmtPct(row.value)} ${fmtCi(row.lo, row.hi)} ${fmtN(row.n)}`, onClick: row.onClick });
    body.append(g);
    body.append(text(L + DOT.plot + 12, cy + 4, row.valueText || `${fmtPct(row.value)} ${fmtCi(row.lo, row.hi)}  ${fmtN(row.n)}`, { size: 10.5, fill: INK2 }));
    y += DOT.row;
  });
  const height = y + 6;
  xAxis(content, x, niceTicks(domain[0], domain[1], 5), DOT.axis - 2, height - 4, format);
  content.append(body);
  const legend = [{ type: "swatch", label: "dot: value; bar: 95% interval", fill: BLUE, stroke: BLUE, strokeWidth: 1.4 }];
  if (rows.some((r) => r.flagged)) legend.push({ type: "swatch", label: "hollow: flagged run (partial or other episode set)", fill: SURFACE, stroke: BLUE, strokeWidth: 1.4 });
  if (rows.some((r) => r.floor !== null && r.floor !== undefined)) legend.push({ type: "swatch", label: opts.floorLegend || "dashed line: do-nothing floor", fill: SURFACE, stroke: INK2, strokeWidth: 1.4 });
  return { content, width, height, legend };
}

// -- heatmap ----------------------------------------------------------------------------------------------

/**
 * A run x category heatmap. `rows`: `{label, flagged}`; `cols`: `{value, label}`; `cell(ri, ci)` is the
 * backend cell `{n, scored, passed, infra, rate, ci_low, ci_high}` or null. The fill is the pass rate on a
 * one-hue ramp, and each cell also writes the rate and its n, so colour is never the only carrier.
 * `onClick(ri, ci, cell)` makes a cell a drill-down.
 */
export function heatmapFig(rows, cols, cell, onClick) {
  const cw = cols.length > 12 ? 62 : 100;
  const ch = 38;
  const { width: left, chars } = gutter(rows.map((r) => r.label), 190);
  const top = 34;
  const width = left + cols.length * cw + 10;
  const content = svgEl("g", {});
  cols.forEach((col, ci) => {
    const t = text(left + ci * cw + cw / 2, top - 10, clip(col.label, Math.floor(cw / 6.2)), { size: 10.5, anchor: "middle", weight: 600 });
    t.append(svgEl("title", {}, col.label));
    content.append(t);
  });
  rows.forEach((row, ri) => {
    const y = top + ri * ch;
    content.append(rowLabel(left - 10, y + ch / 2 + 4, row.label, chars));
    cols.forEach((col, ci) => {
      const c = cell(ri, ci);
      const g = svgEl("g", {});
      if (!c) {
        g.append(svgEl("rect", { x: left + ci * cw, y, width: cw - 2, height: ch - 2, fill: NEUTRAL }),
          text(left + ci * cw + cw / 2, y + ch / 2 + 3, "no episodes", { size: 9, anchor: "middle", fill: MUTED }));
        content.append(g);
        return;
      }
      const { fill, ink } = c.scored ? heatColor(c.rate) : { fill: NEUTRAL, ink: INK2 };
      g.append(svgEl("rect", { x: left + ci * cw, y, width: cw - 2, height: ch - 2, rx: 3, fill, stroke: row.flagged ? INK2 : "none",
        "stroke-dasharray": row.flagged ? "3 2" : null }),
      text(left + ci * cw + cw / 2, y + 16, c.scored ? fmtPct(c.rate, 0) : "-", { size: 12, anchor: "middle", fill: ink, weight: 700 }),
      text(left + ci * cw + cw / 2, y + 29, c.scored ? `n=${c.scored}${c.infra ? "*" : ""}` : `${c.infra} infra, none scored`, { size: 9.5, anchor: "middle", fill: ink }));
      mark(g, { tip: `${row.label} / ${col.label}: ${fmtPct(c.rate)} ${fmtCi(c.ci_low, c.ci_high)} passed ${c.passed} of ${c.scored} scored`
        + `${c.infra ? `; ${c.infra} infrastructure failures left out` : ""} (${c.n} episodes)`, onClick: onClick ? () => onClick(ri, ci, c) : null });
      content.append(g);
    });
  });
  const legend = [0, 0.25, 0.5, 0.75, 1].map((r) => ({ type: "swatch", label: `${100 * r}% passed`, fill: heatColor(r).fill, stroke: heatColor(r).fill }));
  legend.push({ type: "swatch", label: "n = scored episodes; * = infrastructure failures left out", fill: SURFACE, stroke: MUTED });
  return { content, width, height: top + rows.length * ch + 6, legend };
}

// -- stacked bars -----------------------------------------------------------------------------------------

const BAR = { label: 190, plot: 520, text: 200, row: 30, axis: 8, thick: 20 };

/**
 * Horizontal stacked bars. `rows`: `{label, parts: [{key, value, text, color, tip, onClick}], note, flagged}`;
 * with `scaleMax` every bar uses the same scale (absolute values, e.g. seconds), without it each bar is its own
 * 100% (shares). A segment carries its label only when the text fits; the legend and the tooltip carry
 * the rest. Segments are separated by a 2 px gap of surface, not by a border.
 */
export function stackedBarsFig(rows, { scaleMax = null, legend = [] } = {}) {
  const { width: LB, chars } = gutter(rows.map((r) => r.label), BAR.label);
  const width = LB + BAR.plot + BAR.text;
  const content = svgEl("g", {});
  rows.forEach((row, i) => {
    const y = BAR.axis + i * BAR.row;
    content.append(rowLabel(LB - 10, y + BAR.row / 2 + 4, row.label, chars));
    const segs = stackLayout(row.parts, BAR.plot, scaleMax ? { total: scaleMax } : {});
    let end = 0;
    segs.forEach((seg) => {
      if (seg.w <= 0) return;
      // A label goes inside only when its text fits with padding; otherwise the legend and tooltip carry it.
      seg.fits = seg.w >= textWidth([seg.text || ""], 10) + 14;
      const g = svgEl("g", {});
      g.append(svgEl("rect", { x: LB + seg.x, y: y + (BAR.row - BAR.thick) / 2, width: seg.w, height: BAR.thick, rx: 3, fill: seg.color }));
      if (seg.fits && seg.text) g.append(text(LB + seg.x + seg.w / 2, y + BAR.row / 2 + 4, seg.text, { size: 10, anchor: "middle", fill: seg.ink || INK, weight: 600 }));
      mark(g, { tip: seg.tip, onClick: seg.onClick });
      content.append(g);
      end = seg.x + seg.w;
    });
    content.append(text(LB + BAR.plot + 12, y + BAR.row / 2 + 4, row.note || "", { size: 10.5, fill: INK2 }));
  });
  return { content, width, height: BAR.axis + rows.length * BAR.row + 6, legend };
}

// -- scatter with the Pareto front ------------------------------------------------------------------------

/**
 * Cost against pass rate. `points`: the backend's `{run, cost, pass_rate, ci_low, ci_high, scored, pareto, flags}`.
 * The front is drawn as a step line and its points filled; the others are hollow. Labels go on the front
 * points first and are dropped where they would overlap. `opts`: `costName`, `costFormat`, `onPoint(point)`.
 */
export function scatterFig(points, opts = {}) {
  const [W, H, L, T, R, B] = [820, 400, 64, 16, 40, 52];
  const xMax = Math.max(...points.map((p) => p.cost)) * 1.08 || 1;
  const yDom = rateDomain(points.map((p) => p.ci_high ?? p.pass_rate));
  const x = linearScale([0, xMax], [L, W - R]);
  const y = linearScale(yDom, [H - B, T]);
  const content = svgEl("g", {});
  // 1. Gridlines and axis labels (the axes are the only scales; points are labelled selectively).
  for (const t of niceTicks(0, yDom[1], 5)) {
    content.append(svgEl("line", { x1: L, y1: y(t), x2: W - R, y2: y(t), stroke: GRID }), text(L - 8, y(t) + 4, fmtPct(t, 0), { size: 10, anchor: "end", fill: MUTED }));
  }
  const costFormat = opts.costFormat || fmtNum;
  for (const t of niceTicks(0, xMax, 6)) {
    content.append(svgEl("line", { x1: x(t), y1: T, x2: x(t), y2: H - B, stroke: GRID }), text(x(t), H - B + 16, costFormat(t), { size: 10, anchor: "middle", fill: MUTED }));
  }
  content.append(svgEl("line", { x1: L, y1: H - B, x2: W - R, y2: H - B, stroke: AXIS }), svgEl("line", { x1: L, y1: T, x2: L, y2: H - B, stroke: AXIS }),
    text((L + W - R) / 2, H - 10, opts.costName || "cost", { anchor: "middle", fill: INK2, size: 11.5 }),
    svgEl("text", { transform: `translate(14,${(T + H - B) / 2}) rotate(-90)`, "text-anchor": "middle", "font-size": 11.5, fill: INK2 }, "pass rate (scored episodes)"));
  // 2. The front as a 2 px step line, then the points over it.
  const steps = paretoSteps(points, x, y);
  if (steps.length > 1) content.append(svgEl("polyline", { points: steps.map((p) => p.join(",")).join(" "), fill: "none", stroke: BLUE, "stroke-width": 2, opacity: 0.55, "stroke-linejoin": "round" }));
  const labelled = placeLabels(points.map((p) => ({ x: x(p.cost), y: y(p.pass_rate), label: p.run, priority: p.pareto ? 2 : 1 })), { minDx: 200 });
  for (const p of points) {
    const g = svgEl("g", {});
    if (p.ci_low !== null && p.ci_low !== undefined) g.append(svgEl("line", { x1: x(p.cost), y1: y(p.ci_low), x2: x(p.cost), y2: y(p.ci_high), stroke: BLUE, "stroke-width": 1.5, opacity: 0.6 }));
    const flagged = p.flags && p.flags.length;
    g.append(svgEl("circle", { cx: x(p.cost), cy: y(p.pass_rate), r: 5.5, fill: p.pareto && !flagged ? BLUE : SURFACE, stroke: BLUE, "stroke-width": 2 }),
      svgEl("circle", { cx: x(p.cost), cy: y(p.pass_rate), r: 12, fill: "transparent" }));
    mark(g, { tip: `${runShort(p.run)}: ${fmtPct(p.pass_rate)} ${fmtCi(p.ci_low, p.ci_high)} ${fmtN(p.scored)}; ${opts.costName || "cost"} ${costFormat(p.cost)}${p.pareto ? "; on the Pareto front" : ""}${flagged ? "; flagged run" : ""}`,
      onClick: opts.onPoint ? () => opts.onPoint(p) : null });
    content.append(g);
    if (labelled.has(p.run)) content.append(text(x(p.cost) + 9, y(p.pass_rate) - 8, `${runShort(p.run)}  n=${p.scored}`, { size: 10, fill: INK2 }));
  }
  const legend = [{ type: "swatch", label: "filled: on the Pareto front (nothing is cheaper and better)", fill: BLUE, stroke: BLUE, strokeWidth: 1.4 },
    { type: "swatch", label: "hollow: beaten, or a flagged run", fill: SURFACE, stroke: BLUE, strokeWidth: 1.4 }];
  return { content, width: W, height: H, legend };
}

// -- gained / lost ----------------------------------------------------------------------------------------

const FLIP = { label: 190, half: 230, text: 360, row: 30, axis: 22 };

/**
 * Diverging bars of a paired comparison: `lost` to the left (red), `gained` to the right (blue), on one
 * shared scale. `rows`: `{label, gained, lost, delta, pText, n, flagged, onGained, onLost}`. The right text
 * gives the change in pass rate, McNemar's p (always marked uncorrected) and n (episodes both scored).
 */
export function flipBarsFig(rows) {
  const max = Math.max(1, ...rows.flatMap((r) => [r.gained, r.lost]));
  const { width: LB, chars } = gutter(rows.map((r) => r.label), FLIP.label);
  const mid = LB + FLIP.half;
  const width = LB + 2 * FLIP.half + FLIP.text;
  const content = svgEl("g", {});
  content.append(text(mid - 8, 14, "lost: baseline passed, run failed", { size: 10, anchor: "end", fill: INK2 }), text(mid + 8, 14, "gained: baseline failed, run passed", { size: 10, fill: INK2 }));
  rows.forEach((row, i) => {
    const y = FLIP.axis + i * FLIP.row;
    const { lostW, gainedW } = divergingBar(row.gained, row.lost, max, FLIP.half - 46);
    content.append(rowLabel(LB - 10, y + FLIP.row / 2 + 4, row.label, chars));
    const lost = svgEl("g", {}, svgEl("rect", { x: mid - lostW - 1, y: y + 5, width: Math.max(lostW, 1.5), height: FLIP.row - 12, rx: 3, fill: RED }), svgEl("rect", { x: mid - FLIP.half, y, width: FLIP.half, height: FLIP.row, fill: "transparent" }));
    const gained = svgEl("g", {}, svgEl("rect", { x: mid + 1, y: y + 5, width: Math.max(gainedW, 1.5), height: FLIP.row - 12, rx: 3, fill: BLUE }), svgEl("rect", { x: mid, y, width: FLIP.half, height: FLIP.row, fill: "transparent" }));
    mark(lost, { tip: `${row.label}: lost ${row.lost} episodes (${fmtN(row.n)})`, onClick: row.onLost });
    mark(gained, { tip: `${row.label}: gained ${row.gained} episodes (${fmtN(row.n)})`, onClick: row.onGained });
    content.append(lost, gained,
      text(mid - lostW - 6, y + FLIP.row / 2 + 4, String(row.lost), { size: 10.5, anchor: "end", weight: 700 }),
      text(mid + gainedW + 6, y + FLIP.row / 2 + 4, String(row.gained), { size: 10.5, weight: 700 }),
      text(LB + 2 * FLIP.half + 14, y + FLIP.row / 2 + 4, `change ${fmtDelta(row.delta)}; ${fmtP(row.pText)}; ${fmtN(row.n)}`, { size: 10.5, fill: INK2 }));
  });
  content.append(svgEl("line", { x1: mid, y1: FLIP.axis - 4, x2: mid, y2: FLIP.axis + rows.length * FLIP.row, stroke: AXIS, "stroke-width": 1 }));
  return { content, width, height: FLIP.axis + rows.length * FLIP.row + 6,
    legend: [{ type: "swatch", label: "lost", fill: RED, stroke: RED }, { type: "swatch", label: "gained", fill: BLUE, stroke: BLUE }] };
}

/** Three-stop one-hue ramp: `t` in [0,1] from light (the neutral) through `mid` to `dark`. */
function rampColor(mid, dark, t) {
  const mix = (a, b, f) => {
    const c = (hex, i) => parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16);
    return `#${[0, 1, 2].map((i) => Math.round(c(a, i) + (c(b, i) - c(a, i)) * f).toString(16).padStart(2, "0")).join("")}`;
  };
  return t < 0.5 ? mix(NEUTRAL, mid, t * 2) : mix(mid, dark, (t - 0.5) * 2);
}

/**
 * The flips matrix of one category: a row per value, a `gained` and a `lost` cell (count, shaded by the
 * largest count of the matrix), and the net. `rows`: `{value, gained, lost}`. `onClick(value, direction)`
 * opens the episodes of that cell, both arms' replays included.
 */
export function flipMatrixFig(rows, onClick) {
  const max = Math.max(1, ...rows.flatMap((r) => [r.gained, r.lost]));
  const [left, cw, ch, top] = [210, 84, 28, 30];
  const content = svgEl("g", {});
  content.append(text(left + cw / 2, top - 10, "lost", { size: 10.5, anchor: "middle", weight: 600 }), text(left + 1.5 * cw, top - 10, "gained", { size: 10.5, anchor: "middle", weight: 600 }),
    text(left + 2 * cw + 20, top - 10, "net (gained - lost)", { size: 10.5, weight: 600 }));
  rows.forEach((row, i) => {
    const y = top + i * ch;
    content.append(rowLabel(left - 10, y + ch / 2 + 4, row.value, 32));
    [["lost", row.lost, RED, RED_DARK], ["gained", row.gained, BLUE, BLUE_DARK]].forEach(([direction, count, mid, dark], k) => {
      const fill = rampColor(mid, dark, count / max);
      const ink = count / max > 0.45 ? "#ffffff" : INK;
      const g = svgEl("g", {}, svgEl("rect", { x: left + k * cw, y, width: cw - 2, height: ch - 2, rx: 3, fill }),
        text(left + k * cw + cw / 2, y + ch / 2 + 4, String(count), { size: 12, anchor: "middle", fill: ink, weight: 700 }));
      mark(g, { tip: `${row.value}: ${direction} ${count} episodes`, onClick: onClick ? () => onClick(row.value, direction) : null });
      content.append(g);
    });
    const net = row.gained - row.lost;
    content.append(text(left + 2 * cw + 20, y + ch / 2 + 4, `${net > 0 ? "+" : ""}${net}`, { size: 11, fill: INK2 }));
  });
  return { content, width: left + 2 * cw + 150, height: top + rows.length * ch + 6,
    legend: [{ type: "swatch", label: "gained (blue)", fill: rampColor(BLUE, BLUE_DARK, 0.7), stroke: BLUE_DARK },
      { type: "swatch", label: "lost (red); in both, darker = more episodes", fill: rampColor(RED, RED_DARK, 0.7), stroke: RED_DARK }] };
}

// -- grouped bars -------------------------------------------------------------------------------------------

/**
 * Horizontal grouped bars: a row per `key`, one thin bar per series (a run, or in/out tokens).
 * `rows`: `{label, bars: [{series, value, text, tip}]}`; `series`: `{key, label, color}` in fixed slot order.
 * `format` writes a value at the bar's tip. One scale for the whole chart.
 */
export function groupedBarsFig(rows, series, format = fmtNum) {
  const max = Math.max(1e-9, ...rows.flatMap((r) => r.bars.map((b) => b.value || 0)));
  const label = Math.min(230, Math.max(120, textWidth(rows.map((r) => r.label), 11) + 16));  // rows are counters here, not runs
  const [plot, bh, gap] = [420, 11, 2];
  const content = svgEl("g", {});
  let y = 6;
  rows.forEach((row) => {
    const rowH = row.bars.length * (bh + gap) + 8;
    content.append(rowLabel(label - 10, y + rowH / 2 + 3, row.label, 34));
    row.bars.forEach((bar, k) => {
      const w = (bar.value / max) * plot;
      const color = series.find((s) => s.key === bar.series)?.color || BLUE;
      const g = svgEl("g", {}, svgEl("rect", { x: label, y: y + 4 + k * (bh + gap), width: Math.max(w, 1.5), height: bh, rx: 2.5, fill: color }),
        svgEl("rect", { x: label, y: y + 4 + k * (bh + gap) - 1, width: plot, height: bh + 2, fill: "transparent" }));
      mark(g, { tip: bar.tip || `${row.label} / ${bar.series}: ${format(bar.value)}` });
      content.append(g, text(label + w + 6, y + 4 + k * (bh + gap) + bh - 1.5, bar.text || format(bar.value), { size: 9.5, fill: INK2 }));
    });
    y += rowH;
  });
  return { content, width: label + plot + 90, height: y + 4, legend: series.map((s) => ({ type: "swatch", label: s.label, fill: s.color, stroke: s.color })) };
}

// -- the frame -----------------------------------------------------------------------------------------------

/**
 * The chart in the page: a toolbar (title, optional extra buttons, SVG and PNG export), the responsive
 * svg, the legend and a one-line footnote. Returns `{el, api}`; `el.graphApi = api` (as the
 * waterfall does) and `api.exportSvg()` / `api.exportPng()` are what the toolbar buttons call, so a test
 * can export without clicking. `opts`: `id`, `title`, `subtitle`, `filename`, `footnote`, `extra` (nodes).
 */
export function chartFrame(fig, opts = {}) {
  // A chart shrinks with the window down to 90% of its drawn size; a wide one (a heatmap of 37 homes) keeps its
  // size and scrolls inside its frame, because text at half size is not readable.
  const minWidth = fig.width > 1100 ? fig.width : Math.round(fig.width * 0.9);
  const view = svgEl("svg", { class: "gv-svg mc-svg", viewBox: `0 0 ${fig.width} ${fig.height}`, width: "100%",
    style: `max-width:${Math.round(fig.width * 1.3)}px;min-width:${minWidth}px`, role: "img", "aria-label": opts.title || "chart" }, fig.content);
  const exportRoot = () => composeSvg({ content: fig.content.cloneNode(true), width: fig.width, height: fig.height, legend: fig.legend,
    lines: [opts.title || "Metrics chart", opts.subtitle || ""] });
  const api = {
    fig,
    exportSvg: () => serializeSvg(exportRoot()),
    async exportPng() {
      const root = exportRoot();
      return svgToPng(serializeSvg(root), Number(root.getAttribute("width")), Number(root.getAttribute("height")));
    },
  };
  const base = opts.filename || "metrics-chart";
  const button = (label, title, onclick) => h("button", { class: "btn btn-small", title, onclick }, label);
  const toolbar = h("div", { class: "gv-toolbar" }, h("b", {}, opts.title || ""), opts.subtitle ? h("span", { class: "dim" }, opts.subtitle) : null,
    h("span", { class: "spacer" }), opts.extra || null,
    button("SVG", "download the chart as SVG", () => download(`${base}.svg`, new Blob([api.exportSvg()], { type: "image/svg+xml" }))),
    button("PNG", "download the chart as PNG", () => api.exportPng().then((blob) => download(`${base}.png`, blob))));
  const el = h("div", { class: "mchart", "data-chart": opts.id || base }, toolbar, h("div", { class: "mc-stage" }, view),
    h("div", { class: "kind-legend" }, h("span", { class: "dim" }, "Legend: "),
      ...fig.legend.map((item) => h("span", { class: "kind-key" },
        h("span", { class: "kind-swatch", style: `background:${item.fill};border-color:${item.stroke}` }), item.label))),
    opts.footnote ? h("p", { class: "hint mc-foot" }, opts.footnote) : null);
  el.graphApi = api;
  return { el, api };
}
