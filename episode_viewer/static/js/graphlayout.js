/**
 * graphlayout.js: a stable, layered layout for the context graph (no physics, no randomness:
 * the same graph always gets the same coordinates, so a slide and the live page match).
 *
 * Input is the backend's Graph envelope (backend_api.md, section 6): nodes with `kind`,
 * `parent` and `cluster`, edges with `source`, `target`, `label`. Output is plain data:
 *
 *   {nodes: Map id -> {x, y, w, h}, clusters: [{id, x, y, w, h}], edges: [{..., d, lx, ly, rail}],
 *    width, height}
 *
 * The layers, top to bottom:
 *
 *   home         one node, top left; a rail down the left margin and one bus line per shelf
 *                of rooms carry its `contains` edges
 *   rooms        each room is a CLUSTER (a box) with its room node as the header; clusters are
 *                packed in shelves (rows) of about equal width
 *   devices      inside a cluster, in rows below the header; the room's edges run along a rail
 *                on the cluster's left and a bus line above each row (a tree, no crossings)
 *   detail       with the detailed layer, a device becomes a block: the device on top, its
 *                actions in the left column, its properties in the right column (ordered by
 *                the action that acts upon them); a room's environment is one more block with
 *                its variables in a column
 *
 * Edges are routed on rails and buses where that avoids crossing nodes; the few edges that
 * must cross (an action affecting a variable of another block) are smooth curves.
 */

const SIZE = {
  home: [170, 38], room: [170, 30], device: [176, 46],
  action: [128, 24], property: [128, 24], environment: [150, 34], variable: [150, 24],
};
const PAD = 16;            // inside a cluster box
const SHELF_GAP = 44;      // between rows of clusters (the home's bus line runs in it)
const CLUSTER_GAP = 26;
const ROW_PITCH = 28;      // one action / property / variable row
const BLOCK_GAP = 34;      // between detail blocks (rails run in it)
const COL_GAP = 44;        // between a block's action and property columns
const LEFT = 44;           // the margin the home's rail runs in

/** Group `items` by `key(item)`, keeping the input order inside each group. */
function groupBy(items, key) {
  const groups = new Map();
  for (const item of items) {
    const k = key(item);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(item);
  }
  return groups;
}

/** A rect {x, y, w, h} for a node of `kind` at (x, y). */
function rect(kind, x, y, w = null) {
  const [dw, dh] = SIZE[kind] || [140, 26];
  return { x, y, w: w ?? dw, h: dh };
}

const num = (v) => Math.round(v * 10) / 10;

/** Number of columns for `n` compact devices in a room. */
function compactColumns(n) {
  if (n <= 1) return 1;
  if (n <= 4) return 2;
  return n <= 9 ? 3 : 4;
}

// -- one cluster -----------------------------------------------------------------------------

/**
 * The content of one room cluster placed at (ox, oy): node rects, the cluster's width and
 * height, and the rail/bus geometry its edges use. Called once with (0, 0) to measure and
 * once at the final position (cheap: a room has at most a few hundred nodes).
 */
function layoutCluster(index, room, detailed, ox, oy) {
  const nodes = new Map();
  const rail = ox + 14;
  const roomRect = rect("room", ox + PAD + 12, oy + PAD);
  nodes.set(room.id, roomRect);
  const buses = new Map();     // node id -> {rail, bus} for the room's own bus-routed edges
  const blocks = [];           // {ids, w, h, build(x, y)}
  const devices = index.byKind(room.id, "device");
  const env = index.byKind(room.id, "environment")[0];

  if (!detailed) {
    // 1. Compact: devices as cards in a grid of `cols` columns.
    const cols = compactColumns(devices.length);
    for (const d of devices) {
      blocks.push({ w: SIZE.device[0], h: SIZE.device[1], build: (x, y) => nodes.set(d.id, rect("device", x, y)),
        id: d.id });
    }
    return finishCluster(room, nodes, buses, blocks, cols, ox, oy, rail, roomRect, 12, 22, 0);
  }

  // 2. Detailed: one block per device (device, actions left, properties right) ...
  for (const d of devices) {
    const actions = index.children(d.id, "action");
    const props = orderProperties(index, d.id, index.children(d.id, "property"));
    const w = SIZE.action[0] * 2 + COL_GAP;
    const rows = Math.max(actions.length, props.length);
    blocks.push({ id: d.id, w, h: SIZE.device[1] + 10 + rows * ROW_PITCH, build: (x, y) => {
      nodes.set(d.id, rect("device", x, y, w));
      const top = y + SIZE.device[1] + 10;
      actions.forEach((a, i) => nodes.set(a.id, rect("action", x, top + i * ROW_PITCH)));
      props.forEach((p, i) => nodes.set(p.id, rect("property", x + w - SIZE.property[0], top + i * ROW_PITCH)));
    } });
  }
  // ... and one block for the room's environment with its variables.
  if (env) {
    const vars = index.children(env.id, "variable");
    blocks.push({ id: env.id, w: SIZE.environment[0], h: SIZE.environment[1] + 10 + vars.length * ROW_PITCH,
      build: (x, y) => {
        nodes.set(env.id, rect("environment", x, y));
        vars.forEach((v, i) => nodes.set(v.id, rect("variable", x, y + SIZE.environment[1] + 10 + i * ROW_PITCH)));
      } });
  }
  return finishCluster(room, nodes, buses, blocks, 0, ox, oy, rail, roomRect, BLOCK_GAP, 34, 1100);
}

/** Properties in the order of the first action that acts upon them (the rest after). */
function orderProperties(index, deviceId, props) {
  const order = new Map();
  index.children(deviceId, "action").forEach((a, i) => {
    for (const p of index.targets(a.id, "acts upon")) if (!order.has(p)) order.set(p, i);
  });
  return props.map((p, i) => [p, i]).sort((a, b) => (order.get(a[0].id) ?? 1e6) - (order.get(b[0].id) ?? 1e6)
    || a[1] - b[1]).map((pair) => pair[0]);
}

/**
 * Place the blocks in rows (a fixed number of columns when `cols` > 0, else wrapping at
 * `maxWidth`), then derive the cluster size and the bus line of every row.
 */
function finishCluster(room, nodes, buses, blocks, cols, ox, oy, rail, roomRect, gapX, gapY, maxWidth) {
  const left = ox + PAD + 14;
  const firstTop = roomRect.y + roomRect.h + 34;
  const rows = [];
  let current = null;
  for (const block of blocks) {
    const full = cols ? current && current.items.length >= cols
      : current && current.w + gapX + block.w > maxWidth;
    if (!current || full) {
      current = { items: [], w: 0, h: 0 };
      rows.push(current);
    }
    block.dx = current.w ? current.w + gapX : 0;
    current.items.push(block);
    current.w = block.dx + block.w;
    current.h = Math.max(current.h, block.h);
  }
  let y = firstTop;
  let width = roomRect.w + 12;
  const drops = [];            // {id, x, bus, top}: where a room edge reaches a block
  rows.forEach((row, r) => {
    const bus = y - (r === 0 ? 17 : gapY / 2);
    for (const block of row.items) {
      block.build(left + block.dx, y);
      drops.push({ id: block.id, x: left + block.dx + block.w / 2, bus, top: y });
    }
    width = Math.max(width, row.w + 14);
    y += row.h + gapY;
  });
  const bottom = rows.length ? y - gapY : firstTop - 17;
  return { room, nodes, rail, roomRect, drops, buses,
    w: width + 2 * PAD, h: bottom - oy + PAD };
}

// -- the graph index ------------------------------------------------------------------------

/** Lookups over the envelope: nodes by id, children by parent, edge targets by label. */
function buildIndex(graph) {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const kids = groupBy(graph.nodes.filter((n) => n.parent), (n) => n.parent);
  const cluster = groupBy(graph.nodes.filter((n) => n.cluster), (n) => n.cluster);
  const out = new Map();
  for (const e of graph.edges) {
    const key = `${e.source}|${e.label}`;
    if (!out.has(key)) out.set(key, []);
    out.get(key).push(e.target);
  }
  return {
    byId,
    children: (id, kind) => (kids.get(id) || []).filter((n) => n.kind === kind),
    byKind: (clusterId, kind) => (cluster.get(clusterId) || []).filter((n) => n.kind === kind),
    targets: (id, label) => out.get(`${id}|${label}`) || [],
  };
}

// -- edge routing ----------------------------------------------------------------------------

const mid = (r) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2 });

/** A smooth curve from the right side of `a` to the right side of `b` (an edge that must
 *  cross other nodes: it leaves and enters sideways so it is easy to follow). */
function curve(a, b) {
  const s = { x: a.x + a.w, y: a.y + a.h / 2 };
  const t = { x: b.x + b.w, y: b.y + b.h / 2 };
  const out = Math.max(s.x, t.x) + 36;
  return { d: `M${num(s.x)},${num(s.y)} C${num(out)},${num(s.y)} ${num(out)},${num(t.y)} ${num(t.x)},${num(t.y)}`,
    lx: out - 8, ly: (s.y + t.y) / 2 };
}

/** The route of one edge, or null when an endpoint has no rect. `ctx` holds the geometry of
 *  the edge's cluster (rail and bus lines) and `homeBus` the home's drops. */
function route(edge, rects, ctx, index) {
  const a = rects.get(edge.source);
  const b = rects.get(edge.target);
  if (!a || !b) return null;
  const sourceKind = index.byId.get(edge.source).kind;
  const targetKind = index.byId.get(edge.target).kind;
  // 1. The home's edge to a room: down the margin rail, along the shelf's bus, down into the room.
  if (sourceKind === "home") {
    const bus = ctx.homeBus.get(edge.target);
    const x = mid(b).x;
    return { d: `M${num(a.x + 22)},${num(a.y + a.h)} V${num(bus)} H${num(x)} V${num(b.y)}`,
      lx: x + 5, ly: b.y - 6 };
  }
  // 2. A room's edge to a device or its environment: left rail, the row's bus, down to the block.
  if (sourceKind === "room") {
    const cluster = ctx.clusterOf.get(edge.source);
    const drop = cluster && cluster.drops.find((d) => d.id === edge.target);
    if (!drop) return null;
    return { d: `M${num(a.x)},${num(a.y + a.h / 2)} H${num(cluster.rail)} V${num(drop.bus)} H${num(mid(b).x)} V${num(b.y)}`,
      lx: mid(b).x - 5, ly: drop.bus - 3, anchor: "end" };
  }
  // 3. A device's actions (left bracket) and properties (right bracket).
  if (sourceKind === "device" && edge.label === "has action") {
    return { d: `M${num(a.x)},${num(a.y + a.h / 2)} H${num(a.x - 9)} V${num(b.y + b.h / 2)} H${num(b.x)}`,
      lx: a.x - 12, ly: b.y + b.h / 2, rail: `${edge.source}|has action`, rot: -90 };
  }
  if (sourceKind === "device" && edge.label === "has property") {
    return { d: `M${num(a.x + a.w)},${num(a.y + a.h / 2)} H${num(a.x + a.w + 9)} V${num(b.y + b.h / 2)} H${num(b.x + b.w)}`,
      lx: a.x + a.w + 12, ly: b.y + b.h / 2, rail: `${edge.source}|has property`, rot: 90 };
  }
  // 4. An environment's variables (left bracket).
  if (sourceKind === "environment") {
    return { d: `M${num(a.x)},${num(a.y + a.h / 2)} H${num(a.x - 9)} V${num(b.y + b.h / 2)} H${num(b.x)}`,
      lx: a.x - 12, ly: b.y + b.h / 2, rail: `${edge.source}|has variable`, rot: -90 };
  }
  // 5. An action to the property it acts upon: across the block's gap.
  if (edge.label === "acts upon" && sourceKind === "action" && targetKind === "property") {
    const s = { x: a.x + a.w, y: a.y + a.h / 2 };
    const t = { x: b.x, y: b.y + b.h / 2 };
    const m = (s.x + t.x) / 2;
    return { d: `M${num(s.x)},${num(s.y)} C${num(m)},${num(s.y)} ${num(m)},${num(t.y)} ${num(t.x)},${num(t.y)}`,
      lx: m, ly: (s.y + t.y) / 2 - 3, anchor: "middle" };
  }
  // 6. Anything else (affects variable, observed by): a sideways curve.
  return curve(a, b);
}

// -- public ----------------------------------------------------------------------------------

/**
 * Lay out a context graph. `detailed` is true when the envelope holds the detail layer (its
 * `mode`). Returns the geometry described in the file header; nodes the layout cannot place
 * (an unknown cluster) are put in a row under the home so nothing is silently dropped.
 */
export function layoutContext(graph) {
  const detailed = graph.mode === "detailed";
  const index = buildIndex(graph);
  const rooms = graph.nodes.filter((n) => n.kind === "room");
  const home = graph.nodes.find((n) => n.kind === "home");
  // 1. Measure every cluster, then pack them in shelves of about equal width.
  const measured = rooms.map((room) => layoutCluster(index, room, detailed, 0, 0));
  const area = measured.reduce((sum, c) => sum + (c.w + CLUSTER_GAP) * (c.h + SHELF_GAP), 0);
  const widest = Math.max(0, ...measured.map((c) => c.w));
  const shelfWidth = Math.max(widest, Math.sqrt(area * (detailed ? 2.4 : 2.6)));
  const shelves = [];
  let shelf = null;
  measured.forEach((c, i) => {
    if (!shelf || shelf.w + CLUSTER_GAP + c.w > shelfWidth) {
      shelf = { items: [], w: 0, h: 0 };
      shelves.push(shelf);
    }
    shelf.items.push(i);
    shelf.w += (shelf.w ? CLUSTER_GAP : 0) + c.w;
    shelf.h = Math.max(shelf.h, c.h);
  });
  // 2. Place them: the home first, then each shelf below it.
  const rects = new Map();
  const clusters = [];
  const clusterOf = new Map();
  const homeBus = new Map();
  const homeRect = rect("home", 0, 0);
  if (home) rects.set(home.id, homeRect);
  let y = homeRect.h + 56;
  let width = homeRect.w;
  for (const row of shelves) {
    let x = LEFT;
    for (const i of row.items) {
      const placed = layoutCluster(index, rooms[i], detailed, x, y);
      for (const [id, r] of placed.nodes) rects.set(id, r);
      clusters.push({ id: rooms[i].id, x, y, w: placed.w, h: placed.h });
      clusterOf.set(rooms[i].id, placed);
      homeBus.set(rooms[i].id, y - 18);
      x += placed.w + CLUSTER_GAP;
    }
    width = Math.max(width, x - CLUSTER_GAP);
    y += row.h + SHELF_GAP;
  }
  // 3. Nodes outside every room (should not happen) go in a row below, so none vanishes.
  let strayX = LEFT;
  for (const n of graph.nodes) {
    if (rects.has(n.id)) continue;
    rects.set(n.id, rect(n.kind, strayX, y));
    strayX += (SIZE[n.kind] || [140])[0] + 12;
  }
  const height = y + (strayX > LEFT ? 40 : 0);
  // 4. Route the edges (the home's drops need the room rects, so this comes last).
  const ctx = { homeBus, clusterOf };
  const edges = [];
  for (const edge of graph.edges) {
    const routed = route(edge, rects, ctx, index);
    if (routed) edges.push({ ...edge, ...routed });
  }
  return { nodes: rects, clusters, edges, width: width + 24, height: height + 8 };
}
