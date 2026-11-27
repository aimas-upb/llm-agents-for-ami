/**
 * flowlayout.js: stable layouts for the plan graph and the pipeline graph (the second and third
 * graphs of backend_api.md, section 6). Like graphlayout.js there is no physics and no
 * randomness: the same graph always gets the same coordinates, so a slide and the live page
 * match. The output has the same shape, so graph.js draws all three kinds with one code path:
 *
 *   {nodes: Map id -> {x, y, w, h}, clusters: [{id, x, y, w, h}],
 *    edges: [{..., d, lx, ly, anchor, vertical, once}], width, height}
 *
 * Pipeline graph: a strip. Six columns, one per stage (segmentation, context, structuring,
 * planning, execution, reply); one lane (a cluster) per intent branch holding the four middle
 * stages, the lane's executed actions stacked in the execution column; segmentation on the left
 * and the reply on the right, each centred on all the lanes. Edges run left to right as straight
 * lines or elbows whose vertical part sits in the gap before the target column.
 *
 * Plan graph: one cluster per plan. The intent is the cluster's header bar; below it one row per
 * goal: the goal on the left, its predicates (guards) stacked under the row's first line in the
 * next column, and the goal's part of the plan tree as a chain to the right. The order between
 * goals (`after_goal` / `with_goal`) runs on rails in the left margin.
 */

const num = (v) => Math.round(v * 10) / 10;

// -- pipeline ---------------------------------------------------------------------------------

const PL = { w: 160, h: 52, gapX: 70, pad: 16, head: 26, headGap: 10, laneGap: 16, rowGap: 10 };
const STAGE_COLUMN = { segmentation: 0, context: 1, structuring: 2, planning: 3, execution: 4, reply: 5 };
const colX = (c) => c * (PL.w + PL.gapX);

/** A straight line when `a` and `b` are level, else an elbow whose vertical part is in the gap
 *  before `b` (so it never runs through a node of the columns in between). */
function elbow(a, b) {
  const sy = a.y + a.h / 2;
  const ty = b.y + b.h / 2;
  const sx = a.x + a.w;
  if (Math.abs(sy - ty) < 0.5) {
    return { d: `M${num(sx)},${num(sy)} H${num(b.x)}`, lx: (sx + b.x) / 2, ly: sy - 5, anchor: "middle" };
  }
  const mx = b.x - PL.gapX / 2;
  return { d: `M${num(sx)},${num(sy)} H${num(mx)} V${num(ty)} H${num(b.x)}`, lx: mx + 4, ly: ty - 5, anchor: "start" };
}

/** Place the lanes, then segmentation and the reply on the left and right. */
function layoutPipeline(graph) {
  const nodes = new Map();
  const clusters = [];
  const laneLeft = colX(1) - PL.pad;
  const laneWidth = colX(4) + PL.w + PL.pad - laneLeft;
  let y = 0;
  // 1. One lane per branch: the stages in their columns, the executed actions stacked.
  for (const lane of graph.nodes.filter((n) => n.kind === "branch")) {
    const members = graph.nodes.filter((n) => n.cluster === lane.id && n.kind !== "branch");
    const execs = members.filter((n) => n.kind === "execution");
    const contentH = Math.max(PL.h, execs.length * (PL.h + PL.rowGap) - PL.rowGap);
    const top = y + PL.pad + PL.head + PL.headGap;
    const laneH = top - y + contentH + PL.pad;
    clusters.push({ id: lane.id, x: laneLeft, y, w: laneWidth, h: laneH });
    nodes.set(lane.id, { x: laneLeft + PL.pad, y: y + PL.pad, w: laneWidth - 2 * PL.pad, h: PL.head });
    for (const n of members) {
      const column = STAGE_COLUMN[n.kind] ?? 3;
      const row = n.kind === "execution" ? execs.indexOf(n) : 0;
      const oy = n.kind === "execution" ? top + row * (PL.h + PL.rowGap) : top + (contentH - PL.h) / 2;
      nodes.set(n.id, { x: colX(column), y: oy, w: PL.w, h: PL.h });
    }
    y += laneH + PL.laneGap;
  }
  const total = Math.max(PL.h, y - PL.laneGap);
  // 2. Segmentation and the reply (no cluster) centred on the lanes; anything else in a row below.
  let strayX = 0;
  for (const n of graph.nodes) {
    if (nodes.has(n.id)) continue;
    const column = STAGE_COLUMN[n.kind];
    if (column === 0 || column === 5) nodes.set(n.id, { x: colX(column), y: (total - PL.h) / 2, w: PL.w, h: PL.h });
    else {
      nodes.set(n.id, { x: strayX, y: total + 30, w: PL.w, h: PL.h });
      strayX += PL.w + 12;
    }
  }
  const height = total + (strayX ? 30 + PL.h : 0);
  // 3. Edges.
  const edges = [];
  for (const e of graph.edges) {
    const a = nodes.get(e.source);
    const b = nodes.get(e.target);
    if (a && b) edges.push({ ...e, ...elbow(a, b), once: `${e.target}|${e.label}` });
  }
  return { nodes, clusters, edges, width: colX(5) + PL.w + 8, height: height + 8 };
}

// -- plan -------------------------------------------------------------------------------------

const PN = { goal: [280, 62], guard: [236, 62], action: [214, 46] };
const P = { gap: 56, pad: 16, head: 28, headGap: 22, rowGap: 22, clusterGap: 26, rail: 14, minW: 440 };
const ORDER = new Set(["after_goal", "with_goal"]);
const CHAIN = new Set(["plan", "then"]);

/** `{w, h}` of a plan node by kind. */
function sizeOf(kind) {
  const [w, h] = PN[kind] || PN.action;
  return { w, h };
}

/** The nodes of a chain: from the first `plan` edge of `head`, following `then`. */
function chainFrom(head, out, byId, taken) {
  const chain = [];
  let next = (out.get(head) || []).find((e) => e.label === "plan");
  while (next && byId.has(next.target) && !taken.has(next.target)) {
    taken.add(next.target);
    chain.push(byId.get(next.target));
    next = (out.get(next.target) || []).find((e) => e.label === "then");
  }
  return chain;
}

/** One plan's nodes placed at (ox, oy); returns the rects, the cluster box and the edge routes. */
function layoutOnePlan(root, members, edges, byId, out, ox, oy) {
  const nodes = new Map();
  const goals = members.filter((n) => n.kind === "goal");
  const goalEdges = edges.filter((e) => ORDER.has(e.label) && byId.get(e.source)?.cluster === root.id);
  const left = ox + P.pad + 12 + P.rail * Math.min(goalEdges.length, 5);
  const taken = new Set();
  // 1. What belongs to each row: a goal's predicates (first parent only) and its chain.
  const rows = goals.map((goal) => {
    const preds = (out.get(goal.id) || []).filter((e) => !CHAIN.has(e.label) && !ORDER.has(e.label))
      .map((e) => byId.get(e.target)).filter((n) => n && !taken.has(n.id));
    preds.forEach((n) => taken.add(n.id));
    return { head: goal, preds, chain: chainFrom(goal.id, out, byId, taken) };
  });
  const unowned = chainFrom(root.id, out, byId, taken);
  const loose = members.filter((n) => n.kind !== "goal" && !taken.has(n.id));
  const hasPreds = rows.some((r) => r.preds.length);
  const predX = left + PN.goal[0] + P.gap;
  const chainX = hasPreds ? predX + PN.guard[0] + P.gap : left + PN.goal[0] + P.gap;
  // 2. Place the rows under the header.
  let y = oy + P.pad + P.head + P.headGap;
  let right = ox + P.minW;
  const placeChain = (chain, x0, rowY) => chain.forEach((n, i) => {
    const s = sizeOf(n.kind);
    nodes.set(n.id, { x: x0 + i * (s.w + P.gap), y: rowY, ...s });
    right = Math.max(right, x0 + i * (s.w + P.gap) + s.w);
  });
  for (const row of rows) {
    const g = sizeOf("goal");
    nodes.set(row.head.id, { x: left, y, ...g });
    right = Math.max(right, left + g.w);
    placeChain(row.chain, chainX, y);
    row.preds.forEach((n, j) => {
      const s = sizeOf(n.kind);
      nodes.set(n.id, { x: predX, y: y + (j + 1) * (s.h + 10), ...s });
      right = Math.max(right, predX + s.w);
    });
    y += (1 + row.preds.length) * (g.h + 10) - 10 + P.rowGap;
  }
  if (unowned.length) {
    placeChain(unowned, left, y);
    y += PN.action[1] + P.rowGap;
  }
  if (loose.length) {
    placeChain(loose, left, y);
    y += PN.action[1] + P.rowGap;
  }
  const hasRows = rows.length || unowned.length || loose.length;
  const clusterW = right - ox + P.pad;
  const clusterH = (hasRows ? y - P.rowGap : y - P.headGap) - oy + P.pad;
  nodes.set(root.id, { x: ox + P.pad, y: oy + P.pad, w: clusterW - 2 * P.pad, h: P.head });
  return { nodes, cluster: { id: root.id, x: ox, y: oy, w: clusterW, h: clusterH }, left, goalEdges };
}

/** The route of one plan-graph edge, or null when an end has no rect. `placed` is the plan's
 *  layout (its rail margin and the goal-to-goal edges, whose rail depends on their order). */
function planRoute(edge, nodes, byId, placed) {
  const a = nodes.get(edge.source);
  const b = nodes.get(edge.target);
  if (!a || !b) return null;
  const from = byId.get(edge.source);
  // 1. Order between goals: out of the goal's left side, down a rail in the margin, into the other's.
  if (ORDER.has(edge.label)) {
    const rail = placed.goalEdges.findIndex((e) => e.source === edge.source && e.target === edge.target
      && e.label === edge.label);
    const rx = placed.cluster.x + P.pad + 4 + P.rail * Math.max(0, rail);
    const sy = a.y + a.h / 2;
    const ty = b.y + b.h / 2;
    return { d: `M${num(a.x)},${num(sy)} H${num(rx)} V${num(ty)} H${num(b.x)}`, lx: rx - 3, ly: (sy + ty) / 2,
      anchor: "middle", vertical: true };
  }
  // 2. The intent's own chain (elements no goal owns): straight down from the header.
  if (from.kind === "intent") {
    const x = b.x + b.w / 2;
    return { d: `M${num(x)},${num(a.y + a.h)} V${num(b.y)}`, lx: x + 5, ly: (a.y + a.h + b.y) / 2 + 3, anchor: "start" };
  }
  // 3. A goal's predicate (a role edge): down or up the goal's centre line, then across.
  if (!CHAIN.has(edge.label)) {
    const x = a.x + a.w / 2;
    const below = b.y + b.h / 2 > a.y + a.h / 2;
    const sy = below ? a.y + a.h : a.y;
    return { d: `M${num(x)},${num(sy)} V${num(b.y + b.h / 2)} H${num(b.x)}`, lx: b.x - 6, ly: b.y + b.h / 2 - 5, anchor: "end" };
  }
  // 4. A chain step (`plan`, `then`): straight along the row, else an elbow.
  const sy = a.y + a.h / 2;
  const ty = b.y + b.h / 2;
  if (Math.abs(sy - ty) < 0.5) {
    const lx = edge.label === "plan" ? a.x + a.w + 6 : (a.x + a.w + b.x) / 2;
    return { d: `M${num(a.x + a.w)},${num(sy)} H${num(b.x)}`, lx, ly: sy - 5, anchor: edge.label === "plan" ? "start" : "middle" };
  }
  const mx = b.x - P.gap / 2;
  return { d: `M${num(a.x + a.w)},${num(sy)} H${num(mx)} V${num(ty)} H${num(b.x)}`, lx: mx + 4, ly: ty - 5, anchor: "start" };
}

/** Lay out the plan graph: the plans' clusters stacked top to bottom. */
function layoutPlan(graph) {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const out = new Map();
  for (const e of graph.edges) {
    if (!out.has(e.source)) out.set(e.source, []);
    out.get(e.source).push(e);
  }
  const nodes = new Map();
  const clusters = [];
  const placedOf = new Map();
  let y = 0;
  let width = P.minW;
  for (const root of graph.nodes.filter((n) => n.kind === "intent")) {
    const members = graph.nodes.filter((n) => n.cluster === root.id && n.kind !== "intent");
    const placed = layoutOnePlan(root, members, graph.edges, byId, out, 0, y);
    for (const [id, r] of placed.nodes) nodes.set(id, r);
    clusters.push(placed.cluster);
    placedOf.set(root.id, placed);
    width = Math.max(width, placed.cluster.w);
    y += placed.cluster.h + P.clusterGap;
  }
  const edges = [];
  for (const e of graph.edges) {
    const placed = placedOf.get(byId.get(e.source)?.cluster);
    const routed = placed && planRoute(e, nodes, byId, placed);
    if (routed) edges.push({ ...e, ...routed, once: `${e.source}|${e.target}|${e.label}` });
  }
  return { nodes, clusters, edges, width: width + 8, height: Math.max(60, y - P.clusterGap) + 8 };
}

// -- public ----------------------------------------------------------------------------------

/** Lay out a plan or a pipeline graph (`graph.kind`); see the file header for the shapes. */
export function layoutFlow(graph) {
  return graph.kind === "plan" ? layoutPlan(graph) : layoutPipeline(graph);
}
