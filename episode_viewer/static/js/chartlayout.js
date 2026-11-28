/**
 * chartlayout.js: the geometry of the Metrics tab's charts (no DOM, so it runs under node).
 *
 * The drawing code (charts.js) only places marks where these functions say; the functions hold
 * the decisions that can go wrong silently: the scale of a rate axis, where a label may go,
 * which text colour a heat cell needs, how a stacked bar's segments are sized and how the
 * Pareto front is joined. One example: `stackLayout([{key:"a",value:3},{key:"b",value:1}], 200)`
 * gives two segments of 150 and 50 px.
 */

/** A linear map from `domain` to `range`; a flat domain maps to the middle of the range. */
export function linearScale(domain, range) {
  const [d0, d1] = domain;
  const [r0, r1] = range;
  return (v) => (d1 === d0 ? (r0 + r1) / 2 : r0 + ((v - d0) / (d1 - d0)) * (r1 - r0));
}

/** "Nice" tick values covering [lo, hi]: steps of 1, 2, 2.5 or 5 times a power of ten. */
export function niceTicks(lo, hi, count = 5) {
  if (!(hi > lo)) return [lo];
  const raw = (hi - lo) / Math.max(1, count);
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => s >= raw) || 10 * pow;
  const ticks = [];
  for (let t = Math.ceil(lo / step - 1e-9) * step; t <= hi + 1e-9; t += step) ticks.push(Number(t.toPrecision(12)));
  return ticks;
}

/**
 * The domain of a rate axis: 0 to 1 unless every interval lies in a narrow band, in which case
 * the axis starts at 0 anyway (a rate axis that does not start at zero hides the size of a gap),
 * and ends at the next 10% above the largest value.
 */
export function rateDomain(values) {
  const top = Math.max(0.1, ...values.filter((v) => typeof v === "number"));
  return [0, Math.min(1, Math.ceil(top * 10) / 10)];
}

// -- heat cells ---------------------------------------------------------------------------------------

/** One-hue sequential ramp, light to dark (the viewer's blue, steps 100 to 700). */
export const HEAT_RAMP = ["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7", "#3987e5",
  "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"];

/** Relative luminance of a "#rrggbb" colour (0 black, 1 white), for choosing the text colour. */
export function luminance(hex) {
  const channel = (i) => {
    const c = parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(0) + 0.7152 * channel(1) + 0.0722 * channel(2);
}

/**
 * The text colour that reads best on `fill`: near black above a luminance of 0.19 (where the contrast of
 * black and of white against the fill are equal), white below it.
 */
export function inkFor(fill) {
  return luminance(fill) > 0.19 ? "#0b0b0b" : "#ffffff";
}

/** The fill of a rate in [0, 1] and the ink that reads on it (dark on light fills, white on dark). */
export function heatColor(rate) {
  if (rate === null || rate === undefined || Number.isNaN(rate)) return { fill: "#f0efec", ink: "#52514e" };
  const at = Math.min(HEAT_RAMP.length - 1, Math.max(0, Math.round(rate * (HEAT_RAMP.length - 1))));
  const fill = HEAT_RAMP[at];
  return { fill, ink: inkFor(fill) };
}

// -- bars -------------------------------------------------------------------------------------------------

/**
 * The segments of a stacked bar `width` px long: `parts` is `[{key, value}]`, `total` the whole
 * (default: their sum). A segment keeps `gap` px of surface on its right, so neighbours are
 * separated by space, not by a border; one too thin to hold a label has `fits: false`.
 */
export function stackLayout(parts, width, { total = null, gap = 2, minLabel = 30 } = {}) {
  const whole = total === null ? parts.reduce((s, p) => s + (p.value || 0), 0) : total;
  let x = 0;
  return parts.map((part) => {
    const w = whole > 0 ? ((part.value || 0) / whole) * width : 0;
    const seg = { ...part, x, w: Math.max(0, w - gap), fits: w - gap >= minLabel };
    x += w;
    return seg;
  });
}

/**
 * A diverging bar around a centre line: `lost` runs left, `gained` right, both on the scale of
 * `max` (the largest count of the whole chart, so bars of different rows are comparable).
 */
export function divergingBar(gained, lost, max, half) {
  const unit = max > 0 ? half / max : 0;
  return { lostW: lost * unit, gainedW: gained * unit };
}

// -- scatter and the Pareto front ------------------------------------------------------------------------

/**
 * The step line of a Pareto front: the front points sorted by cost, joined by steps (a point
 * dominates everything above-right of it, so the boundary goes right then up). `points` carry
 * the backend's `pareto` flag; the front is not recomputed here.
 */
export function paretoSteps(points, x, y) {
  const front = points.filter((p) => p.pareto).sort((a, b) => a.cost - b.cost || b.pass_rate - a.pass_rate);
  const path = [];
  front.forEach((p, i) => {
    if (i > 0) path.push([x(p.cost), y(front[i - 1].pass_rate)]);
    path.push([x(p.cost), y(p.pass_rate)]);
  });
  return path;
}

/**
 * Label positions for the points of a scatter: the front points and the first `extra` others get
 * a label; a label that would overlap one already placed (within `minDy` px vertically and
 * `minDx` horizontally) is dropped, so the labels never pile up. `pts` are `{x, y, label, priority}`.
 */
export function placeLabels(pts, { minDx = 70, minDy = 12 } = {}) {
  const placed = [];
  for (const p of [...pts].sort((a, b) => (b.priority || 0) - (a.priority || 0))) {
    if (placed.every((q) => Math.abs(q.x - p.x) > minDx || Math.abs(q.y - p.y) > minDy)) placed.push(p);
  }
  return new Set(placed.map((p) => p.label));
}

/** The longest text of `labels` as an approximate pixel width at `size` px (no DOM to measure). */
export function textWidth(labels, size = 11) {
  return Math.ceil(Math.max(0, ...labels.map((l) => String(l).length)) * size * 0.56);
}

/** Clip a text to `n` characters with an ellipsis. */
export function clip(text, n) {
  const s = String(text ?? "");
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}
