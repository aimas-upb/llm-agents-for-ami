/**
 * home.js: the Home tab, the smart home as a room -> device tree with its state, and the
 * difference between the initial home and the final one (or a snapshot tick).
 *
 * The data is the backend's StateView (backend_api.md, section 5). Three views of it:
 *
 *   Diff     what changed, by room and device, each change with its cause:
 *            `agent` (a device an executed action reached), `drift` (the simulated clock
 *            moved a value) or `unattributed`
 *   Initial  the tree before the episode, the attributes that later change marked
 *   Final    the tree after, the changed attributes shown as before -> after
 *   Graph    the home as a node-and-edge graph with the part sent to the model highlighted
 *            (graphpanel.js, the same component the prompt part and the step card open)
 *
 * The cause is a device-level heuristic of the backend, not an attribute-level replay of the
 * actions, and the tab says so.
 *
 * A room starts open when it holds a change or when it was in the context sent to the model for
 * the episode's request (the graph endpoint knows the sent rooms); the others start collapsed,
 * so the rooms the request is about are the ones on screen.
 */

import { episodePath, get } from "./api.js";
import { badge, clear, details, h, heading, note, table, valueNode } from "./dom.js";
import { renderContextGraph, sentRoomTitles } from "./graphpanel.js";

const CAUSE_CLASS = { agent: "b-agent", drift: "b-mute", unattributed: "b-warn" };

// HomeBench spells the dining room `ding_room` in its state; the graph says "Dining Room".
const ROOM_ALIASES = { dingroom: "diningroom" };

/** A room name reduced to what the state keys (`living_room`) and the graph titles ("Living
 *  Room") share: lower-case letters only. */
export function roomKey(name) {
  const key = String(name).toLowerCase().replace(/[^a-z0-9]/g, "");
  return ROOM_ALIASES[key] || key;
}

/** `room/device` -> {attribute: change}, from the diff, to mark attributes in the trees. */
function changeIndex(diff) {
  const index = new Map();
  for (const device of (diff && diff.devices) || []) {
    index.set(`${device.room}/${device.device_id}`,
      new Map(device.changes.map((c) => [c.attribute, c])));
  }
  return index;
}

// -- the tree ----------------------------------------------------------------------------------------

/** One device: type, how many attributes changed, and its attributes (changed ones marked). */
function deviceNode(room, device, changes, mode) {
  const here = changes.get(`${room}/${device.device_id}`) || new Map();
  const head = h("span", { class: "dev-head" }, h("b", {}, device.device_id),
    badge(device.device_type, "b-mute"),
    here.size ? badge(`${here.size} changed`, "b-warn") : null);
  const rows = Object.entries(device.attributes || {}).map(([name, value]) => {
    const change = here.get(name);
    const cell = change && mode === "final"
      ? h("span", {}, valueNode(change.before), h("span", { class: "arrow" }, " -> "), valueNode(change.after))
      : valueNode(value);
    const row = [name, cell, change ? badge(change.cause, CAUSE_CLASS[change.cause] || "b-mute") : ""];
    row.rowClass = change ? "row-changed" : "";
    return row;
  });
  return details(head, () => table(["attribute", "value", ""], rows, "tbl-kv"), { open: here.size > 0, cls: "dev" });
}

/** One room: its own state values (temperature, humidity, ...) and its devices. */
function roomNode(room, changes, roomChanges, mode, context) {
  const moved = new Map(roomChanges.filter((c) => c.room === room.room).map((c) => [c.key, c]));
  const deviceChanges = room.devices.filter((d) => changes.has(`${room.room}/${d.device_id}`)).length;
  const inContext = Boolean(context) && context.has(roomKey(room.room));
  const head = h("span", { class: "room-head" }, h("b", {}, room.room),
    h("span", { class: "dim" }, `${room.devices.length} devices`),
    deviceChanges ? badge(`${deviceChanges} changed`, "b-warn") : null,
    inContext ? badge("in request context", "b-info", "this room was part of the context sent to the model") : null);
  return details(head, () => {
    const stateRows = Object.entries(room.state || {}).map(([key, value]) => {
      const change = moved.get(key);
      const row = [key, change && mode === "final"
        ? h("span", {}, valueNode(change.before), h("span", { class: "arrow" }, " -> "), valueNode(change.after))
        : valueNode(value), change ? badge(change.cause, CAUSE_CLASS[change.cause] || "b-mute") : ""];
      row.rowClass = change ? "row-changed" : "";
      return row;
    });
    return h("div", { class: "room-body" },
      stateRows.length ? table(["room state", "value", ""], stateRows, "tbl-kv") : null,
      room.devices.map((d) => deviceNode(room.room, d, changes, mode)));
  }, { open: deviceChanges > 0 || inContext, cls: "room" });
}

/** A whole home tree (`initial` or `final` of the StateView). */
function treeView(tree, diff, mode, context) {
  if (!tree) return note("This state is not available for the episode.", "warn");
  const changes = changeIndex(diff);
  const roomChanges = (diff && diff.room_state) || [];
  const c = tree.counts || {};
  return h("div", {},
    h("p", { class: "hint" }, `${c.rooms} rooms, ${c.devices} devices, ${c.attributes} attributes`
      + (tree.current_time ? `; clock ${tree.current_time} (tick ${tree.current_tick})` : "")
      + (context ? "; open: rooms with a change and rooms in the request's context"
        : "; open: rooms with a change (the request's context is unknown for this episode)")),
    tree.rooms.map((room) => roomNode(room, changes, roomChanges, mode, context)));
}

// -- the diff ------------------------------------------------------------------------------------------

/** One line of counts: how many devices and attributes changed and from which cause. */
function diffSummary(summary) {
  return h("div", { class: "chips" },
    badge(`${summary.changed_devices} devices changed`, "b-info"),
    badge(`${summary.changed_attributes} attributes`, "b-info"),
    badge(`${summary.room_state_changes} room-state values`, "b-info"),
    badge(`agent ${summary.agent}`, "b-agent"), badge(`drift ${summary.drift}`, "b-mute"),
    badge(`unattributed ${summary.unattributed}`, summary.unattributed ? "b-warn" : "b-mute"),
    summary.added_devices ? badge(`${summary.added_devices} added`, "b-warn") : null,
    summary.removed_devices ? badge(`${summary.removed_devices} removed`, "b-warn") : null);
}

/** The rooms sent to the model, as a line above the diff (nothing when the context is unknown). */
function contextLine(titles) {
  if (!titles) return null;
  return h("div", { class: "chips" }, h("span", { class: "dim" }, "Rooms in the request's context: "),
    titles.length ? titles.map((t) => badge(t, "b-info")) : h("span", { class: "dim" }, "none"));
}

/** The diff by device, agent-touched devices first. */
function diffView(diff) {
  if (!diff) return note("No diff: the initial or the final state is missing (see the notes above).", "warn");
  const root = h("div", {}, diffSummary(diff.summary));
  const devices = [...diff.devices].sort((a, b) => Number(b.touched_by_agent) - Number(a.touched_by_agent));
  if (!devices.length && !diff.room_state.length) root.append(note("Nothing changed between the two states.", "info"));
  for (const device of devices) {
    root.append(h("div", { class: "diff-dev" },
      h("div", { class: "dev-head" }, h("b", {}, `${device.room} / ${device.device_id}`), badge(device.device_type, "b-mute"),
        device.touched_by_agent ? badge("touched by the agent", "b-agent") : null),
      table(["attribute", "before", "after", "cause"], device.changes.map((c) => [
        c.attribute, valueNode(c.before), valueNode(c.after), badge(c.cause, CAUSE_CLASS[c.cause] || "b-mute")]), "tbl-kv")));
  }
  if (diff.room_state.length) {
    root.append(heading("Room state"), table(["room", "value", "before", "after", "cause"], diff.room_state.map((c) => [
      c.room, c.key, valueNode(c.before), valueNode(c.after), badge(c.cause, CAUSE_CLASS[c.cause] || "b-mute")]), "tbl-kv"));
  }
  for (const [label, list] of [["Added devices", diff.added_devices], ["Removed devices", diff.removed_devices]]) {
    if (list && list.length) root.append(heading(label), h("div", { class: "chips" }, list.map((d) => badge(String(d.device_id || d), "b-warn"))));
  }
  return root;
}

// -- the tab ---------------------------------------------------------------------------------------------

/** The Home tab: fetched when opened (the state is a separate, larger request). */
export function renderHome(view) {
  const root = h("div", { class: "home" });
  const body = h("div", {});
  const path = `${episodePath(view.suite, view.run, view.episode)}/state`;
  let mode = "diff";
  let data = null;
  let context = null;              // room keys of the sent context; null when unknown
  let sentTitles = null;           // the same rooms as the graph titles them
  let graphPanel = null;           // built on first use, kept so switching views keeps its state

  // 1. The controls: which view, and which snapshot when the episode kept some.
  const draw = () => {
    clear(body);
    if (mode === "graph") {
      graphPanel = graphPanel || renderContextGraph(view);
      body.append(graphPanel);
      return;
    }
    if (!data) return;
    for (const text of data.notes || []) body.append(note(text, "warn"));
    if (mode === "diff") body.append(contextLine(sentTitles), diffView(data.diff));
    else body.append(treeView(data[mode], data.diff, mode, context));
  };
  const controls = h("div", { class: "controls" });
  for (const [id, label] of [["diff", "Diff"], ["initial", "Initial home"], ["final", "Final home"], ["graph", "Graph"]]) {
    controls.append(h("button", { class: `mini-tab${id === mode ? " active" : ""}`, "data-tab": id, onclick: () => {
      mode = id;
      for (const b of controls.querySelectorAll(".mini-tab")) b.classList.toggle("active", b.dataset.tab === id);
      draw();
    } }, label));
  }
  const load = (at) => {
    clear(body).append(h("span", { class: "dim" }, "Loading the home state..."));
    get(at === null || at === "final" ? path : `${path}?at=${at}`).then((state) => {
      data = state;
      draw();
    }).catch((error) => clear(body).append(note(`The state could not be loaded: ${error.message}`, "bad")));
  };
  root.append(controls, body);

  // 2. The first load decides whether snapshots exist; if they do, offer them.
  Promise.all([get(path), sentRoomTitles(view)]).then(([state, sent]) => {
    data = state;
    sentTitles = sent;
    context = sent ? new Set(sent.map(roomKey)) : null;
    if (state.snapshot_ticks && state.snapshot_ticks.length) {
      const select = h("select", { onchange: () => load(select.value) },
        h("option", { value: "final" }, "final state"),
        state.snapshot_ticks.map((t) => h("option", { value: t }, `snapshot at tick ${t}`)));
      controls.append(h("label", { class: "inline" }, "State: ", select));
    }
    controls.append(h("span", { class: "dim" }, `initial home from the ${state.initial_source === "trace" ? "capture trace"
      : state.initial_source === "benchmark" ? "benchmark (rebuilt offline)" : "nowhere (unavailable)"}`));
    draw();
  }).catch((error) => body.append(note(`The state could not be loaded: ${error.message}`, "bad")));
  body.append(h("span", { class: "dim" }, "Loading the home state..."));
  root.append(note("The cause of a change is a device-level heuristic: a successful action reached the device (agent), or the simulated clock moved the value (drift). It is not a replay of the actions.", "info"));
  return root;
}
